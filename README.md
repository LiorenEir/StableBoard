# StableBoard 稳定白板

StableBoard 是一款面向 Windows 的本地白板软件，重点适配 Windows 触屏设备，也完整支持鼠标与触控笔。参考 Yiouboard 的底部悬浮工具栏交互，使用 Python + PySide6（Qt）原生绘制，不依赖浏览器内核、不联网。画布初始为黑色，笔初始为白色，专注板书、讲课与草图。

项目主页：<https://github.com/LiorenEir/StableBoard>

## 直接使用

系统要求：Windows 10 / 11，64 位。无需安装 Python、Qt 或其他运行库。

发布文件位于 `Releases`，有三种形式，任选其一：

| 形式 | 文件 | 说明 |
| --- | --- | --- |
| 安装程序 | `StableBoardSetup.exe` | 安装到当前用户目录，创建开始菜单/桌面快捷方式，注册 `.sboard` 打开方式和专用文件图标，尝试固定到任务栏，并注册控制面板卸载项 |
| 单文件版 | `StableBoard.exe` | 只有一个 exe，首次启动需要解包，约 2–5 秒；之后正常 |
| 便携版 | `StableBoard-portable.zip` | 解压后运行文件夹内的 `StableBoard.exe`，启动更快，适合拷贝到 U 盘 |

> 程序没有数字签名。Windows 首次运行可能显示 SmartScreen 提示，点“更多信息 → 仍要运行”即可。若单文件版或安装程序在受限账户或安全软件下无法启动，请使用便携版。

## 安装版

双击 `StableBoardSetup.exe` 打开安装向导：

- 默认安装到 `%LOCALAPPDATA%\Programs\StableBoard`，只安装给当前用户，不需要管理员权限；也可以点“浏览”换位置。
- 可以勾选创建桌面快捷方式、注册 `.sboard` 打开方式、安装后启动。
- “固定到任务栏”由安装程序向 Windows 发出请求；Windows 10/11 对自动固定有系统限制，若没有自动出现，请在开始菜单中找到 StableBoard，右键选择“固定到任务栏”。安装程序会清理之前遗留的“StableBoard (2).lnk”等重复快捷方式。
- 安装程序会在当前用户注册 `.sboard`：双击板书文件即可打开，或在文件上右键 →“打开方式”→ StableBoard；`.sboard` 文件会显示 StableBoard 白板专用图标。若 Windows 仍询问打开方式，勾选“始终使用”即可。
- 安装目录内会释放 `StableBoardUninstall.exe`。也可以打开 Windows“设置 → 应用 → 已安装的应用”或控制面板“程序和功能”，找到 “StableBoard 白板” 卸载。卸载只移除程序、快捷方式和文件关联，不会删除你的 `.sboard` 板书文件。
- 安装版和便携版共用 `%APPDATA%\StableBoard\` 中的设置；卸载不需要删除个人 `.sboard` 文件。

安装程序的静默用法（供批量部署）：

```powershell
StableBoardSetup.exe --silent --target "$env:LOCALAPPDATA\Programs\StableBoard"
# 可加 --no-desktop --no-pin --no-association --no-launch
```


打开软件后以无边框全屏显示，覆盖 Windows 任务栏；没有系统标题栏，界面内也没有额外的标题栏或最小化/最大化/关闭按钮。退出请用“目录 → 退出”或 Alt+F4。底部左侧是“最小化 / 目录 / 锁定”，中间是“选择 / 笔 / 橡皮 / 漫游 / 撤销 / 恢复 / 更多”，右侧是“新建 / 上一页 / 页码索引 / 下一页”。界面以触屏操作为主，不依赖键盘快捷键。

## 功能

- **选择**：点击选中一条连续笔画（最上层优先）；在空白处拖出选框可框选多条笔画。选中后可复制到附近空白处、置顶、锁定/解锁、删除，也可直接拖动调整位置。
- **笔**：硬笔手感，线条均匀、边缘抗锯齿；笔的图标和笔模式下的指针圆点会跟随当前颜色变化。提供 9 种颜色和 1–32 px 粗细滑条。第一次点“笔”只切换到画笔；当“笔”已经是当前工具时，再点一次才展开调色/粗细面板。点画布空白处可收起面板。
- **橡皮**：像素式硬擦除，直径 4–180 px 可调；第一次点“橡皮”只切换工具，已经是当前工具时再点一次才展开直径/粉笔雪面板。只有真正擦到笔画时才可能落下六角分枝的细小雪花（粉笔灰），不会在空白处凭空出现；雪花的颜色继承被擦掉的字迹颜色，会近乎垂直地快速落到屏幕底端，可在设置中关闭并调节下落速度、雪花大小。橡皮面板内还有“清屏”，只清除当前画布的全部字迹，不清除其他画布；清屏后面板自动收起并切回笔，立即用“撤销”即可恢复。笔模式下指针是一个小圆点，不遮挡手写笔迹。
- **漫游**：画布固定 1:1 显示，不缩放；世界为 4096 × 2560，比屏幕大，因此可以按住画布拖动查看屏幕外内容。漫游范围被限制在画布内，不会拖出画布看到桌面背景。
- **触屏**：单指按当前工具书写、擦除或选择；双指及多指触控只用于防误触，不会留下笔画，也不会缩放或平移。索引页支持触摸滑动。触控笔书写时，手掌触摸会被忽略，抬起后短暂防误触。
- **撤销 / 恢复**：对画布操作（书写、擦除、移动、删除、置顶、锁定、复制、新建页面等）逐步撤销/恢复，最多保留 240 步。
- **多画布**：新建、上一页、下一页；点击页码或“索引”打开缩略图总览，点击缩略图切换页面。
- **目录**：新建白板、新建画布、打开、保存、另存为、导出当前页 PNG、设置、检查更新、项目主页、关于、退出。
- **设置**：默认画笔颜色/粗细、橡皮直径、粉笔雪开关、雪花下落速度、雪花大小；设置保存在本机。
- **锁定**：锁定后画布只读，避免误画；仍可漫游，点击左下角“已锁定”解锁。选中笔画后的“锁定”是锁定笔画本身，不会锁住整个画布。
- **性能**：已完成的笔画缓存在屏幕分辨率图层中，书写时只重绘当前一笔；即使一页有很多笔画，新笔画仍保持跟手。多页缩略图单独缓存，不会拖慢主画布。
- **窗口**：无边框全屏，启动即覆盖任务栏，没有系统标题栏，也没有界面内的标题栏或最小化/最大化/关闭按钮。需要退出时使用“目录 → 退出”或 Alt+F4；左下角仍保留“最小化”按钮。程序只保留一个窗口：重复启动会激活已有窗口，不会在任务栏产生“StableBoard (2)”。
- **更新**：只有手动点击“目录 → 检查更新…”才会访问 GitHub Releases；不会自动检查、自动下载或后台提醒。更新源和发布步骤见 `GITHUB.md`。

## 触屏操作

界面针对 Windows 触屏设备设计，所有功能均可直接点按底部工具栏完成，不需要键盘。

| 操作 | 效果 |
| --- | --- |
| 单指点按/拖动 | 使用当前工具书写、擦除或选择 |
| 双指或多指 | 防止误触，不产生笔画，也不缩放画布 |
| 点按“漫游”后拖动 | 在画布范围内移动视野 |
| 点按页码或“索引” | 打开缩略图，点缩略图切换画布 |

## 白板文件 `.sboard`

StableBoard 使用自有格式 `.sboard`，内容是压缩后的 JSON，带文件头、版本号和 CRC32 校验：

- 文件头：`<8sHHII`，魔数 `SBOARD\0\1`、版本 1、标志 0、CRC32、压缩长度
- 数据：zlib 压缩的 UTF-8 JSON
- 保存：先写临时文件，再原子替换，避免中途失败损坏原文件
- 兼容性：版本不匹配、文件截断、CRC 错误、压缩炸弹、超大页面/对象数都会被拒绝并给出提示

打开方式：`目录 → 打开…`，或在命令行执行 `StableBoard.exe 文件.sboard`。使用安装程序后 `.sboard` 已在当前用户注册，可直接双击打开，并在资源管理器中显示专用的“白板页面 + S”文件图标；便携版用户可在资源管理器中右键 `.sboard` 文件 →“打开方式”→ 选择 `StableBoard.exe` 并勾选“始终使用”。

## 从源码运行 / 构建

```powershell
# Python 3.11+（本项目在 3.15 + PySide6 6.12 上构建）
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install PySide6==6.12.1 pyinstaller pillow

# 源码运行
.\.venv\Scripts\python.exe main.py

# 单文件构建
.\.venv\Scripts\python.exe -m PyInstaller --clean --noconfirm StableBoard.spec

# 便携版构建（输出 dist-portable\StableBoard\，可整体压缩）
.\.venv\Scripts\python.exe -m PyInstaller --clean --noconfirm --distpath dist-portable StableBoardPortable.spec

# 安装程序构建（输出 dist\StableBoardSetup.exe，内含便携版 zip）
.\.venv\Scripts\python.exe -m PyInstaller --clean --noconfirm StableBoardSetup.spec

# 卸载程序（发布前放入 assets\StableBoardUninstall.exe）
.\.venv\Scripts\python.exe -m PyInstaller --clean --noconfirm --onefile --windowed --name StableBoardUninstall --icon assets\StableBoard.ico --distpath dist-uninstaller installer\uninstaller.py

# 图标
.\.venv\Scripts\python.exe tools\make_icon.py
.\.venv\Scripts\python.exe tools\make_file_icon.py
```

运行测试（无显示器环境使用 offscreen）：

```powershell
$env:QT_QPA_PLATFORM="offscreen"
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

测试覆盖文档模型、撤销栈、命中/框选/移动、锁定、页面、专有格式往返、CRC/截断/压缩炸弹、设置读写，以及绘制、擦除、选择、页面索引、保存/打开/导出等交互。

## 目录结构

```
main.py                    启动入口
stableboard/
  model.py                 文档、页面、笔画、撤销栈
  storage.py               .sboard 编解码与校验
  config.py                设置持久化
  canvas.py                画布绘制、笔/橡皮/选择/漫游
  widgets.py               悬浮工具栏、调色板、索引、设置等控件
  theme.py                 配色、图标、字体
  effects.py               粉笔灰雪花
  updater.py               手动检查 GitHub Releases 更新
  singleinstance.py         单实例与文件转发
  app.py                   主窗口、文件、页面、触屏界面
tests/                     单元与 GUI 测试
tools/                     截图、示例、图标生成脚本
installer/
  core.py                  安装、快捷方式、任务栏固定、文件关联、卸载注册
  installer.py             安装向导与静默安装入口
  uninstaller.py           原生卸载程序（释放到安装目录）
assets/
  StableBoardFile.ico      .sboard 专用文件图标
StableBoard.spec           单文件打包配置
StableBoardPortable.spec   便携版打包配置
StableBoardSetup.spec      安装程序打包配置
```

## 开源与更新

源码以 MIT License 开源，仓库说明见 `GITHUB.md`。首次上传、修改代码后的提交/打标签/发布 Release 步骤，以及更新源配置，都写在该文件中。

应用不会自动检查更新。只有点击“目录 → 检查更新…”时，才会读取 GitHub 的 latest release；发现新版本时只显示发布说明和“打开发布页”按钮，不会自动下载或安装。发布 Release 时请上传 `StableBoardSetup.exe` 与 `StableBoard-portable.zip`。

## 已知边界

- 画布世界固定为 4096 × 2560，不提供无限画布；固定 1:1 显示，不支持缩放。
- 笔为硬笔，不读取数位板压感/倾斜；没有荧光笔、图形、文字、套索、激光笔等扩展工具。
- “更多”中放入了全选、铺满画布、清空当前页、页面索引等常用命令，未做插件系统。
- 所有内容只保存在本机；除用户主动点击“检查更新”外，不会联网，也没有云同步/账号功能。
- 单文件版依赖 PyInstaller 在临时目录解包；在极少数受限账户或安全软件环境中可能被阻止，此时请使用便携版。
- 安装程序的“固定到任务栏”是向 Windows 发出的请求，最终是否固定由系统策略决定；Windows 11 可能要求在开始菜单中手动右键固定。

## 故障排查

- 设置与日志目录：`%APPDATA%\StableBoard\`（可通过环境变量 `STABLEBOARD_CONFIG_DIR` 覆盖）。
- 若程序异常退出，查看同目录下的 `error.log`。
- 首次启动慢：单文件版需要解包 Qt 运行库，属正常现象；便携版没有这一步。
- 文件打不开：确认扩展名为 `.sboard`，且文件未被截断；程序会给出具体错误原因。
- 检查更新失败：确认 `stableboard/updater.py` 的 `GITHUB_OWNER`/`GITHUB_REPO` 与真实仓库一致，并已在 GitHub 发布 Release；GitHub API 未认证访问有速率限制。

---

StableBoard 1.1.0 · 本地、离线、专注书写。
