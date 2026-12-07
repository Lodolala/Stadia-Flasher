"""Thin wrapper around the repo's sdp_watch / stadiatool helpers."""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from typing import Any

import fuse_state
from paths import ensure_vendor_on_path, stadiatool_dir
from runner import run_script

ensure_vendor_on_path()


def probe_state() -> dict[str, Any]:
    """Read-only device probe. Safe to call once per second."""
    import sdp_watch as sw  # noqa: PLC0415  (vendor path must be set first)

    p = sw.probe()
    state, label = p.state, p.label
    if state == "sdp_unfused" and fuse_state.get():
        state = "sdp_fused"
        label = "已进入 SDP（熔丝已烧，OCOTP / 当前 USB 产品名确认）"
    return {
        "state": state,
        "label": label,
        "fuse_burned": fuse_state.get(),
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


def sdp_driver_services() -> list[dict[str, str]]:
    """Read the real PnP driver service for 1FC9:0135 nodes.

    set_configuration() succeeds under HIDusb too, which made the driver check
    report "ready" while the oversized HAB payload could not be delivered.
    """
    try:
        import sdp_watch as sw  # noqa: PLC0415

        script = r"""
$ErrorActionPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$items = Get-PnpDevice -PresentOnly |
    Where-Object { $_.InstanceId -match 'VID_1FC9&PID_0135' }
if (-not $items) { '[]'; exit }
$items | ForEach-Object {
    $iid = [string]$_.InstanceId
    $svc = ''
    $inf = ''
    $drv = ''
    try {
        $svc = (Get-PnpDeviceProperty -InstanceId $iid -KeyName DEVPKEY_Device_DriverService -ErrorAction Stop).Data
    } catch {}
    try {
        $inf = (Get-PnpDeviceProperty -InstanceId $iid -KeyName DEVPKEY_Device_DriverInfPath -ErrorAction Stop).Data
    } catch {}
    try {
        $drv = (Get-PnpDeviceProperty -InstanceId $iid -KeyName DEVPKEY_Device_DriverName -ErrorAction Stop).Data
    } catch {}
    # Win32_PnPSignedDriver enumerates every driver on the machine and is slow.
    # Only use it when the fast PnP properties returned nothing at all.
    if (-not $svc -and -not $inf) {
        $wmi = Get-CimInstance Win32_PnPSignedDriver | Where-Object { $_.DeviceID -eq $iid } | Select-Object -First 1
        if ($wmi) {
            if (-not $inf) { $inf = $wmi.InfName }
            if (-not $drv) { $drv = $wmi.DriverName }
        }
    }
    [pscustomobject]@{
        Name = [string]$_.FriendlyName
        Service = [string]$svc
        Inf = [string]$inf
        DriverName = [string]$drv
        InstanceId = $iid
    }
} | ConvertTo-Json -Compress
"""
        out = sw.ps_run(script).strip()
        if not out:
            return []
        data = json.loads(out)
        if isinstance(data, dict):
            data = [data]
        if not isinstance(data, list):
            return []
        return [
            {
                "name": str(item.get("Name") or ""),
                "service": str(item.get("Service") or ""),
                "inf": str(item.get("Inf") or ""),
                "driver_name": str(item.get("DriverName") or ""),
                "instance_id": str(item.get("InstanceId") or ""),
            }
            for item in data
        ]
    except Exception:
        return []


def sdp_driver_infos_from_pnputil() -> list[dict[str, str]]:
    """Fallback for Windows 11 where Get-PnpDevice can return nothing."""
    try:
        import sdp_watch as sw  # noqa: PLC0415

        script = r"""
$ErrorActionPreference = 'SilentlyContinue'
# pnputil is a native console tool: it writes ANSI (GBK on a Chinese system).
# Read it with the system default code page, then switch back to UTF-8 for our
# own JSON output, otherwise the device names come out as mojibake.
[Console]::OutputEncoding = [System.Text.Encoding]::Default
$text = & pnputil.exe /enum-devices /connected 2>&1 | Out-String
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
if (-not $text) { '[]'; exit }
$blocks = $text -split '\r?\n\s*\r?\n'
$result = @()
foreach ($b in $blocks) {
    if ($b -notmatch 'VID_1FC9&PID_0135') { continue }
    $inf = ''
    $name = ''
    if ($b -match '(?im)^\s*(?:Driver Name|驱动程序名称)\s*:\s*(.+\.inf)\s*$') {
        $inf = $Matches[1].Trim()
    } elseif ($b -match '(?i)(oem\d+\.inf|winusb\.inf|libusbk\.inf|libusb-win32\.inf)') {
        $inf = $Matches[1]
    }
    if ($b -match '(?im)^\s*(?:Device Description|设备描述)\s*:\s*(.+)$') {
        $name = $Matches[1].Trim()
    }
    $result += [pscustomobject]@{
        Name = [string]$name
        Service = ''
        Inf = [string]$inf
        DriverName = ''
        InstanceId = 'pnputil'
    }
}
$result | ConvertTo-Json -Compress
"""
        out = sw.ps_run(script).strip()
        if not out:
            return []
        data = json.loads(out)
        if isinstance(data, dict):
            data = [data]
        if not isinstance(data, list):
            return []
        return [
            {
                "name": str(item.get("Name") or ""),
                "service": str(item.get("Service") or ""),
                "inf": str(item.get("Inf") or ""),
                "driver_name": str(item.get("DriverName") or ""),
                "instance_id": str(item.get("InstanceId") or ""),
            }
            for item in data
        ]
    except Exception:
        return []


def driver_inf_details(inf: str) -> dict[str, str]:
    """Read Provider/Service from an OEM INF for driver diagnostics."""
    name = inf.strip().lower()
    if not name or not re.fullmatch(r"[a-z0-9_]+\.inf", name):
        return {}
    windir = os.environ.get("WINDIR", r"C:\Windows")
    path = Path(windir) / "INF" / name
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return {}
    result: dict[str, str] = {}
    for key in ("Provider", "Service", "Class"):
        m = re.search(rf"(?im)^\s*{key}\s*=\s*(.+?)\s*$", text)
        if m:
            result[key.lower()] = m.group(1).strip().strip('"')
    return result


def winusb_accessible(
    state: dict[str, Any] | None = None,
    services: list[dict[str, str]] | None = None,
) -> bool | None:
    """Can libusb open the SDP device?

    Callers may pass a cached probe_state()/driver list so check_driver does not
    enumerate the USB bus and query Windows twice for one button click.
    """
    if state is None:
        state = probe_state()
    if state["state"] == "flashloader":
        # The controller already left SDP and the flashloader node is up; the
        # driver step is behind us, so report ready instead of stalling on the
        # install page (which only understands sdp_* states).
        return True
    if state["state"] not in ("sdp_fused", "sdp_unfused", "sdp_unknown"):
        return None
    try:
        import usb.core  # noqa: PLC0415
        import usb.util  # noqa: PLC0415

        # HIDusb also allows set_configuration(); only WinUSB/libusb can carry
        # the oversized SET_REPORT used by the HAB exploit.
        if services is None:
            services = sdp_driver_services() + sdp_driver_infos_from_pnputil()
        accepted_services = {
            "winusb", "libusbk", "libusb0", "libusb-win32", "libusb"
        }
        accepted_infs = ("winusb.inf", "libusbk.inf", "libusb-win32.inf")

        def _is_accepted(item: dict[str, str]) -> bool:
            service = item.get("service", "").strip().lower()
            inf = item.get("inf", "").strip().lower()
            name = item.get("driver_name", "").strip().lower()
            # Zadig installs WinUSB through a generated OEM INF (oem37.inf etc.)
            # instead of winusb.inf on some Windows builds.
            oem_inf = inf.startswith("oem") and inf.endswith(".inf")
            return (
                service in accepted_services
                or any(part in inf for part in accepted_infs)
                or oem_inf
                or "winusb" in name
                or "libusb" in name
            )

        known = [
            item
            for item in services
            if item.get("service") or item.get("inf") or item.get("driver_name")
        ]
        # An empty PnP result cannot prove WinUSB: HIDusb can also open the
        # endpoint with set_configuration(). Send the user to the install page
        # instead of risking a silent HAB exploit failure.
        if not known:
            return False
        if not any(_is_accepted(item) for item in known):
            return False

        # The driver/service name already tells WinUSB/libusb apart from HIDusb
        # (_is_accepted rejects input.inf / hidusb). Probing by actually opening
        # the device is redundant and harmful: on Windows dispose_resources()
        # does not release the libusb context, so every open leaks a handle and
        # leaves the controller locked — the following flash step then fails
        # with "Access denied (Errno 13)".
        return True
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
