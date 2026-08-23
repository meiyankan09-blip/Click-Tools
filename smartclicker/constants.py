"""集中管理触发模式、配色与默认值。

重构前这些值散落在各处：mode_map 在 _on_mode_changed 和 _start 里各写一遍，
十几种色值直接硬编码在控件参数里，改一个要全文搜索。这里是唯一真源。
"""

# ============================================================
# 触发模式
# ============================================================

MODE_TEXT = "text"
MODE_IMAGE = "image"
MODE_TEXT_OR_IMAGE = "text_or_image"
MODE_TEXT_AND_IMAGE = "text_and_image"

# 界面下拉框显示值 → 引擎内部模式名（下拉框选项顺序也取自这里）
MODE_LABEL_TO_MODE = {
    "文字触发": MODE_TEXT,
    "图像触发": MODE_IMAGE,
    "文字或图像": MODE_TEXT_OR_IMAGE,
    "文字+图像": MODE_TEXT_AND_IMAGE,
}
MODE_LABELS = list(MODE_LABEL_TO_MODE)
DEFAULT_MODE_LABEL = "文字触发"

# 运行日志里显示的中文短名
MODE_SHORT_NAME = {
    MODE_TEXT: "文字",
    MODE_IMAGE: "图像",
    MODE_TEXT_OR_IMAGE: "文字或图像",
    MODE_TEXT_AND_IMAGE: "文字+图像",
}

# 哪些模式需要关键词 / 需要触发图片
MODES_NEEDING_TEXT = (MODE_TEXT, MODE_TEXT_OR_IMAGE, MODE_TEXT_AND_IMAGE)
MODES_NEEDING_IMAGE = (MODE_IMAGE, MODE_TEXT_OR_IMAGE, MODE_TEXT_AND_IMAGE)



# ============================================================
# 步骤动作类型
# ============================================================

ACTION_CLICK = "click"
ACTION_RIGHT_CLICK = "right_click"
ACTION_DOUBLE_CLICK = "double_click"
ACTION_TEXT = "text"
ACTION_KEY = "key"

# 步骤行下拉框显示值 → 内部动作名
ACTION_LABEL_TO_ACTION = {
    "点击": ACTION_CLICK,
    "右键点击": ACTION_RIGHT_CLICK,
    "双击": ACTION_DOUBLE_CLICK,
    "输入文本": ACTION_TEXT,
    "按键": ACTION_KEY,
}
ACTION_LABELS = list(ACTION_LABEL_TO_ACTION)
ACTION_TO_LABEL = {v: k for k, v in ACTION_LABEL_TO_ACTION.items()}
DEFAULT_ACTION = ACTION_CLICK

# 需要先在屏幕上找到图片的动作（其余是键盘动作，不需要图片）
IMAGE_ACTIONS = (ACTION_CLICK, ACTION_RIGHT_CLICK, ACTION_DOUBLE_CLICK)

# 鼠标动作 → pyautogui 的 (button, clicks)
MOUSE_BUTTONS = {
    ACTION_CLICK: ("left", 1),
    ACTION_RIGHT_CLICK: ("right", 1),
    ACTION_DOUBLE_CLICK: ("left", 2),
}

# 各动作的主字段占位提示
ACTION_PLACEHOLDER = {
    ACTION_TEXT: "要输入的文字，支持中文",
    ACTION_KEY: "如 enter、tab、esc、f5、ctrl+a",
}

TYPE_DELAY = 0.01          # 逐字输入的间隔，太快有些程序会漏字
DOUBLE_CLICK_INTERVAL = 0.08

# ============================================================
# 默认值
# ============================================================

DEFAULT_SCAN_INTERVAL = 2.0
DEFAULT_COOLDOWN = 5.0
DEFAULT_OCR_SCALE = 0.5

# 触发图片精度：输入框初值与解析失败时的回退值本就不一致，保持原状不擅改
DEFAULT_TRIGGER_CONF_TEXT = "0.80"   # 输入框初值 / 读配置时的回退
DEFAULT_TRIGGER_CONF = 0.85          # 解析失败时的回退 / 引擎默认

DEFAULT_WAIT_BEFORE = 0.5
DEFAULT_WAIT_AFTER = 0.5
DEFAULT_TIMEOUT = 5.0
DEFAULT_STEP_CONF = 0.85

MIN_SCAN_INTERVAL = 0.1   # 再小主循环就空转烧 CPU
STOP_HOTKEY = "f2"
OCR_LANGS = ["ch_sim", "en"]
TEMPLATE_POLL_INTERVAL = 0.3   # 等待步骤图片出现时的轮询间隔（秒）

# 最佳与次佳匹配分数差小于这个值时，认为模板不够独特、这次匹配不可信。
# 实测「最小化按钮」那种一根横线的模板，屏幕上有二十多处同样像它的位置，
# 最佳 0.9166、次佳 0.9165 —— 点谁纯属随机。宁可不点也不要点错。
AMBIGUITY_MARGIN = 0.02
KEEP_SCREENSHOTS = 3           # 「清理截图」保留的最新张数
MIN_CAPTURE_SIZE = 5           # 框选区域的最小边长（像素）


# ============================================================
# 配色与尺寸
# ============================================================

class Theme:
    """配色表，每项都是 (浅色值, 深色值) 二元组。

    customtkinter 原生支持这种写法，会按当前外观模式自动取值 ——
    所以切换主题只要调 set_appearance_mode，不需要再挨个改控件颜色。
    灰阶沿用 CTk 自己的 grayNN 记法，好跟内置控件对齐。
    """

    CARD = ("gray92", "gray16")        # 分区卡片
    INSET = ("gray86", "gray12")       # 卡片里再嵌一层（步骤列表、日志、截图库）
    ROW = ("gray94", "gray20")         # 步骤行 / 截图库条目
    ROW_HOVER = ("gray88", "gray26")

    SUBTLE = ("gray80", "gray28")      # 次级按钮
    SUBTLE_HOVER = ("gray73", "gray34")
    BORDER = ("gray70", "gray32")
    MUTED_TEXT = ("gray40", "gray60")  # 说明文字、占位符
    # 透明底按钮必须显式指定文字色，CTkButton 的默认值是配蓝底的近白色
    BODY_TEXT = ("gray15", "gray88")
    ICON_TEXT = ("gray30", "gray72")

    DANGER = ("#c0392b", "#a33226")    # 停止按钮
    DANGER_HOVER = ("#a93226", "#8c2b20")
    DELETE_HOVER = ("#c0392b", "#a33226")

    LOG_BG = ("gray96", "gray10")
    LOG_FG = ("gray25", "gray75")


class Size:
    """统一的间距与高度，避免又出现 padx=3/5/8/15/20 这种随手值。"""

    PAD = 12          # 卡片外边距
    GAP = 8           # 卡片之间、行之间
    INNER = 10        # 卡片内边距
    LOG_HEIGHT = 104
    GALLERY_HEIGHT = 62   # 内层画布高度，要装得下缩略图；外面还会加横向滚动条
    STEP_LIST_MIN = 120   # 步骤列表的兜底高度，别被截图库挤没

    # 缩略图的外接框，图片按比例缩到框内（只缩不放）
    GALLERY_THUMB = (152, 40)   # 截图库条目
    ROW_THUMB = (104, 22)       # 动作行、触发图片行的行内小图
    PREVIEW_MAX = (460, 320)    # 悬停预览的上限


# 运行所需的第三方依赖：(import 名, pip 包名)
REQUIRED_PACKAGES = [
    ("pyautogui", "pyautogui"),
    ("cv2", "opencv-python"),
    ("PIL", "pillow"),
    ("keyboard", "keyboard"),
    ("easyocr", "easyocr"),
    ("customtkinter", "customtkinter"),
]
