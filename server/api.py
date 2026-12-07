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
import hid_cleanup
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
        # probe_state() always enumerates over libusb, even when SetupAPI already
        # found the device. While a flash/backup owns the controller that second
        # enumeration races the open handle and surfaces as USBError Errno 5.
        # Freeze polling for the duration of a task; explicit state events from
        # the task itself keep the UI up to date.
        last = None
        while True:
            if _task_busy():
                await asyncio.sleep(0.5)
                continue
            try:
                st = await asyncio.to_thread(probe_state)
            except Exception:
                await asyncio.sleep(2)
                continue
            if st != last:
                last = st
                await outbox.put({"type": "state", "data": st})
            await asyncio.sleep(1.0)

    async def emit_driver_check() -> None:
        """One driver probe, shared by the toolbar button and post-install check."""
        if _task_busy():
            emit("log", "驱动检测跳过：已有任务占用设备")
            await outbox.put({"type": "driver_ok", "data": None})
            return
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
        except Exception as exc:  # noqa: BLE001
            emit("log", f"[救砖失败] {type(exc).__name__}: {exc}")
            await outbox.put({"type": "error", "data": str(exc)})
        finally:
            _end_task()

    async def do_check_handles() -> None:
        """统计系统当前识别到几个手柄（XInput），供完成后的一步展示。"""
        count = await asyncio.to_thread(hid_cleanup.count_xinput)
        emit("log", f"[重复条目] 检测到 {count} 个手柄")
        await outbox.put({"type": "handles_check", "data": {"count": count}})

    async def do_clean_handles() -> None:
        """清理同一只手柄被重复注册的 HID 节点（需要一次 UAC）。"""
        count = await asyncio.to_thread(hid_cleanup.count_xinput)
        if count == 1:
            await outbox.put(
                {
                    "type": "handles_clean",
                    "data": {"phase": "done", "ok": True, "removed": 0,
                             "note": "系统只识别到 1 个手柄，无需清理", "log": []},
                }
            )
            return
        ok, note = await asyncio.to_thread(hid_cleanup.launch)
        emit("log", f"[重复条目] {note}")
        await outbox.put(
            {"type": "handles_clean",
             "data": {"phase": "starting", "ok": ok, "removed": 0, "note": note, "log": []}}
        )
        if not ok:
            return
        deadline = time.time() + 40
        while time.time() < deadline:
            await asyncio.sleep(0.5)
            status = await asyncio.to_thread(hid_cleanup.read_status)
            if status is None:
                continue
            await outbox.put(
                {"type": "handles_clean",
                 "data": {"phase": "done", "ok": bool(status.get("ok")),
                          "removed": int(status.get("removed", 0) or 0),
                          "note": "清理完成", "log": status.get("log", [])}}
            )
            return
        await outbox.put(
            {"type": "handles_clean",
             "data": {"phase": "done", "ok": False, "removed": 0,
                      "note": "等待清理结果超时，可在设备管理器里确认", "log": []}}
        )

    async def do_flash(fid: int) -> None:
        if not _begin_task():
            await outbox.put({"type": "error", "data": "已有任务在进行"})
            return
        try:
            result = await asyncio.to_thread(flasher.flash, fid, emit, _TASK_CANCEL)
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

        # Verify against the real device every time, not just when the shell
        # commands returned 0: pnputil can report "no more items" or a benign
        # failure while the driver is actually bound and working.
        await asyncio.sleep(1.0)
        await emit_driver_check()

    async def reader() -> None:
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
                asyncio.create_task(do_flash(int(msg.get("firmware", 1))))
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
            elif cmd == "check_handles":
                asyncio.create_task(do_check_handles())
            elif cmd == "clean_handles":
                asyncio.create_task(do_clean_handles())
            elif cmd == "open_zadig":
                ok, note = await asyncio.to_thread(launch_zadig_elevated)
                await outbox.put(
                    {"type": "driver", "data": {"ok": ok, "note": note, "steps": DRIVER_STEPS}}
                )
            elif cmd == "install_driver":
                asyncio.create_task(do_install_driver())
            elif cmd == "check_driver":
                asyncio.create_task(emit_driver_check())
            elif cmd == "info":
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
