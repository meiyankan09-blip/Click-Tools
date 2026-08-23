"""动作序列里的一行控件。

一行两层：上层是序号 + 动作类型 + 主字段 + 行内操作（上移/下移/删除），
下层是数值参数。主字段和下层字段都随动作类型变：
    点击 / 右键点击 / 双击 → 主字段是图片按钮，下层多出「超时」和「精度」
    输入文本 / 按键        → 主字段是输入框，下层只有前等/后等
"""

import tkinter as tk
from pathlib import Path

import customtkinter as ctk

from . import thumbs
from .constants import (
    Size,
    ACTION_LABEL_TO_ACTION,
    ACTION_LABELS,
    ACTION_PLACEHOLDER,
    ACTION_TO_LABEL,
    DEFAULT_ACTION,
    DEFAULT_STEP_CONF,
    DEFAULT_TIMEOUT,
    DEFAULT_WAIT_AFTER,
    DEFAULT_WAIT_BEFORE,
    IMAGE_ACTIONS,
    Theme,
)
from .models import Step

# (属性名, 标签, 解析失败时的回退值, 是否只对图片类动作有意义)
NUMERIC_FIELDS = (
    ("wait_before", "前等", DEFAULT_WAIT_BEFORE, False),
    ("wait_after", "后等", DEFAULT_WAIT_AFTER, False),
    ("timeout", "超时", DEFAULT_TIMEOUT, True),
    ("confidence", "精度", DEFAULT_STEP_CONF, True),
    # 偏移：点击落点相对匹配区域中心的像素偏移。
    # 特征太少的按钮（比如最小化那根横线）没法单独匹配，只能连周围一起截，
    # 再靠偏移把落点挪回真正要点的地方 —— 这两个字段以前只能手改配置文件。
    ("offset_x", "偏移X", 0, True),
    ("offset_y", "偏移Y", 0, True),
)

MAX_NAME_CHARS = 26   # 文件名超过这个长度就从头部省略


def set_widget_state(widget, state):
    """安全切换控件可用状态（不支持 state 的控件自动跳过）。"""
    if widget is None:
        return
    try:
        widget.configure(state=state)
    except Exception:
        pass


def read_float(entry, default):
    """读输入框里的浮点数，非法输入回退到默认值。"""
    try:
        return float(entry.get())
    except ValueError:
        return default


def elide(name, limit=MAX_NAME_CHARS):
    """从头部省略，保留更有辨识度的尾部（时间戳在后面）。"""
    return name if len(name) <= limit else "…" + name[-(limit - 1):]


class StepRow:
    """动作序列中的一行。"""

    def __init__(self, parent, step: Step, on_pick_image, on_delete, on_move):
        self.image_path = step.image_path

        self.frame = ctk.CTkFrame(parent, fg_color=Theme.ROW, corner_radius=8)
        self.frame.pack(fill="x", pady=3, padx=3)

        self._build_top_line(step, on_pick_image, on_delete, on_move)
        self._build_fields_line(step)
        self._relayout()

    # ==================== 构建 ====================

    def _build_top_line(self, step, on_pick_image, on_delete, on_move):
        top = ctk.CTkFrame(self.frame, fg_color="transparent")
        top.pack(fill="x", padx=10, pady=(8, 2))

        self.num_label = ctk.CTkLabel(top, text="1", width=18, anchor="w",
                                      font=ctk.CTkFont(size=13, weight="bold"),
                                      text_color=Theme.MUTED_TEXT)
        self.num_label.pack(side="left")

        self._action_var = ctk.StringVar(
            value=ACTION_TO_LABEL.get(step.action, ACTION_TO_LABEL[DEFAULT_ACTION]))
        self.action_menu = ctk.CTkOptionMenu(top, values=ACTION_LABELS, width=92,
                                             height=28, font=ctk.CTkFont(size=12),
                                             variable=self._action_var,
                                             command=lambda _label: self._relayout())
        self.action_menu.pack(side="left", padx=(4, 6))

        # 行内操作先 pack 到右侧，中间的主字段才好吃掉剩余空间
        self.del_btn = self._icon_button(top, "✕", lambda: on_delete(self),
                                         hover=Theme.DELETE_HOVER)
        self.down_btn = self._icon_button(top, "↓", lambda: on_move(self, 1))
        self.up_btn = self._icon_button(top, "↑", lambda: on_move(self, -1))

        # 主字段两个，同一位置按动作类型换
        self._main_slot = top
        self.img_btn = ctk.CTkButton(
            top, text="", anchor="w", height=28, compound="left",
            font=ctk.CTkFont(size=12), fg_color="transparent",
            hover_color=Theme.ROW_HOVER, border_width=1, border_color=Theme.BORDER,
            text_color=Theme.BODY_TEXT, command=lambda: on_pick_image(self))
        self._render_image_button()
        HoverPreview(self.img_btn, lambda: self.image_path)
        self.value_entry = ctk.CTkEntry(top, height=28, font=ctk.CTkFont(size=12))
        if step.value:
            self.value_entry.insert(0, step.value)

    @staticmethod
    def _icon_button(parent, text, command, hover=Theme.SUBTLE_HOVER):
        # 必须显式给 text_color：CTkButton 默认文字色是配蓝底的近白色，
        # 放在 fg_color="transparent" 的浅色背景上会直接看不见
        btn = ctk.CTkButton(parent, text=text, width=28, height=28,
                            font=ctk.CTkFont(size=13),
                            fg_color="transparent", hover_color=hover,
                            text_color=Theme.ICON_TEXT, command=command)
        btn.pack(side="right", padx=1)
        return btn

    def _build_fields_line(self, step):
        self._fields_line = ctk.CTkFrame(self.frame, fg_color="transparent")
        self._fields_line.pack(fill="x", padx=10, pady=(0, 9))
        # 跟上层的序号对齐
        ctk.CTkLabel(self._fields_line, text="", width=18).pack(side="left")

        self.entries = {}
        self._field_widgets = []      # [(标签, 输入框, 是否图片专属)]，重排时按序 pack
        for attr, label, _default, image_only in NUMERIC_FIELDS:
            lbl = ctk.CTkLabel(self._fields_line, text=label,
                               font=ctk.CTkFont(size=11), text_color=Theme.MUTED_TEXT)
            entry = ctk.CTkEntry(self._fields_line, width=46, height=26,
                                 font=ctk.CTkFont(size=12))
            entry.insert(0, str(getattr(step, attr)))
            self.entries[attr] = entry
            self._field_widgets.append((lbl, entry, image_only))

    # ==================== 按动作重排 ====================

    @property
    def action(self):
        return ACTION_LABEL_TO_ACTION.get(self._action_var.get(), DEFAULT_ACTION)

    def _relayout(self):
        """动作类型变了：换主字段，并显隐只对图片动作有意义的参数。"""
        needs_image = self.action in IMAGE_ACTIONS

        self.img_btn.pack_forget()
        self.value_entry.pack_forget()
        main = self.img_btn if needs_image else self.value_entry
        main.pack(side="left", fill="x", expand=True, padx=(0, 8))
        if not needs_image:
            self.value_entry.configure(
                placeholder_text=ACTION_PLACEHOLDER.get(self.action, ""))

        # 整行重排而不是单个 pack_forget —— 后者会把重新显示的字段挪到末尾
        for lbl, entry, _ in self._field_widgets:
            lbl.pack_forget()
            entry.pack_forget()
        for lbl, entry, image_only in self._field_widgets:
            if image_only and not needs_image:
                continue
            lbl.pack(side="left", padx=(7, 3))
            entry.pack(side="left")

    # ==================== 读写 ====================

    @staticmethod
    def _button_text(image_path):
        return elide(Path(image_path).name) if image_path else "点击选择按钮图片…"

    def _render_image_button(self):
        """按钮上同时放缩略图和文件名 —— 只有名字的话根本认不出是哪张图。"""
        thumb = thumbs.load(self.image_path, Size.ROW_THUMB) if self.image_path else None
        self.img_btn.configure(image=thumb or "",
                               text=" " + self._button_text(self.image_path))

    def to_step(self) -> Step:
        values = {}
        for attr, _label, default, _img in NUMERIC_FIELDS:
            raw = read_float(self.entries[attr], default)
            values[attr] = int(raw) if attr.startswith("offset") else raw
        return Step(action=self.action,
                    image_path=self.image_path,
                    value=self.value_entry.get(),
                    **values)

    def set_image(self, path):
        self.image_path = path
        self._render_image_button()

    def set_index(self, i, total):
        """更新序号，并让首行的 ↑ / 末行的 ↓ 失效。"""
        self.num_label.configure(text=str(i + 1))
        set_widget_state(self.up_btn, "disabled" if i == 0 else "normal")
        set_widget_state(self.down_btn, "disabled" if i == total - 1 else "normal")

    def set_enabled(self, enabled):
        state = "normal" if enabled else "disabled"
        for w in (self.action_menu, self.img_btn, self.value_entry,
                  self.up_btn, self.down_btn, self.del_btn, *self.entries.values()):
            set_widget_state(w, state)

    def destroy(self):
        self.frame.destroy()


def bind_deep(widget, event, handler):
    """把事件绑到控件本身以及它所有子控件上。

    CTkButton 内部有 canvas 和 label 铺满整个按钮，鼠标移进去时外层
    只收到 <Leave>。只绑外层的话悬停事件根本收不到。
    """
    widget.bind(event, handler, add="+")
    for child in widget.winfo_children():
        bind_deep(child, event, handler)


class HoverPreview:
    """鼠标停在控件上时，在它下方弹出图片的大图预览。

    截图库里多是很窄的按钮裁剪，缩略图只够区分「是哪一张」，
    要确认细节还得看接近原尺寸的图。

    弹窗用原生 tk.Toplevel 而不是 CTkToplevel —— 后者带一套标题栏配色逻辑，
    会和 overrideredirect 打架。
    """

    SHOW_DELAY_MS = 320
    HIDE_DELAY_MS = 90     # 在按钮内部的子控件之间移动会连发 Leave/Enter，去抖

    def __init__(self, widget, get_path):
        self._widget = widget
        self._get_path = get_path
        self._popup = None
        self._show_timer = None
        self._hide_timer = None
        widget._hover_preview = self      # 留个引用，方便调试和测试时拿到
        bind_deep(widget, "<Enter>", self._on_enter)
        bind_deep(widget, "<Leave>", self._on_leave)
        bind_deep(widget, "<Button-1>", self._on_click)
        widget.bind("<Destroy>", lambda e: self.hide(), add="+")

    # ==================== 事件 ====================

    def _on_enter(self, _event=None):
        self._cancel(self._hide_timer); self._hide_timer = None
        if self._popup is not None or self._show_timer is not None:
            return
        self._show_timer = self._after(self.SHOW_DELAY_MS, self._show)

    def _on_leave(self, _event=None):
        self._cancel(self._show_timer); self._show_timer = None
        self._cancel(self._hide_timer)
        self._hide_timer = self._after(self.HIDE_DELAY_MS, self.hide)

    def _on_click(self, _event=None):
        self.hide()

    def _after(self, ms, fn):
        try:
            return self._widget.after(ms, fn)
        except Exception:
            return None

    def _cancel(self, timer):
        if timer is not None:
            try:
                self._widget.after_cancel(timer)
            except Exception:
                pass

    # ==================== 显示 ====================

    def _show(self):
        self._show_timer = None
        path = self._get_path()
        if not path or not Path(path).exists():
            return
        image = thumbs.load(path, Size.PREVIEW_MAX)
        if image is None:
            return

        self._popup = tk.Toplevel(self._widget)
        self._popup.overrideredirect(True)
        self._popup.attributes("-topmost", True)

        card = ctk.CTkFrame(self._popup, fg_color=Theme.CARD, corner_radius=6,
                            border_width=1, border_color=Theme.BORDER)
        card.pack()
        ctk.CTkLabel(card, image=image, text="").pack(padx=8, pady=(8, 4))

        size = thumbs.natural_size(path)
        caption = Path(path).name + (f"   {size[0]}×{size[1]}" if size else "")
        ctk.CTkLabel(card, text=caption, font=ctk.CTkFont(size=11),
                     text_color=Theme.MUTED_TEXT).pack(padx=8, pady=(0, 8))

        self._popup.update_idletasks()
        x = self._widget.winfo_rootx()
        y = self._widget.winfo_rooty() + self._widget.winfo_height() + 6
        # 别掉到屏幕外
        x = min(x, self._popup.winfo_screenwidth() - self._popup.winfo_reqwidth() - 8)
        y = min(y, self._popup.winfo_screenheight() - self._popup.winfo_reqheight() - 8)
        self._popup.geometry(f"+{max(0, x)}+{max(0, y)}")

    def hide(self, _event=None):
        self._cancel(self._show_timer); self._show_timer = None
        self._cancel(self._hide_timer); self._hide_timer = None
        if self._popup is not None:
            try:
                self._popup.destroy()
            except Exception:
                pass
            self._popup = None

    @property
    def visible(self):
        return self._popup is not None
