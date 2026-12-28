"""Shared theme tokens, cached fonts, label mappings, and widget helpers for Windows UI."""
from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import customtkinter as ctk

from core.models import ActionType, BurstTriggerMode, MouseButton

# Compact Gaming Widget Cyber-Minimalist Palette (v1.4.3)
BG_MAIN = "#090D16"
BG_CARD = "#111827"
BG_INPUT = "#0B1120"
BORDER_SUBTLE = "#1E293B"
BORDER_INPUT = "#334155"

ACCENT_CYAN = "#06B6D4"
ACCENT_CYAN_HOVER = "#22D3EE"
ACCENT_AMBER = "#F59E0B"
ACCENT_AMBER_HOVER = "#FBBF24"
ACCENT_RED = "#EF4444"
ACCENT_RED_HOVER = "#F87171"
ACCENT_GREEN = "#22C55E"

BTN_SURFACE = "#1E293B"
BTN_SURFACE_HOVER = "#334155"
TEXT_PRIMARY = "#F8FAFC"
TEXT_SECONDARY = "#CBD5E1"
TEXT_MUTED = "#94A3B8"
CARD_RADIUS = 10
CTRL_HEIGHT = 28

# Tab names (Compact Gaming Widget)
TAB_BURST = "⚡ Burst"
TAB_SINGLE = "🖱 Single"
TAB_MULTI = "🎯 Multi"
TAB_PIXEL = "🎨 Màu"
TAB_SETTINGS = "⚙ Cài đặt"
ALL_TABS = [TAB_BURST, TAB_SINGLE, TAB_MULTI, TAB_PIXEL, TAB_SETTINGS]

# Human-friendly Vietnamese display labels <-> Canonical Enum values
MOUSE_BTN_TO_VI: Dict[str, str] = {
    MouseButton.LEFT.value: "Chuột trái",
    MouseButton.RIGHT.value: "Chuột phải",
    MouseButton.MIDDLE.value: "Chuột giữa",
}
VI_TO_MOUSE_BTN: Dict[str, str] = {v: k for k, v in MOUSE_BTN_TO_VI.items()}

ACTION_TO_VI: Dict[str, str] = {
    ActionType.SINGLE_CLICK.value: "Click đơn",
    ActionType.DOUBLE_CLICK.value: "Click đôi",
    ActionType.LONG_PRESS.value: "Giữ (Long Press)",
    ActionType.SWIPE.value: "Kéo thả (Swipe)",
    ActionType.KEY_PRESS.value: "Bấm phím",
    ActionType.SCROLL_UP.value: "Cuộn lên",
    ActionType.SCROLL_DOWN.value: "Cuộn xuống",
}
VI_TO_ACTION: Dict[str, str] = {v: k for k, v in ACTION_TO_VI.items()}

SINGLE_ACTION_LABELS = [
    ACTION_TO_VI[ActionType.SINGLE_CLICK.value],
    ACTION_TO_VI[ActionType.DOUBLE_CLICK.value],
    ACTION_TO_VI[ActionType.LONG_PRESS.value],
]
BURST_ACTION_LABELS = [
    ACTION_TO_VI[ActionType.SINGLE_CLICK.value],
    ACTION_TO_VI[ActionType.DOUBLE_CLICK.value],
]
ALL_ACTION_LABELS = [ACTION_TO_VI[a.value] for a in ActionType]
MOUSE_BTN_LABELS = [MOUSE_BTN_TO_VI[b.value] for b in MouseButton]

BURST_TRIGGER_TO_VI: Dict[str, str] = {
    BurstTriggerMode.PRESS_AND_BURST.value: "Bấm 1 lần → Xả N",
    BurstTriggerMode.HOLD_TO_AUTO.value: "Giữ chạy / Thả dừng",
}
VI_TO_BURST_TRIGGER: Dict[str, str] = {v: k for k, v in BURST_TRIGGER_TO_VI.items()}
BURST_TRIGGER_LABELS = list(BURST_TRIGGER_TO_VI.values())

_FONT_CACHE: Dict[Tuple[str, int, str], ctk.CTkFont] = {}


def get_font(family: str = "Segoe UI", size: int = 11, weight: str = "normal") -> ctk.CTkFont:
    """Return a cached CTkFont instance to avoid allocating duplicate Tk font objects."""
    key = (family, int(size), weight)
    font = _FONT_CACHE.get(key)
    if font is None:
        font = ctk.CTkFont(family=family, size=size, weight=weight)
        _FONT_CACHE[key] = font
    return font


def clear_font_cache() -> None:
    _FONT_CACHE.clear()


def resolve_asset_path(filename: str) -> Optional[Path]:
    """Locate bundled asset in both PyInstaller (--onedir) and development runs."""
    candidates: List[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "assets" / filename)
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        candidates.append(exe_dir / "assets" / filename)
        candidates.append(exe_dir / "_internal" / "assets" / filename)
    candidates.append(Path(__file__).resolve().parent.parent / "assets" / filename)
    for path in candidates:
        if path.exists():
            return path
    return None


def load_tray_icon_image():
    """Lazily import Pillow only when minimizing to the system tray."""
    try:
        from PIL import Image, ImageDraw
    except Exception:  # pragma: no cover
        return None
    png_path = resolve_asset_path("app_icon.png")
    if png_path is not None:
        try:
            return Image.open(png_path).convert("RGBA").resize((64, 64))
        except Exception:
            pass
    img = Image.new("RGBA", (64, 64), (9, 13, 22, 255))
    draw = ImageDraw.Draw(img)
    draw.ellipse((8, 8, 56, 56), outline=(6, 182, 212, 255), width=4)
    draw.polygon([(35, 10), (20, 34), (31, 34), (27, 54), (44, 28), (33, 28)], fill=(245, 158, 11, 255))
    return img


def setup_ui_logger(log_dir: Path) -> logging.Logger:
    logger = logging.getLogger("autoclicker.ui")
    logger.setLevel(logging.ERROR)
    logger.propagate = False
    if logger.handlers:
        return logger
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(
            log_dir / "ui_errors.log",
            maxBytes=512 * 1024,
            backupCount=2,
            encoding="utf-8",
        )
        handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
        logger.addHandler(handler)
    except Exception:
        pass
    return logger


def make_entry(parent, width: int = 110, placeholder_text: str = "", height: int = CTRL_HEIGHT) -> ctk.CTkEntry:
    return ctk.CTkEntry(
        parent,
        width=width,
        height=height,
        corner_radius=8,
        fg_color=BG_INPUT,
        border_width=1,
        border_color=BORDER_INPUT,
        text_color=TEXT_PRIMARY,
        placeholder_text=placeholder_text,
        placeholder_text_color=TEXT_MUTED,
        font=get_font("Segoe UI", 12),
    )


def make_option_menu(
    parent,
    values: List[str],
    width: int = 130,
    height: int = CTRL_HEIGHT,
    font_size: int = 12,
    command=None,
) -> ctk.CTkOptionMenu:
    return ctk.CTkOptionMenu(
        parent,
        values=values,
        width=width,
        height=height,
        corner_radius=8,
        fg_color=BG_INPUT,
        button_color=BTN_SURFACE,
        button_hover_color=BTN_SURFACE_HOVER,
        dropdown_fg_color=BG_CARD,
        dropdown_hover_color=BTN_SURFACE,
        text_color=TEXT_PRIMARY,
        font=get_font("Segoe UI", font_size),
        command=command,
    )


def make_field_label(parent, text: str) -> ctk.CTkLabel:
    return ctk.CTkLabel(
        parent,
        text=text,
        text_color=TEXT_MUTED,
        font=get_font("Segoe UI", 11, "bold"),
        anchor="w",
    )


def set_entry(entry: ctk.CTkEntry, text: str) -> None:
    entry.delete(0, "end")
    entry.insert(0, text)
