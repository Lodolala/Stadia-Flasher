"""WinUSB driver help for the SDP device.

We cannot install WinUSB silently. A hand-written INF is rejected because Windows
enforces driver signing, and the only supported trick — a self-signed cert added
to the trust store — is what libwdi does inside Zadig. libwdi ships only as the
Zadig executable (no standalone DLL), so we drive Zadig instead of reimplementing
its signing dance.

"One click" therefore means: detect the missing driver, launch Zadig elevated via
UAC (no right-click needed), and show the exact three clicks to perform there.
"""
from __future__ import annotations

import ctypes
import subprocess

from paths import tools_dir

DRIVER_STEPS = [
    "Zadig 里点 Options → List All Devices",
    "下拉框选 1FC9 / 0135（可能显示 NXP FR Blank RT Family）",
    "确认右侧驱动是 WinUSB，点 Replace Driver，等进度条走完",
]


def zadig_path():
    for name in ("zadig-2.9.exe", "zadig.exe"):
        p = tools_dir() / name
        if p.exists():
            return p
    return None


def launch_zadig() -> tuple[bool, str]:
    """Plain launch (no elevation). Kept as a fallback."""
    exe = zadig_path()
    if exe is None:
        return False, "找不到 Zadig，请从 zadig.akeo.ie 下载 2.9"
    try:
        subprocess.Popen([str(exe)], cwd=str(tools_dir()))
        return True, "已启动 Zadig：Options → List All Devices，选 1FC9/0135 后点 Replace Driver"
    except Exception as exc:  # noqa: BLE001
        return False, f"启动 Zadig 失败：{type(exc).__name__}: {exc}"


def launch_zadig_elevated() -> tuple[bool, str]:
    """Launch Zadig through the UAC prompt so it can actually install a driver."""
    exe = zadig_path()
    if exe is None:
        return False, "找不到 Zadig，请从 zadig.akeo.ie 下载 2.9"

    try:
        rc = ctypes.windll.shell32.ShellExecuteW(
            None, "runas", str(exe), None, str(exe.parent), 1
        )
    except Exception as exc:  # noqa: BLE001
        return False, f"启动 Zadig 失败：{type(exc).__name__}: {exc}"

    if rc <= 32:
        if rc == 5:
            return False, "你取消了管理员授权，驱动没装成。可以再试一次。"
        return False, f"启动 Zadig 失败（ShellExecute 返回 {rc}）"
    return True, "Zadig 已用管理员权限打开，按下面三步操作"
