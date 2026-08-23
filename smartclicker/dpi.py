"""DPI 感知设置。

必须在任何窗口创建前调用，否则 tkinter 坐标(逻辑像素) 与 pyautogui
截图坐标(物理像素) 在高 DPI 缩放(如150%)下错位，导致截图内容对不上
→ 匹配 0%。
"""


def enable_dpi_awareness():
    try:
        import ctypes
        try:
            # PER_MONITOR_AWARE_V2 (Win10 1703+)
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            try:
                # 兼容旧系统：system DPI aware
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass
    except Exception:
        pass
