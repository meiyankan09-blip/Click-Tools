"""键盘输入。

必须用 keyboard 库，不能用点击那边的 pyautogui —— 实测 pyautogui.write
连纯 ASCII 都会丢字符（"Hello123" 打成 "Hello23"），中文更是完全打不出来
（返回空串）。keyboard.write 中英混排都正常。

keyboard 本来就是现有依赖（F2 急停热键用的就是它），不用新增。
"""

from .constants import TYPE_DELAY


def type_text(text: str):
    """把一段文字打进当前焦点窗口，支持中文。"""
    if not text:
        return
    import keyboard
    keyboard.write(text, delay=TYPE_DELAY)


def send_keys(combo: str):
    """发送一个按键或组合键，如 enter、tab、ctrl+a、ctrl+shift+v。"""
    if not combo:
        return
    import keyboard
    keyboard.send(combo)


def combo_error(combo: str):
    """校验组合键写法，返回错误说明；合法返回 None。

    在「开始监控」前就拦下来，免得跑到一半那一步静默失败。
    """
    if not combo or not combo.strip():
        return "按键不能为空"
    try:
        import keyboard
        keyboard.parse_hotkey(combo.strip())
    except ImportError:
        return None          # 依赖缺失是另一回事，不在这里报
    except Exception:
        return f"无法识别的按键写法：{combo}"
    return None
