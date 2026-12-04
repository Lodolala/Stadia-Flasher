"""FastAPI app: static front-end + one WebSocket that carries state and commands."""
from __future__ import annotations

import asyncio
import json
import os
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
from driver import DRIVER_STEPS, launch_zadig_elevated
from paths import web_dist
from probe import controller_info, probe_state, winusb_accessible

app = FastAPI(title="Stadia Flasher")

DIST = web_dist()

UPLOAD_DIR = Path(tempfile.gettempdir()) / "stadia-flasher"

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
        loop.call_soon_threadsafe(outbox.put_nowait, {"type": kind, "data": data})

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

    def friendly_error(exc: Exception) -> str:
        msg = str(exc)
        if type(exc).__name__ == "USBError" or "Input/Output Error" in msg:
            return (
                "USB 通讯中断（可能线松了，或设备被别的程序占用）。"
                "任务已停止，固件没被改动；插稳后可重新进 SDP 再试。"
            )
        return f"{type(exc).__name__}: {msg}"

    async def do_flash(fid: int) -> None:
        if not _begin_task():
            await outbox.put({"type": "error", "data": "已有任务在进行"})
            return
        try:
            result = await asyncio.to_thread(flasher.flash, fid, emit)
            await outbox.put({"type": "done", "data": result})
        except flasher.FlashError as exc:
            await outbox.put({"type": "error", "data": str(exc)})
        except Exception as exc:  # noqa: BLE001
            await outbox.put({"type": "error", "data": friendly_error(exc)})
        finally:
            _end_task()

    async def do_flash_file(path: str) -> None:
        if not _begin_task():
            await outbox.put({"type": "error", "data": "已有任务在进行"})
            return
        try:
            result = await asyncio.to_thread(flasher.flash_file, path, emit)
            await outbox.put({"type": "done", "data": result})
        except flasher.FlashError as exc:
            await outbox.put({"type": "error", "data": str(exc)})
        except Exception as exc:  # noqa: BLE001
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
            await outbox.put({"type": "backup_cancelled", "data": str(exc)})
        except Exception as exc:  # noqa: BLE001
            await outbox.put({"type": "error", "data": friendly_error(exc)})
        finally:
            _end_task()

    async def reader() -> None:
        while True:
            raw = await ws.receive_text()
            try:
                msg = json.loads(raw)
            except Exception:
                continue
            cmd = msg.get("cmd")
            if cmd == "flash":
                asyncio.create_task(do_flash(int(msg.get("firmware", 1))))
            elif cmd == "flash_file":
                asyncio.create_task(do_flash_file(str(msg.get("path"))))
            elif cmd == "backup":
                part = str(msg.get("partition", "b"))
                path = str(msg.get("path") or default_backup_path(part))
                asyncio.create_task(do_backup(part, path))
            elif cmd == "cancel":
                _TASK_CANCEL.set()
                await outbox.put({"type": "log", "data": "已请求取消，正在停止…"})
            elif cmd == "open_zadig":
                ok, note = await asyncio.to_thread(launch_zadig_elevated)
                await outbox.put(
                    {"type": "driver", "data": {"ok": ok, "note": note, "steps": DRIVER_STEPS}}
                )
            elif cmd == "check_driver":
                ok = await asyncio.to_thread(winusb_accessible)
                await outbox.put({"type": "driver_ok", "data": ok})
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
