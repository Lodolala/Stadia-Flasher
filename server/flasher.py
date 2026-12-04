"""Flash orchestration: the same sequence the CLI wizard runs, driven by callbacks.

Each blocking step runs the vendored stadiatool in-process (see runner.py) rather
than as a child process — the packaged app has no python.exe to spawn.
"""
from __future__ import annotations

import hashlib
import re
import struct
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from paths import firmware_dir, stadiatool_dir
from probe import probe_state
from runner import run_script


@dataclass(frozen=True)
class Firmware:
    id: int
    name: str
    filename: str
    sha256: str
    expect_state: str
    becomes: str

    @property
    def path(self) -> Path:
        return firmware_dir() / self.filename


FIRMWARES: dict[int, Firmware] = {
    1: Firmware(
        1,
        "圆形去死区",
        "bruce_pvt_xbox.EXPERIMENTAL-INVALID-SIGNATURE.bin",
        "452fef2863979e7e4a68998feb2aa0c5b48b8fc023057764980fe3365602a29e",
        "xbox",
        "045E:028E",
    ),
    2: Firmware(
        2,
        "方形去死区",
        "bruce_pvt_xbox_square.EXPERIMENTAL-INVALID-SIGNATURE.bin",
        "e2e2405cc3818f244aad34b02e8ecb36b4d679268433765e02e4b1271ee0e9cf",
        "xbox",
        "045E:028E",
    ),
    3: Firmware(
        3,
        "Stadia 模式 + 1000Hz",
        "bruce_pvt_stadia_vibration_fix.EXPERIMENTAL-INVALID-SIGNATURE.bin",
        "4cc7010cb42c47c1ff4502fe57fabd7756ea74b79aac8cc0bc78a99c1559ab95",
        "normal",
        "18D1:9400",
    ),
    4: Firmware(
        4,
        "上游原版 Xbox（备用）",
        "bruce_pvt_xbox_stock.EXPERIMENTAL-INVALID-SIGNATURE.bin",
        "e2d681121fd9248c2c34e7948f93a96b48249fa1e744552a4885272a04a82c72",
        "xbox",
        "045E:028E",
    ),
    5: Firmware(
        5,
        "官方原厂镜像（回滚）",
        "bruce_pvt_a_prod_signed.bin",
        "466ddd2dbcd8d1a66e2826f25849a6e5e45d9bb7e696e3fe0d500af56a5507a3",
        "normal",
        "18D1:9400",
    ),
}

Emit = Callable[[str, object], None]
SDP_STATES = {"sdp_fused", "sdp_unfused", "sdp_unknown"}


class FlashError(RuntimeError):
    pass


def _run(script: str, args: list[str], emit: Emit, label: str) -> str:
    emit("log", f"$ {script} {' '.join(args)}".rstrip())
    code, out = run_script(stadiatool_dir() / script, args)
    out = out.strip()
    for line in out.splitlines():
        if line.strip():
            emit("log", line.rstrip())
    if code != 0:
        raise FlashError(f"{label} 失败（退出码 {code}）")
    return out


def _wait_for(states: set[str], timeout: float, emit: Emit, note: str) -> dict:
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        st = probe_state()
        if st["state"] != last:
            emit("state", st)
            last = st["state"]
        if st["state"] in states:
            return st
        time.sleep(0.8)
    raise FlashError(f"{note} 超时（{timeout:.0f} 秒）")


def ensure_flashloader(emit: Emit) -> dict:
    """Make sure the flashloader (15A2:0073) is running, loading it if needed.

    Both flashing and backing up need it; only flashing used to load it, so backup
    failed with "找不到 15A2:0073" while the controller sat in SDP.
    """
    st = probe_state()
    emit("state", st)
    if st["state"] == "flashloader":
        emit("log", "flashloader 已在运行")
        return st
    if st["state"] not in SDP_STATES:
        raise FlashError("手柄不在 SDP。先按三步进入 SDP，再点这里。")

    emit("log", "载入 flashloader（只进内存，不写 flash）")
    _run("stadiatool.py", ["flashloader"], emit, "载入 flashloader")
    emit("log", "（SDP load result 不是 0 属于已知假失败，以设备 ID 为准）")
    return _wait_for({"flashloader"}, 25, emit, "等待 flashloader")


def verify_firmware(fw: Firmware, emit: Emit) -> None:
    path = fw.path
    if not path.exists():
        raise FlashError(f"找不到固件 {fw.filename}")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest != fw.sha256:
        raise FlashError(f"固件哈希不对：{digest[:16]}… != {fw.sha256[:16]}…")
    emit("log", f"固件完整：{fw.name} · {fw.sha256[:16]}…")


def _read_map(emit: Emit) -> dict[int, tuple[int, int]]:
    out = _run("map_flash.py", [], emit, "布局扫描")
    values: dict[int, tuple[int, int]] = {}
    for m in re.finditer(r"0x([0-9a-fA-F]{6}):\s+([0-9a-fA-F]{8})\s+([0-9a-fA-F]{8})", out):
        values[int(m.group(1), 16)] = (int(m.group(2), 16), int(m.group(3), 16))
    return values


def _require_partition(
    values: dict[int, tuple[int, int]], addr: int, label: str, emit: Emit
) -> None:
    pair = values.get(addr)
    if pair is None:
        raise FlashError(f"没读到 {label}，先不要刷")
    if pair == (0xFFFFFFFF, 0xFFFFFFFF):
        raise FlashError(f"{label} 是空的：写入另一个分区会覆盖唯一有效固件，已中止")
    emit("log", f"{label} 有固件，另一个分区可以安全写入")


def check_app_b(emit: Emit) -> None:
    _require_partition(_read_map(emit), 0x840000, "App B", emit)


def flash(firmware_id: int, emit: Emit) -> dict:
    """Full sequence. Raises FlashError on any unrecoverable problem."""
    fw = FIRMWARES.get(firmware_id)
    if fw is None:
        raise FlashError(f"未知固件编号 {firmware_id}")

    emit("progress", 5)
    verify_firmware(fw, emit)

    emit("progress", 15)
    ensure_flashloader(emit)
    emit("progress", 35)

    emit("progress", 45)
    check_app_b(emit)

    emit("progress", 60)
    _run("stadiatool.py", ["flash_firmware", str(fw.path)], emit, "写入固件")

    emit("progress", 90)
    final = _wait_for({fw.expect_state}, 45, emit, "等待设备重新枚举")
    emit("progress", 100)
    emit("log", f"完成：{final['label']}")
    return {"state": final, "firmware": fw.name, "becomes": fw.becomes}


# --------------------------------------------------------------- custom image

def inspect_image(path: str) -> dict:
    """Parse a .bin the same way stadiatool does, without touching the device."""
    p = Path(path)
    if not p.exists():
        raise FlashError(f"文件不存在：{path}")
    data = p.read_bytes()
    if len(data) < 0x500:
        raise FlashError("文件太小，不像固件镜像")

    bootable = struct.unpack(">I", data[0:4])[0] == 0xD1002041
    bi_off = 0x400 + (0x1000 if bootable else 0)
    if bi_off + 0x100 > len(data):
        raise FlashError("读不到 build info，不是有效固件")

    header, _, bi_size = struct.unpack("<III", data[bi_off : bi_off + 12])
    footer = struct.unpack("<I", data[bi_off + 0xFC : bi_off + 0x100])[0]
    if header != 0x747315A2 or footer != 0x4786CD88 or bi_size != 0x100:
        raise FlashError("build info 校验失败，不是有效固件镜像")

    rh_off = 4 + (0x1000 if bootable else 0)
    reset_handler = struct.unpack("<I", data[rh_off : rh_off + 4])[0]
    if 0x60040000 <= reset_handler <= 0x60800000:
        slot, partition = 1, "Application A"
    elif 0x60840000 <= reset_handler <= 0x61000000:
        slot, partition = 2, "Application B"
    else:
        raise FlashError(f"无法确定分区（reset handler 0x{reset_handler:08x}）")

    return {
        "path": str(p),
        "name": p.name,
        "size": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "bootable": bootable,
        "slot": slot,
        "partition": partition,
        "reset_handler": f"0x{reset_handler:08x}",
    }


def flash_file(path: str, emit: Emit) -> dict:
    """Flash an arbitrary image the user picked."""
    info = inspect_image(path)
    emit(
        "log",
        f"镜像：{info['name']} · {info['size']} 字节 · 目标 {info['partition']}"
        f"（reset handler {info['reset_handler']}）",
    )
    emit("image", info)

    emit("progress", 20)
    ensure_flashloader(emit)

    emit("progress", 35)
    # Never leave the controller without a valid image: check the partition we
    # are NOT about to overwrite before writing a user-supplied image.
    layout = _read_map(emit)
    if info["slot"] == 2:
        _require_partition(layout, 0x040000, "App A", emit)
        emit("log", "目标 App B：已确认 App A 有固件，允许写入")
    else:
        _require_partition(layout, 0x840000, "App B", emit)
        emit("log", "目标 App A：已确认 App B 有原厂固件，允许写入")

    emit("progress", 50)
    _run("stadiatool.py", ["flash_firmware", str(Path(path).resolve())], emit, "写入固件")

    emit("progress", 90)
    emit("log", "等待设备重新枚举（镜像身份未知，任何已知状态都算成功）")
    final = _wait_for({"xbox", "normal", "xbox_bt", "flashloader"}, 45, emit, "等待重新枚举")
    emit("progress", 100)
    emit("log", f"完成，设备现在报告：{final['label']}")
    return {"state": final, "image": info["name"], "partition": info["partition"]}
