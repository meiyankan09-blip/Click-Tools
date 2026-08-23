"""后台监控引擎：轮询屏幕 → 命中触发条件 → 执行点击序列。"""

import threading
import time
from pathlib import Path

from . import keys
from .constants import (
    ACTION_KEY,
    AMBIGUITY_MARGIN,
    ACTION_TEXT,
    ACTION_TO_LABEL,
    DEFAULT_COOLDOWN,
    DEFAULT_OCR_SCALE,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_TRIGGER_CONF,
    IMAGE_ACTIONS,
    MIN_SCAN_INTERVAL,
    MODE_IMAGE,
    MODE_SHORT_NAME,
    MODE_TEXT,
    MODE_TEXT_AND_IMAGE,
    MODE_TEXT_OR_IMAGE,
    MODES_NEEDING_IMAGE,
    MODES_NEEDING_TEXT,
    MOUSE_BUTTONS,
    STOP_HOTKEY,
    TEMPLATE_POLL_INTERVAL,
)
from .vision import (OcrEngine, capture_screen, click_at, count_matches,
                     imread_unicode, match_template)


def validate_config(trigger_mode, keywords, trigger_image, steps):
    """校验一份监控配置。

    返回 (标题, 说明) 描述第一个问题；全部合法返回 None。
    界面拿标题做弹窗抬头，引擎只用说明写状态栏 —— 重构前两边各写了
    一套判断，措辞还不一致。
    """
    if trigger_mode in MODES_NEEDING_TEXT and not keywords:
        return "缺少关键词", "文字触发模式下请输入至少一个触发关键词"

    if trigger_mode in MODES_NEEDING_IMAGE:
        if not trigger_image or not Path(trigger_image).exists():
            return "缺少触发图片", "图像触发模式下请选择触发图片"

    if not steps:
        return "缺少步骤", "请至少添加一个点击步骤"

    for i, s in enumerate(steps):
        problem = _validate_step(i, s)
        if problem:
            return problem

    return None


def _validate_step(i, step):
    """单个步骤的校验，按动作类型分别要求。"""
    n = i + 1
    if step.action in IMAGE_ACTIONS:
        if not step.image_path or not Path(step.image_path).exists():
            return "步骤图片缺失", f"步骤 {n} 的按钮图片不存在，请重新选择"
        return None

    if step.action == ACTION_TEXT:
        if not step.value:
            return "缺少文本", f"步骤 {n} 是「输入文本」，但没填要输入的内容"
        return None

    if step.action == ACTION_KEY:
        error = keys.combo_error(step.value)
        if error:
            return "按键有误", f"步骤 {n}：{error}"
        return None

    return "未知动作", f"步骤 {n} 的动作类型无法识别：{step.action}"


class MonitorEngine:
    """后台引擎"""

    def __init__(self):
        self._running = False
        self._thread = None
        self._ocr = OcrEngine()
        self._last_trigger_time = 0.0
        self._last_trigger_score = 0.0
        self._stop_hotkey_registered = False

        # ---- 触发条件 ----
        self.trigger_mode = MODE_TEXT
        self.keywords: list[str] = []
        self.keyword_mode = "any"          # "any" | "all"
        self.trigger_image: str | None = None
        self.trigger_image_conf = DEFAULT_TRIGGER_CONF

        # ---- 扫描参数 ----
        self.scan_interval = DEFAULT_SCAN_INTERVAL
        self.cooldown = DEFAULT_COOLDOWN
        self.scan_region = None            # (x, y, w, h)；None 表示全屏
        self.ocr_scale = DEFAULT_OCR_SCALE
        self.steps: list = []

        # ---- 回调（由界面接管）----
        self.on_status = lambda msg: None
        self.on_triggered = lambda reason: None
        self.on_step_start = lambda i, s: None
        # reason 只在失败时有值，界面靠它把「没找到」和「不敢点」区分开写进日志
        self.on_step_done = lambda i, s, ok=True, reason="": None
        self.on_sequence_done = lambda: None
        self.on_stopped = lambda: None

    # ==================== 配置 ====================

    def configure(self, **kwargs):
        for k, v in kwargs.items():
            if hasattr(self, k):
                setattr(self, k, v)

    def set_steps(self, steps: list):
        self.steps = steps

    def init_ocr(self):
        self.on_status("正在加载 OCR 模型（首次需下载约 100MB，请稍候）…")
        self._ocr.init()
        self.on_status("OCR 模型就绪，可以开始监控")

    # ==================== 启停 ====================

    def start(self) -> bool:
        """启动监控。返回 True 表示已启动，False 表示校验未通过。"""
        if self._running:
            return True

        # 等待上一次监控线程彻底退出，避免快速「停止→开始」累积线程
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=2.0)

        problem = validate_config(self.trigger_mode, self.keywords,
                                  self.trigger_image, self.steps)
        if problem:
            self.on_status(f"无法启动：{problem[1]}")
            return False

        # 防御性钳制：扫描间隔过小或为负数时，主循环会空转烧 CPU
        self.scan_interval = max(MIN_SCAN_INTERVAL, self.scan_interval)

        self._running = True
        self._thread = threading.Thread(target=self._loop_guarded, daemon=True)
        self._thread.start()
        self._register_hotkey()
        return True

    def stop(self):
        self._running = False
        self._cleanup_hotkey()
        self.on_stopped()

    # ==================== 急停热键 ====================

    def _register_hotkey(self):
        try:
            import keyboard
            if not self._stop_hotkey_registered:
                keyboard.add_hotkey(STOP_HOTKEY, self.stop)
                self._stop_hotkey_registered = True
        except Exception:
            pass

    def _cleanup_hotkey(self):
        self._stop_hotkey_registered = False
        try:
            import keyboard
        except Exception:
            return
        # 按 F2 时 stop() 运行在 keyboard 库的监听线程里，
        # 在该线程内直接 remove_hotkey 有死锁风险，放到独立线程移除
        threading.Thread(target=self._safe_remove_hotkey,
                         args=(keyboard,), daemon=True).start()

    @staticmethod
    def _safe_remove_hotkey(keyboard):
        try:
            keyboard.remove_hotkey(STOP_HOTKEY)
        except Exception:
            pass

    # ==================== 主循环 ====================

    def _loop_guarded(self):
        """兜底保护：任何未捕获异常都要让界面复位，而不是静默卡死"""
        try:
            self._loop()
        except Exception as e:
            self._running = False
            self.on_status(f"引擎异常退出：{e}")
            self._cleanup_hotkey()
            self.on_stopped()

    def _loop(self):
        tm = self.trigger_mode
        self.on_status(f"开始监控（{MODE_SHORT_NAME.get(tm, tm)}模式）…")

        need_ocr = tm in MODES_NEEDING_TEXT
        need_image = tm in MODES_NEEDING_IMAGE

        while self._running:
            triggered = False
            trigger_reason = ""
            image_hit_for_and = False

            # --- 图像检测（比 OCR 快，先做）---
            if need_image:
                if self._check_trigger_image():
                    score = self._last_trigger_score
                    self.on_status(f"图像命中（置信度 {score:.0%}）")
                    if tm in (MODE_IMAGE, MODE_TEXT_OR_IMAGE):
                        triggered = True
                        trigger_reason = f"检测到触发图片 (置信度 {score:.0%})"
                    elif tm == MODE_TEXT_AND_IMAGE:
                        image_hit_for_and = True
                else:
                    self.on_status(
                        f"图像未命中（最佳匹配 {self._last_trigger_score:.0%}，"
                        f"阈值 {self.trigger_image_conf:.0%}）")

            # --- 文字检测 ---
            if need_ocr and not triggered:
                self.on_status("OCR 识别中…")
                matched = self._match_keywords(self._ocr_screen())
                if matched:
                    if tm in (MODE_TEXT, MODE_TEXT_OR_IMAGE):
                        triggered = True
                        trigger_reason = f"检测到关键词: {matched}"
                    elif tm == MODE_TEXT_AND_IMAGE and image_hit_for_and:
                        triggered = True
                        trigger_reason = f"检测到关键词: {matched}（图像+文字同时命中）"

            # --- 触发 ---
            if triggered:
                now = time.time()
                if now - self._last_trigger_time >= self.cooldown:
                    self._last_trigger_time = now
                    self.on_status(f"触发：{trigger_reason}")
                    self.on_triggered(trigger_reason)
                    self._execute_sequence()
                    self.on_sequence_done()
                else:
                    self.on_status("冷却中…")

            self._sleep(self.scan_interval)

        self.on_status("监控已停止")

    def _sleep(self, seconds):
        """可中断的等待：每 0.1 秒检查一次停止标志。"""
        for _ in range(max(1, int(seconds * 10))):
            if not self._running:
                return
            time.sleep(0.1)

    # ==================== 检测 ====================

    def _check_trigger_image(self) -> bool:
        """检测触发图片是否出现，顺便把最佳分数记到 _last_trigger_score。"""
        if not self.trigger_image:
            return False
        try:
            needle = imread_unicode(self.trigger_image)
            if needle is None:
                self._last_trigger_score = 0.0
                self.on_status(f"无法读取触发图片：{self.trigger_image}")
                return False
            screen = capture_screen(self.scan_region)
            m = match_template(screen, needle, self.trigger_image_conf)
            self._last_trigger_score = m.score
            if m.box is None:
                return False
            if self._is_ambiguous(m, self.trigger_image_conf):
                self.on_status(
                    f"触发图片在屏幕上有多处相似（最佳 {m.score:.1%}，"
                    f"次佳 {m.runner_up:.1%}），不可信，已忽略")
                return False
            return True
        except Exception:
            self._last_trigger_score = 0.0
            return False

    @staticmethod
    def _is_ambiguous(match, confidence) -> bool:
        """次佳也过了阈值、且和最佳几乎一样高 —— 说明模板认不出唯一目标。"""
        return (match.runner_up >= confidence
                and match.score - match.runner_up < AMBIGUITY_MARGIN)

    def _ocr_screen(self) -> list:
        if not self._ocr.ready:
            return []
        try:
            return self._ocr.read_texts(capture_screen(self.scan_region),
                                        self.ocr_scale)
        except Exception as e:
            self.on_status(f"OCR 出错：{e}")
            return []

    def _match_keywords(self, texts):
        """返回命中的关键词串；未命中返回 None。"""
        if not self.keywords:
            return None
        matched = [kw for kw in self.keywords
                   if any(kw.lower() in t.lower() for t in texts)]
        if self.keyword_mode == "all" and len(matched) != len(self.keywords):
            return None
        return ", ".join(matched) if matched else None

    # ==================== 序列执行 ====================

    def _execute_sequence(self):
        for i, step in enumerate(self.steps):
            if not self._running:
                self.on_status("序列已中断")
                return

            self.on_step_start(i, step)
            if step.wait_before > 0:
                time.sleep(step.wait_before)
            if not self._running:
                return

            ok, reason = self._run_step(i, step)
            self.on_step_done(i, step, ok, reason)

            if step.wait_after > 0:
                time.sleep(step.wait_after)

        self.on_status("序列执行完毕")

    def _run_step(self, i, step):
        """执行一个步骤，返回 (是否成功, 失败原因)。

        原因要一路带回界面写进日志 —— 「屏幕上没有这张图」和「有一堆长得
        一样的、不敢点」是完全不同的问题，只写「超时未找到」会让人白排查。
        """
        label = ACTION_TO_LABEL.get(step.action, step.action)
        n = i + 1
        try:
            if step.action in IMAGE_ACTIONS:
                return self._run_mouse_step(n, step, label)
            if step.action == ACTION_TEXT:
                keys.type_text(step.value)
                self.on_status(f"步骤 {n}：已输入 {len(step.value)} 个字符")
                return True, ""
            if step.action == ACTION_KEY:
                keys.send_keys(step.value)
                self.on_status(f"步骤 {n}：已按下 {step.value}")
                return True, ""
            reason = f"未知动作 {step.action}"
            self.on_status(f"步骤 {n}：{reason}")
            return False, reason
        except Exception as e:
            reason = f"{label}出错：{e}"
            self.on_status(f"步骤 {n}（{label}）出错：{e}")
            return False, reason

    def _run_mouse_step(self, n, step, label):
        loc, reason = self._wait_for_image(step.image_path, step.confidence,
                                           step.timeout)
        if loc is None:
            self.on_status(f"步骤 {n}：{reason}")
            return False, reason
        button, clicks = MOUSE_BUTTONS[step.action]
        cx = loc.left + loc.width // 2
        cy = loc.top + loc.height // 2
        click_at(cx + step.offset_x, cy + step.offset_y, button=button, clicks=clicks)
        self.on_status(f"步骤 {n}：已{label}")
        return True, ""

    def _wait_for_image(self, path, conf, timeout):
        """轮询等待目标图片出现。

        返回 (Box | None, 失败原因)。原因用来区分「屏幕上没有」和
        「有一堆长得一样的、不敢点」—— 后者是模板本身的问题，
        提示语得说清楚，否则用户只会看到「超时未找到」一头雾水。
        """
        needle = imread_unicode(path)
        if needle is None:
            return None, f"图片无法读取：{path}"

        saw_ambiguous = None
        deadline = time.time() + timeout
        while self._running and time.time() < deadline:
            try:
                screen = capture_screen(self.scan_region)
                m = match_template(screen, needle, conf)
                if m.box is not None:
                    if not self._is_ambiguous(m, conf):
                        return m.box, ""
                    saw_ambiguous = (screen, m)
            except Exception:
                pass
            time.sleep(TEMPLATE_POLL_INTERVAL)

        if saw_ambiguous is not None:
            screen, m = saw_ambiguous
            try:
                n = count_matches(screen, needle, conf)
            except Exception:
                n = 0
            where = f"屏幕上有 {n} 处" if n > 1 else "屏幕上有多处"
            return None, (f"这张图特征太少，{where}长得一样"
                          f"（最佳 {m.score:.1%}，次佳 {m.runner_up:.1%}），"
                          "不敢点。建议重新截图时把周围多框一点，再用偏移对准目标")
        return None, "超时未找到"
