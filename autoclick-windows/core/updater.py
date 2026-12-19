from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.request
import webbrowser
from pathlib import Path
from typing import Callable, Optional, Tuple

APP_VERSION = "1.2.3"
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


def download_and_launch_update(
    download_url: str,
    on_progress: Optional[Callable[[int], None]] = None,
) -> Tuple[bool, str]:
    tmp_dir = Path(tempfile.gettempdir())
    tmp_exe = tmp_dir / "AutoClicker-Win-update.exe"

    req = urllib.request.Request(
        download_url,
        headers={"User-Agent": f"AutoClickerPro-Win/{APP_VERSION}"},
    )
    with urllib.request.urlopen(req, timeout=60.0) as resp:
        total = int(resp.headers.get("Content-Length") or 0)
        downloaded = 0
        with tmp_exe.open("wb") as out:
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                out.write(chunk)
                downloaded += len(chunk)
                if on_progress and total > 0:
                    on_progress(min(100, int(downloaded * 100 / total)))

    if getattr(sys, "frozen", False) and sys.platform == "win32":
        current_exe = Path(sys.executable)
        pid = os.getpid()
        bat_path = tmp_dir / "autoclick_self_update.bat"
        bat_content = (
            "@echo off\r\n"
            f":waitloop\r\n"
            f'tasklist /FI "PID eq {pid}" 2>NUL | find "{pid}" >NUL\r\n'
            "if not errorlevel 1 (\r\n"
            "  timeout /t 1 /nobreak >NUL\r\n"
            "  goto waitloop\r\n"
            ")\r\n"
            f'copy /y "{tmp_exe}" "{current_exe}" >NUL\r\n'
            f'del /f /q "{tmp_exe}" >NUL 2>&1\r\n'
            f'start "" "{current_exe}"\r\n'
            'del "%~f0" >NUL 2>&1\r\n'
        )
        bat_path.write_text(bat_content, encoding="utf-8")
        subprocess.Popen(
            ["cmd.exe", "/c", str(bat_path)],
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return True, "restarting"

    return False, f"Đã tải bản mới tại: {tmp_exe}"
