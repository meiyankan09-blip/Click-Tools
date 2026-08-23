"""智能按钮点击器 — 程序入口。

OCR 监控屏幕文字 / 图像模板匹配 → 命中触发条件 → 按序列依次点击按钮。
具体实现拆在 smartclicker/ 包里，这里只负责 DPI 设置、依赖检查和启动。
"""

import importlib
import sys

from smartclicker.constants import REQUIRED_PACKAGES
from smartclicker.dpi import enable_dpi_awareness


def missing_packages() -> list:
    """返回缺失的 pip 包名列表。"""
    missing = []
    for module_name, package_name in REQUIRED_PACKAGES:
        try:
            importlib.import_module(module_name)
        except ImportError:
            missing.append(package_name)
    return missing


def main() -> int:
    # DPI 感知必须在任何窗口创建前设置，所以放在导入 App 之前
    enable_dpi_awareness()

    missing = missing_packages()
    if missing:
        print("缺少依赖，请运行:")
        print(f"  pip install {' '.join(missing)}")
        print("或:")
        print("  pip install -r requirements.txt")
        return 1

    from smartclicker.app import App
    App().mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
