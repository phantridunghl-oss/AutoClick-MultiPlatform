from __future__ import annotations

import json
import re
import urllib.request
import webbrowser
from typing import Tuple

APP_VERSION = "1.4.2"
GITHUB_REPO = "phantridunghl-oss/AutoClick-MultiPlatform"
LATEST_RELEASE_API = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
RELEASES_PAGE_URL = f"https://github.com/{GITHUB_REPO}/releases/latest"


def parse_version(tag: str) -> Tuple[int, ...]:
    cleaned = str(tag or "").strip().lstrip("vV")
    nums = [int(p) for p in re.findall(r"\d+", cleaned)]
    return tuple(nums) if nums else (0,)


def is_newer_version(latest_tag: str, current_version: str = APP_VERSION) -> bool:
    latest = parse_version(latest_tag)
    current = parse_version(current_version)
    max_len = max(len(latest), len(current))
    latest_padded = latest + (0,) * (max_len - len(latest))
    current_padded = current + (0,) * (max_len - len(current))
    return latest_padded > current_padded


def check_latest_release(current_version: str = APP_VERSION, timeout: float = 8.0) -> dict:
    req = urllib.request.Request(
        LATEST_RELEASE_API,
        headers={
            "User-Agent": f"AutoClickerPro-Win/{current_version}",
            "Accept": "application/vnd.github+json",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    tag_name = str(data.get("tag_name", "")).strip()
    html_url = str(data.get("html_url", "")).strip() or RELEASES_PAGE_URL
    assets = data.get("assets", []) or []

    download_url = ""
    for asset in assets:
        name = str(asset.get("name", ""))
        if name.lower() == "autoclicker-win-portable.zip":
            download_url = str(asset.get("browser_download_url", ""))
            break
    if not download_url:
        for asset in assets:
            name = str(asset.get("name", ""))
            if name.lower().endswith(".zip"):
                download_url = str(asset.get("browser_download_url", ""))
                break
    if not download_url:
        for asset in assets:
            name = str(asset.get("name", ""))
            if name.lower().endswith(".exe"):
                download_url = str(asset.get("browser_download_url", ""))
                break

    return {
        "has_update": bool(tag_name and is_newer_version(tag_name, current_version)),
        "tag_name": tag_name,
        "download_url": download_url,
        "html_url": html_url,
    }


def open_release_page(url: str = "") -> str:
    """Open the GitHub release page in the default browser."""
    target = (url or "").strip() or RELEASES_PAGE_URL
    webbrowser.open(target, new=2)
    return target
