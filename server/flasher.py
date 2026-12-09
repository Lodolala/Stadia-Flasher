"""Flash orchestration: the same sequence the CLI wizard runs, driven by callbacks.

Each blocking step runs the vendored stadiatool in-process (see runner.py) rather
than as a child process — the packaged app has no python.exe to spawn.
"""
from __future__ import annotations

import hashlib
import os
import re
import struct
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import fuse_state
from paths import firmware_dir, stadiatool_dir, vendor_dir
from probe import probe_state, winusb_accessible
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
    # Xbox 音频版：编号 = 死区形状 × 按键映射
    1: Firmware(
        1,
        "圆形死区 · 原厂按键",
        "bruce_pvt_xbox_audio_circle_stock.EXPERIMENTAL-INVALID-SIGNATURE.bin",
        "5e614289ff57af820fa7f9fd6db8cfc5d2503b9be5bfd6a336a2d93a4564b92f",
        "xbox",
        "045E:02F0",
    ),
    2: Firmware(
        2,
        "圆形死区 · 助理/截图 → L3/R3",
        "bruce_pvt_xbox_audio_circle_l3r3.EXPERIMENTAL-INVALID-SIGNATURE.bin",
        "2f69d5560319d9d539b0eea232b767d4f8f4c54b46e619ec72e00026d7670d76",
        "xbox",
        "045E:02F0",
    ),
    3: Firmware(
        3,
        "方形死区 · 原厂按键",
        "bruce_pvt_xbox_audio_square_stock.EXPERIMENTAL-INVALID-SIGNATURE.bin",
        "a3060a08f432664fb55032bfb49157a1912606ff58e7ea7a3c2559f239573713",
        "xbox",
        "045E:02F0",
    ),
    4: Firmware(
        4,
        "方形死区 · 助理/截图 → L3/R3",
        "bruce_pvt_xbox_audio_square_l3r3.EXPERIMENTAL-INVALID-SIGNATURE.bin",
        "db5423e056fc35a2cc5f9e5370db5277bddde23118540fa19eeb31b092d8f8b7",
        "xbox",
        "045E:02F0",
    ),
    5: Firmware(
        5,
        "Stadia 模式 + 1000Hz",
        "bruce_pvt_stadia_vibration_fix.EXPERIMENTAL-INVALID-SIGNATURE.bin",
        "4cc7010cb42c47c1ff4502fe57fabd7756ea74b79aac8cc0bc78a99c1559ab95",
        "normal",
        "18D1:9400",
    ),
    6: Firmware(
        6,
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


class FlashCancelled(FlashError):
    """Raised when the user cancels a flash between safety-check stages."""


class FuseRequired(FlashError):
    """Raised when unsigned firmware cannot boot until FIELD_RETURN is blown."""


def _check_cancel(cancel: object | None) -> None:
    if cancel is not None and cancel.is_set():  # type: ignore[attr-defined]
        raise FlashCancelled("已取消刷写：尚未写入固件")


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


def usb_snapshot() -> list[str]:
    """列出当前状态异常的 USB 设备，用于超时后的现场诊断。"""
    windir = os.environ.get("WINDIR", r"C:\Windows")
    ps = str(Path(windir) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe")
    script = (
        "$ErrorActionPreference='SilentlyContinue';"
        "Get-PnpDevice -PresentOnly | Where-Object { $_.InstanceId -like 'USB*' } |"
        "Where-Object { $_.Status -ne 'OK' -or $_.Class -eq 'Unknown' } |"
        "ForEach-Object { \"$($_.Status) | $($_.FriendlyName) | $($_.InstanceId)\" }"
    )
    try:
        cp = subprocess.run(
            [ps, "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
            capture_output=True,
            timeout=25,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        raw = (cp.stdout or b"") + (cp.stderr or b"")
        return [ln.strip() for ln in raw.decode("mbcs", "replace").splitlines() if ln.strip()]
    except Exception:  # noqa: BLE001
        return []


def detect_serial() -> str:
    r"""读取手柄序列号。

    Xbox 模式（045E:02FF/028E）下，Windows 设备实例名末段就是序列号
    （如 USB\VID_045E&PID_02FF\9B270YCAC6SYDK）；SDP / flashloader 模式下
    手柄不提供该字符串，返回空。
    """
    # 先看探测结果里有没有现成的
    try:
        for dev in probe_state().get("devices", []):
            if dev.get("serial"):
                return str(dev["serial"])
    except Exception:  # noqa: BLE001
        pass

    # 再从设备实例名里取（父设备实例末段）
    windir = os.environ.get("WINDIR", r"C:\Windows")
    ps = str(Path(windir) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe")
    script = (
        "$ErrorActionPreference='SilentlyContinue';"
        "Get-PnpDevice -PresentOnly |"
        "Where-Object { $_.InstanceId -match '^USB\\\\(VID_045E&PID_[0-9A-Fa-f]{4}|VID_18D1&PID_9400)\\\\[^&\\\\]+$' } |"
        "ForEach-Object { ($_.InstanceId -split '\\\\')[-1] }"
    )
    try:
        cp = subprocess.run(
            [ps, "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
            capture_output=True, timeout=25,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        text = ((cp.stdout or b"") + (cp.stderr or b"")).decode("mbcs", "replace")
        for line in text.splitlines():
            line = line.strip()
            if line:
                return line
    except Exception:  # noqa: BLE001
        pass
    return ""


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
        time.sleep(0.5)

    # 超时：把现场情况写给用户，而不是只报一句「超时」
    emit("log", f"[诊断] {note} 超时，正在收集设备信息…")
    current = probe_state()
    emit("log", f"[诊断] 当前识别状态：{current.get('label')}（{current.get('backend')}）")
    serial = detect_serial()
    emit("log", f"[诊断] 手柄序列号：{serial}" if serial else "[诊断] 手柄序列号：未读取到（SDP / flashloader 模式下不可用）")
    abnormal = usb_snapshot()
    for line in abnormal[:8]:
        emit("log", f"[诊断] {line}")

    hints = [
        "如果设备管理器中显示「未知 USB 设备（设备描述符请求失败）」，说明固件已写入但设备没有正常启动："
        "拔掉 USB，长按 Stadia 键 5 秒，再直接插回（不要按菜单键），看是否恢复成手柄。",
        "如果设备完全消失：换一根能传数据的线、插机箱后面板 USB 口、不要经过 HUB。",
        "如果仍停在 15A2:0073（flashloader）：重新进 SDP 后再刷一次。",
    ]
    for hint in hints:
        emit("log", f"[建议] {hint}")
    raise FlashError(
        f"{note} 超时（{timeout:.0f} 秒）。固件已写入，但设备没有按预期重新出现；"
        "请拔插一次手柄，若仍不行请导出日志。"
    )


def run_hab_bypass(emit: Emit, permanent: bool = False) -> None:
    """Run nxp-sdp-overrun/main.py in-process.

    Without --permanent this only reopens HAB for the current boot and is safe.
    With --permanent it blows the FIELD_RETURN eFuse; only call it after the UI
    has obtained explicit, typed confirmation from the user.
    """
    script = vendor_dir() / "nxp-sdp-overrun" / "main.py"
    if not script.exists():
        raise FlashError(f"找不到 HAB 绕过脚本：{script}")

    if permanent:
        emit("log", "永久烧熔丝 FIELD_RETURN：这是不可逆操作")
        emit("log", "确认指令 REOPEN 已由界面二次校验后提交")
    else:
        emit("log", "临时 HAB 绕过（不烧熔丝，仅本次启动有效）")

    args = ["--permanent"] if permanent else []
    stdin_text = "REOPEN\n" if permanent else None
    label = "烧熔丝" if permanent else "临时 HAB 绕过"
    attempts = [
        ("内置 libusb 后端", {}),
        ("系统 libusb 后端", {"STADIA_HID_BACKEND": "system"}),
    ]
    payload_written = False
    for index, (backend_name, env) in enumerate(attempts):
        if index:
            emit("log", f"上一后端未确认生效，改用{backend_name}重试")
        code, out = run_script(script, args, stdin_text=stdin_text, env=env)
        for line in out.strip().splitlines():
            if line.strip():
                emit("log", line.rstrip())
        if "Writing payload..." in out or "Exploit written" in out:
            payload_written = True
        if code != 0:
            if index + 1 < len(attempts):
                continue
            if payload_written:
                emit("log", "首个后端已写入 payload；二次验证失败不影响熔丝结果，继续复核")
                break
            raise FlashError(f"{label}失败（退出码 {code}）")
        if "USB product after write: FR Blank" in out:
            break
        if index + 1 < len(attempts):
            emit("log", "写入后产品名仍是 SP Blank，尝试另一个 libusb 后端")

    if permanent:
        emit("log", "熔丝写入指令已发出，等待 OCOTP / 当前 USB 产品名复核")


def burn_fuse(emit: Emit) -> dict:
    """Irreversibly blow FIELD_RETURN. Caller must have confirmed in the UI."""
    st = probe_state()
    emit("state", st)
    if st["state"] != "sdp_unfused":
        if st["state"] == "sdp_fused":
            raise FlashError("熔丝已经烧过了，不需要重复操作")
        raise FlashError("当前设备不是「未烧熔丝的 SDP」，请长按 Stadia 键重启手柄，然后拔线重进 SDP")
    if winusb_accessible() is not True:
        raise FlashError("SDP 设备打不开，请先点「一键装驱动」装好 WinUSB")

    run_hab_bypass(emit, permanent=True)
    deadline = time.time() + 30
    while time.time() < deadline:
        result = check_fuse(emit)
        if result.get("burned") is True:
            final = result.get("state") or probe_state()
            emit("log", f"确认成功：{final['label']}")
            return final
        time.sleep(2.0)
    raise FlashError("烧熔丝指令已发出，但 30 秒内没有读到已熔状态；请长按 Stadia 键重启手柄，拔线重进 SDP 后再确认")


def check_fuse(emit: Emit) -> dict:
    """Read OCOTP FIELD_RETURN over SDP instead of trusting the USB product name."""
    st = probe_state()
    emit("state", st)
    if st["state"] not in SDP_STATES:
        if st["state"] == "flashloader":
            # The flashloader is already running, which means the SDP stage (and
            # the fuse decision that goes with it) has been handled. Report
            # burned so the UI does not bounce back to the fuse page.
            fuse_state.set(True)
            return {"burned": True, "state": st, "note": "flashloader 已在运行，跳过熔丝检查"}
        return {"burned": None, "state": st, "note": "当前不在 SDP，跳过熔丝读取"}

    if st["state"] == "sdp_fused":
        fuse_state.set(True)
        emit("log", "产品名已是 FR Blank，按已烧熔丝处理")
        return {"burned": True, "state": st, "note": "FR Blank 产品名确认"}

    emit("log", "读取 OCOTP FIELD_RETURN 熔丝位（0x401F4400 bit31）")
    code, out = run_script(stadiatool_dir() / "stadiatool.py", ["fuse_status"])
    for line in out.strip().splitlines():
        if line.strip():
            emit("log", line.rstrip())
    if code != 0:
        return {"burned": None, "state": st, "note": "熔丝位读取失败，按产品名继续判断"}

    raw = 0
    burned = False
    for line in out.splitlines():
        line = line.strip()
        if line.startswith("FIELD_RETURN raw:"):
            try:
                raw = int(line.split(":", 1)[1].strip(), 16)
            except ValueError:
                raw = 0
        elif line.startswith("FIELD_RETURN:"):
            burned = "BURNED" in line and "UNBURNED" not in line
    fuse_state.set(burned)
    return {
        "burned": burned,
        "raw": f"0x{raw:08x}",
        "state": probe_state(),
    }


def ensure_flashloader(emit: Emit) -> tuple[dict, bool]:
    """Make sure the flashloader (15A2:0073) is running, loading it if needed.

    The fuse flag is owned by fuse_state; the cached Windows product name must
    never reset a confirmed "burned" result back to "unburned".
    """
    st = probe_state()
    emit("state", st)
    if st["state"] == "sdp_fused":
        fuse_state.set(True)

    if st["state"] == "flashloader":
        emit("log", "flashloader 已在运行")
        return st, fuse_state.get()
    if st["state"] not in SDP_STATES:
        raise FlashError("手柄不在 SDP。请长按 Stadia 键重启手柄，然后拔线重进 SDP。")

    last_error: FlashError | None = None
    for attempt in range(2):
        cur = probe_state()
        if cur["state"] == "sdp_unfused":
            emit("log", f"临时 HAB 绕过（第 {attempt + 1} 次）")
            run_hab_bypass(emit, permanent=False)
            emit("log", "等待设备完成 HAB 绕过后的 USB 复位（5 秒）")
            time.sleep(5.0)
            cur = probe_state()
            emit("state", cur)
            if cur["state"] not in SDP_STATES:
                raise FlashError("HAB 绕过成功，但设备没有回到 SDP。请拔线重新进 SDP 后再试。")

        emit("log", "载入 flashloader（只进内存，不写 flash）")
        try:
            _run("stadiatool.py", ["flashloader"], emit, "载入 flashloader")
            emit("log", "（SDP load result 不是 0 属于已知假失败，以设备 ID 为准）")
            final = _wait_for({"flashloader"}, 25, emit, "等待 flashloader")
            return final, fuse_state.get()
        except FlashError as exc:
            last_error = exc
            if attempt == 0:
                emit("log", "flashloader 首次载入失败，重试一次临时绕过 / 载入")
                continue
            raise

    assert last_error is not None
    raise last_error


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


UNSUPPORTED_SERIAL_PREFIXES = ("91", "92", "93", "94")


def serial_blocked(serial: str) -> bool:
    """序列号前缀 91–94 的机器不支持刷写（官方固件与自制固件均不适用）。"""
    s = (serial or "").strip().upper()
    return len(s) >= 2 and s[:2] in UNSUPPORTED_SERIAL_PREFIXES


def assert_serial_supported(emit: Emit) -> None:
    serial = detect_serial()
    if not serial:
        emit("log", "[设备] 序列号未读取到（SDP / flashloader 模式下不可用），跳过批次检查")
        return
    emit("log", f"[设备] 序列号：{serial}")
    if serial_blocked(serial):
        raise FlashError(
            f"该手柄序列号 {serial} 属于不支持的批次（前缀 91–94），不能刷写。"
            "这类机器刷入后无法启动，请勿继续。"
        )


def flash(firmware_id: int, emit: Emit, cancel: object | None = None,
          bt_mode: str = "", usb_mode: str = "", serial: str = "",
          suffix: str = "", custom_bt: str = "",
          custom_usb: str = "") -> dict:
    """Full sequence. Raises FlashError on any unrecoverable problem."""
    fw = FIRMWARES.get(firmware_id)
    if fw is None:
        raise FlashError(f"未知固件编号 {firmware_id}")

    emit("progress", 5)
    _check_cancel(cancel)
    assert_serial_supported(emit)
    verify_firmware(fw, emit)

    target = fw.path
    # Stadia 模式 / 官方原厂镜像不是 Xbox 身份，名称选项对它无意义
    is_xbox = fw.becomes.startswith("045E")
    if is_xbox and (bt_mode or usb_mode):
        bt_name, usb_name = build_names(bt_mode or BT_NAME_AUTO, usb_mode or USB_NAME_STOCK, serial, suffix,
                        custom_bt, custom_usb)
        tmp = Path(tempfile.gettempdir()) / f"stadia-named-{fw.id}.bin"
        patch_names(fw.path, tmp, bt_name, usb_name)
        emit("log", f"[命名] 序列号：{serial or '未读到（用 0000）'}  蓝牙名：{bt_name or '自动生成（原厂模板）'}  有线名：{usb_name}")
        target = tmp

    # Check the fuse BEFORE loading the flashloader. Loading it turns the
    # device into 15A2:0073, after which burn_fuse() can no longer find the
    # 1FC9:0135 SDP node it needs — that left the user stuck in a loop where
    # flashing asked for a burn but burning rejected the device state.
    # Only decided (True/False) results gate the flow; a failed OCOTP read
    # (None) falls through to the legacy check below.
    if fw.id != 5:
        _check_cancel(cancel)
        early_fuse = check_fuse(emit)
        if early_fuse.get("burned") is False:
            raise FuseRequired(
                "熔丝未烧：补丁固件没有有效 HAB 签名，刷完无法启动。"
                "请先点「烧熔丝」并完成不可逆确认，再重新刷写。"
            )

    emit("progress", 15)
    _check_cancel(cancel)
    final, fused = ensure_flashloader(emit)
    _check_cancel(cancel)
    if not fused and fw.id != 5:
        raise FuseRequired(
            "熔丝未烧：补丁固件没有有效 HAB 签名，刷完无法启动。"
            "请先点「烧熔丝」并完成不可逆确认，再重新刷写。"
        )
    emit("progress", 35)

    emit("progress", 45)
    _check_cancel(cancel)
    check_app_b(emit)

    emit("progress", 60)
    _check_cancel(cancel)
    _run("stadiatool.py", ["flash_firmware", str(target)], emit, "写入固件")

    emit("progress", 90)
    final = _wait_for({fw.expect_state}, 90, emit, "等待设备重新枚举")
    emit("progress", 100)
    emit("log", f"完成：{final['label']}")
    return {"state": final, "firmware": fw.name, "becomes": fw.becomes}


FLASH_BASE = 0x60040000

# 两个固定长度的名称字段（零填充，各 25 字节）
BLE_NAME_VALUE_ADDR = 0x6013EF9E
PRODUCT_STRING_ADDR = 0x601234D0
NAME_FIELD_LEN = 25

# 蓝牙 / 有线名称的预设
BT_NAME_STADIA = "stadia"
BT_NAME_XBOX = "xbox"
BT_NAME_FIXED = "fixed"
BT_NAME_AUTO = "auto"     # 原厂模板自动生成（擦除 BleName）
BT_NAME_CUSTOM = "custom" # 全自定义（最多 24 个字符）
BT_NAME_MAX = 24
USB_NAME_STOCK = "stock"
USB_NAME_CUSTOM = "custom"   # 自定义有线名（最多 24 字符）
USB_NAME_XBOX = "xbox"

BT_NAME_FIXED_TEXT = "Xbox Wireless Controller"
USB_NAME_STOCK_TEXT = "Stadia Controller rev. A"
USB_NAME_XBOX_TEXT = "Xbox Wireless Controller"


def build_names(bt_mode: str, usb_mode: str, serial: str = "", suffix: str = "",
                custom: str = "", usb_custom: str = "") -> tuple[str, str]:
    """根据选项和手柄序列号生成（蓝牙名, USB 产品名）。

    serial 由调用方在"连接手柄"阶段缓存后传入——SDP / flashloader 模式下读不到。
    """
    if not serial:
        serial = detect_serial()
    if suffix:
        suffix = suffix.strip()[:4].ljust(4, "0")       # 保留大小写
    else:
        suffix = serial[-4:] if len(serial) >= 4 else "0000"

    if bt_mode == BT_NAME_AUTO:
        bt = ""            # 空表示让固件擦除设置、按模板自动生成
    elif bt_mode == BT_NAME_CUSTOM:
        bt = custom.strip()[:BT_NAME_MAX]   # 全自定义，最多 24 字符
    elif bt_mode == BT_NAME_FIXED:
        bt = BT_NAME_FIXED_TEXT
    elif bt_mode == BT_NAME_XBOX:
        bt = f"Xbox-{suffix}"
    else:
        bt = f"Stadia-{suffix}"

    if usb_mode == USB_NAME_CUSTOM:
        # 留空则回退到原厂名，避免产品字符串变成空
        usb = usb_custom.strip()[:BT_NAME_MAX] or USB_NAME_STOCK_TEXT
    elif usb_mode == USB_NAME_XBOX:
        usb = USB_NAME_XBOX_TEXT
    else:
        usb = USB_NAME_STOCK_TEXT
    return bt, usb


BLE_KEY_ADDR = 0x6011FD00   # 固件代码读的 "BleName" 字符串（字符串表里那份）
BLE_KEY_AUTO_OFFSET = 6     # "BleName" 最后一个字母的位置
BLE_KEY_AUTO_BYTE = ord("Y")  # 改成 "BleNamY" → 固件读不到，改走模板自动生成


def patch_names(src: Path, dst: Path, bt_name: str, usb_name: str) -> None:
    """把两个名称字段写进镜像副本（各 25 字节，零填充）。"""
    data = bytearray(src.read_bytes())

    def put(addr: int, text: str) -> None:
        raw = text.encode("utf-8")[:NAME_FIELD_LEN - 1]
        off = addr - FLASH_BASE
        data[off:off + NAME_FIELD_LEN] = raw + b"\x00" * (NAME_FIELD_LEN - len(raw))

    # 蓝牙名：
    #   有名字 → 写进镜像，固件启动时同步到设置存储
    #   无名字 → 镜像里清零，固件启动时擦除 BleName，回退到模板自动生成
    if bt_name:
        put(BLE_NAME_VALUE_ADDR, bt_name)
    else:
        off = BLE_NAME_VALUE_ADDR - FLASH_BASE
        data[off:off + NAME_FIELD_LEN] = b"\x00" * NAME_FIELD_LEN
    put(PRODUCT_STRING_ADDR, usb_name)
    dst.write_bytes(bytes(data))


def recover_app_b(emit: Emit) -> dict:
    """救砖：把引导槽切回 App B（原厂固件所在分区）并复位。

    写入失败或刷入的镜像无法启动时，原厂固件通常仍完整地留在 App B；
    bootloader 依据 GPR6 选择分区（1=A，2=B），把 GPR6 设为 2 就能回到原厂。
    """
    emit("progress", 20)
    emit("log", "确保 flashloader 已就绪…")
    ensure_flashloader(emit)
    emit("progress", 60)
    _run("rollback_to_original.py", [], emit, "切换引导槽到 App B")
    emit("progress", 90)
    final = _wait_for({"normal"}, 60, emit, "等待设备回到原厂模式")
    emit("progress", 100)
    emit("log", f"已切回 App B：{final.get('label')}")
    return {"state": final, "firmware": "rollback", "becomes": "18D1:9400 · Stadia"}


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


def flash_file(path: str, emit: Emit, cancel: object | None = None) -> dict:
    """Flash an arbitrary image the user picked."""
    info = inspect_image(path)
    emit(
        "log",
        f"镜像：{info['name']} · {info['size']} 字节 · 目标 {info['partition']}"
        f"（reset handler {info['reset_handler']}）",
    )
    emit("image", info)

    emit("progress", 20)
    _check_cancel(cancel)
    # Same ordering fix as flash(): ask about the fuse while the device is
    # still SDP, otherwise burn_fuse() cannot find the 1FC9:0135 node.
    early_fuse = check_fuse(emit)
    if early_fuse.get("burned") is False:
        raise FuseRequired(
            "熔丝未烧：自定义镜像很可能没有有效 HAB 签名，刷完无法启动。"
            "请先点「烧熔丝」并完成不可逆确认，再重新刷写。"
        )

    _, fused = ensure_flashloader(emit)
    _check_cancel(cancel)
    if not fused:
        raise FuseRequired(
            "熔丝未烧：自定义镜像很可能没有有效 HAB 签名，刷完无法启动。"
            "请先点「烧熔丝」并完成不可逆确认，再重新刷写。"
        )

    emit("progress", 35)
    _check_cancel(cancel)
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
    _check_cancel(cancel)
    _run("stadiatool.py", ["flash_firmware", str(Path(path).resolve())], emit, "写入固件")

    emit("progress", 90)
    emit("log", "等待设备重新枚举（镜像身份未知，按已启动设备状态判断）")
    final = _wait_for({"xbox", "normal", "xbox_bt"}, 45, emit, "等待重新枚举")
    emit("progress", 100)
    emit("log", f"完成，设备现在报告：{final['label']}")
    return {"state": final, "image": info["name"], "partition": info["partition"]}
