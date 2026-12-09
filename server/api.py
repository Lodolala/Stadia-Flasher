"""FastAPI app: static front-end + one WebSocket that carries state and commands."""
from __future__ import annotations

import asyncio
import datetime
import json
import os
import platform
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

import backup as backup_mod
import flasher
import fuse_state
import selfcheck
import update
import silent_driver
from driver import DRIVER_STEPS, launch_silent_install, launch_zadig_elevated
from paths import web_dist
from probe import (
    controller_info,
    driver_inf_details,
    probe_state,
    sdp_driver_infos_from_pnputil,
    sdp_driver_services,
    winusb_accessible,
)
from version import APP_VERSION

app = FastAPI(title="Stadia Flasher")

_SERIAL: dict[str, str] = {"value": ""}
_SERIAL_TRY: dict[str, float] = {"at": 0.0}
_BUSY_NOTE: dict[str, float] = {"at": 0.0}
_UPDATE_CHECKED = False

DIST = web_dist()

UPLOAD_DIR = Path(tempfile.gettempdir()) / "stadia-flasher"
DEBUG_LOG = UPLOAD_DIR / "last-run.log"

_DESKTOP = Path(os.environ.get("USERPROFILE", str(Path.home()))) / "Desktop"
if not _DESKTOP.is_dir():  # OneDrive redirect / unusual profile
    _DESKTOP = Path.home()
_LOG_LOCK = threading.Lock()
_LOG_BUFFER: list[str] = []


def _append_log(text: str) -> None:
    """Buffer a timestamped line and mirror it to the temp debug log."""
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')}\t{text}"
    with _LOG_LOCK:
        _LOG_BUFFER.append(line)
        try:
            DEBUG_LOG.parent.mkdir(parents=True, exist_ok=True)
            with DEBUG_LOG.open("a", encoding="utf-8") as fh:
                fh.write(line + "\n")
        except OSError:
            pass


def _export_desktop_log() -> Path:
    """Write the buffered session log to Desktop when the user asks for it."""
    now = datetime.datetime.now()
    stamp = now.strftime("%Y%m%d_%H%M%S") + f"_{now.microsecond // 1000:03d}"
    path = _DESKTOP / f"日志{stamp}_{APP_VERSION}.txt"
    with _LOG_LOCK:
        lines = list(_LOG_BUFFER)
        lines.append(f"{time.strftime('%Y-%m-%d %H:%M:%S')}\t=== 导出桌面日志: {path} ===")
        try:
            _DESKTOP.mkdir(parents=True, exist_ok=True)
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        except OSError:
            pass
    return path


_append_log("=== 程序启动 ===")
_append_log(f"版本: {APP_VERSION}")
_append_log(f"平台: {platform.platform()} | Python: {platform.python_version()}")
_append_log("点击左上角图标可导出桌面日志")

# Task state must be process-wide, not per WebSocket. A WebView reload used to
# create a second connection with busy=False while the first flash was running.
_TASK_LOCK = threading.Lock()
_TASK_BUSY = False
_TASK_CANCEL = threading.Event()


def _task_busy() -> bool:
    with _TASK_LOCK:
        return _TASK_BUSY


def _begin_task() -> bool:
    global _TASK_BUSY
    with _TASK_LOCK:
        if _TASK_BUSY:
            return False
        _TASK_BUSY = True
        _TASK_CANCEL.clear()
        _append_log("=== 任务开始 ===")
        return True


def _end_task() -> None:
    global _TASK_BUSY
    with _TASK_LOCK:
        _TASK_BUSY = False


def _reset_task_state() -> None:
    """新会话开始时清掉残留的"任务占用"，避免轮询被永久跳过。"""
    global _TASK_BUSY
    with _TASK_LOCK:
        _TASK_BUSY = False
    _TASK_CANCEL.clear()


def default_backup_path(partition: str) -> Path:
    """Downloads if it exists, otherwise the home folder."""
    base = Path.home() / "Downloads"
    if not base.is_dir():
        base = Path.home()
    stamp = time.strftime("%Y%m%d_%H%M%S")
    return base / f"stadia_app{partition}_{stamp}.bin"


@app.get("/api/health")
async def health() -> dict[str, Any]:
    return {"ok": True, "dist": str(DIST), "exists": DIST.exists()}


@app.post("/api/export-log")
async def export_log() -> dict[str, Any]:
    path = await asyncio.to_thread(_export_desktop_log)
    return {"ok": True, "path": str(path)}


@app.get("/api/status")
async def status() -> dict[str, Any]:
    return await asyncio.to_thread(probe_state)


@app.get("/api/firmwares")
async def firmwares() -> list[dict[str, Any]]:
    return [
        {
            "id": fw.id,
            "name": fw.name,
            "filename": fw.filename,
            "sha256": fw.sha256,
            "becomes": fw.becomes,
        }
        for fw in flasher.FIRMWARES.values()
    ]


@app.post("/api/upload")
async def upload(request: Request, name: str = "image.bin") -> dict[str, Any]:
    """Take the raw bytes of a user-picked file (browser FileReader -> body).

    The browser never exposes the real path of a chosen file, so we write the
    bytes to a temp file here and flash from that.
    """
    data = await request.body()
    if not data:
        raise HTTPException(status_code=400, detail="空文件")
    if len(data) > 32 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="文件过大（>32MB）")

    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    safe = Path(name).name or "image.bin"
    dest = UPLOAD_DIR / safe
    dest.write_bytes(data)

    try:
        return await asyncio.to_thread(flasher.inspect_image, str(dest))
    except flasher.FlashError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/open-folder")
async def open_folder(body: dict[str, Any]) -> dict[str, Any]:
    raw = str(body.get("path") or "")
    p = Path(raw)
    target = p if p.is_dir() else p.parent
    if not target.exists():
        raise HTTPException(status_code=404, detail="目录不存在")
    os.startfile(str(target))  # noqa: S606  (Windows-only app)
    return {"ok": True, "opened": str(target)}


@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket) -> None:
    await ws.accept()
    # 新连接视为新会话：清掉上次可能残留的"任务占用"，否则轮询会被永久跳过
    _reset_task_state()
    loop = asyncio.get_running_loop()
    outbox: asyncio.Queue[dict[str, Any]] = asyncio.Queue()

    def emit(kind: str, data: object) -> None:
        _append_log(f"{kind}\t{data}")
        loop.call_soon_threadsafe(outbox.put_nowait, {"type": kind, "data": data})

    emit("log", "WebSocket 已连接")

    async def sender() -> None:
        while True:
            msg = await outbox.get()
            await ws.send_json(msg)

    async def poller() -> None:
        """设备状态轮询：探测 + 序列号读取。"""
        last = None
        while True:
            if _task_busy():
                now = time.monotonic()
                if now - _BUSY_NOTE["at"] >= 10:
                    _BUSY_NOTE["at"] = now
                    emit("log", "[探测] 有任务占用中，暂停设备轮询")
                await asyncio.sleep(0.5)
                continue

            try:
                # 枚举可能因 USB 状态异常而永久阻塞，必须加超时，否则轮询停摆
                st = await asyncio.wait_for(asyncio.to_thread(probe_state), timeout=5)
            except asyncio.TimeoutError:
                emit("log", "[探测] 设备枚举超时（5 秒），稍后重试")
                await asyncio.sleep(2)
                continue
            except Exception as exc:  # noqa: BLE001
                emit("log", f"[探测] 枚举异常：{type(exc).__name__}: {exc}")
                await asyncio.sleep(2)
                continue

            if st != last:
                last = st
                await outbox.put({"type": "state", "data": st})

            # 序列号每 3 秒尝试一次（与状态变化无关）：
            # 手柄一旦进入 SDP 就读不到，必须在它还处于 Xbox 模式时尽量抓到
            if not _SERIAL["value"]:
                now = time.monotonic()
                if now - _SERIAL_TRY["at"] >= 3:
                    _SERIAL_TRY["at"] = now
                    try:
                        serial = await asyncio.wait_for(
                            asyncio.to_thread(flasher.detect_serial), timeout=8
                        )
                        # 原厂 Stadia 模式下实例名里没有序列号，走 stadiatool info（该模式安全）
                        if not serial and st.get("state") == "normal":
                            info = await asyncio.wait_for(
                                asyncio.to_thread(controller_info), timeout=12
                            )
                            serial = (info or {}).get("serial", "")
                    except Exception:  # noqa: BLE001
                        serial = ""
                    if serial:
                        _SERIAL["value"] = serial
                        emit("log", f"[设备] 序列号：{serial}")
                        blocked = flasher.serial_blocked(serial)
                        if blocked:
                            emit("log", f"[警告] 序列号 {serial} 属于不支持刷写的批次（91–94）")
                        await outbox.put(
                            {"type": "serial", "data": {"serial": serial, "blocked": blocked}}
                        )

            await asyncio.sleep(1.0)

    async def emit_driver_check() -> None:
        """One driver probe, shared by the toolbar button and post-install check."""
        if _task_busy():
            emit("log", "驱动检测跳过：已有任务占用设备")
            await outbox.put({"type": "driver_ok", "data": None})
            return
        try:
            async with asyncio.timeout(30):
                state = await asyncio.to_thread(probe_state)
                services = await asyncio.to_thread(sdp_driver_services)
                pnputil = await asyncio.to_thread(sdp_driver_infos_from_pnputil)
                emit("log", f"SDP 驱动服务: {services}")
                emit("log", f"PNPUtil 驱动: {pnputil}")
                infs = sorted(
                    {
                        str(item.get("inf") or "")
                        for item in services + pnputil
                        if item.get("inf")
                    }
                )
                for inf in infs:
                    emit("log", f"INF {inf}: {driver_inf_details(inf)}")
                ok = await asyncio.to_thread(winusb_accessible, state, services + pnputil)
                emit("log", f"驱动检测结果：{ok}")
        except Exception as exc:  # noqa: BLE001
            emit("log", f"[驱动检测] 异常或超时：{type(exc).__name__}: {exc}")
            await outbox.put({"type": "driver_ok", "data": False})
            return
        await outbox.put({"type": "driver_ok", "data": ok})

    def friendly_error(exc: Exception) -> str:
        msg = str(exc)
        if type(exc).__name__ == "USBError" or "Input/Output Error" in msg:
            return (
                "USB 通讯中断（可能线松了，或设备被别的程序占用）。"
                "任务已停止，固件没被改动；插稳后可重新进 SDP 再试。"
            )
        return f"{type(exc).__name__}: {msg}"

    async def do_recover_app_b() -> None:
        """救砖：切回 App B 启动原厂固件。"""
        if not _begin_task():
            await outbox.put({"type": "error", "data": "已有任务在进行"})
            return
        try:
            result = await asyncio.to_thread(flasher.recover_app_b, emit)
            emit("log", f"[救砖完成] {result}")
            await outbox.put({"type": "done", "data": result})
            await run_selfcheck(result.get("becomes", ""))
        except Exception as exc:  # noqa: BLE001
            emit("log", f"[救砖失败] {type(exc).__name__}: {exc}")
            await outbox.put({"type": "error", "data": str(exc)})
        finally:
            _end_task()

    async def run_selfcheck(becomes: str) -> None:
        """刷完立刻验证：设备 ID、XInput 数量、音频端点。"""
        try:
            info = await asyncio.to_thread(selfcheck.run, becomes)
        except Exception as exc:  # noqa: BLE001
            emit("log", f"[自检] 执行失败：{type(exc).__name__}: {exc}")
            return
        ids = ", ".join(info.get("ids") or []) or "无"
        emit("log", f"[自检] 设备状态：{info.get('label')}（{ids}）")
        if info.get("expect"):
            emit(
                "log",
                f"[自检] 设备 ID 匹配 {info['expect']}：{'是' if info.get('id_match') else '否'}",
            )
        pads = info.get("xinput", -1)
        if pads >= 0:
            emit("log", f"[自检] XInput 手柄数量：{pads}" + ("（正常）" if pads == 1 else "（异常，正常应为 1）"))
        audio = info.get("audio") or []
        emit("log", "[自检] 音频端点：" + ("、".join(audio) if audio else "未检测到（当前固件可能不带耳机）"))
        verdict = "通过" if info.get("ok") else "有异常，建议照上面的日志排查"
        emit("log", f"[自检] 结论：{verdict}")
        await outbox.put({"type": "self_check", "data": info})

    async def do_check_update() -> None:
        info = await asyncio.to_thread(update.check)
        if info.get("newer"):
            emit("log", f"[更新] 发现新版本 {info['latest']}（当前 {info['current']}）")
        await outbox.put({"type": "update", "data": info})

    async def do_flash(fid: int, bt_mode: str = "", usb_mode: str = "", suffix: str = "",
                       custom_bt: str = "", custom_usb: str = "") -> None:
        if flasher.serial_blocked(_SERIAL.get("value", "")):
            msg = (
                f"该手柄序列号 {_SERIAL['value']} 属于不支持的批次（前缀 91–94），不能刷写。"
            )
            emit("log", f"[拦截] {msg}")
            await outbox.put({"type": "error", "data": msg})
            return
        if not _begin_task():
            await outbox.put({"type": "error", "data": "已有任务在进行"})
            return
        try:
            result = await asyncio.to_thread(
                flasher.flash, fid, emit, _TASK_CANCEL, bt_mode, usb_mode,
                _SERIAL.get("value", ""), suffix, custom_bt, custom_usb
            )
            emit("log", f"[任务完成] {result}")
            await outbox.put({"type": "done", "data": result})
        except flasher.FlashCancelled as exc:
            emit("log", f"[取消] {exc}")
            await outbox.put({"type": "cancelled", "data": str(exc)})
        except flasher.FuseRequired as exc:
            emit("log", f"[需要烧熔丝] {exc}")
            await outbox.put({"type": "fuse_required", "data": str(exc)})
        except flasher.FlashError as exc:
            emit("log", f"[错误] {type(exc).__name__}: {exc}")
            await outbox.put({"type": "error", "data": str(exc)})
        except Exception as exc:  # noqa: BLE001
            emit("log", f"[异常] {type(exc).__name__}: {exc}")
            await outbox.put({"type": "error", "data": friendly_error(exc)})
        finally:
            _end_task()

    async def do_flash_file(path: str) -> None:
        if not _begin_task():
            await outbox.put({"type": "error", "data": "已有任务在进行"})
            return
        try:
            result = await asyncio.to_thread(flasher.flash_file, path, emit, _TASK_CANCEL)
            emit("log", f"[任务完成] {result}")
            await outbox.put({"type": "done", "data": result})
        except flasher.FlashCancelled as exc:
            emit("log", f"[取消] {exc}")
            await outbox.put({"type": "cancelled", "data": str(exc)})
        except flasher.FuseRequired as exc:
            emit("log", f"[需要烧熔丝] {exc}")
            await outbox.put({"type": "fuse_required", "data": str(exc)})
        except flasher.FlashError as exc:
            emit("log", f"[错误] {type(exc).__name__}: {exc}")
            await outbox.put({"type": "error", "data": str(exc)})
        except Exception as exc:  # noqa: BLE001
            emit("log", f"[异常] {type(exc).__name__}: {exc}")
            await outbox.put({"type": "error", "data": friendly_error(exc)})
        finally:
            _end_task()

    async def do_backup(partition: str, path: str) -> None:
        if not _begin_task():
            await outbox.put({"type": "error", "data": "已有任务在进行"})
            return
        size = 0x110000  # 1.06 MB covers the whole firmware body
        try:
            # Backup reads through the flashloader, so make sure it is running
            # first (the controller may still be sitting in SDP).
            await asyncio.to_thread(flasher.ensure_flashloader, emit)
            result = await asyncio.to_thread(
                backup_mod.backup, partition, size, path, emit, _TASK_CANCEL
            )
            await outbox.put({"type": "backup_done", "data": result})
        except backup_mod.BackupCancelled as exc:
            emit("log", f"[取消备份] {exc}")
            await outbox.put({"type": "backup_cancelled", "data": str(exc)})
        except Exception as exc:  # noqa: BLE001
            emit("log", f"[备份异常] {type(exc).__name__}: {exc}")
            await outbox.put({"type": "error", "data": friendly_error(exc)})
        finally:
            _end_task()

    async def do_check_fuse() -> None:
        if not _begin_task():
            await outbox.put(
                {"type": "fuse_status", "data": {"burned": None, "note": "已有任务在进行，稍后再检查"}}
            )
            return
        try:
            result = await asyncio.to_thread(flasher.check_fuse, emit)
            await outbox.put({"type": "fuse_status", "data": result})
        except Exception as exc:  # noqa: BLE001
            emit("log", f"[熔丝检查异常] {type(exc).__name__}: {exc}")
            await outbox.put(
                {"type": "fuse_status", "data": {"burned": None, "note": str(exc)}}
            )
        finally:
            _end_task()

    async def do_burn_fuse() -> None:
        if not _begin_task():
            await outbox.put({"type": "error", "data": "已有任务在进行"})
            return
        try:
            result = await asyncio.to_thread(flasher.burn_fuse, emit)
            await outbox.put({"type": "fuse_done", "data": result})
        except flasher.FlashError as exc:
            emit("log", f"[烧熔丝错误] {type(exc).__name__}: {exc}")
            await outbox.put({"type": "error", "data": str(exc)})
        except Exception as exc:  # noqa: BLE001
            emit("log", f"[烧熔丝异常] {type(exc).__name__}: {exc}")
            await outbox.put({"type": "error", "data": friendly_error(exc)})
        finally:
            _end_task()

    async def do_install_driver() -> None:
        """Elevate a helper to install the bundled WinUSB driver, then re-probe."""
        if not _begin_task():
            await outbox.put(
                {
                    "type": "driver_install",
                    "data": {
                        "phase": "done",
                        "ok": False,
                        "note": "已有任务在进行，稍后再装驱动",
                        "log": [],
                    },
                }
            )
            return
        success = False
        try:
            ok, note = await asyncio.to_thread(launch_silent_install)
            emit("log", f"[静默装驱动] {note}")
            await outbox.put(
                {
                    "type": "driver_install",
                    "data": {
                        "phase": "starting",
                        "ok": ok,
                        "note": note,
                        "steps": DRIVER_STEPS,
                    },
                }
            )
            if not ok:
                await outbox.put(
                    {
                        "type": "driver_install",
                        "data": {
                            "phase": "done",
                            "ok": False,
                            "note": note,
                            "log": [],
                        },
                    }
                )
                return

            deadline = time.monotonic() + 150
            result = None
            while time.monotonic() < deadline:
                await asyncio.sleep(0.5)
                result = await asyncio.to_thread(silent_driver.read_status)
                if result is not None:
                    break

            if result is None:
                note = "驱动安装超时，请打开 Zadig 手动安装"
                emit("log", f"[静默装驱动] {note}")
                await outbox.put(
                    {
                        "type": "driver_install",
                        "data": {
                            "phase": "done",
                            "ok": False,
                            "note": note,
                            "log": [],
                        },
                    }
                )
                return

            log_lines = [str(line) for line in result.get("log", [])]
            for line in log_lines:
                emit("log", f"[静默装驱动] {line}")
            success = bool(result.get("ok"))
            note = (
                "WinUSB 驱动已安装，正在重新检测"
                if success
                else "安装命令报告异常，正在实测设备是否已可访问"
            )
            await outbox.put(
                {
                    "type": "driver_install",
                    "data": {
                        "phase": "done",
                        "ok": success,
                        "note": note,
                        "log": log_lines,
                    },
                }
            )
        finally:
            _end_task()

        # 只要设备真的能用了就算成功：pnputil 对某个包报错，
        # 不代表目标设备没有绑上驱动（例如包里另一个 INF 已经生效）。
        try:
            await asyncio.sleep(1.0)
            state = await asyncio.to_thread(probe_state)
            services = await asyncio.to_thread(sdp_driver_services)
            pnputil = await asyncio.to_thread(sdp_driver_infos_from_pnputil)
            verified = await asyncio.to_thread(
                winusb_accessible, state, services + pnputil
            )
        except Exception:  # noqa: BLE001
            verified = False
        if verified and not success:
            success = True
            note = "WinUSB 驱动已就绪（部分驱动包报错但不影响本机设备）"
            emit("log", f"[静默装驱动] {note}")
            await outbox.put(
                {
                    "type": "driver_install",
                    "data": {
                        "phase": "done",
                        "ok": True,
                        "note": note,
                        "log": log_lines,
                    },
                }
            )

        # Verify against the real device every time, not just when the shell
        # commands returned 0.
        await emit_driver_check()

    async def reader() -> None:
        global _UPDATE_CHECKED
        while True:
            raw = await ws.receive_text()
            try:
                msg = json.loads(raw)
            except Exception:
                continue
            cmd = msg.get("cmd")
            emit("log", f"收到命令: {cmd} {json.dumps(msg, ensure_ascii=False)[:400]}")
            if cmd == "client_log":
                emit("log", f"前端阶段: {msg.get('phase')}")
            elif cmd == "flash":
                asyncio.create_task(do_flash(int(msg.get("firmware", 1)),
                                             str(msg.get("bt_name", "") or "auto"),
                                             str(msg.get("usb_name", "") or "stock"),
                                             str(msg.get("bt_suffix", "")),
                                             str(msg.get("bt_custom", "")),
                                             str(msg.get("usb_custom", ""))))
            elif cmd == "flash_file":
                asyncio.create_task(do_flash_file(str(msg.get("path"))))
            elif cmd == "backup":
                part = str(msg.get("partition", "b"))
                path = str(msg.get("path") or default_backup_path(part))
                asyncio.create_task(do_backup(part, path))
            elif cmd == "check_fuse":
                asyncio.create_task(do_check_fuse())
            elif cmd == "burn_fuse":
                asyncio.create_task(do_burn_fuse())
            elif cmd == "reset_fuse_state":
                fuse_state.reset()
                await outbox.put({"type": "log", "data": "已清除本次会话的熔丝状态缓存"})
            elif cmd == "cancel":
                _TASK_CANCEL.set()
                await outbox.put({"type": "log", "data": "已请求取消，正在停止…"})
            elif cmd == "recover_app_b":
                asyncio.create_task(do_recover_app_b())
            elif cmd == "open_zadig":
                ok, note = await asyncio.to_thread(launch_zadig_elevated)
                await outbox.put(
                    {"type": "driver", "data": {"ok": ok, "note": note, "steps": DRIVER_STEPS}}
                )
            elif cmd == "install_driver":
                asyncio.create_task(do_install_driver())
            elif cmd == "check_driver":
                asyncio.create_task(emit_driver_check())
            elif cmd == "check_update":
                asyncio.create_task(do_check_update())
            elif cmd == "info":
                if not _UPDATE_CHECKED:
                    _UPDATE_CHECKED = True
                    asyncio.create_task(do_check_update())
                info = await asyncio.to_thread(controller_info)
                await outbox.put({"type": "info", "data": info})
            elif cmd == "ping":
                await outbox.put({"type": "pong", "data": None})

    tasks = [
        asyncio.create_task(sender()),
        asyncio.create_task(poller()),
        asyncio.create_task(reader()),
    ]
    try:
        await asyncio.gather(*tasks)
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        for t in tasks:
            t.cancel()


# Mount last so /api and /ws win over the catch-all static handler.
if DIST.exists():
    app.mount("/", StaticFiles(directory=str(DIST), html=True), name="web")
else:

    @app.get("/")
    async def missing() -> FileResponse:  # pragma: no cover
        raise RuntimeError(f"front-end not built: {DIST}")
