"""Native file dialogs via comdlg32.

Why not tkinter: it is excluded from the frozen build (adds ~10 MB and a second
GUI toolkit). Why not pywebview's dialog: it must be called on the GUI thread
while an API request runs on a worker thread. GetOpenFileNameW builds its own
modal message loop and is safe to call from a worker.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes

OFN_OVERWRITEPROMPT = 0x00000002
OFN_NOCHANGEDIR = 0x00000008
OFN_PATHMUSTEXIST = 0x00000800
OFN_FILEMUSTEXIST = 0x00001000
OFN_EXPLORER = 0x00080000

MAX_PATH = 1024


class OPENFILENAMEW(ctypes.Structure):
    _fields_ = [
        ("lStructSize", wintypes.DWORD),
        ("hwndOwner", wintypes.HWND),
        ("lpstrFilter", wintypes.LPCWSTR),
        ("lpstrCustomFilter", wintypes.LPWSTR),
        ("nMaxCustFilter", wintypes.DWORD),
        ("nFilterIndex", wintypes.DWORD),
        ("lpstrFile", wintypes.LPWSTR),
        ("nMaxFile", wintypes.DWORD),
        ("lpstrFileTitle", wintypes.LPWSTR),
        ("nMaxFileTitle", wintypes.DWORD),
        ("lpstrInitialDir", wintypes.LPCWSTR),
        ("lpstrTitle", wintypes.LPCWSTR),
        ("Flags", wintypes.DWORD),
        ("nFileOffset", wintypes.WORD),
        ("nFileExtension", wintypes.WORD),
        ("lpstrDefExt", wintypes.LPCWSTR),
        ("lCustData", wintypes.LPARAM),
        ("lpfnHook", ctypes.c_void_p),
        ("lpTemplateName", wintypes.LPCWSTR),
    ]


BIN_FILTER = "固件镜像 (*.bin)\0*.bin\0所有文件 (*.*)\0*.*\0\0"


def _run(dialog, save: bool) -> str | None:
    buf = ctypes.create_unicode_buffer(MAX_PATH)
    if save and dialog[0]:
        buf.value = dialog[0]

    ofn = OPENFILENAMEW()
    ofn.lStructSize = ctypes.sizeof(OPENFILENAMEW)
    ofn.hwndOwner = None
    ofn.lpstrFilter = dialog[1]
    ofn.nFilterIndex = 1
    ofn.lpstrFile = ctypes.cast(buf, wintypes.LPWSTR)
    ofn.nMaxFile = MAX_PATH
    ofn.lpstrTitle = dialog[2]
    ofn.Flags = OFN_EXPLORER | OFN_PATHMUSTEXIST | OFN_NOCHANGEDIR
    ofn.Flags |= OFN_OVERWRITEPROMPT if save else OFN_FILEMUSTEXIST
    ofn.lpstrDefExt = "bin" if save else None

    comdlg32 = ctypes.WinDLL("comdlg32", use_last_error=True)
    fn = comdlg32.GetSaveFileNameW if save else comdlg32.GetOpenFileNameW
    fn.argtypes = [ctypes.POINTER(OPENFILENAMEW)]
    fn.restype = wintypes.BOOL

    ok = fn(ctypes.byref(ofn))
    if not ok:
        return None
    return buf.value or None


def ask_save(default_name: str, title: str = "保存备份镜像") -> str | None:
    return _run((default_name, BIN_FILTER, title), save=True)


def ask_open(title: str = "选择要刷入的镜像") -> str | None:
    return _run(("", BIN_FILTER, title), save=False)
