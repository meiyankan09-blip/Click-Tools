"""图片缩略图，带缓存。

两件事必须注意：

1. Tk 的图片对象一旦失去 Python 引用就会被回收，控件上直接变成空白。
   所以 CTkImage 必须留在这里的缓存里，不能建完就扔。
2. 用 CTkImage 而不是 PhotoImage —— 它会跟着 customtkinter 的缩放走，
   高 DPI 下才不会糊。
"""

from pathlib import Path

import customtkinter as ctk
from PIL import Image

# key: (归一化路径, 修改时间, 目标框) -> CTkImage
_cache = {}
MAX_CACHE = 200


def fit(size, box):
    """按比例缩放到 box 以内，返回 (宽, 高)。

    只缩不放 —— 按钮截图往往很小，放大只会变糊，不如保持原尺寸。
    """
    w, h = size
    bw, bh = box
    if w <= 0 or h <= 0:
        return bw, bh
    scale = min(bw / w, bh / h, 1.0)
    return max(1, round(w * scale)), max(1, round(h * scale))


def load(path, box):
    """返回适配 box 的 CTkImage；路径无效或图片损坏时返回 None。"""
    if not path:
        return None
    p = Path(path)
    try:
        mtime = p.stat().st_mtime
    except OSError:
        return None

    key = (str(p).lower(), mtime, box)
    if key in _cache:
        return _cache[key]

    try:
        with Image.open(p) as img:
            img.load()
            image = img.convert("RGBA")
    except Exception:
        return None

    size = fit(image.size, box)
    # 深浅色用同一张图：截图本来就是屏幕原样，不该跟着主题变
    ctk_image = ctk.CTkImage(light_image=image, dark_image=image, size=size)

    if len(_cache) >= MAX_CACHE:
        _cache.clear()          # 简单粗暴：满了就整体丢掉重建
    _cache[key] = ctk_image
    return ctk_image


def natural_size(path):
    """图片原始像素尺寸，读不出来返回 None。"""
    try:
        with Image.open(path) as img:
            return img.size
    except Exception:
        return None


def clear():
    _cache.clear()
