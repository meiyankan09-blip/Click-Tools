"""配置档案与全局设置。

一份档案就是 configs/<名字>.json，内容格式和单配置时代的 config.json
完全一致，所以老配置能原样搬过来。

主题、上次用的档案这类跟具体自动化无关的偏好放 settings.json，不进档案 ——
否则切换配置会连界面主题一起变，很怪。
"""

import json
import os
import re
from pathlib import Path

from .paths import (CONFIGS_DIR, LEGACY_CONFIG_FILE, SETTINGS_FILE,
                    to_absolute)

DEFAULT_PROFILE_NAME = "默认"
MAX_NAME_LEN = 40
_INVALID_CHARS = re.compile(r'[\\/:*?"<>|]')

DEFAULT_SETTINGS = {
    "last_profile": "",
    "theme": "Dark",
    "ask_on_startup": True,
}


# ============================================================
# 名字与路径
# ============================================================

def sanitize_name(name: str) -> str:
    """档案名会直接当文件名用，去掉 Windows 不允许的字符。

    返回空串表示这个名字没法用，调用方应该拒绝。
    """
    cleaned = _INVALID_CHARS.sub("", (name or "").strip())
    cleaned = cleaned.strip(". ")   # Windows 不接受结尾的点和空格
    return cleaned[:MAX_NAME_LEN]


def profile_path(name: str) -> Path:
    return CONFIGS_DIR / f"{name}.json"


def normalized(path) -> str:
    """路径比较用：统一大小写和分隔符（Windows 不区分大小写）。"""
    return os.path.normcase(os.path.abspath(str(path)))


# ============================================================
# 档案增删改查
# ============================================================

def list_profiles() -> list:
    if not CONFIGS_DIR.exists():
        return []
    return sorted((p.stem for p in CONFIGS_DIR.glob("*.json")), key=str.lower)


def exists(name: str) -> bool:
    return profile_path(name).exists()


def read_profile(name: str):
    """读一份档案。不存在返回 None；文件损坏时抛异常，由调用方记日志。"""
    p = profile_path(name)
    if not p.exists():
        return None
    with open(p, "r", encoding="utf-8") as f:
        return json.load(f)


def write_profile(name: str, config: dict):
    CONFIGS_DIR.mkdir(parents=True, exist_ok=True)
    with open(profile_path(name), "w", encoding="utf-8") as f:
        json.dump(config, f, indent=2, ensure_ascii=False)


def delete_profile(name: str):
    profile_path(name).unlink(missing_ok=True)


def rename_profile(old: str, new: str):
    profile_path(old).rename(profile_path(new))


def step_count(name: str) -> int:
    """档案里有几个步骤，给选择框显示用。读不出来就当 0。"""
    try:
        return len((read_profile(name) or {}).get("steps", []))
    except Exception:
        return 0


def unique_name(base: str) -> str:
    """在 base 后面加序号直到不重名。"""
    if not exists(base):
        return base
    n = 2
    while exists(f"{base} {n}"):
        n += 1
    return f"{base} {n}"


# ============================================================
# 跨档案的图片引用
# ============================================================

def referenced_images() -> set:
    """所有档案（包括当前没加载的那些）引用到的图片，归一化绝对路径。

    清理截图库时靠它避开别的档案还在用的图 —— 这是多档案下最容易
    悄无声息踩到的坑：删的时候你正在用另一份配置，等切回去才发现坏了。
    """
    used = set()
    for name in list_profiles():
        try:
            cfg = read_profile(name) or {}
        except Exception:
            continue        # 单份档案坏了不该影响别人的图片保护
        candidates = [cfg.get("trigger_image", "")]
        candidates += [s.get("image_path", "") for s in cfg.get("steps", [])]
        for rel in candidates:
            if rel:
                used.add(normalized(to_absolute(rel)))
    return used


# ============================================================
# 全局设置
# ============================================================

def read_settings() -> dict:
    values = dict(DEFAULT_SETTINGS)
    if SETTINGS_FILE.exists():
        try:
            with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
                values.update(json.load(f))
        except Exception:
            pass            # 设置文件坏了不该拦住启动，用默认值就好
    return values


def write_settings(changes: dict):
    values = read_settings()
    values.update(changes)
    with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
        json.dump(values, f, indent=2, ensure_ascii=False)


# ============================================================
# 从单配置迁移
# ============================================================

def migrate_legacy_config():
    """把旧的 config.json 搬成 configs/默认.json，返回档案名。

    原 config.json 保留不动 —— 万一要退回旧版 exe 还得靠它。
    只在 configs/ 里一个档案都没有时才执行，所以是幂等的。
    """
    if list_profiles() or not LEGACY_CONFIG_FILE.exists():
        return None
    try:
        with open(LEGACY_CONFIG_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return None

    theme = data.pop("theme", DEFAULT_SETTINGS["theme"])   # 主题升级为全局设置
    write_profile(DEFAULT_PROFILE_NAME, data)
    write_settings({"last_profile": DEFAULT_PROFILE_NAME, "theme": theme})
    return DEFAULT_PROFILE_NAME
