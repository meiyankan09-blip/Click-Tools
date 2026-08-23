"""全屏框选截图工具。"""

import tkinter as tk
from tkinter import messagebox

from .constants import MIN_CAPTURE_SIZE
from .paths import new_screenshot_path
from .vision import capture_screen


class ScreenshotTool:
    """铺一层半透明全屏覆盖层，让用户拖拽框选一块区域并存成 png。"""

    def __init__(self, callback):
        self.callback = callback
        self.on_cancel = None   # ESC 或区域太小时回调，用于恢复主窗口
        self.win = None
        self.canvas = None
        self.sx = self.sy = 0
        self.rid = None

    def open(self):
        self.win = tk.Toplevel()
        self.win.title("框选区域 — ESC 取消")
        self.win.attributes("-fullscreen", True, "-topmost", True, "-alpha", 0.30)
        self.win.configure(bg="gray")

        self.canvas = tk.Canvas(self.win, bg="gray", highlightthickness=0, cursor="cross")
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<ButtonPress-1>", self._press)
        self.canvas.bind("<B1-Motion>", self._drag)
        self.canvas.bind("<ButtonRelease-1>", self._release)
        self.win.bind("<Escape>", lambda e: self._cancel())

    def _press(self, e):
        self.sx, self.sy = e.x, e.y
        self.rid = self.canvas.create_rectangle(e.x, e.y, e.x, e.y,
                                                outline="#00FF00", width=3)

    def _drag(self, e):
        self.canvas.coords(self.rid, self.sx, self.sy, e.x, e.y)

    def _release(self, e):
        x1, y1 = min(self.sx, e.x), min(self.sy, e.y)
        x2, y2 = max(self.sx, e.x), max(self.sy, e.y)
        w, h = x2 - x1, y2 - y1
        self.win.destroy()

        if w < MIN_CAPTURE_SIZE or h < MIN_CAPTURE_SIZE:
            self._notify_cancel()
            messagebox.showwarning("区域太小", "框选区域太小，请重新截取")
            return

        path = new_screenshot_path()
        capture_screen(region=(x1, y1, w, h)).save(path)
        self.callback(str(path))

    def _cancel(self):
        """ESC 取消：关闭覆盖层并通知主程序恢复窗口"""
        try:
            if self.win:
                self.win.destroy()
        except Exception:
            pass
        self._notify_cancel()

    def _notify_cancel(self):
        if self.on_cancel:
            self.on_cancel()
