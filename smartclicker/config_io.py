"""配置内容的编解码。

只负责步骤列表在「内存对象」和「可写进 json 的字典」之间转换；
文件读写归 profiles 模块管。

图片路径在磁盘上一律存相对路径，这样整个文件夹搬到别处仍然可用。
"""

from .models import Step
from .paths import to_absolute, to_relative


def encode_steps(steps) -> list:
    """Step 列表 → 可写入 json 的 dict 列表（路径转相对）。"""
    out = []
    for s in steps:
        d = s.to_dict()
        d["image_path"] = to_relative(d["image_path"])
        out.append(d)
    return out


def decode_steps(items) -> list:
    """json dict 列表 → Step 列表（路径还原为绝对）。

    逐字段取值而不是 Step(**d)，这样旧配置缺字段、新配置多字段都不会
    让整份配置加载失败。加键盘动作之前存的步骤没有 action 字段，
    取默认值「点击」，正好就是它们原来的行为。
    """
    defaults = Step()
    steps = []
    for d in items or []:
        steps.append(Step(
            action=d.get("action", defaults.action),
            value=d.get("value", defaults.value),
            image_path=to_absolute(d.get("image_path", "")),
            wait_before=d.get("wait_before", defaults.wait_before),
            wait_after=d.get("wait_after", defaults.wait_after),
            timeout=d.get("timeout", defaults.timeout),
            offset_x=d.get("offset_x", defaults.offset_x),
            offset_y=d.get("offset_y", defaults.offset_y),
            confidence=d.get("confidence", defaults.confidence),
        ))
    return steps
