"""Shared theme tokens (loaded from design_tokens.json), cached fonts, and widget helpers."""
from __future__ import annotations

import json
import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import customtkinter as ctk

from core.models import ActionType, BurstTriggerMode, MouseButton

# Canonical fallback matching root design_tokens.json (used in frozen PyInstaller builds)
_DEFAULT_TOKENS: Dict[str, Any] = {
    "version": "1.5.0",
    "colors": {
        "bg_base": "#090D16",
        "bg_surface": "#111827",
        "bg_elevated": "#182235",
        "bg_input": "#0B1120",
        "border_subtle": "#1E293B",
        "border_input": "#334155",
        "accent_primary": "#06B6D4",
        "accent_primary_hover": "#22D3EE",
        "accent_primary_text": "#062129",
        "status_running": "#22C55E",
        "status_running_bg": "#0B2F1D",
        "status_stopped": "#EF4444",
        "status_stopped_hover": "#F87171",
        "status_stopped_bg": "#3B1219",
        "status_warning": "#F59E0B",
        "status_warning_hover": "#FBBF24",
        "status_warning_bg": "#3A2807",
        "text_primary": "#F8FAFC",
        "text_secondary": "#CBD5E1",
        "text_muted": "#94A3B8",
    },
    "spacing": {"xs": 4, "sm": 8, "md": 12, "lg": 16},
    "radius": {"sm": 8, "md": 12, "lg": 16, "pill": 999},
    "typography": {"caption": 11, "body": 12, "subtitle": 13, "title": 16, "hero": 18},
    "touch": {"android_min_dp": 48, "windows_control_height": 32},
    "animation": {"short_ms": 170, "snap_ms": 180, "running_bar_dim_alpha": 0.35},
}


def _load_design_tokens() -> Dict[str, Any]:
    candidates: List[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "design_tokens.json")
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        candidates.append(exe_dir / "design_tokens.json")
        candidates.append(exe_dir / "_internal" / "design_tokens.json")
    candidates.append(Path(__file__).resolve().parent.parent.parent / "design_tokens.json")
    for path in candidates:
        if path.exists():
            try:
                loaded = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict) and "colors" in loaded:
                    return loaded
            except Exception:
                pass
    return _DEFAULT_TOKENS


TOKENS: Dict[str, Any] = _load_design_tokens()
COLORS: Dict[str, str] = {**_DEFAULT_TOKENS["colors"], **TOKENS.get("colors", {})}
SPACING: Dict[str, int] = {**_DEFAULT_TOKENS["spacing"], **TOKENS.get("spacing", {})}
RADIUS: Dict[str, int] = {**_DEFAULT_TOKENS["radius"], **TOKENS.get("radius", {})}
TYPOGRAPHY: Dict[str, int] = {**_DEFAULT_TOKENS["typography"], **TOKENS.get("typography", {})}
TOUCH: Dict[str, int] = {**_DEFAULT_TOKENS["touch"], **TOKENS.get("touch", {})}
ANIMATION: Dict[str, Any] = {**_DEFAULT_TOKENS["animation"], **TOKENS.get("animation", {})}

# Shared Control-Panel Palette (v1.5.0)
BG_MAIN = COLORS["bg_base"]
BG_CARD = COLORS["bg_surface"]
BG_ELEVATED = COLORS["bg_elevated"]
BG_INPUT = COLORS["bg_input"]
BORDER_SUBTLE = COLORS["border_subtle"]
BORDER_INPUT = COLORS["border_input"]

ACCENT_CYAN = COLORS["accent_primary"]
ACCENT_CYAN_HOVER = COLORS["accent_primary_hover"]
ACCENT_CYAN_TEXT = COLORS["accent_primary_text"]
ACCENT_AMBER = COLORS["status_warning"]
ACCENT_AMBER_HOVER = COLORS["status_warning_hover"]
ACCENT_AMBER_BG = COLORS["status_warning_bg"]
ACCENT_RED = COLORS["status_stopped"]
ACCENT_RED_HOVER = COLORS["status_stopped_hover"]
ACCENT_RED_BG = COLORS["status_stopped_bg"]
ACCENT_GREEN = COLORS["status_running"]
ACCENT_GREEN_BG = COLORS["status_running_bg"]

BTN_SURFACE = COLORS["border_subtle"]
BTN_SURFACE_HOVER = COLORS["border_input"]
TEXT_PRIMARY = COLORS["text_primary"]
TEXT_SECONDARY = COLORS["text_secondary"]
TEXT_MUTED = COLORS["text_muted"]

CARD_RADIUS = RADIUS["md"]
CTRL_HEIGHT = TOUCH["windows_control_height"]

# Tab names (clean, zero emoji)
TAB_BURST = "Burst"
TAB_SINGLE = "Đơn"
TAB_MULTI = "Đa điểm"
TAB_PIXEL = "Màu"
TAB_SETTINGS = "Cài đặt"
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


def get_font(family: str = "Segoe UI", size: int = 12, weight: str = "normal") -> ctk.CTkFont:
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
        corner_radius=RADIUS["sm"],
        fg_color=BG_INPUT,
        border_width=1,
        border_color=BORDER_INPUT,
        text_color=TEXT_PRIMARY,
        placeholder_text=placeholder_text,
        placeholder_text_color=TEXT_MUTED,
        font=get_font("Segoe UI", TYPOGRAPHY["body"]),
    )


def make_option_menu(
    parent,
    values: List[str],
    width: int = 130,
    height: int = CTRL_HEIGHT,
    font_size: int = TYPOGRAPHY["body"],
    command=None,
) -> ctk.CTkOptionMenu:
    return ctk.CTkOptionMenu(
        parent,
        values=values,
        width=width,
        height=height,
        corner_radius=RADIUS["sm"],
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
        font=get_font("Segoe UI", TYPOGRAPHY["caption"], "bold"),
        anchor="w",
    )


def make_section_label(parent, text: str) -> ctk.CTkLabel:
    return ctk.CTkLabel(
        parent,
        text=text,
        text_color=TEXT_SECONDARY,
        font=get_font("Segoe UI", TYPOGRAPHY["subtitle"], "bold"),
        anchor="w",
    )


def set_entry(entry: ctk.CTkEntry, text: str) -> None:
    entry.delete(0, "end")
    entry.insert(0, text)
