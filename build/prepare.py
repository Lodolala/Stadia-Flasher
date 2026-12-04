"""Gather everything the frozen app needs into build/vendor and build/tools.

Keeping this separate from the .spec makes it obvious what ships inside the exe:
the flash tool, the firmware images, the payloads and Zadig — nothing else.
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent          # flasher-app/build
APP = HERE.parent                               # flasher-app
ROOT = APP.parent                               # workspace
REPO = ROOT / "Stadia-Xbox-Firmware"
OFFLINE = ROOT / "Stadia手柄刷写离线包" / "工具"

VENDOR = HERE / "vendor"
TOOLS = HERE / "tools"

IGNORE = shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo", ".build", "*.egg-info")


def reset(path: Path) -> None:
    if path.exists():
        shutil.rmtree(path)
    path.mkdir(parents=True)


def copy_tree(src: Path, dst: Path) -> None:
    if not src.exists():
        sys.exit(f"missing source: {src}")
    shutil.copytree(src, dst, ignore=IGNORE)


def main() -> int:
    if not REPO.exists():
        sys.exit(f"repo not found: {REPO}")

    reset(VENDOR)
    reset(TOOLS)

    # 1. probe/detection script used by the backend
    shutil.copy2(REPO / "sdp_watch.py", VENDOR / "sdp_watch.py")

    # 2. flash tool + firmware images
    copy_tree(
        REPO / "StadiaController-main" / "stadiatool",
        VENDOR / "StadiaController-main" / "stadiatool",
    )

    # 3. HAB bypass (only needed when the eFuse is still unburnt)
    nxp_dst = VENDOR / "nxp-sdp-overrun"
    nxp_dst.mkdir(parents=True)
    for name in ("main.py", "hid.py", "structtuple.py", "targetmemory.py",
                 "payload_perm.bin", "payload_temp.bin", "README.md", "LICENSE"):
        src = REPO / "nxp-sdp-overrun" / name
        if src.exists():
            shutil.copy2(src, nxp_dst / name)

    # 4. Zadig for the WinUSB swap
    zadig = OFFLINE / "zadig-2.9.exe"
    if zadig.exists():
        shutil.copy2(zadig, TOOLS / "zadig-2.9.exe")
    else:
        print(f"[warn] Zadig not found at {zadig}; driver step will be manual")

    total = sum(f.stat().st_size for f in VENDOR.rglob("*") if f.is_file())
    total += sum(f.stat().st_size for f in TOOLS.rglob("*") if f.is_file())
    print(f"vendor: {len(list(VENDOR.rglob('*')))} entries")
    print(f"tools : {[p.name for p in TOOLS.iterdir()]}")
    print(f"payload total: {total / 1048576:.1f} MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
