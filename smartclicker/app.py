"""主窗口。

布局是固定三段：顶部标题栏、底部状态+控制栏，中间放三张卡片
（触发条件 / 动作序列 / 运行日志）。动作序列卡片吃掉剩余空间，
所以整个界面只有步骤列表一个纵向滚动区 —— 重构前是外层滚动里
再套步骤滚动再套截图库横向滚动，一共三层。
"""

import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk

from . import profiles
from .config_io import decode_steps, encode_steps
from .constants import (
    DEFAULT_COOLDOWN,
    DEFAULT_MODE_LABEL,
    DEFAULT_OCR_SCALE,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_STEP_CONF,
    DEFAULT_TRIGGER_CONF,
    DEFAULT_TRIGGER_CONF_TEXT,
    KEEP_SCREENSHOTS,
    MIN_SCAN_INTERVAL,
    MODE_LABEL_TO_MODE,
    MODE_LABELS,
    MODES_NEEDING_IMAGE,
    MODES_NEEDING_TEXT,
    Size,
    Theme,
)
from .engine import MonitorEngine, validate_config
from .vision import (capture_screen, count_matches, imread_unicode,
                     match_template)
from .models import Step
from .paths import (SCREENSHOTS_DIR, list_screenshots, resource_path,
                    to_absolute, to_relative)
from .screenshot import ScreenshotTool
from . import thumbs
from .widgets import (HoverPreview, StepRow, elide, read_float,
                      set_widget_state)

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

IMAGE_FILETYPES = [("图片", "*.png *.jpg *.jpeg *.bmp"), ("所有", "*.*")]
LABEL_WIDTH = 66   # 触发条件区左侧标签列宽，保证各行对齐


class App(ctk.CTk):

    def __init__(self, startup_profile):
        """startup_profile 由 chooser.resolve_startup_profile() 事先定好。"""
        super().__init__()

        self.title("智能按钮点击器")
        # 高度按内容实际需要定：4 行触发条件 + 列表兜底 + 日志 + 底栏
        self.geometry("640x820")
        self.minsize(600, 740)

        self.engine = MonitorEngine()
        self.screenshot_tool = ScreenshotTool(self._on_ss_saved)
        self.screenshot_tool.on_cancel = self._on_ss_cancel

        self._step_rows: list[StepRow] = []
        self._trigger_img_path: str | None = None
        self._current_profile: str | None = None
        self._closing = False          # 关闭过程中不再让引擎回调碰控件
        # 截图完成后要把结果给谁：触发图片还是新步骤
        self._pending_capture = None   # None | "trigger" | "step"

        self._set_window_icon()
        self._wire_engine_callbacks()
        self._build_ui()
        self._refresh_ss_list()
        self._startup_flow(startup_profile)

    # ==================== 启动流程 ====================

    def _startup_flow(self, name):
        """加载指定配置并应用全局设置。

        「选哪份配置」由 chooser.resolve_startup_profile() 在主窗口创建之前
        决定 —— 把选择框放在这里会让它的嵌套事件循环跑进 CTk 的启动阶段。
        """
        settings = profiles.read_settings()
        theme = settings.get("theme", "Dark")
        ctk.set_appearance_mode(theme)
        self._theme_btn.configure(text="深色" if theme == "Light" else "浅色")

        self._refresh_profile_list()
        self._load_profile(name)
        self.after(500, self._init_ocr_async)

    def _set_window_icon(self):
        """标题栏与任务栏图标。"""
        ico = resource_path("assets/icon.ico")
        if not ico.exists():
            return
        try:
            self.iconbitmap(str(ico))
            # CTk 在 __init__ 之后还会自己动一次标题栏，延迟再设一遍才吃得住
            self.after(250, lambda: self.iconbitmap(str(ico)))
        except Exception:
            pass

    def _wire_engine_callbacks(self):
        """引擎跑在后台线程，回调一律经 after(0, ...) 弹回主线程。

        窗口关闭时 destroy() 会停引擎，引擎又会回调 on_stopped —— 那时控件
        已经销毁了。两处都挡一道 _closing，避免回调打在废弃控件上。
        """
        def ui(fn):
            def bounce(*a, **kw):
                if self._closing:
                    return
                self.after(0, lambda: None if self._closing else fn(*a, **kw))
            return bounce

        self.engine.on_status = ui(self._status)
        self.engine.on_triggered = ui(lambda r: self._log(f"触发：{r}"))
        self.engine.on_step_start = ui(lambda i, s: self._log(f"步骤 {i + 1} 开始"))
        self.engine.on_step_done = ui(
            lambda i, s, ok=True, reason="": self._log(
                f"步骤 {i + 1} 完成" if ok else f"步骤 {i + 1} 失败：{reason or '未找到目标'}"))
        self.engine.on_sequence_done = ui(lambda: self._log("序列执行完毕，继续监控…"))
        self.engine.on_stopped = ui(self._on_stopped)

    # ==================== UI 构建 ====================

    def _build_ui(self):
        # pack 顺序决定空间分配：先占掉上下两端，剩下的给中间
        self._build_header()
        self._build_footer()
        self._build_log_card()
        self._build_trigger_card()
        self._build_sequence_card()   # expand=True，吃掉剩余空间

    def _build_header(self):
        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.pack(side="top", fill="x", padx=Size.PAD, pady=(Size.PAD, Size.GAP))

        ctk.CTkLabel(bar, text="智能按钮点击器",
                     font=ctk.CTkFont(size=19, weight="bold")).pack(side="left")

        # 配置选择器。副标题让位给它 —— 当前用哪份配置比一句说明重要得多
        ctk.CTkLabel(bar, text="配置", font=ctk.CTkFont(size=12),
                     text_color=Theme.MUTED_TEXT).pack(side="left", padx=(16, 5))
        self._profile_var = ctk.StringVar(value="")
        self._profile_menu = ctk.CTkOptionMenu(bar, values=[""], width=132, height=28,
                                               font=ctk.CTkFont(size=12),
                                               variable=self._profile_var,
                                               command=self._on_profile_selected)
        self._profile_menu.pack(side="left")
        self._profile_more_btn = self._ghost_button(bar, "⋯", self._open_profile_menu,
                                                    width=30)
        self._profile_more_btn.pack(side="left", padx=(4, 0))

        self._save_btn = self._ghost_button(bar, "保存", self._save_config, width=54)
        self._save_btn.pack(side="right")
        self._theme_btn = self._ghost_button(bar, "浅色", self._toggle_theme, width=54)
        self._theme_btn.pack(side="right", padx=(0, 6))

    def _build_trigger_card(self):
        _head, body = self._card("触发条件", side="top")

        # --- 触发模式 + 扫描参数 ---
        self._mode_row = ctk.CTkFrame(body, fg_color="transparent")
        self._field_label(self._mode_row, "触发模式")
        self._trigger_mode_var = ctk.StringVar(value=DEFAULT_MODE_LABEL)
        self._trigger_mode_menu = ctk.CTkOptionMenu(
            self._mode_row, values=MODE_LABELS, variable=self._trigger_mode_var,
            width=118, command=self._on_mode_changed)
        self._trigger_mode_menu.pack(side="left")

        self._scan_int_entry = self._suffixed_entry(self._mode_row, "扫描间隔",
                                                    DEFAULT_SCAN_INTERVAL, "秒")
        self._cooldown_entry = self._suffixed_entry(self._mode_row, "冷却",
                                                    DEFAULT_COOLDOWN, "秒")

        # --- 关键词 ---
        self._kw_row = ctk.CTkFrame(body, fg_color="transparent")
        self._field_label(self._kw_row, "关键词")
        self._kw_entry = ctk.CTkEntry(self._kw_row, height=30,
                                      placeholder_text="逗号分隔，例: 更新完成, 安装完毕, 操作成功")
        self._kw_entry.pack(side="left", fill="x", expand=True)

        # --- 触发图片 ---
        self._img_row = ctk.CTkFrame(body, fg_color="transparent")
        self._field_label(self._img_row, "触发图片")
        self._trigger_img_btn = self._ghost_button(self._img_row, "选择",
                                                   self._pick_trigger_image, width=48)
        self._trigger_img_btn.pack(side="left")
        self._trigger_capture_btn = self._ghost_button(self._img_row, "截取",
                                                       self._capture_trigger, width=48)
        self._trigger_capture_btn.pack(side="left", padx=(4, 8))
        self._trigger_img_label = ctk.CTkLabel(self._img_row, text="未选择", anchor="w",
                                               compound="left",
                                               font=ctk.CTkFont(size=12),
                                               text_color=Theme.MUTED_TEXT)
        self._trigger_img_label.pack(side="left", padx=(0, 14))
        HoverPreview(self._trigger_img_label, lambda: self._trigger_img_path)
        ctk.CTkLabel(self._img_row, text="精度", font=ctk.CTkFont(size=12),
                     text_color=Theme.MUTED_TEXT).pack(side="left", padx=(0, 4))
        self._trigger_img_conf_entry = ctk.CTkEntry(self._img_row, width=54, height=28)
        self._trigger_img_conf_entry.insert(0, DEFAULT_TRIGGER_CONF_TEXT)
        self._trigger_img_conf_entry.pack(side="left")

        # --- OCR 缩放 ---
        self._ocr_row = ctk.CTkFrame(body, fg_color="transparent")
        self._field_label(self._ocr_row, "OCR 缩放")
        self._scale_var = ctk.DoubleVar(value=DEFAULT_OCR_SCALE)
        self._scale_slider = ctk.CTkSlider(self._ocr_row, from_=0.2, to=1.0,
                                           variable=self._scale_var,
                                           width=150, number_of_steps=16)
        self._scale_slider.pack(side="left")
        self._scale_label = ctk.CTkLabel(self._ocr_row, text=f"{DEFAULT_OCR_SCALE:.1f}",
                                         width=28, font=ctk.CTkFont(size=12))
        self._scale_label.pack(side="left", padx=6)
        ctk.CTkLabel(self._ocr_row, text="越小越快，越大越准", font=ctk.CTkFont(size=11),
                     text_color=Theme.MUTED_TEXT).pack(side="left")
        self._scale_var.trace_add("write", lambda *a: self._scale_label.configure(
            text=f"{self._scale_var.get():.1f}"))

        # 各行按固定顺序显隐，见 _on_mode_changed
        self._trigger_rows = (self._mode_row, self._kw_row, self._img_row, self._ocr_row)
        self._on_mode_changed(DEFAULT_MODE_LABEL)

    def _build_sequence_card(self):
        head, body = self._card("动作序列", side="top", expand=True)

        self._capture_step_btn = self._ghost_button(head, "截取按钮", self._capture_step,
                                                    width=72)
        self._capture_step_btn.pack(side="right")
        self._add_step_btn = ctk.CTkButton(head, text="＋ 添加步骤", width=88, height=28,
                                           font=ctk.CTkFont(size=12),
                                           command=self._add_step)
        self._add_step_btn.pack(side="right", padx=(0, 6))

        # --- 截图库 ---
        # 先把截图库钉在卡片底部再 pack 步骤列表：步骤列表是 expand=True，
        # 空间不足时 Tk 会把它后面 pack 的兄弟压成 0 高
        self._ss_container = ctk.CTkScrollableFrame(
            body, height=Size.GALLERY_HEIGHT, fg_color=Theme.INSET,
            corner_radius=8, orientation="horizontal")
        self._ss_container.pack(side="bottom", fill="x")

        gallery_head = ctk.CTkFrame(body, fg_color="transparent")
        gallery_head.pack(side="bottom", fill="x", pady=(Size.GAP, 2))
        ctk.CTkLabel(gallery_head, text="截图库（点击加入序列）",
                     font=ctk.CTkFont(size=11), anchor="w",
                     text_color=Theme.MUTED_TEXT).pack(side="left")
        self._cleanup_btn = self._ghost_button(gallery_head, "清理",
                                               self._cleanup_screenshots,
                                               width=44, height=24)
        self._cleanup_btn.pack(side="right")

        self._step_container = ctk.CTkScrollableFrame(body, fg_color=Theme.INSET,
                                                      corner_radius=8,
                                                      height=Size.STEP_LIST_MIN)
        self._step_container.pack(side="top", fill="both", expand=True)

    def _build_log_card(self):
        _head, body = self._card("运行日志", side="bottom")
        self._log_box = ctk.CTkTextbox(body, height=Size.LOG_HEIGHT,
                                       font=("Consolas", 12),
                                       fg_color=Theme.LOG_BG, text_color=Theme.LOG_FG,
                                       corner_radius=8, wrap="word",
                                       activate_scrollbars=True)
        self._log_box.pack(fill="both", expand=True)
        self._log_box.configure(state="disabled")

    def _build_footer(self):
        # 先 pack 控制条再 pack 分隔线，side="bottom" 是自下而上堆的，
        # 这样分隔线才落在控制条上方
        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.pack(side="bottom", fill="x", padx=Size.PAD, pady=Size.INNER)
        ctk.CTkFrame(self, height=1, fg_color=Theme.BORDER,
                     corner_radius=0).pack(side="bottom", fill="x")

        self._stop_btn = ctk.CTkButton(bar, text="停止 (F2)", width=118, height=38,
                                       font=ctk.CTkFont(size=14, weight="bold"),
                                       fg_color=Theme.DANGER, hover_color=Theme.DANGER_HOVER,
                                       state="disabled", command=self._stop)
        self._stop_btn.pack(side="right")
        self._start_btn = ctk.CTkButton(bar, text="开始监控", width=118, height=38,
                                        font=ctk.CTkFont(size=14, weight="bold"),
                                        command=self._start)
        self._start_btn.pack(side="right", padx=(0, 8))

        self._status_var = ctk.StringVar(value="正在初始化 OCR...")
        ctk.CTkLabel(bar, textvariable=self._status_var, anchor="w",
                     font=ctk.CTkFont(size=12)).pack(side="left", fill="x",
                                                     expand=True, padx=(2, 10))

    # ==================== UI 小工具 ====================

    def _card(self, title, side="top", expand=False):
        """一张带标题的卡片，返回 (标题行, 内容区)。标题行右侧可以塞操作按钮。"""
        outer = ctk.CTkFrame(self, fg_color=Theme.CARD, corner_radius=10)
        outer.pack(side=side, fill="both" if expand else "x", expand=expand,
                   padx=Size.PAD, pady=(0, Size.GAP))

        head = ctk.CTkFrame(outer, fg_color="transparent")
        head.pack(fill="x", padx=Size.INNER, pady=(Size.INNER, 6))
        ctk.CTkLabel(head, text=title, anchor="w",
                     font=ctk.CTkFont(size=14, weight="bold")).pack(side="left")

        body = ctk.CTkFrame(outer, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=Size.INNER, pady=(0, Size.INNER))
        return head, body

    @staticmethod
    def _ghost_button(parent, text, command, width=60, height=28):
        """次级按钮：描边不填色，避免和主操作抢视觉重量。"""
        return ctk.CTkButton(parent, text=text, width=width, height=height,
                             font=ctk.CTkFont(size=12), fg_color="transparent",
                             hover_color=Theme.SUBTLE_HOVER, border_width=1,
                             border_color=Theme.BORDER, text_color=("gray20", "gray85"),
                             command=command)

    @staticmethod
    def _field_label(parent, text):
        ctk.CTkLabel(parent, text=text, width=LABEL_WIDTH, anchor="w",
                     font=ctk.CTkFont(size=12)).pack(side="left")

    @staticmethod
    def _suffixed_entry(parent, label, default, suffix):
        """「标签 [输入框] 单位」三件套。"""
        ctk.CTkLabel(parent, text=label, font=ctk.CTkFont(size=12),
                     text_color=Theme.MUTED_TEXT).pack(side="left", padx=(14, 5))
        entry = ctk.CTkEntry(parent, width=54, height=28)
        entry.insert(0, str(default))
        entry.pack(side="left")
        ctk.CTkLabel(parent, text=suffix, font=ctk.CTkFont(size=12),
                     text_color=Theme.MUTED_TEXT).pack(side="left", padx=(4, 0))
        return entry

    # ==================== 配置管理 ====================

    def _refresh_profile_list(self):
        names = profiles.list_profiles() or [profiles.DEFAULT_PROFILE_NAME]
        self._profile_menu.configure(values=names)

    def _load_profile(self, name):
        """把一份配置加载到界面上。"""
        self._current_profile = name
        self._profile_var.set(name)
        profiles.write_settings({"last_profile": name})
        try:
            self._apply_config(profiles.read_profile(name) or {})
            self._log(f"已加载配置「{name}」")
        except Exception as e:
            self._log(f"加载配置失败：{e}")

    def _on_profile_selected(self, name):
        """下拉框切换：先把当前配置存住，再加载新的。"""
        if name == self._current_profile:
            return
        self._save_config()
        self._load_profile(name)

    def _open_profile_menu(self):
        menu = tk.Menu(self, tearoff=0)
        menu.add_command(label="新建配置…", command=self._new_profile)
        menu.add_command(label="另存为…", command=self._save_as_profile)
        menu.add_command(label="重命名…", command=self._rename_profile)
        menu.add_separator()
        menu.add_command(label="删除当前配置", command=self._delete_profile)
        btn = self._profile_more_btn
        try:
            menu.tk_popup(btn.winfo_rootx(), btn.winfo_rooty() + btn.winfo_height())
        finally:
            menu.grab_release()

    def _ask_profile_name(self, title, prompt, default=""):
        """弹输入框要一个合法的配置名；取消或不合法返回 None。"""
        raw = ctk.CTkInputDialog(title=title, text=prompt).get_input()
        if raw is None:
            return None
        name = profiles.sanitize_name(raw)
        if not name:
            messagebox.showwarning("名字不可用",
                                   r'配置名不能为空，也不能包含 \ / : * ? " < > |')
            return None
        return name

    def _new_profile(self):
        name = self._ask_profile_name("新建配置", "给新配置起个名字：")
        if not name:
            return
        self._save_config()
        name = profiles.unique_name(name)
        profiles.write_profile(name, {})
        self._refresh_profile_list()
        self._load_profile(name)

    def _save_as_profile(self):
        name = self._ask_profile_name("另存为", "新配置的名字：",
                                      self._current_profile or "")
        if not name:
            return
        if profiles.exists(name) and not messagebox.askyesno(
                "已存在", f"配置「{name}」已存在，覆盖它吗？"):
            return
        profiles.write_profile(name, self._collect_config())
        self._refresh_profile_list()
        self._load_profile(name)

    def _rename_profile(self):
        old = self._current_profile
        if not old:
            return
        name = self._ask_profile_name("重命名", "新的名字：", old)
        if not name or name == old:
            return
        if profiles.exists(name):
            messagebox.showwarning("重名", f"已经有一份叫「{name}」的配置了")
            return
        self._save_config()
        profiles.rename_profile(old, name)
        self._refresh_profile_list()
        self._load_profile(name)
        self._log(f"配置已重命名：{old} → {name}")

    def _delete_profile(self):
        name = self._current_profile
        if not name:
            return
        if len(profiles.list_profiles()) <= 1:
            messagebox.showinfo("无法删除", "至少要保留一份配置")
            return
        if not messagebox.askyesno("删除配置",
                                   f"确定删除配置「{name}」吗？此操作不可撤销。\n\n"
                                   "（它引用的截图不会被删除）"):
            return
        profiles.delete_profile(name)
        self._current_profile = None      # 别让紧接着的保存又把它写回来
        self._refresh_profile_list()
        self._load_profile(profiles.list_profiles()[0])
        self._log(f"已删除配置「{name}」")

    # ==================== 主题与模式 ====================

    def _toggle_theme(self):
        new = "Light" if ctk.get_appearance_mode() == "Dark" else "Dark"
        ctk.set_appearance_mode(new)
        # 配色全是 (浅色, 深色) 二元组，控件会自己跟着变，这里只更新按钮文案
        self._theme_btn.configure(text="深色" if new == "Light" else "浅色")

    def _current_mode(self):
        """界面下拉框显示值 → 引擎内部模式名。"""
        return MODE_LABEL_TO_MODE.get(self._trigger_mode_var.get(),
                                      MODE_LABEL_TO_MODE[DEFAULT_MODE_LABEL])

    def _on_mode_changed(self, choice):
        """按当前模式重排触发条件区的行。

        每次都整体重排而不是单独 pack/pack_forget —— 后者会把重新显示的行
        追加到末尾，导致「触发图片」跑到「扫描间隔」下面去。
        """
        mode = MODE_LABEL_TO_MODE.get(choice, MODE_LABEL_TO_MODE[DEFAULT_MODE_LABEL])
        visible = {
            self._mode_row: True,
            self._kw_row: mode in MODES_NEEDING_TEXT,
            self._img_row: mode in MODES_NEEDING_IMAGE,
            self._ocr_row: mode in MODES_NEEDING_TEXT,
        }
        for row in self._trigger_rows:
            row.pack_forget()
            if visible[row]:
                row.pack(fill="x", pady=4)

    # ==================== OCR 初始化 ====================

    def _init_ocr_async(self):
        def _init():
            try:
                self.engine.init_ocr()
            except Exception as e:
                self.after(0, lambda: self._log(f"OCR 初始化失败：{e}"))
        threading.Thread(target=_init, daemon=True).start()

    # ==================== 步骤管理 ====================

    def _add_step(self, step: Step = None):
        row = StepRow(self._step_container, step or Step(),
                      on_pick_image=self._pick_step_image,
                      on_delete=self._del_step,
                      on_move=self._move_step)
        self._step_rows.append(row)
        self._renumber()

    def _del_step(self, row: StepRow):
        row.destroy()
        self._step_rows.remove(row)
        self._renumber()

    def _move_step(self, row: StepRow, direction):
        i = self._step_rows.index(row)
        target = i + direction
        if not 0 <= target < len(self._step_rows):
            return
        self._step_rows[i], self._step_rows[target] = \
            self._step_rows[target], self._step_rows[i]
        self._rebuild_steps()

    def _rebuild_steps(self):
        """按当前顺序重建所有步骤行。"""
        saved = self._collect_all_steps()
        self._clear_step_rows()
        for step in saved:
            self._add_step(step)

    def _clear_step_rows(self):
        for row in self._step_rows:
            row.destroy()
        self._step_rows.clear()

    def _renumber(self):
        total = len(self._step_rows)
        for i, row in enumerate(self._step_rows):
            row.set_index(i, total)

    def _collect_all_steps(self) -> list:
        return [row.to_step() for row in self._step_rows]

    # ==================== 选图 / 截图 ====================

    @staticmethod
    def _ask_image_path(title):
        initial = str(SCREENSHOTS_DIR) if SCREENSHOTS_DIR.exists() else "."
        return filedialog.askopenfilename(title=title, filetypes=IMAGE_FILETYPES,
                                          initialdir=initial)

    def _pick_trigger_image(self):
        path = self._ask_image_path("选择触发图片")
        if path:
            self._set_trigger_image(path)

    def _pick_step_image(self, row: StepRow):
        path = self._ask_image_path("选择按钮截图")
        if path:
            row.set_image(path)

    def _set_trigger_image(self, path):
        self._trigger_img_path = path
        thumb = thumbs.load(path, Size.ROW_THUMB)
        self._trigger_img_label.configure(image=thumb or "",
                                          text=" " + elide(Path(path).name, 20))

    def _capture_trigger(self):
        self._begin_capture("trigger")

    def _capture_step(self):
        self._begin_capture("step")

    def _begin_capture(self, target):
        """最小化主窗口后再铺覆盖层，免得把自己截进去。"""
        self._pending_capture = target
        self.iconify()
        self.after(400, self.screenshot_tool.open)

    def _ambiguity_warning(self, path):
        """刚截的图在当前屏幕上有多少处相似？多于一处就该提醒。

        趁主窗口还没恢复的时候查 —— 这时屏幕就是用户刚才截图时看到的样子，
        判断才准。等跑起来点错了才发现就太晚了。
        """
        try:
            needle = imread_unicode(path)
            if needle is None:
                return None
            screen = capture_screen()
            m = match_template(screen, needle, DEFAULT_STEP_CONF)
            if m.box is None or m.runner_up < DEFAULT_STEP_CONF:
                return None
            n = count_matches(screen, needle, DEFAULT_STEP_CONF)
            if n <= 1:
                return None
            return (f"这块区域在当前屏幕上有 {n} 处长得一样"
                    f"（最佳 {m.score:.1%}，次佳 {m.runner_up:.1%}）。\n\n"
                    "运行时会认不出该点哪一个，程序会拒绝点击。\n"
                    "建议重新截图时把周围多框一点让它更独特，"
                    "再用「偏移」把落点挪回目标上。")
        except Exception:
            return None

    def _on_ss_saved(self, path):
        warning = self._ambiguity_warning(path)
        self.deiconify()
        self._refresh_ss_list()
        target, self._pending_capture = self._pending_capture, None
        if target == "trigger":
            self._set_trigger_image(path)
        elif target == "step":
            self._add_step(Step(image_path=path))
        if warning:
            messagebox.showwarning("这张图容易认错", warning)

    def _on_ss_cancel(self):
        """截图被 ESC 取消或框选区域太小时：恢复窗口并清除待处理标记"""
        self.deiconify()
        self._pending_capture = None

    # ==================== 截图库 ====================

    def _refresh_ss_list(self):
        """截图库渲染成缩略图。

        以前只显示 btn_20260816_200342.png 这样的文件名，根本没法判断
        是哪张图；现在直接看图，悬停还能看接近原尺寸的大图。
        """
        for w in self._ss_container.winfo_children():
            w.destroy()

        files = list_screenshots()
        if not files:
            ctk.CTkLabel(self._ss_container, text="暂无截图，用「截取按钮」框选一块屏幕",
                         font=ctk.CTkFont(size=11),
                         text_color=Theme.MUTED_TEXT).pack(side="left", padx=10)
            return

        for f in files:
            thumb = thumbs.load(f, Size.GALLERY_THUMB)
            # 格子宽度跟着缩略图走：方形小图不该和长条按钮占一样宽，
            # 否则一屏塞不下几张，而且看着全是空白
            width = (thumb.cget("size")[0] + 12) if thumb else 96
            cell = ctk.CTkButton(
                self._ss_container, image=thumb or "",
                text="" if thumb else elide(f.name, 14),
                width=width, height=Size.GALLERY_THUMB[1] + 8,
                font=ctk.CTkFont(size=10), fg_color=Theme.ROW,
                hover_color=Theme.ROW_HOVER, text_color=Theme.BODY_TEXT,
                command=lambda p=str(f): self._add_step(Step(image_path=p)))
            cell.pack(side="left", padx=3, pady=3)
            HoverPreview(cell, lambda p=str(f): p)

    def _images_in_use(self) -> set:
        """所有配置引用的图片，外加界面上当前这份（可能还没保存）。"""
        used = profiles.referenced_images()
        if self._trigger_img_path:
            used.add(profiles.normalized(self._trigger_img_path))
        for row in self._step_rows:
            if row.image_path:
                used.add(profiles.normalized(row.image_path))
        return used

    def _cleanup_screenshots(self):
        """清理截图库。

        绝不删除任何配置引用过的图 —— 包括当前没加载的那些配置。
        否则清理时删掉的是别份配置的按钮图，你要等切过去才发现坏了。
        """
        files = list_screenshots()
        if not files:
            messagebox.showinfo("清理截图", "截图库为空")
            return

        in_use = self._images_in_use()
        removable = [f for f in files if profiles.normalized(f) not in in_use]
        protected = len(files) - len(removable)

        if not removable:
            messagebox.showinfo("清理截图",
                                f"共 {len(files)} 张截图，全部都被配置引用中，没有可清理的。")
            return

        choice = messagebox.askyesnocancel(
            "清理截图",
            f"截图库共 {len(files)} 张，其中 {protected} 张被配置引用（不会删除）。\n"
            f"可清理 {len(removable)} 张。\n\n"
            f"选择「是」→ 在可清理的里保留最新 {KEEP_SCREENSHOTS} 张\n"
            "选择「否」→ 删除全部可清理的\n"
            "选择「取消」→ 不清理")
        if choice is None:
            return

        to_delete = removable[KEEP_SCREENSHOTS:] if choice else removable
        if not to_delete:
            messagebox.showinfo("清理截图", "没有需要删除的截图")
            return

        deleted = 0
        for f in to_delete:
            try:
                f.unlink()
                deleted += 1
            except Exception:
                pass
        self._refresh_ss_list()
        self._log(f"已清理 {deleted} 张截图，保护了 {protected} 张被引用的")
        messagebox.showinfo("清理截图",
                            f"已删除 {deleted} 张，保护了 {protected} 张被配置引用的截图")

    # ==================== 控制 ====================

    def _start(self):
        mode = self._current_mode()
        keywords = [k.strip() for k in self._kw_entry.get().strip().split(",") if k.strip()]
        steps = self._collect_all_steps()

        problem = validate_config(mode, keywords, self._trigger_img_path, steps)
        if problem:
            messagebox.showwarning(*problem)
            return

        scan_interval = max(MIN_SCAN_INTERVAL,
                            read_float(self._scan_int_entry, DEFAULT_SCAN_INTERVAL))
        cooldown = max(0.0, read_float(self._cooldown_entry, DEFAULT_COOLDOWN))

        self.engine.configure(
            trigger_mode=mode,
            trigger_image=self._trigger_img_path,
            trigger_image_conf=read_float(self._trigger_img_conf_entry,
                                          DEFAULT_TRIGGER_CONF),
            keywords=keywords,
            scan_interval=scan_interval,
            cooldown=cooldown,
            ocr_scale=self._scale_var.get(),
        )
        self.engine.set_steps(steps)
        if not self.engine.start():
            self._log("启动失败，请查看状态栏提示")
            return

        self._start_btn.configure(state="disabled")
        self._stop_btn.configure(state="normal")
        self._set_running_locked(True)
        self._save_config()
        self._log("开始监控…")

    def _stop(self):
        self.engine.stop()

    def _on_stopped(self):
        self._start_btn.configure(state="normal")
        self._stop_btn.configure(state="disabled")
        self._set_running_locked(False)

    def _set_running_locked(self, locked):
        """监控运行期间锁定会影响引擎行为的控件，避免「改了不生效」的困惑。"""
        state = "disabled" if locked else "normal"
        for w in (self._profile_menu, self._profile_more_btn, self._save_btn,
                  self._trigger_mode_menu, self._trigger_img_btn,
                  self._trigger_capture_btn, self._trigger_img_conf_entry,
                  self._kw_entry, self._scan_int_entry, self._cooldown_entry,
                  self._scale_slider, self._add_step_btn, self._capture_step_btn,
                  self._cleanup_btn):
            set_widget_state(w, state)

        for row in self._step_rows:
            row.set_enabled(not locked)
        if not locked:
            # set_enabled 会把所有 ↑↓ 都放开，重新算一遍首末行的禁用
            self._renumber()

        for w in self._ss_container.winfo_children():
            set_widget_state(w, state)

    # ==================== 日志 ====================

    def _log(self, msg):
        self._log_box.configure(state="normal")
        self._log_box.insert("end", f"[{time.strftime('%H:%M:%S')}] {msg}\n")
        self._log_box.see("end")
        self._log_box.configure(state="disabled")

    def _status(self, msg):
        self._status_var.set(msg)

    # ==================== 配置持久化 ====================

    def _collect_config(self) -> dict:
        """把界面上的当前状态收成一份配置字典（不含主题，主题是全局设置）。"""
        return {
            "trigger_mode": self._trigger_mode_var.get(),
            "trigger_image": to_relative(self._trigger_img_path),
            "trigger_image_conf": self._trigger_img_conf_entry.get(),
            "keywords": self._kw_entry.get().strip(),
            "scan_interval": self._scan_int_entry.get(),
            "cooldown": self._cooldown_entry.get(),
            "ocr_scale": self._scale_var.get(),
            "steps": encode_steps(self._collect_all_steps()),
        }

    def _save_config(self):
        """保存到当前配置档案，静默完成。"""
        if not self._current_profile:
            return
        try:
            profiles.write_profile(self._current_profile, self._collect_config())
            profiles.write_settings({"last_profile": self._current_profile,
                                     "theme": ctk.get_appearance_mode()})
            self._log("配置已保存")
        except Exception as e:
            self._log(f"保存配置失败：{e}")

    def _apply_config(self, config: dict):
        """把一份配置字典铺到界面上。"""
        mode_label = config.get("trigger_mode", DEFAULT_MODE_LABEL)
        self._trigger_mode_var.set(mode_label)
        self._on_mode_changed(mode_label)

        trigger_img = to_absolute(config.get("trigger_image", ""))
        if trigger_img and Path(trigger_img).exists():
            self._set_trigger_image(trigger_img)
        else:
            self._trigger_img_path = None
            self._trigger_img_label.configure(image="", text="未选择")

        self._set_entry(self._trigger_img_conf_entry,
                        config.get("trigger_image_conf", DEFAULT_TRIGGER_CONF_TEXT))
        self._set_entry(self._kw_entry, config.get("keywords", ""))
        self._set_entry(self._scan_int_entry,
                        config.get("scan_interval", str(DEFAULT_SCAN_INTERVAL)))
        self._set_entry(self._cooldown_entry,
                        config.get("cooldown", str(DEFAULT_COOLDOWN)))
        self._scale_var.set(config.get("ocr_scale", DEFAULT_OCR_SCALE))

        self._clear_step_rows()
        for step in decode_steps(config.get("steps", [])):
            self._add_step(step)

    @staticmethod
    def _set_entry(entry, value):
        entry.delete(0, "end")
        entry.insert(0, value)

    # ==================== 退出 ====================

    def destroy(self):
        self._closing = True
        self._save_config()
        self.engine.stop()
        super().destroy()
