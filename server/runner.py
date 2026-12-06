"""Run the vendored stadiatool scripts inside this process.

Why not subprocess: after PyInstaller packaging there is no python.exe — the only
executable is StadiaFlasher.exe itself, so `[sys.executable, "stadiatool.py", ...]`
re-launches the GUI and argparse rejects the extra arguments.

The scripts are written as __main__ programs (top-level code reads sys.argv and
touches the USB device), so we run them with runpy under a lock, redirecting
stdout. `map_flash.py` also resolves a relative `data/...` path, hence the
temporary chdir.
"""
from __future__ import annotations

import contextlib
import io
import os
import runpy
import sys
import threading
import traceback
from pathlib import Path

_lock = threading.Lock()


@contextlib.contextmanager
def _redirect_stdin(stream: io.StringIO):
    """contextlib has redirect_stdout/err but no redirect_stdin."""
    old = sys.stdin
    sys.stdin = stream
    try:
        yield
    finally:
        sys.stdin = old


_PACKAGES_TO_RESET = ("usb", "libusb_package")
_MODULES_TO_RESET = (
    "flashloader",
    "sdp",
    "oem",
    "utils",
    "hid",
    "probe_read",
    "fast_read",
    "flash_read",
)


def _reset_modules() -> None:
    """Drop the USB stack and tool modules so the next script starts clean.

    A child process would get fresh module state for free. Running in-process,
    ``libusb`` keeps device/context caches that make the following script read
    short packets ("unpack requires a buffer of 4 bytes").

    The whole ``usb`` package has to go: leaving it half-imported breaks
    ``usb.libloader`` on the next ``import usb.backend.libusb1``.
    """
    for name in list(sys.modules):
        if name in _MODULES_TO_RESET:
            sys.modules.pop(name, None)
            continue
        if any(name == pkg or name.startswith(pkg + ".") for pkg in _PACKAGES_TO_RESET):
            sys.modules.pop(name, None)


def _release_usb() -> None:
    """Dispose libusb handles before the modules are dropped."""
    try:
        import usb.core  # noqa: PLC0415
        import usb.util  # noqa: PLC0415

        for dev in usb.core.find(find_all=True):
            try:
                usb.util.dispose_resources(dev)
            except Exception:
                pass
    except Exception:
        pass


def run_script(
    script: Path,
    args: list[str],
    stdin_text: str | None = None,
    env: dict[str, str] | None = None,
) -> tuple[int, str]:
    """Execute a script in-process. Returns (exit_code, captured_output).

    ``stdin_text`` is needed for nxp-sdp-overrun's irreversible ``REOPEN``
    confirmation; the packaged app has no interactive console.
    """
    script = script.resolve()
    if not script.exists():
        return 1, f"脚本不存在：{script}"

    buf = io.StringIO()
    code = 0

    with _lock:
        old_argv = sys.argv
        old_cwd = os.getcwd()
        old_path = list(sys.path)
        old_env = {k: os.environ.get(k) for k in (env or {})}
        for key, value in (env or {}).items():
            os.environ[key] = value
        _release_usb()
        _reset_modules()
        try:
            sys.path.insert(0, str(script.parent))
            sys.argv = [str(script), *args]
            os.chdir(script.parent)
            with (
                contextlib.redirect_stdout(buf),
                contextlib.redirect_stderr(buf),
                _redirect_stdin(io.StringIO(stdin_text or "")),
            ):
                runpy.run_path(str(script), run_name="__main__")
        except SystemExit as exc:
            code = int(exc.code) if isinstance(exc.code, int) else (0 if exc.code is None else 1)
        except Exception:  # noqa: BLE001
            code = 1
            buf.write(traceback.format_exc())
        finally:
            sys.argv = old_argv
            sys.path = old_path
            os.chdir(old_cwd)
            for key, value in old_env.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value
            _release_usb()
            _reset_modules()

    return code, buf.getvalue()
