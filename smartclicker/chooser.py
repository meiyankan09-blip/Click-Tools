"""启动时的配置选择框。"""

import customtkinter as ctk

from . import profiles
from .constants import Size, Theme
from .paths import resource_path

ROW_GAP = 4            # 每行的上下 pady 之和
LIST_PADDING = 10      # 列表框自身的内边距余量
MIN_LIST_HEIGHT = 56   # 一份配置时也别缩成一条缝
MAX_LIST_HEIGHT = 240  # 配置再多也不让弹窗无限长高


class ProfileChooser(ctk.CTkToplevel):
    """模态窗口：选一份已有配置，或新建一份。

    结束后读 result：配置名表示选好了，None 表示用户直接关掉窗口
    （调用方据此退出程序）。remember 表示勾了「下次不再询问」。
    """

    def __init__(self, master, names, preselect=None):
        super().__init__(master)
        self.result = None
        self.remember = False

        self.title("选择配置")
        self.resizable(False, False)
        self.protocol("WM_DELETE_WINDOW", self._cancel)
        try:
            ico = resource_path("assets/icon.ico")
            if ico.exists():
                self.after(200, lambda: self.iconbitmap(str(ico)))
        except Exception:
            pass

        self._var = ctk.StringVar(value=preselect or (names[0] if names else ""))
        self._build(names)
        self._center_on_screen()

        # 必须先显示出来再 grab_set，否则窗口还没映射会抛 TclError
        self.transient(master)
        self.update_idletasks()
        self.grab_set()
        self.bind("<Escape>", lambda e: self._cancel())
        self.bind("<Return>", lambda e: self._confirm())

    # ==================== 构建 ====================

    def _build(self, names):
        root = ctk.CTkFrame(self, fg_color="transparent")
        root.pack(fill="both", expand=True, padx=Size.PAD, pady=Size.PAD)

        ctk.CTkLabel(root, text="选择配置",
                     font=ctk.CTkFont(size=17, weight="bold")).pack(anchor="w")
        ctk.CTkLabel(root, text="每份配置是一套独立的触发条件和点击序列",
                     font=ctk.CTkFont(size=12),
                     text_color=Theme.MUTED_TEXT).pack(anchor="w", pady=(2, 10))

        # CTkScrollableFrame 的 height 只是建议值，内容一多它就自己长高，
        # 所以外面套一个关掉 propagate 的定高容器来真正卡住。
        # 高度不按「每行多少像素」估算 —— 那个值在不同 DPI 和字体下都不一样，
        # 先把行建出来再问 Tk 要真实高度才准。
        holder = ctk.CTkFrame(root, fg_color="transparent", height=MAX_LIST_HEIGHT)
        holder.pack(fill="x")
        holder.pack_propagate(False)

        self._listbox = ctk.CTkScrollableFrame(holder, width=360,
                                               fg_color=Theme.INSET, corner_radius=8)
        self._listbox.pack(fill="both", expand=True)

        rows = []
        for name in names:
            row = ctk.CTkFrame(self._listbox, fg_color="transparent")
            row.pack(fill="x", pady=2, padx=4)
            rows.append(row)
            ctk.CTkRadioButton(row, text=name, variable=self._var, value=name,
                               font=ctk.CTkFont(size=13),
                               radiobutton_width=18, radiobutton_height=18,
                               command=self._confirm_if_double).pack(side="left")
            ctk.CTkLabel(row, text=f"{profiles.step_count(name)} 个步骤",
                         font=ctk.CTkFont(size=11),
                         text_color=Theme.MUTED_TEXT).pack(side="right", padx=6)

        self.update_idletasks()
        needed = sum(r.winfo_reqheight() + ROW_GAP for r in rows) + LIST_PADDING
        holder.configure(height=max(MIN_LIST_HEIGHT, min(MAX_LIST_HEIGHT, needed)))

        self._remember_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(root, text="下次直接用这个，不再询问",
                        variable=self._remember_var, font=ctk.CTkFont(size=12),
                        checkbox_width=18, checkbox_height=18).pack(anchor="w",
                                                                    pady=(12, 0))

        buttons = ctk.CTkFrame(root, fg_color="transparent")
        buttons.pack(fill="x", pady=(14, 0))
        ctk.CTkButton(buttons, text="使用选中", width=100, height=34,
                      font=ctk.CTkFont(size=13, weight="bold"),
                      command=self._confirm).pack(side="right")
        ctk.CTkButton(buttons, text="＋ 新建配置", width=104, height=34,
                      font=ctk.CTkFont(size=13), fg_color="transparent",
                      border_width=1, border_color=Theme.BORDER,
                      text_color=Theme.BODY_TEXT, hover_color=Theme.SUBTLE_HOVER,
                      command=self._create).pack(side="left")

    def _center_on_screen(self):
        self.update_idletasks()
        w, h = self.winfo_reqwidth(), self.winfo_reqheight()
        x = (self.winfo_screenwidth() - w) // 2
        y = (self.winfo_screenheight() - h) // 3
        self.geometry(f"+{max(0, x)}+{max(0, y)}")

    # ==================== 交互 ====================

    def _confirm_if_double(self):
        pass   # 单击只选中；确认统一走「使用选中」按钮或回车

    def _confirm(self):
        name = self._var.get()
        if not name:
            return
        self.result = name
        self.remember = bool(self._remember_var.get())
        self._close()

    def _create(self):
        dialog = ctk.CTkInputDialog(title="新建配置", text="给新配置起个名字：")
        raw = dialog.get_input()
        if raw is None:
            return                     # 用户取消
        name = profiles.sanitize_name(raw)
        if not name:
            return
        name = profiles.unique_name(name)
        profiles.write_profile(name, {})
        self.result = name
        self.remember = bool(self._remember_var.get())
        self._close()

    def _cancel(self):
        self.result = None
        self._close()

    def _close(self):
        try:
            self.grab_release()
        except Exception:
            pass
        self.destroy()


def choose_profile(names, preselect=None):
    """弹出配置选择框，返回 (配置名 | None, 是否记住选择)。

    用自己的临时 root，而不是挂在主窗口上。主窗口此时还没创建，
    于是 wait_window 的嵌套事件循环不会跑在 CTk 的启动阶段里 ——
    之前挂在主窗口上时，CTk.mainloop() 启动阶段的 update() 会提前触发
    这个嵌套循环，导致主窗口卡在 withdrawn，取消时还会抛 TclError。
    """
    root = ctk.CTk()
    root.withdraw()
    try:
        dialog = ProfileChooser(root, names, preselect)
        root.wait_window(dialog)
        return dialog.result, dialog.remember
    finally:
        try:
            root.destroy()
        except Exception:
            pass


def resolve_startup_profile():
    """决定启动时该加载哪份配置。必须在创建主窗口之前调用。

    返回配置名；None 表示用户关掉了选择框，调用方应当退出程序。
    """
    profiles.migrate_legacy_config()
    settings = profiles.read_settings()
    names = profiles.list_profiles()

    if not names:                       # 首次运行，直接建一份默认配置
        profiles.write_profile(profiles.DEFAULT_PROFILE_NAME, {})
        return profiles.DEFAULT_PROFILE_NAME

    last = settings.get("last_profile")
    if not settings.get("ask_on_startup", True) and last in names:
        return last                     # 勾过「不再询问」

    name, remember = choose_profile(names, last if last in names else names[0])
    if name and remember:
        profiles.write_settings({"ask_on_startup": False})
    return name
