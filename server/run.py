"""Entry point: serve the API on a loopback port, then open a native window.

Dev:  python run.py --dev          # HTTP only, point a browser at it
App:  python run.py                # opens the pywebview window
"""
from __future__ import annotations

import argparse
import socket
import sys
import threading
import time


class _NullStream:
    """Stand-in for std streams in PyInstaller windowed builds.

    With ``console=False`` PyInstaller sets sys.stdout/stderr/stdin to None.
    uvicorn's default formatter calls ``sys.stderr.isatty()`` and crashes with
    ``AttributeError: 'NoneType' object has no attribute 'isatty'``.
    """

    encoding = "utf-8"

    def write(self, s: str) -> int:
        return len(s)

    def flush(self) -> None:
        pass

    def isatty(self) -> bool:
        return False

    def fileno(self) -> int:
        return -1

    def read(self, *_args: object) -> str:
        return ""

    def readline(self, *_args: object) -> str:
        return ""


if getattr(sys, "frozen", False):
    for _stream in ("stdin", "stdout", "stderr"):
        if getattr(sys, _stream) is None:
            setattr(sys, _stream, _NullStream())

# uvicorn / api are imported inside main() so the elevated --install-driver
# path never needs to boot (or even import) the web stack.


# Kept at module level so pywebview never serialises the Window object when it
# introspects the JS API. Exposing it as an attribute caused recursive COM
# errors ("window.native.AccessibilityObject... maximum recursion depth").
_WINDOW = None


class WindowApi:
    """Small JS bridge for the frameless window's custom title bar."""

    def minimize(self) -> None:
        if _WINDOW is not None:
            _WINDOW.minimize()

    def maximize(self) -> None:
        if _WINDOW is not None:
            _WINDOW.maximize()

    def restore(self) -> None:
        if _WINDOW is not None:
            _WINDOW.restore()

    def close(self) -> None:
        if _WINDOW is not None:
            _WINDOW.destroy()


def free_port() -> int:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def main() -> int:
    global _WINDOW
    ap = argparse.ArgumentParser()
    ap.add_argument("--dev", action="store_true", help="HTTP only, no window")
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument(
        "--install-driver",
        action="store_true",
        help="elevated silent WinUSB install; no server, no window",
    )
    ap.add_argument(
        "--driver-status", default="", help="JSON status file for --install-driver"
    )
    ap.add_argument(
        "--clean-hid",
        action="store_true",
        help="elevated cleanup of duplicate HID gamepad nodes; no server, no window",
    )
    ap.add_argument(
        "--clean-status", default="", help="JSON status file for --clean-hid"
    )
    args = ap.parse_args()

    if args.clean_hid:
        import json  # noqa: PLC0415
        from pathlib import Path  # noqa: PLC0415

        import hid_cleanup  # noqa: PLC0415

        result = hid_cleanup.clean_all()
        if args.clean_status:
            try:
                target = Path(args.clean_status)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
            except OSError:
                pass
        return 0 if result.get("ok") else 2

    if args.install_driver:
        import json  # noqa: PLC0415
        from pathlib import Path  # noqa: PLC0415

        import silent_driver  # noqa: PLC0415

        result = silent_driver.install_all()
        if args.driver_status:
            try:
                target = Path(args.driver_status)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(
                    json.dumps(result, ensure_ascii=False), encoding="utf-8"
                )
            except OSError:
                pass
        return 0 if result.get("ok") else 2

    import uvicorn  # noqa: PLC0415  (stream shim installed at import time)
    from api import app  # noqa: PLC0415

    port = args.port or free_port()
    config = uvicorn.Config(
        app, host="127.0.0.1", port=port, log_level="warning", log_config=None
    )
    server = uvicorn.Server(config)

    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    deadline = time.time() + 15
    while not server.started and time.time() < deadline:
        time.sleep(0.05)
    if not server.started:
        print("server failed to start", file=sys.stderr)
        return 1

    url = f"http://127.0.0.1:{port}"

    if args.dev:
        print(f"serving on {url}  (Ctrl+C to stop)")
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            return 0

    import webview  # imported lazily so --dev works without a GUI stack

    # QQ-style immersive window: no native title bar, only the React title bar
    # (marked with .pywebview-drag-region) is draggable.
    webview.settings['DRAG_REGION_SELECTOR'] = '.pywebview-drag-region'
    webview.settings['DRAG_REGION_DIRECT_TARGET_ONLY'] = False

    window = webview.create_window(
        "Stadia 刷机助手",
        url,
        js_api=WindowApi(),
        width=900,
        height=620,
        min_size=(760, 560),
        background_color="#07070a",
        frameless=True,
        easy_drag=False,
        shadow=True,
    )
    _WINDOW = window
    webview.start()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
