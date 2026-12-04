# -*- mode: python ; coding: utf-8 -*-
"""One-file build: front-end bundle + python backend + vendored firmware/tools."""
from pathlib import Path

HERE = Path(SPECPATH)              # flasher-app/build
APP = HERE.parent                  # flasher-app
VENDOR = HERE / "vendor"
TOOLS = HERE / "tools"
WEB = APP / "web" / "dist"

a = Analysis(
    [str(APP / "server" / "run.py")],
    pathex=[str(APP / "server")],
    binaries=[],
    datas=[
        (str(WEB), "web"),
        (str(VENDOR), "vendor"),
        (str(TOOLS), "tools"),
    ],
    hiddenimports=[
        # uvicorn resolves these by string at runtime
        "uvicorn.logging",
        "uvicorn.loops",
        "uvicorn.loops.auto",
        "uvicorn.protocols",
        "uvicorn.protocols.http",
        "uvicorn.protocols.http.auto",
        "uvicorn.protocols.websockets",
        "uvicorn.protocols.websockets.auto",
        "uvicorn.lifespan",
        "uvicorn.lifespan.on",
        # pywebview windows backend
        "webview.platforms.edgechromium",
        "webview.platforms.winforms",
        "clr_loader",
        "pythonnet",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "numpy", "pandas", "PIL", "pytest"],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="StadiaFlasher",
    icon="app-icon.ico",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
