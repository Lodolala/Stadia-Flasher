"""刷写后自检：确认设备真的以预期形态工作，而不是只看进度条。"""
from __future__ import annotations

import ctypes
import os
import subprocess
from pathlib import Path
from typing import Any

from probe import probe_state


def xinput_count() -> int:
    """当前连接中的 XInput 设备数量；读不到驱动返回 -1。"""

    class _Gamepad(ctypes.Structure):
        _fields_ = [
            ("wButtons", ctypes.c_ushort),
            ("bLeftTrigger", ctypes.c_ubyte),
            ("bRightTrigger", ctypes.c_ubyte),
            ("sThumbLX", ctypes.c_short),
            ("sThumbLY", ctypes.c_short),
            ("sThumbRX", ctypes.c_short),
            ("sThumbRY", ctypes.c_short),
        ]

    class _State(ctypes.Structure):
        _fields_ = [("dwPacketNumber", ctypes.c_uint), ("Gamepad", _Gamepad)]

    lib = None
    for name in ("xinput1_4.dll", "xinput1_3.dll", "xinput9_1_0.dll"):
        try:
            lib = ctypes.WinDLL(name)
            break
        except OSError:
            continue
    if lib is None:
        return -1

    count = 0
    for slot in range(4):
        if lib.XInputGetState(slot, ctypes.byref(_State())) == 0:
            count += 1
    return count


def _powershell(script: str, timeout: int = 25) -> list[str]:
    windir = os.environ.get("WINDIR", r"C:\Windows")
    ps = str(Path(windir) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe")
    try:
        cp = subprocess.run(
            [ps, "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
            capture_output=True,
            timeout=timeout,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except Exception:  # noqa: BLE001
        return []
    raw = (cp.stdout or b"") + (cp.stderr or b"")
    return [ln.strip() for ln in raw.decode("mbcs", "replace").splitlines() if ln.strip()]


def audio_endpoints() -> list[str]:
    """与 Xbox 手柄相关的音频端点名称（耳机 / 麦克风）。"""
    script = (
        "$ErrorActionPreference='SilentlyContinue';"
        "Get-PnpDevice -PresentOnly -Class AudioEndpoint |"
        "Where-Object { $_.FriendlyName -match 'Xbox|Stadia' } |"
        "ForEach-Object { $_.FriendlyName }"
    )
    return _powershell(script)


def run(becomes: str = "") -> dict[str, Any]:
    """返回自检结果：设备状态、ID 是否匹配、XInput 数量、音频端点。"""
    state = probe_state()
    devices = state.get("devices", [])

    ids = []
    for d in devices:
        vid = str(d.get("vid", "")).lower()
        pid = str(d.get("pid", "")).lower()
        if vid and pid:
            ids.append(f"{vid}:{pid}")

    expect = (becomes or "").strip().lower()
    id_match = None
    if expect and ":" in expect:
        want = expect.replace("0x", "")
        id_match = want in ids

    audio = audio_endpoints()
    pads = xinput_count()

    ok = bool(devices) and (id_match is not False) and (pads >= 0)
    return {
        "ok": ok,
        "state": state.get("state"),
        "label": state.get("label"),
        "ids": sorted(set(ids)),
        "expect": expect,
        "id_match": id_match,
        "xinput": pads,
        "audio": audio,
    }
