"""Installer backend for StableBoard.

The app itself is a self-contained PyInstaller folder.  This module only
copies that folder into the user's profile, creates shortcuts, asks Explorer
to pin the app, and registers the .sboard file association under HKCU.
Everything here is per-user and needs no administrator rights.
"""

from __future__ import annotations

import ctypes
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Callable
from zipfile import ZipFile, ZIP_DEFLATED

APP_NAME = "StableBoard"
APP_EXE = "StableBoard.exe"
UNINSTALLER = "StableBoardUninstall.exe"
FILE_ICON = "StableBoardFile.ico"
PROG_ID = "StableBoard.sboard"
EXTENSION = ".sboard"
UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\StableBoard"
REGISTERED_APP = "StableBoard"
DISPLAY_VERSION = "1.1.0"

Progress = Callable[[str], None]


def default_install_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA")
    if base:
        return Path(base) / "Programs" / APP_NAME
    return Path.home() / "AppData" / "Local" / "Programs" / APP_NAME


def start_menu_shortcut() -> Path:
    base = os.environ.get("APPDATA")
    if not base:
        base = str(Path.home() / "AppData" / "Roaming")
    return Path(base) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / f"{APP_NAME}.lnk"


def desktop_shortcut() -> Path:
    desktop = Path(os.environ.get("USERPROFILE", str(Path.home()))) / "Desktop"
    return desktop / f"{APP_NAME}.lnk"


def pinned_taskbar_dir() -> Path | None:
    base = os.environ.get("APPDATA")
    if not base:
        return None
    return (
        Path(base)
        / "Microsoft"
        / "Internet Explorer"
        / "Quick Launch"
        / "User Pinned"
        / "TaskBar"
    )


def _unpin_numbered_pins() -> None:
    """Ask Explorer to unpin duplicate StableBoard (2)/(3) taskbar items.

    Deleting the shortcut file alone can leave the old button in the live
    taskbar.  The shell verb is best effort, exactly like pinning itself.
    """
    pinned = pinned_taskbar_dir()
    if pinned is None or not pinned.is_dir():
        return
    script = "\n".join(
        [
            "$ErrorActionPreference = 'SilentlyContinue'",
            "$pinned = Join-Path $env:APPDATA 'Microsoft\\Internet Explorer\\Quick Launch\\User Pinned\\TaskBar'",
            "$shell = New-Object -ComObject Shell.Application",
            "$folder = $shell.Namespace($pinned)",
            "Get-ChildItem -LiteralPath $pinned -Filter 'StableBoard (*).lnk' | ForEach-Object {",
            "  $item = $folder.ParseName($_.Name)",
            "  if ($null -ne $item) { try { $item.InvokeVerb('unpinfromtaskbar') } catch { } }",
            "}",
        ]
    )
    _run_powershell(script)


def _remove_numbered_shortcuts() -> list[Path]:
    """Remove Explorer's duplicate "StableBoard (2).lnk" style shortcuts.

    A previous failed/duplicate pin can leave a numbered shortcut whose display
    name then becomes "StableBoard (2)" on the taskbar. Only exact numbered
    copies of our own shortcut are removed; user-renamed shortcuts are kept.
    """
    directories = {
        start_menu_shortcut().parent,
        desktop_shortcut().parent,
    }
    pinned = pinned_taskbar_dir()
    if pinned is not None:
        directories.add(pinned)
    removed: list[Path] = []
    pattern = re.compile(r"^StableBoard \(\d+\)\.lnk$", re.IGNORECASE)
    for directory in directories:
        if not directory.is_dir():
            continue
        try:
            entries = list(directory.iterdir())
        except OSError:
            continue
        for entry in entries:
            if not entry.is_file() or not pattern.match(entry.name):
                continue
            try:
                entry.unlink()
                removed.append(entry)
            except OSError:
                pass
    return removed


def bundled_payload() -> Path:
    """Return the app zip both when frozen and when running from source."""
    if getattr(sys, "frozen", False):
        root = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
        return root / "payload" / "StableBoard-portable.zip"
    return Path(__file__).resolve().parents[1] / "dist" / "StableBoard-portable.zip"


def asset_path(name: str) -> Path:
    """Return a packaged support file (uninstaller or document icon)."""
    if getattr(sys, "frozen", False):
        root = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent)) / "assets"
    else:
        root = Path(__file__).resolve().parents[1] / "assets"
    return root / name


def _delete_tree(root, path: str) -> None:
    import winreg

    try:
        with winreg.OpenKey(root, path, 0, winreg.KEY_ALL_ACCESS) as key:
            while True:
                try:
                    child = winreg.EnumKey(key, 0)
                except OSError:
                    break
                _delete_tree(root, path + "\\" + child)
        winreg.DeleteKey(root, path)
    except OSError:
        pass



def _ps_quote(value: str | Path) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def _run_powershell(script: str) -> tuple[bool, str]:
    powershell = shutil.which("powershell.exe") or shutil.which("powershell")
    if not powershell:
        return False, "未找到 Windows PowerShell"
    path = Path(tempfile.gettempdir()) / f"stableboard-install-{os.getpid()}.ps1"
    try:
        path.write_text(script, encoding="utf-8-sig")
        completed = subprocess.run(
            [
                powershell,
                "-NoProfile",
                "-NonInteractive",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(path),
            ],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=30,
        )
        return completed.returncode == 0, f"PowerShell 返回码 {completed.returncode}"
    except Exception as exc:  # pragma: no cover - Windows shell dependent
        return False, str(exc)
    finally:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass


def create_shortcut(
    exe: Path,
    shortcut: Path,
    *,
    description: str = "StableBoard 白板",
    working_dir: Path | None = None,
) -> tuple[bool, str]:
    shortcut.parent.mkdir(parents=True, exist_ok=True)
    script = "\n".join(
        [
            "$ErrorActionPreference = 'Stop'",
            "$ws = New-Object -ComObject WScript.Shell",
            f"$sc = $ws.CreateShortcut({_ps_quote(shortcut)})",
            f"$sc.TargetPath = {_ps_quote(exe)}",
            f"$sc.WorkingDirectory = {_ps_quote(working_dir or exe.parent)}",
            f"$sc.IconLocation = {_ps_quote(str(exe) + ',0')}",
            f"$sc.Description = {_ps_quote(description)}",
            "$sc.Save()",
        ]
    )
    ok, detail = _run_powershell(script)
    return (ok and shortcut.exists()), detail


def pin_to_taskbar(shortcut: Path) -> tuple[bool, str]:
    """Best-effort pin request.

    Windows 10/11 deliberately restrict programmatic taskbar pinning.  The
    canonical shell verb works on many systems; on locked-down Windows 11 it
    may be ignored.  The installer reports this instead of failing the install.
    """
    if not shortcut.exists():
        return False, "快捷方式尚未创建"
    _unpin_numbered_pins()
    _remove_numbered_shortcuts()
    script = "\n".join(
        [
            "$ErrorActionPreference = 'Stop'",
            "$shell = New-Object -ComObject Shell.Application",
            f"$folder = $shell.Namespace({_ps_quote(shortcut.parent)})",
            f"$item = $folder.ParseName({_ps_quote(shortcut.name)})",
            "if ($null -eq $item) { throw '找不到开始菜单快捷方式' }",
            "try { $item.InvokeVerb('taskbarpin') } catch { }",
            "# Windows 11 removed the public taskbarpin verb on many builds.  The",
            "# per-user pinned folder is the documented Explorer store; copying the",
            "# shortcut there lets Explorer adopt it on the next refresh/restart.",
            "$pinned = Join-Path $env:APPDATA 'Microsoft\\Internet Explorer\\Quick Launch\\User Pinned\\TaskBar'",
            "if (Test-Path $pinned) {",
            f"  Copy-Item -LiteralPath {_ps_quote(shortcut)} -Destination (Join-Path $pinned {_ps_quote(shortcut.name)}) -Force",
            "}",
        ]
    )
    return _run_powershell(script)


def register_file_association(
    exe: Path,
    *,
    icon: Path | None = None,
    extension: str = EXTENSION,
    prog_id: str = PROG_ID,
    notify: bool = True,
) -> None:
    import winreg

    exe_text = str(exe)
    icon_text = str(icon) if icon else exe_text
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"Software\Classes\{extension}") as key:
        winreg.SetValueEx(key, "", 0, winreg.REG_SZ, prog_id)
        with winreg.CreateKey(key, "OpenWithProgids") as open_with:
            winreg.SetValueEx(open_with, prog_id, 0, winreg.REG_SZ, "")
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"Software\Classes\{prog_id}") as key:
        winreg.SetValueEx(key, "", 0, winreg.REG_SZ, "StableBoard 白板")
        winreg.SetValueEx(key, "FriendlyTypeName", 0, winreg.REG_SZ, "StableBoard 白板")
        with winreg.CreateKey(key, "DefaultIcon") as icon_key:
            winreg.SetValueEx(icon_key, "", 0, winreg.REG_SZ, f"{icon_text},0")
        with winreg.CreateKey(key, r"shell\open\command") as command:
            winreg.SetValueEx(command, "", 0, winreg.REG_SZ, f'"{exe_text}" "%1"')
        with winreg.CreateKey(key, "Application") as application:
            winreg.SetValueEx(application, "ApplicationName", 0, winreg.REG_SZ, APP_NAME)
            winreg.SetValueEx(application, "ApplicationIcon", 0, winreg.REG_SZ, f"{exe_text},0")
    with winreg.CreateKey(
        winreg.HKEY_CURRENT_USER, rf"Software\Classes\Applications\{APP_EXE}"
    ) as key:
        winreg.SetValueEx(key, "FriendlyAppName", 0, winreg.REG_SZ, "StableBoard 白板")
        with winreg.CreateKey(key, r"shell\open\command") as command:
            winreg.SetValueEx(command, "", 0, winreg.REG_SZ, f'"{exe_text}" "%1"')
        with winreg.CreateKey(key, "SupportedTypes") as supported:
            winreg.SetValueEx(supported, extension, 0, winreg.REG_SZ, "")
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"Software\{APP_NAME}\Capabilities") as key:
        winreg.SetValueEx(key, "ApplicationName", 0, winreg.REG_SZ, APP_NAME)
        winreg.SetValueEx(
            key,
            "ApplicationDescription",
            0,
            winreg.REG_SZ,
            "StableBoard 本地白板，可保存和打开 .sboard 板书",
        )
        with winreg.CreateKey(key, "FileAssociations") as associations:
            winreg.SetValueEx(associations, extension, 0, winreg.REG_SZ, prog_id)
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\RegisteredApplications") as key:
        winreg.SetValueEx(
            key,
            APP_NAME,
            0,
            winreg.REG_SZ,
            rf"Software\{APP_NAME}\Capabilities",
        )
    if notify:
        _notify_shell()


def unregister_file_association(
    *,
    extension: str = EXTENSION,
    prog_id: str = PROG_ID,
    notify: bool = True,
) -> None:
    """Remove only the values this installer owns (used by tests/uninstall)."""
    import winreg

    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, rf"Software\Classes\{extension}", 0, winreg.KEY_ALL_ACCESS
        ) as key:
            try:
                if winreg.QueryValueEx(key, "")[0] == prog_id:
                    winreg.DeleteValue(key, "")
            except OSError:
                pass
            try:
                with winreg.OpenKey(key, "OpenWithProgids", 0, winreg.KEY_ALL_ACCESS) as child:
                    try:
                        winreg.DeleteValue(child, prog_id)
                    except OSError:
                        pass
            except OSError:
                pass
    except OSError:
        pass
    _delete_tree(winreg.HKEY_CURRENT_USER, rf"Software\Classes\{prog_id}")
    _delete_tree(winreg.HKEY_CURRENT_USER, rf"Software\Classes\Applications\{APP_EXE}")
    _delete_tree(winreg.HKEY_CURRENT_USER, rf"Software\{APP_NAME}\Capabilities")
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, r"Software\RegisteredApplications", 0, winreg.KEY_ALL_ACCESS
        ) as key:
            winreg.DeleteValue(key, APP_NAME)
    except OSError:
        pass
    if notify:
        _notify_shell()


def _notify_shell() -> None:
    try:
        ctypes.windll.shell32.SHChangeNotify(0x08000000, 0, None, None)
    except Exception:
        pass


def register_uninstall_entry(target: Path) -> None:
    """Add StableBoard to Settings > Apps / Control Panel > Programs."""
    import winreg

    target = target.resolve()
    exe = target / APP_EXE
    uninstaller = target / UNINSTALLER
    if not uninstaller.exists():
        raise FileNotFoundError(f"缺少卸载程序：{uninstaller}")
    estimated_kb = 0
    try:
        estimated_kb = sum(p.stat().st_size for p in target.rglob("*") if p.is_file()) // 1024
    except OSError:
        pass
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY) as key:
        winreg.SetValueEx(key, "DisplayName", 0, winreg.REG_SZ, "StableBoard 白板")
        winreg.SetValueEx(key, "DisplayVersion", 0, winreg.REG_SZ, DISPLAY_VERSION)
        winreg.SetValueEx(key, "Publisher", 0, winreg.REG_SZ, APP_NAME)
        winreg.SetValueEx(key, "InstallLocation", 0, winreg.REG_SZ, str(target))
        winreg.SetValueEx(key, "DisplayIcon", 0, winreg.REG_SZ, f"{exe},0")
        winreg.SetValueEx(key, "UninstallString", 0, winreg.REG_SZ, f'"{uninstaller}"')
        winreg.SetValueEx(
            key, "QuietUninstallString", 0, winreg.REG_SZ, f'"{uninstaller}" --silent'
        )
        winreg.SetValueEx(key, "NoModify", 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(key, "NoRepair", 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(key, "EstimatedSize", 0, winreg.REG_DWORD, max(1, estimated_kb))


def unregister_uninstall_entry() -> None:
    import winreg

    _delete_tree(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY)
    _notify_shell()


def _safe_extract(archive: ZipFile, destination: Path) -> None:
    root = destination.resolve()
    for member in archive.infolist():
        target = (destination / member.filename).resolve()
        if target != root and root not in target.parents:
            raise ValueError("安装包包含非法路径")
    archive.extractall(destination)


def _payload_source(payload: Path, staging: Path, progress: Progress) -> Path:
    if payload.is_dir():
        return payload
    if payload.suffix.lower() != ".zip":
        raise ValueError("安装包格式无效")
    progress("正在解压安装包…")
    with ZipFile(payload) as archive:
        _safe_extract(archive, staging)
    candidates = [p for p in staging.iterdir() if p.is_dir()]
    if len(candidates) == 1 and (candidates[0] / APP_EXE).exists():
        return candidates[0]
    if (staging / APP_EXE).exists():
        return staging
    raise ValueError("安装包中未找到 StableBoard.exe")


def _ensure_support_files(target: Path) -> None:
    for name in (UNINSTALLER, FILE_ICON):
        destination = target / name
        if destination.exists():
            continue
        source = asset_path(name)
        if not source.exists():
            raise FileNotFoundError(f"安装包缺少 {name}")
        shutil.copy2(source, destination)


def install(
    payload: Path,
    target: Path,
    *,
    desktop: bool = True,
    pin: bool = True,
    associate: bool = True,
    launch: bool = True,
    progress: Progress | None = None,
) -> dict[str, str]:
    """Install StableBoard and return a small human-readable report."""
    report: dict[str, str] = {}
    say = progress or (lambda _message: None)
    payload = payload.expanduser().resolve()
    target = target.expanduser().resolve()
    if not payload.exists():
        raise FileNotFoundError(f"找不到安装包：{payload}")
    if len(target.parts) <= 1:
        raise ValueError("不能安装到磁盘根目录")

    say("正在准备安装目录…")
    target.parent.mkdir(parents=True, exist_ok=True)
    staging = target.parent / f".{APP_NAME}.installing-{os.getpid()}"
    if staging.exists():
        shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True, exist_ok=True)
    try:
        source = _payload_source(payload, staging, say)
        if not (source / APP_EXE).exists():
            raise ValueError("安装源缺少 StableBoard.exe")
        say("正在复制程序文件…")
        target.mkdir(parents=True, exist_ok=True)
        shutil.copytree(source, target, dirs_exist_ok=True)
    finally:
        shutil.rmtree(staging, ignore_errors=True)

    exe = target / APP_EXE
    _ensure_support_files(target)
    try:
        register_uninstall_entry(target)
        report["uninstaller"] = "已注册卸载程序"
    except Exception as exc:
        report["uninstaller"] = f"注册卸载程序失败：{exc}"
    start_lnk = start_menu_shortcut()
    say("正在整理快捷方式…")
    _unpin_numbered_pins()
    _remove_numbered_shortcuts()
    say("正在创建开始菜单快捷方式…")
    ok, detail = create_shortcut(exe, start_lnk)
    report["start_menu"] = "已创建" if ok else f"创建失败：{detail}"
    if desktop:
        say("正在创建桌面快捷方式…")
        ok_desktop, detail_desktop = create_shortcut(exe, desktop_shortcut())
        report["desktop"] = "已创建" if ok_desktop else f"创建失败：{detail_desktop}"
    if pin:
        say("正在请求固定到任务栏…")
        ok_pin, detail_pin = pin_to_taskbar(start_lnk)
        report["taskbar"] = "已请求固定" if ok_pin else f"系统未接受固定请求：{detail_pin}"
    if associate:
        say("正在注册 .sboard 打开方式…")
        try:
            register_file_association(exe, icon=target / FILE_ICON)
            report["association"] = "已注册 .sboard"
        except Exception as exc:  # registry failures should not lose the install
            report["association"] = f"注册失败：{exc}"
    if launch:
        say("正在启动 StableBoard…")
        try:
            launch_app(exe)
            report["launch"] = "已启动"
        except Exception as exc:
            report["launch"] = f"启动失败：{exc}"
    say("安装完成")
    report["target"] = str(target)
    return report


def launch_app(exe: Path) -> None:
    flags = 0
    if sys.platform == "win32":
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    subprocess.Popen(
        [str(exe)],
        cwd=str(exe.parent),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=flags,
        close_fds=True,
    )


def _remove_contents(target: Path, skip: Path | None = None) -> None:
    skip = skip.resolve() if skip else None
    for child in list(target.iterdir()):
        if skip is not None and child.resolve() == skip:
            continue
        if child.is_dir() and not child.is_symlink():
            shutil.rmtree(child)
        else:
            child.unlink(missing_ok=True)


def _schedule_directory_removal(target: Path) -> None:
    command = f'timeout /t 1 /nobreak >nul & rmdir /s /q "{target}"'
    flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    subprocess.Popen(
        ["cmd.exe", "/c", command],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=flags,
        close_fds=True,
    )


def uninstall(
    target: Path,
    *,
    skip: Path | None = None,
    defer: bool = False,
) -> None:
    """Remove an installation and the shortcuts/association/registry it owns.

    ``skip`` is the running uninstaller itself; it is left in place while the
    rest of the directory is removed, then Explorer/CMD removes the folder
    after this process exits (``defer=True``).
    """
    target = target.expanduser().resolve()
    if target.name != APP_NAME:
        raise ValueError("卸载目录名称不是 StableBoard")
    pinned = pinned_taskbar_dir()
    shortcuts = [start_menu_shortcut(), desktop_shortcut()]
    if pinned is not None:
        shortcuts.append(pinned / f"{APP_NAME}.lnk")
    for shortcut in shortcuts:
        try:
            shortcut.unlink(missing_ok=True)
        except OSError:
            pass
    _remove_numbered_shortcuts()
    unregister_file_association()
    unregister_uninstall_entry()
    if target.exists():
        if defer:
            _remove_contents(target, skip=skip)
            _schedule_directory_removal(target)
        else:
            shutil.rmtree(target)
