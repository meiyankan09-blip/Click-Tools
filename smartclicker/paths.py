"""应用目录与路径转换。

配置里的图片路径一律以「相对应用目录」的形式保存，这样整个文件夹
搬到别处仍然可用；读取时再还原成绝对路径。
"""

import sys
import time
from pathlib import Path


def app_dir() -> Path:
    """应用根目录（兼容开发模式和 PyInstaller 打包）。

    打包后是 exe 所在目录；开发模式下本文件位于 <root>/smartclicker/，
    需要上溯两级才是项目根。
    """
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent


CONFIGS_DIR = app_dir() / "configs"        # 每份配置一个 <名字>.json
SETTINGS_FILE = app_dir() / "settings.json"  # 全局偏好：上次用的配置、主题
LEGACY_CONFIG_FILE = app_dir() / "config.json"   # 单配置时代的老文件，只用于迁移
SCREENSHOTS_DIR = app_dir() / "screenshots"


def to_relative(path) -> str:
    """绝对路径 → 相对应用目录。不在应用目录下的路径原样返回。"""
    if not path:
        return ""
    try:
        return str(Path(path).relative_to(app_dir()))
    except ValueError:
        return str(path)


def to_absolute(path) -> str:
    """相对路径 → 绝对路径。已是绝对路径的原样返回。"""
    if not path:
        return ""
    p = Path(path)
    if not p.is_absolute():
        p = app_dir() / p
    return str(p)


def resource_path(rel: str) -> Path:
    """随程序分发的只读资源（图标等）。

    PyInstaller 打包后这些文件被收进 _internal/，运行时路径由
    sys._MEIPASS 给出；开发模式下就在项目根目录。
    """
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return Path(base) / rel
    return Path(__file__).resolve().parent.parent / rel


def new_screenshot_path() -> Path:
    """生成一个不冲突的截图路径（同一秒内多次截图不互相覆盖）。"""
    SCREENSHOTS_DIR.mkdir(parents=True, exist_ok=True)
    ts = time.strftime("%Y%m%d_%H%M%S")
    path = SCREENSHOTS_DIR / f"btn_{ts}.png"
    n = 1
    while path.exists():
        path = SCREENSHOTS_DIR / f"btn_{ts}_{n:02d}.png"
        n += 1
    return path


def list_screenshots() -> list:
    """截图库里的 png，按文件名倒序（最新在前）。"""
    if not SCREENSHOTS_DIR.exists():
        return []
    return sorted(SCREENSHOTS_DIR.glob("*.png"), reverse=True)
