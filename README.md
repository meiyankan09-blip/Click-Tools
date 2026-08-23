# SmartClicker 智能按钮点击器

监控屏幕 —— OCR 识别文字或图像模板匹配 —— 命中触发条件后，按预设序列执行点击和键盘操作。

面向的场景是「等某个东西出现，然后替我点几下」：安装程序跑完弹出确认框、AI 编程工具反复要你点「继续」、批处理任务需要人工确认下一步。

Windows 桌面应用，Python + customtkinter。

## 特点

- **中文 OCR 开箱即用** —— EasyOCR 的 `ch_sim` 模型，不用额外配置语言包
- **触发条件与动作序列分离** —— 触发支持「文字 / 图像 / 文字或图像 / 文字且图像」四种组合，命中后才执行序列
- **五种动作** —— 点击、右键点击、双击、输入文本（支持中文）、按键与组合键
- **多套配置** —— 不同场景各存一份，启动时选择或直接沿用上次的
- **框选取图** —— 界面上直接框选屏幕区域存为按钮图片
- **F2 急停** —— 全局热键，跑飞了随时停

## 安装与运行

```bash
pip install -r requirements.txt
python auto_clicker.py
```

首次启动会下载 EasyOCR 模型（约 100MB），只需一次。仅用图像触发模式的话不需要等它。

## 使用

1. **触发条件** —— 选模式，填关键词或框选一张触发图片
2. **动作序列** —— 逐条添加动作。点击类需要一张按钮截图（「截取按钮」直接框选）；键盘类只要填内容
3. **开始监控** —— 后台轮询屏幕，命中就执行序列，然后继续监控

键盘动作是打进**当前焦点窗口**的。序列开头建议先放一个「点击」步骤把焦点确定下来，否则文字可能打到别处。

### 按键写法

用 [`keyboard`](https://github.com/boppreh/keyboard) 库的语法：`enter`、`tab`、`esc`、`f5`、`ctrl+a`、`ctrl+shift+v`、`alt+f4`。写法不合法会在点「开始监控」时就被拦下来，不会跑到一半才失败。

## 配置存放

```
configs/<名字>.json   每份配置一套触发条件和动作序列
settings.json         上次用的配置、主题、是否跳过启动询问
screenshots/          框选截取的按钮图片，所有配置共用
```

图片在配置里存的是相对路径，整个文件夹搬到别处仍然可用。

清理截图库时会扫描**所有**配置（包括当前没加载的），被引用的图片一张都不会删。

## 打包

```bash
python -m PyInstaller SmartClicker.spec --noconfirm
```

产物在 `dist/SmartClicker/`，`SmartClicker.exe` 必须和同级的 `_internal/` 放在一起才能运行。由于打包了 torch 和 opencv，产物约 780MB，不进仓库。

## 代码结构

```
auto_clicker.py          入口：DPI 设置 → 依赖检查 → 启动
smartclicker/
  constants.py           配色、触发模式、动作类型、各项默认值
  models.py              Step 数据结构
  paths.py               应用目录与路径转换（兼容 PyInstaller）
  vision.py              截屏、灰度模板匹配、OCR
  keys.py                键盘输入
  engine.py              后台监控与序列执行
  screenshot.py          全屏框选截图
  profiles.py            配置档案与全局设置
  config_io.py           配置内容编解码
  widgets.py             StepRow 动作行控件
  chooser.py             启动时的配置选择框
  app.py                 主窗口
  dpi.py                 DPI 感知
```

## 几个踩过的坑

留在这里，免得后来的人重踩：

- **`pyautogui` 不能用来打字。** `pyautogui.write` 连纯 ASCII 都会丢字符（`Hello123` 打成 `Hello23`），中文完全打不出来（返回空串）。键盘输入必须走 `keyboard` 库。鼠标操作用 `pyautogui` 没问题。
- **DPI 感知必须在任何窗口创建前设置。** 否则在 150% 缩放下，tkinter 的逻辑像素坐标和 pyautogui 截图的物理像素坐标会错位，截出来的图对不上，匹配率直接掉到 0。见 `dpi.py`。
- **OpenCV 的 `imread` 读不了中文路径**（Windows 上的老问题），得用 `np.fromfile` + `cv2.imdecode` 绕过。见 `vision.imread_unicode`。
- **`keyboard` 库的热键回调跑在它自己的监听线程里**，在回调内部直接 `remove_hotkey` 有死锁风险，要丢到独立线程去移除。
- **CTkButton 在透明背景上必须显式指定 `text_color`。** 它的默认文字色是配蓝色按钮底的近白色，放在浅色背景上会直接看不见。
- **`CTkScrollableFrame` 的 `height` 只是建议值**，内容一多它就自己长高。要真正限制高度，得套一层关掉 `pack_propagate` 的定高容器。

## 依赖

`pyautogui`、`opencv-python`、`pillow`、`keyboard`、`easyocr`、`customtkinter`

## 许可

[MIT](LICENSE)
