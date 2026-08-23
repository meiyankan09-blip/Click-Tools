"""智能按钮点击器 — 监控屏幕（OCR 文字 / 图像匹配）→ 命中触发条件 → 按序列执行点击与键盘动作

模块划分：
    constants   配色、触发模式映射、各项默认值
    models      Step 数据结构
    keys        键盘输入（走 keyboard 库，pyautogui 打不出中文）
    paths       应用目录与路径转换（兼容 PyInstaller 打包）
    vision      截屏、灰度模板匹配、OCR
    engine      MonitorEngine 后台监控与序列执行
    screenshot  框选截图工具
    config_io   config.json 读写
    widgets     StepRow 步骤行控件
    app         App 主窗口
"""

__all__ = ["App"]
__version__ = "1.0.0"


def __getattr__(name):
    # 延迟导入：只有真正取 App 时才拉起 customtkinter
    if name == "App":
        from .app import App
        return App
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
