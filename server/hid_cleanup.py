"""Remove the duplicate XInput entry Windows sometimes keeps for the pad.

The Xbox 360 interface has to carry a HID report descriptor (xusb22 refuses the
device without it), so Windows also creates a HID collection node for the same
physical controller.  If that node ends up bound to xinputhid.sys it is
registered as a SECOND XInput device, which is why some tools and Steam list two
controllers.

Deleting those HID collection nodes and rescanning makes Windows re-bind them to
the generic HID driver, leaving exactly one controller.  Audio (the USB audio
interface) and the gamepad itself are untouched.

This module runs inside the elevated helper process (see run.py --clean-hid).
"""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

STATUS_NAME = "hid-cleanup.json"

# Interfaces whose HID collection can be registered a second time.
HID_INSTANCE_RE = r"VID_045E&PID_(02FF|028E)&IG_"


def status_path() -> Path:
    base = os.environ.get("TEMP") or os.environ.get("TMP") or str(Path.home())
    return Path(base) / "stadia-flasher" / STATUS_NAME


def _system_exe(name: str) -> str:
    windir = os.environ.get("WINDIR", r"C:\Windows")
    return str(Path(windir) / "System32" / name)


def _run(cmd: list[str], timeout: int = 60) -> tuple[int, str]:
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        cp = subprocess.run(cmd, capture_output=True, timeout=timeout,
                            creationflags=flags)
    except subprocess.TimeoutExpired:
        return -1, "命令超时"
    except Exception as exc:  # noqa: BLE001
        return -1, f"{type(exc).__name__}: {exc}"
    raw = (cp.stdout or b"") + (cp.stderr or b"")
    text = raw.decode("mbcs", errors="replace")
    return cp.returncode, " | ".join(p.strip() for p in text.splitlines() if p.strip())


def _find_nodes() -> list[str]:
    """Present instance ids of the controller's HID collection nodes."""
    cmd = [
        _system_exe("WindowsPowerShell\\v1.0\\powershell.exe"),
        "-NoProfile",
        "-ExecutionPolicy", "Bypass",
        "-Command",
        "$ErrorActionPreference='SilentlyContinue';"
        "Get-PnpDevice -PresentOnly |"
        f"Where-Object {{ $_.InstanceId -match '{HID_INSTANCE_RE}' }} |"
        "Select-Object -ExpandProperty InstanceId",
    ]
    rc, out = _run(cmd, timeout=60)
    if rc != 0 or not out:
        return []
    return [part.strip() for part in out.split("|") if part.strip()]


def clean_all() -> dict[str, Any]:
    """Delete the duplicate HID collection nodes, then rescan. Idempotent."""
    if not _is_admin():
        return {"ok": False, "removed": 0, "log": ["没有管理员权限，未做清理"]}

    logs: list[str] = []
    nodes = _find_nodes()
    if not nodes:
        return {"ok": True, "removed": 0, "log": ["没有找到需要清理的 HID 节点"]}

    removed = 0
    for node in nodes:
        rc, out = _run([_system_exe("pnputil.exe"), "/remove-device", node])
        logs.append(f"[删除] {node} rc={rc} {out[:200]}")
        if rc == 0:
            removed += 1

    rc, out = _run([_system_exe("pnputil.exe"), "/scan-devices"], timeout=90)
    logs.append(f"[重新扫描] rc={rc} {out[:200]}")

    return {"ok": removed > 0, "removed": removed, "log": logs}


def _is_admin() -> bool:
    try:
        import ctypes  # noqa: PLC0415

        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:  # noqa: BLE001
        return False


def write_status(result: dict[str, Any]) -> None:
    p = status_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")


def read_status() -> dict[str, Any] | None:
    p = status_path()
    if not p.exists():
        return None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def launch() -> tuple[bool, str]:
    """Elevate this app itself to run the cleanup; writes a JSON status file."""
    import ctypes  # noqa: PLC0415
    import sys  # noqa: PLC0415

    status = status_path()
    try:
        if status.exists():
            status.unlink()
    except OSError:
        pass

    exe = Path(sys.executable)
    if getattr(sys, "frozen", False):
        params = f'--clean-hid --clean-status "{status}"'
        cwd = str(exe.parent)
    else:
        script = Path(__file__).resolve().parent / "run.py"
        params = f'"{script}" --clean-hid --clean-status "{status}"'
        cwd = str(script.parent)

    try:
        rc = ctypes.windll.shell32.ShellExecuteW(None, "runas", str(exe), params, cwd, 0)
    except Exception as exc:  # noqa: BLE001
        return False, f"启动清理失败：{type(exc).__name__}: {exc}"

    if rc <= 32:
        if rc == 5:
            return False, "你取消了管理员授权，重复条目没有清理"
        return False, f"启动清理失败（ShellExecute 返回 {rc}）"
    return True, "已请求管理员权限，正在清理重复的手柄条目…"


def count_xinput() -> int:
    """当前连接中的 XInput 设备数量；读不到驱动时返回 -1。

    同一只手柄正常只占一个槽位；如果被注册了第二次（HID 集合被 xinputhid 接管），
    这里会返回 2，就是需要清理的情形。
    """
    import ctypes  # noqa: PLC0415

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
        state = _State()
        if lib.XInputGetState(slot, ctypes.byref(state)) == 0:
            count += 1
    return count
