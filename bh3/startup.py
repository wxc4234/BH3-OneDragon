# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""Windows panel elevation and local game discovery. Importing this module launches nothing."""

from __future__ import annotations

import ctypes
import subprocess
import sys
import winreg
from pathlib import Path

from .paths import FROZEN, ROOT


def admin():
    return bool(ctypes.windll.shell32.IsUserAnAdmin())


def start_source_panel():
    """Source only. The packaged EXE always delegates elevation to its Windows manifest."""
    if FROZEN:
        raise RuntimeError("发行版不使用二次启动")
    exe = Path(sys.executable).with_name("pythonw.exe")
    args = ["-E", "-s", "-X", "utf8", str(ROOT / "app.py"), "--source-panel"]
    shell = ctypes.windll.shell32.ShellExecuteW
    shell.argtypes = [ctypes.c_void_p] + [ctypes.c_wchar_p] * 4 + [ctypes.c_int]
    shell.restype = ctypes.c_ssize_t
    return shell(None, "runas", str(exe), subprocess.list2cmdline(args), str(ROOT), 1) > 32


def client_path(value: str) -> Path:
    path = Path(value)
    if (
        not path.is_absolute()
        or len(path.drive) != 2
        or not path.drive[0].isascii()
        or not path.drive[0].isalpha()
        or path.name.casefold() != "bh3.exe"
        or ".." in path.parts
        or any(c in value[2:] for c in ':"*?<>|\0\r\n')
    ):
        raise ValueError("请在「游戏设置」选择本机安装目录中的 BH3.exe")
    return path


def installed_client(value: str) -> Path:
    path = client_path(value)
    if (
        not path.is_file()
        or path.is_symlink()
        or not (path.parent / "BH3_Data").is_dir()
        or not (path.parent / "UnityPlayer.dll").is_file()
    ):
        raise ValueError("未找到完整的崩坏3客户端，请在「游戏设置」重新检测或选择 BH3.exe")
    return path


def installation_roots():
    """Only read the machine-wide game's and launcher's installation records."""
    uninstall = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"
    for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, uninstall, 0, winreg.KEY_READ | view) as key:
                for i in range(winreg.QueryInfoKey(key)[0]):
                    try:
                        name = winreg.EnumKey(key, i)
                        if not name.casefold().startswith(("bh3_cn_", "hyp_")):
                            continue
                        with winreg.OpenKey(key, name) as item:
                            display, _ = winreg.QueryValueEx(item, "DisplayName")
                            if display not in {"崩坏3", "米哈游启动器", "miHoYo Launcher"}:
                                continue
                            folder, kind = winreg.QueryValueEx(item, "InstallLocation")
                        if kind == winreg.REG_SZ and folder:
                            yield Path(folder.strip('"'))
                    except OSError:
                        continue
        except OSError:
            continue


def detect_game() -> str:
    matches = set()
    for root in set(installation_roots()):
        for folder in (root, root / "games" / "Honkai Impact 3rd Game"):
            try:
                matches.add(installed_client(str(folder / "BH3.exe")))
            except (OSError, ValueError):
                continue
    return str(matches.pop()) if len(matches) == 1 else ""


def start_game(value: str):
    if not value:
        raise ValueError("未检测到唯一客户端，请在「游戏设置」中选择 BH3.exe，或先手动打开游戏")
    path = installed_client(value)
    # PyInstaller normally prepends its own DLL directory to spawned applications.
    # Let Unity load its own libraries, then restore the panel's DLL directory.
    if FROZEN:
        set_dll = ctypes.windll.kernel32.SetDllDirectoryW
        set_dll.argtypes = [ctypes.c_wchar_p]
        set_dll.restype = ctypes.c_int
        if not set_dll(None):
            raise OSError("无法准备游戏运行环境")
    try:
        return subprocess.Popen([str(path)], cwd=path.parent, shell=False, close_fds=True)
    except OSError as exc:
        code = getattr(exc, "winerror", None) or exc.errno
        raise OSError(f"启动 BH3.exe 失败（{code}），请检查游戏安装与权限") from exc
    finally:
        if FROZEN:
            set_dll(sys._MEIPASS)
