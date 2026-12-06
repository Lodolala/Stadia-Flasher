"""WinUSB driver help for the SDP device.

The preferred path is fully silent: we bundle the INF/CAT pairs Zadig generates
plus their self-signed certificates, then install them with certutil + pnputil in
an elevated helper process (see silent_driver.py). The old Zadig GUI flow is kept
as a manual fallback.
"""
from __future__ import annotations

import ctypes
import subprocess
import sys
from pathlib import Path

from paths import tools_dir
from silent_driver import status_path

DRIVER_STEPS = [
    "Zadig 点 Options → List All Devices（下拉为空就拔插一次 USB）",
    "下拉框选 SP Blank RT Family（Interface 0，不要选 Interface 1；烧熔丝后选 FR Blank RT Family Interface 0）",
    "目标驱动必须选 WinUSB，不是 libusbK；点 Replace Driver，等进度条走完",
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


def launch_silent_install() -> tuple[bool, str]:
    """Elevate this app itself to install the bundled WinUSB packages silently.

    The elevated process writes a JSON status file that api.py polls. SW_HIDE
    keeps the UAC-approved helper out of the user's way.
    """
    status = status_path()
    try:
        if status.exists():
            status.unlink()
    except OSError:
        pass

    exe = Path(sys.executable)
    if getattr(sys, "frozen", False):
        params = f'--install-driver --driver-status "{status}"'
        cwd = str(exe.parent)
    else:
        script = Path(__file__).resolve().parent / "run.py"
        params = f'"{script}" --install-driver --driver-status "{status}"'
        cwd = str(script.parent)

    try:
        rc = ctypes.windll.shell32.ShellExecuteW(
            None, "runas", str(exe), params, cwd, 0
        )
    except Exception as exc:  # noqa: BLE001
        return False, f"启动驱动安装失败：{type(exc).__name__}: {exc}"

    if rc <= 32:
        if rc == 5:
            return False, "你取消了管理员授权，驱动没有安装"
        return False, f"启动驱动安装失败（ShellExecute 返回 {rc}）"
    return True, "已请求管理员权限，正在后台静默安装 WinUSB 驱动…"
