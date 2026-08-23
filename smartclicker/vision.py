"""截屏、灰度模板匹配、OCR。

重构前 _check_trigger_image 和 _wait_for_image 各写了一遍几乎相同的
cv2 匹配流程（转灰度 → 尺寸检查 → matchTemplate → minMaxLoc），
这里合并成 match_template 一个函数，两处共用。
"""

from collections import namedtuple

import cv2
import numpy as np
import pyautogui
from PIL import Image

from .constants import DOUBLE_CLICK_INTERVAL, OCR_LANGS

# 与 pyautogui 的 Box 保持同样的字段名，调用方按 loc[0..3] 取值也成立
Box = namedtuple("Box", ["left", "top", "width", "height"])

# score 是最佳匹配分数，runner_up 是屏幕上第二像的地方的分数。
# 两者差得太近说明模板不够独特，这次匹配不可信。
Match = namedtuple("Match", ["box", "score", "runner_up"])


def imread_unicode(path):
    """读取图片为灰度图。

    OpenCV 的 imread 无法处理含中文的路径（Windows 上的老问题），
    用 np.fromfile + cv2.imdecode 绕过。读取失败返回 None。
    """
    try:
        data = np.fromfile(path, dtype=np.uint8)
        if data.size == 0:
            return None
        return cv2.imdecode(data, cv2.IMREAD_GRAYSCALE)
    except Exception:
        return None


def capture_screen(region=None):
    """截取屏幕，返回 PIL Image。region 为 None 时截全屏。"""
    if region:
        return pyautogui.screenshot(region=region)
    return pyautogui.screenshot()


def click_at(x, y, button="left", clicks=1):
    """真实鼠标点击屏幕坐标。button/clicks 区分左键、右键、双击。"""
    pyautogui.click(x, y, button=button, clicks=clicks,
                    interval=DOUBLE_CLICK_INTERVAL if clicks > 1 else 0.0)


def _suppress(result, loc, shape):
    """把某个峰值的邻域抹掉，好去找下一个不重叠的峰值。"""
    h, w = shape[:2]
    y0, x0 = max(0, loc[1] - h // 2), max(0, loc[0] - w // 2)
    result[y0:loc[1] + h // 2, x0:loc[0] + w // 2] = -1


def match_template(screen_img, needle_gray, confidence) -> Match:
    """在屏幕截图里做灰度模板匹配。

    除了最佳匹配，还要返回「次佳分数」—— 也就是屏幕上第二像的地方有多像。
    特征太少的模板（比如最小化按钮那种一根横线）在屏幕上会有几十处同样
    像它的位置，最佳和次佳只差 0.0001，此时点谁纯属随机。调用方靠这个
    分数差判断该不该信这次匹配。

    多算一次 minMaxLoc 只增加约 2% 耗时，可以忽略。
    """
    screen_gray = cv2.cvtColor(np.array(screen_img), cv2.COLOR_RGB2GRAY)
    if (needle_gray.shape[0] > screen_gray.shape[0]
            or needle_gray.shape[1] > screen_gray.shape[1]):
        return Match(None, 0.0, 0.0)

    result = cv2.matchTemplate(screen_gray, needle_gray, cv2.TM_CCOEFF_NORMED)
    _, best, _, loc = cv2.minMaxLoc(result)

    _suppress(result, loc, needle_gray.shape)
    _, runner_up, _, _ = cv2.minMaxLoc(result)

    if best < confidence:
        return Match(None, best, max(0.0, runner_up))

    h, w = needle_gray.shape
    return Match(Box(loc[0], loc[1], w, h), best, max(0.0, runner_up))


def count_matches(screen_img, needle_gray, confidence, limit=30) -> int:
    """数一数屏幕上有多少处能匹配上（重叠的算一处）。

    只在需要给用户解释「这张图有多容易认错」时才调用 —— 它要反复扫描
    整张结果图，比单次匹配慢得多。
    """
    screen_gray = cv2.cvtColor(np.array(screen_img), cv2.COLOR_RGB2GRAY)
    if (needle_gray.shape[0] > screen_gray.shape[0]
            or needle_gray.shape[1] > screen_gray.shape[1]):
        return 0

    result = cv2.matchTemplate(screen_gray, needle_gray, cv2.TM_CCOEFF_NORMED)
    found = 0
    while found < limit:
        _, best, _, loc = cv2.minMaxLoc(result)
        if best < confidence:
            break
        found += 1
        _suppress(result, loc, needle_gray.shape)
    return found


class OcrEngine:
    """EasyOCR 的薄封装。

    easyocr 会拉起 torch，导入就要好几秒，所以只在 init() 里才 import，
    保证主窗口能立刻显示出来。
    """

    def __init__(self):
        self._reader = None

    @property
    def ready(self) -> bool:
        return self._reader is not None

    def init(self):
        import easyocr
        self._reader = easyocr.Reader(OCR_LANGS, gpu=False, verbose=False)

    def read_texts(self, img, scale=1.0) -> list:
        """识别图片中的所有文字。scale < 1 时先缩小以提速。"""
        if self._reader is None:
            return []
        if scale < 1.0:
            nw = max(1, int(img.width * scale))
            nh = max(1, int(img.height * scale))
            img = img.resize((nw, nh), Image.LANCZOS)
        return [r[1] for r in self._reader.readtext(np.array(img))]
