"""Read a flash partition back to a local file.

The restricted flashloader only lets us read flash through FlexSPI IP commands,
4 bytes at a time (~5 ms/word), so 1 MB takes roughly 20 minutes. There is no
faster path: RFDR FIFO batch reads (8/16/128 bytes) are rejected with
``status 0x27d8`` on this loader. Hence the progress events and the cancel flag.
"""
from __future__ import annotations

import hashlib
import sys
import threading
import time
from pathlib import Path
from typing import Callable

from paths import stadiatool_dir

if str(stadiatool_dir()) not in sys.path:
    sys.path.insert(0, str(stadiatool_dir()))

FLSH = 0x402A8000
RFDR = 0x402A8100
CHUNK_WORDS = 8192          # 32 KB between progress events
REPORT_BYTES = 32768

PARTITIONS = {
    "a": ("App A", 0x040000),
    "b": ("App B（原厂固件所在）", 0x840000),
}

Emit = Callable[[str, object], None]


class BackupError(RuntimeError):
    pass


class BackupCancelled(RuntimeError):
    pass


def _open_flashloader():
    import libusb_package  # noqa: PLC0415
    import usb.core  # noqa: PLC0415
    import flashloader as FL  # noqa: PLC0415

    dev = usb.core.find(
        idVendor=0x15A2,
        idProduct=0x0073,
        backend=libusb_package.get_libusb1_backend(),
    )
    if dev is None:
        raise BackupError("找不到 15A2:0073 —— 先进入 SDP 并载入 flashloader")
    return FL.Flashloader(dev)


def _fast_word(fl, off: int) -> int | None:
    fl.set32(FLSH + 0xA0, off)
    fl.set32(FLSH + 0xB8, 1)
    fl.set32(FLSH + 0xB0, 1)
    return fl.read32(RFDR)


def backup(
    partition: str,
    size: int,
    out_path: str,
    emit: Emit,
    cancel: threading.Event,
) -> dict:
    if partition not in PARTITIONS:
        raise BackupError(f"未知分区 {partition}")

    name, offset = PARTITIONS[partition]
    out = Path(out_path)
    if out.suffix.lower() != ".bin":
        out = out.with_suffix(".bin")

    import flash_read  # noqa: PLC0415

    emit("log", f"备份 {name}（flash 0x{offset:06x}，{size / 1048576:.2f} MB）")
    emit("log", "受限 flashloader 只能逐字读，预计 20 分钟/1MB，请保持插线")

    fl = _open_flashloader()
    fcb = stadiatool_dir() / "data" / "flashloader_fcb_w25q128jw.bin"
    # setup_flash lives in fast_read.py and only writes the FCB; the word-at-a-time
    # path below needs the full FlexSPI init from flash_read.py (same as
    # backup_appb.py). Calling flash_read.setup_flash would raise AttributeError.
    flash_read.init_flexspi(fl, str(fcb))

    total_words = size // 4
    done = 0
    digest = hashlib.sha256()
    t0 = time.time()

    try:
        with open(out, "wb") as fh:
            buf = bytearray()
            while done < total_words:
                if cancel.is_set():
                    fh.close()
                    out.unlink(missing_ok=True)
                    raise BackupCancelled("备份已取消")

                w = _fast_word(fl, offset + done * 4)
                buf += (w if w is not None else 0xFFFFFFFF).to_bytes(4, "little")
                done += 1

                if len(buf) >= REPORT_BYTES:
                    fh.write(buf)
                    digest.update(buf)
                    buf.clear()
                    secs = max(time.time() - t0, 1e-6)
                    rate = done * 4 / 1024 / secs
                    left = (total_words - done) * 4 / 1024 / max(rate, 1e-6)
                    emit(
                        "backup_progress",
                        {
                            "done": done * 4,
                            "total": size,
                            "rate_kb": round(rate, 1),
                            "eta_s": round(left),
                        },
                    )
            if buf:
                fh.write(buf)
                digest.update(buf)
    except Exception:
        # A USBError halfway through must not leave a truncated "backup" that
        # someone might later flash back as if it were complete.
        out.unlink(missing_ok=True)
        raise

    secs = time.time() - t0
    result = {
        "path": str(out),
        "size": out.stat().st_size,
        "sha256": digest.hexdigest(),
        "seconds": round(secs, 1),
        "partition": name,
    }
    emit("log", f"备份完成：{out.name}（{result['size']} 字节，{secs / 60:.1f} 分钟）")
    emit("log", f"SHA256: {result['sha256']}")
    return result
