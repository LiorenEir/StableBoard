# 把 StableBoard 发布到 GitHub，以及后续更新流程

本文给出从当前源码目录发布到 GitHub、以及每次改代码后发布新版本的具体步骤。更新检查是**手动**的：应用不会在启动、后台或定时器里联网，只有用户点击“目录 → 检查更新…”时才会访问 GitHub Releases API。

## 0. 先改两处仓库信息

打开 `stableboard/updater.py`，把顶部改成你自己的 GitHub 用户名和仓库名：

```python
GITHUB_OWNER = "LiorenEir"
GITHUB_REPO = "StableBoard"
```

`PROJECT_URL` 和 `RELEASES_URL` 会由这两个值自动拼出。当前项目地址是 `https://github.com/LiorenEir/StableBoard`；如果以后改仓库名，只改这两行即可。之后“关于”和“项目主页”也会显示这个地址。

## 1. 首次上传源码

在 Windows 安装 [Git for Windows](https://git-scm.com/download/win)，然后在项目根目录打开 PowerShell：

```powershell
git init
git add .
git commit -m "StableBoard 1.1.0"
git branch -M main
git remote add origin https://github.com/LiorenEir/StableBoard.git
git push -u origin main
```

如果 GitHub 上已经建好了空仓库，最后两行可直接使用；如果仓库已有内容，先 `git pull --rebase origin main` 再推送。

`.gitignore` 已排除 `.venv/`、`dist*/`、`shots/`、`__pycache__/` 和安装包二进制；源码、`assets/StableBoard.png`、`assets/StableBoard.ico`、`assets/StableBoardFile.ico` 会进入仓库。`assets/StableBoardUninstall.exe` 是构建产物，不提交，发布前在本地构建。

## 2. 日常改完代码后的更新流程

每次准备发布一个新版本时，按顺序执行：

1. 改代码、跑测试：

   ```powershell
   $env:QT_QPA_PLATFORM="offscreen"
   .\.venv\Scripts\python.exe -m unittest discover -s tests -v
   ```

2. 提升版本号（两处必须一致）：
   - `stableboard/__init__.py` 的 `__version__`
   - `installer/core.py` 的 `DISPLAY_VERSION`

3. 构建应用程序、便携包、卸载器和安装程序：

   ```powershell
   .\.venv\Scripts\python.exe -m PyInstaller --clean --noconfirm StableBoard.spec
   .\.venv\Scripts\python.exe -m PyInstaller --clean --noconfirm --distpath dist-portable StableBoardPortable.spec
   .\.venv\Scripts\python.exe -m PyInstaller --clean --noconfirm --onefile --windowed --name StableBoardUninstall --icon assets\StableBoard.ico --distpath dist-uninstaller installer\uninstaller.py
   Copy-Item dist-uninstaller\StableBoardUninstall.exe assets\StableBoardUninstall.exe -Force
   ```

4. 重建安装包。安装包会把 `dist\StableBoard-portable.zip` 作为内置 payload，所以先重新压缩便携目录：

   ```powershell
   Remove-Item dist\StableBoard-portable.zip -ErrorAction SilentlyContinue
   Compress-Archive -Path dist-portable\StableBoard -DestinationPath dist\StableBoard-portable.zip -Force
   .\.venv\Scripts\python.exe -m PyInstaller --clean --noconfirm StableBoardSetup.spec
   ```

5. 提交并推送源码：

   ```powershell
   git add -A
   git commit -m "release: v1.1.0"
   git push
   ```

6. 打标签并推送：

   ```powershell
   git tag v1.1.0
   git push origin v1.1.0
   ```

7. 在 GitHub 网页仓库 → **Releases → Draft a new release**：
   - Choose a tag：选刚推送的 `v1.1.0`
   - Release title：`StableBoard 1.1.0`
   - 说明：写本次更新内容（应用会显示在“发现新版本”对话框里）
   - 上传附件：`dist\StableBoardSetup.exe` 和 `dist\StableBoard-portable.zip`
   - 点击 **Publish release**

发布后，用户打开软件 → 目录 → “检查更新…”，应用会读取这个 latest release。更新逻辑只比较版本号并打开发布页；不会自动下载、自动安装或后台提醒。

## 3. 更新功能的行为

- 入口只有：目录 → “检查更新…”。
- 请求地址：`https://api.github.com/repos/<owner>/<repo>/releases/latest`。
- 只读取 `tag_name`、`body`、`html_url` 和附件名；不下载可执行文件。
- 版本比较使用三段数字，例如 `v1.1.0`；只有远端版本更大时才提示。
- 没有定时器、没有启动检查、没有后台线程常驻；检查线程只在用户点菜单时创建一次。
- GitHub API 未认证请求有速率限制；返回 403 时会提示稍后再试。

## 4. 许可证

仓库使用 MIT License，见根目录 `LICENSE`。发布时保留该文件和版权声明即可。
