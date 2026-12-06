"""Path resolution for both development and the frozen (PyInstaller) build.

In development everything points back at the repo root; in the packaged exe the
needed pieces are copied into ``vendor/`` next to the bundled front-end.
"""
from __future__ import annotations

import sys
from pathlib import Path

FROZEN = bool(getattr(sys, "frozen", False))


def resource_root() -> Path:
    if FROZEN:
        # PyInstaller onefile unpacks to a temp dir exposed as sys._MEIPASS
        return Path(getattr(sys, "_MEIPASS"))
    return Path(__file__).resolve().parents[2]


def vendor_dir() -> Path:
    """Root that contains ``StadiaController-main/``, ``nxp-sdp-overrun/`` and sdp_watch.py."""
    if FROZEN:
        return resource_root() / "vendor"
    return resource_root() / "Stadia-Xbox-Firmware"


def stadiatool_dir() -> Path:
    return vendor_dir() / "StadiaController-main" / "stadiatool"


def firmware_dir() -> Path:
    return stadiatool_dir() / "data"


def web_dist() -> Path:
    if FROZEN:
        return resource_root() / "web"
    return resource_root() / "flasher-app" / "web" / "dist"


def tools_dir() -> Path:
    """Bundled helper binaries (Zadig)."""
    if FROZEN:
        return resource_root() / "tools"
    return resource_root() / "Stadia手柄刷写离线包" / "工具"


def driver_dir() -> Path:
    """Bundled libwdi INF/CAT/cert packages for silent WinUSB install."""
    if FROZEN:
        return resource_root() / "driver"
    return Path(__file__).resolve().parents[1] / "build" / "driver"


def python_exe() -> str:
    """The interpreter used to run the stadiatool scripts."""
    return sys.executable


def ensure_vendor_on_path() -> None:
    root = str(vendor_dir())
    if root not in sys.path:
        sys.path.insert(0, root)
