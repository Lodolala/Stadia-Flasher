"""检查 GitHub Releases 是否有更新版本（网络不可用时静默失败）。"""
from __future__ import annotations

import json
import urllib.error
import urllib.request

from version import APP_VERSION

REPO = "Lodolala/Stadia-Flasher"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
TIMEOUT = 6


def _parse(tag: str) -> tuple[int, ...]:
    digits = []
    for part in tag.lstrip("vV").split("."):
        num = "".join(ch for ch in part if ch.isdigit())
        digits.append(int(num) if num else 0)
    while len(digits) < 3:
        digits.append(0)
    return tuple(digits[:3])


def check() -> dict:
    """返回 {current, latest, url, newer}；失败时 newer=False。"""
    result = {"current": APP_VERSION, "latest": "", "url": "", "newer": False}
    try:
        req = urllib.request.Request(API)
        req.add_header("User-Agent", f"StadiaFlasher/{APP_VERSION}")
        req.add_header("Accept", "application/vnd.github+json")
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            data = json.loads(resp.read())
    except (urllib.error.URLError, OSError, ValueError, TimeoutError):
        return result

    tag = str(data.get("tag_name", "")).strip()
    if not tag:
        return result
    result["latest"] = tag.lstrip("vV")
    result["url"] = data.get("html_url", "")
    try:
        result["newer"] = _parse(tag) > _parse(APP_VERSION)
    except Exception:  # noqa: BLE001
        result["newer"] = False
    return result
