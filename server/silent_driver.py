"""Silent WinUSB install using the Zadig-generated driver packages we bundle.

Zadig has no CLI install mode and libwdi ships no standalone DLL, but the INF/CAT
pairs Zadig generates can be installed with Windows' own tools:

    certutil -addstore -f Root <pkg>/cert.cer   # trust the self-signed catalog
    pnputil /add-driver <pkg>/*.inf /install    # stage + bind the WinUSB driver

That is exactly what Zadig's "Replace Driver" does behind the scenes. This module
runs inside an elevated helper process; the GUI polls a JSON status file.
"""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any, Callable

from paths import driver_dir

STATUS_NAME = "driver-install.json"


def status_path() -> Path:
    base = os.environ.get("TEMP") or os.environ.get("TMP") or str(Path.home())
    return Path(base) / "stadia-flasher" / STATUS_NAME


def is_admin() -> bool:
    try:
        import ctypes  # noqa: PLC0415  (Windows-only helper)

        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:  # noqa: BLE001
        return False


def _system_exe(name: str) -> str:
    windir = os.environ.get("WINDIR", r"C:\Windows")
    return str(Path(windir) / "System32" / name)


def _run(cmd: list[str], timeout: int = 60) -> tuple[int, str]:
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        cp = subprocess.run(
            cmd,
            capture_output=True,
            timeout=timeout,
            creationflags=flags,
        )
    except subprocess.TimeoutExpired:
        return -1, "命令超时"
    except Exception as exc:  # noqa: BLE001
        return -1, f"{type(exc).__name__}: {exc}"

    # certutil / pnputil are Windows console tools: on a Chinese system their
    # messages use the ANSI code page (GBK), not UTF-8. Decode as bytes with
    # "mbcs" and fold newlines so the log box stays one tidy line per step.
    raw = (cp.stdout or b"") + (cp.stderr or b"")
    text = raw.decode("mbcs", errors="replace")
    out = " | ".join(part.strip() for part in text.splitlines() if part.strip())
    return cp.returncode, out


def install_all(progress: Callable[[str], None] | None = None) -> dict[str, Any]:
    """Install every bundled WinUSB package. Returns a JSON-serialisable result."""
    root = driver_dir()
    logs: list[str] = []

    def say(line: str) -> None:
        logs.append(line)
        if progress is not None:
            progress(line)

    packages = [p for p in sorted(root.iterdir()) if p.is_dir()] if root.exists() else []
    if not packages:
        return {"ok": False, "log": [f"找不到内置驱动包：{root}"]}
    if not is_admin():
        return {"ok": False, "log": ["没有管理员权限，驱动没有安装"]}

    ok = True
    for pkg in packages:
        inf = next(iter(pkg.glob("*.inf")), None)
        cer = next(iter(pkg.glob("*.cer")), None)
        if inf is None or cer is None:
            say(f"[跳过] {pkg.name}：缺少 INF 或证书")
            ok = False
            continue

        say(f"[证书] 信任 {pkg.name} 的签名证书")
        rc, out = _run([_system_exe("certutil.exe"), "-addstore", "-f", "Root", str(cer)])
        say(f"certutil rc={rc} {out[:300]}")
        if rc != 0:
            ok = False
            continue

        say(f"[安装] {inf.name} → WinUSB")
        rc, out = _run(
            [_system_exe("pnputil.exe"), "/add-driver", str(inf), "/install"]
        )
        say(f"pnputil rc={rc} {out[:300]}")
        # rc=259 (ERROR_NO_MORE_ITEMS) is what pnputil returns when the device
        # already uses this or a newer driver — the driver is fine, keep going.
        if rc not in (0, 259):
            ok = False

    return {"ok": ok, "log": logs}


def write_status(result: dict[str, Any], path: Path | None = None) -> None:
    p = path or status_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")


def read_status(path: Path | None = None) -> dict[str, Any] | None:
    p = path or status_path()
    if not p.exists():
        return None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None
