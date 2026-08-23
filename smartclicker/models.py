"""数据结构。"""

from .constants import (
    DEFAULT_ACTION,
    DEFAULT_STEP_CONF,
    DEFAULT_TIMEOUT,
    DEFAULT_WAIT_AFTER,
    DEFAULT_WAIT_BEFORE,
    IMAGE_ACTIONS,
)


class Step:
    """序列中的一个步骤。

    action 决定这一步干什么，也决定哪些字段有意义：
      点击 / 右键点击 / 双击 → 用 image_path、offset、timeout、confidence
      输入文本 / 按键        → 用 value，不需要图片

    原来这个类叫 ClickStep，只能点击；加了键盘动作后名字就不合适了。
    """

    def __init__(self, action=DEFAULT_ACTION, image_path="", value="",
                 wait_before=DEFAULT_WAIT_BEFORE, wait_after=DEFAULT_WAIT_AFTER,
                 timeout=DEFAULT_TIMEOUT, offset_x=0, offset_y=0,
                 confidence=DEFAULT_STEP_CONF):
        self.action = action
        self.image_path = image_path
        self.value = value
        self.wait_before = wait_before
        self.wait_after = wait_after
        self.timeout = timeout
        self.offset_x = offset_x
        self.offset_y = offset_y
        self.confidence = confidence

    @property
    def needs_image(self) -> bool:
        return self.action in IMAGE_ACTIONS

    def to_dict(self):
        return {k: v for k, v in self.__dict__.items()}

    @classmethod
    def from_dict(cls, d):
        return cls(**d)
