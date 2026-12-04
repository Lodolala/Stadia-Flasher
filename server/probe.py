"""Thin wrapper around the repo's sdp_watch / stadiatool helpers."""
from __future__ import annotations

import json
from typing import Any

from paths import ensure_vendor_on_path, stadiatool_dir
from runner import run_script

ensure_vendor_on_path()


def probe_state() -> dict[str, Any]:
    """Read-only device probe. Safe to call once per second."""
    import sdp_watch as sw  # noqa: PLC0415  (vendor path must be set first)

    p = sw.probe()
    return {
        "state": p.state,
        "label": p.label,
        "backend": p.backend,
        "devices": [
            {
                "vid": f"{d.vid:04x}",
                "pid": f"{d.pid:04x}",
                "product": d.product,
                "serial": d.serial,
            }
            for d in p.devices
        ],
    }


def winusb_accessible() -> bool | None:
    """Can libusb open the SDP device?

    Only meaningful while the controller is in SDP (1FC9:0135). Returns None when
    the device is not in SDP, True/False otherwise.
    """
    state = probe_state()
    if state["state"] not in ("sdp_fused", "sdp_unfused", "sdp_unknown"):
        return None
    try:
        import usb.core  # noqa: PLC0415
        import libusb_package  # noqa: PLC0415

        dev = usb.core.find(
            idVendor=0x1FC9,
            idProduct=0x0135,
            backend=libusb_package.get_libusb1_backend(),
        )
        return dev is not None
    except Exception:
        return False


def controller_info() -> dict[str, Any] | None:
    """Serial / firmware build, read through stadiatool.py info (OEM mode only)."""
    code, out = run_script(stadiatool_dir() / "stadiatool.py", ["info"])
    if code != 0:
        return None
    info: dict[str, Any] = {"raw": out}
    for line in out.splitlines():
        line = line.strip()
        if line.startswith("Controller serial number:"):
            info["serial"] = line.split(":", 1)[1].strip()
        elif line.startswith("Current firmware is"):
            info["firmware"] = line.replace("Current firmware is", "").strip()
        elif line.startswith("Controller is a"):
            info["device_type"] = line.replace("Controller is a", "").replace("device", "").strip()
    return info


def json_state() -> str:
    return json.dumps(probe_state(), ensure_ascii=False)
