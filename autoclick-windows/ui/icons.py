"""Cached 4x supersampled stroke-vector icons rendered with Pillow for Windows UI."""
from __future__ import annotations

import math
from typing import Any, Dict, Optional, Tuple

_ICON_CACHE: Dict[Tuple[str, str, int], Any] = {}


def _hex_to_rgba(color: str, alpha: int = 255) -> Tuple[int, int, int, int]:
    c = color.strip().lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    if len(c) != 6:
        return (248, 250, 252, alpha)
    return (int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16), alpha)


def _draw_icon(draw, name: str, s: int, color: Tuple[int, int, int, int]) -> None:
    """Draw a clean 24x24-proportioned vector icon onto a supersampled RGBA canvas."""
    k = s / 24.0
    w = max(2, int(round(2.0 * k)))
    wt = max(2, int(round(1.8 * k)))

    def p(x: float, y: float) -> Tuple[float, float]:
        return (x * k, y * k)

    def line(x1: float, y1: float, x2: float, y2: float, width: int = w) -> None:
        draw.line([p(x1, y1), p(x2, y2)], fill=color, width=width, joint="curve")

    def polyline(pts, width: int = w, closed: bool = False) -> None:
        scaled = [p(x, y) for x, y in pts]
        if closed:
            scaled.append(scaled[0])
        draw.line(scaled, fill=color, width=width, joint="curve")

    def poly(pts) -> None:
        draw.polygon([p(x, y) for x, y in pts], fill=color)

    if name == "bolt":
        poly([(13, 2), (4, 13.5), (11, 13.5), (10, 22), (20, 10.5), (13, 10.5)])
    elif name == "play":
        poly([(7, 4.5), (19.5, 12), (7, 19.5)])
    elif name == "stop":
        draw.rounded_rectangle([p(6, 6), p(18, 18)], radius=int(2.2 * k), fill=color)
    elif name == "record":
        draw.ellipse([p(4.5, 4.5), p(19.5, 19.5)], outline=color, width=wt)
        draw.ellipse([p(8.5, 8.5), p(15.5, 15.5)], fill=color)
    elif name == "cursor":
        poly([(5.5, 3.5), (18.5, 12.2), (12.6, 13.3), (10.5, 19.5)])
    elif name == "target":
        draw.ellipse([p(4, 4), p(20, 20)], outline=color, width=wt)
        draw.ellipse([p(8.5, 8.5), p(15.5, 15.5)], outline=color, width=wt)
        draw.ellipse([p(10.8, 10.8), p(13.2, 13.2)], fill=color)
        line(12, 2, 12, 5.5, wt)
        line(12, 18.5, 12, 22, wt)
        line(2, 12, 5.5, 12, wt)
        line(18.5, 12, 22, 12, wt)
    elif name == "eyedropper":
        polyline([(4, 20), (6.5, 15), (14, 7.5), (16.5, 10), (9, 17.5), (4, 20)], width=wt)
        line(12.5, 6, 18, 11.5, wt)
        poly([(14.5, 5.5), (17.2, 2.8), (21.2, 6.8), (18.5, 9.5)])
    elif name == "settings":
        cx, cy = 12.0, 12.0
        for i in range(8):
            ang = i * math.pi / 4.0
            x1 = cx + 6.8 * math.cos(ang)
            y1 = cy + 6.8 * math.sin(ang)
            x2 = cx + 9.4 * math.cos(ang)
            y2 = cy + 9.4 * math.sin(ang)
            line(x1, y1, x2, y2, max(2, int(round(2.6 * k))))
        draw.ellipse([p(6.2, 6.2), p(17.8, 17.8)], outline=color, width=wt)
        draw.ellipse([p(9.5, 9.5), p(14.5, 14.5)], outline=color, width=wt)
    elif name == "pin":
        poly([(9, 3.5), (15, 3.5), (14, 9), (17.5, 12.5), (17.5, 14), (6.5, 14), (6.5, 12.5), (10, 9)])
        line(12, 14, 12, 21, wt)
    elif name == "minimize":
        line(5, 12, 19, 12, w)
    elif name == "expand":
        polyline([(4, 9), (4, 4), (9, 4)], wt)
        polyline([(15, 4), (20, 4), (20, 9)], wt)
        polyline([(20, 15), (20, 20), (15, 20)], wt)
        polyline([(9, 20), (4, 20), (4, 15)], wt)
    elif name == "refresh":
        draw.arc([p(4.5, 4.5), p(19.5, 19.5)], start=35, end=315, fill=color, width=wt)
        poly([(16.5, 3.2), (20.8, 6.8), (15.5, 8.6)])
    elif name == "plus":
        line(12, 5, 12, 19, w)
        line(5, 12, 19, 12, w)
    elif name == "minus":
        line(5, 12, 19, 12, w)
    elif name == "trash":
        line(4.5, 6.5, 19.5, 6.5, wt)
        polyline([(9, 6.5), (9.5, 4), (14.5, 4), (15, 6.5)], wt)
        polyline([(6.5, 6.5), (7.5, 19.5), (16.5, 19.5), (17.5, 6.5)], wt)
        line(10.2, 10, 10.5, 16, wt)
        line(13.8, 10, 13.5, 16, wt)
    elif name == "save":
        polyline([(5, 4), (16.5, 4), (20, 7.5), (20, 20), (4, 20), (4, 4), (5, 4)], wt)
        polyline([(8, 4), (8, 9.5), (15, 9.5), (15, 4)], wt)
        draw.rectangle([p(7.5, 13.5), p(16.5, 19.5)], outline=color, width=wt)
    elif name == "folder":
        polyline([(3.5, 7), (3.5, 19), (20.5, 19), (20.5, 8), (12, 8), (10, 5.5), (3.5, 5.5), (3.5, 7)], wt)
    elif name == "chevron_down":
        polyline([(6, 9), (12, 15), (18, 9)], w)
    elif name == "chevron_up":
        polyline([(6, 15), (12, 9), (18, 15)], w)
    elif name == "arrow_up":
        line(12, 19, 12, 5.5, w)
        polyline([(7, 10.5), (12, 5.5), (17, 10.5)], w)
    elif name == "arrow_down":
        line(12, 5, 12, 18.5, w)
        polyline([(7, 13.5), (12, 18.5), (17, 13.5)], w)
    elif name == "sliders":
        line(4, 7, 20, 7, wt)
        line(4, 12, 20, 12, wt)
        line(4, 17, 20, 17, wt)
        draw.ellipse([p(7, 4.8), p(11.4, 9.2)], fill=color)
        draw.ellipse([p(13.2, 9.8), p(17.6, 14.2)], fill=color)
        draw.ellipse([p(8.5, 14.8), p(12.9, 19.2)], fill=color)
    elif name == "check":
        polyline([(4.5, 12.5), (9.5, 17.5), (19.5, 6.5)], w)
    elif name == "warning":
        polyline([(12, 3.5), (21, 19.5), (3, 19.5)], wt, closed=True)
        line(12, 9.5, 12, 14, wt)
        draw.ellipse([p(11, 16), p(13, 18)], fill=color)
    elif name == "error":
        draw.ellipse([p(3.5, 3.5), p(20.5, 20.5)], outline=color, width=wt)
        line(8.8, 8.8, 15.2, 15.2, wt)
        line(15.2, 8.8, 8.8, 15.2, wt)
    elif name == "lock":
        draw.rounded_rectangle([p(5.5, 10.5), p(18.5, 20)], radius=int(2 * k), outline=color, width=wt)
        draw.arc([p(8, 4.5), p(16, 13.5)], start=180, end=360, fill=color, width=wt)
        line(8, 9, 8, 10.8, wt)
        line(16, 9, 16, 10.8, wt)
    elif name == "unlock":
        draw.rounded_rectangle([p(5.5, 10.5), p(18.5, 20)], radius=int(2 * k), outline=color, width=wt)
        draw.arc([p(8, 3.8), p(16, 12.5)], start=190, end=360, fill=color, width=wt)
        line(16, 8, 16, 10.8, wt)
    elif name == "edit":
        polyline([(4.5, 19.5), (5.8, 14.5), (15.8, 4.5), (19.5, 8.2), (9.5, 18.2), (4.5, 19.5)], wt)
        line(13.8, 6.5, 17.5, 10.2, wt)
    else:
        draw.ellipse([p(6, 6), p(18, 18)], outline=color, width=wt)


def get_icon(name: str, color: str = "#F8FAFC", size: int = 16):
    """Return a cached CTkImage vector icon, or None if Pillow/CTkImage is unavailable."""
    key = (name, color.lower(), int(size))
    if key in _ICON_CACHE:
        return _ICON_CACHE[key]
    try:
        from PIL import Image, ImageDraw
        import customtkinter as ctk

        if not hasattr(ctk, "CTkImage"):
            return None
        scale = 4
        px = max(12, int(size)) * scale
        img = Image.new("RGBA", (px, px), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        _draw_icon(draw, name, px, _hex_to_rgba(color))
        resample = getattr(getattr(Image, "Resampling", Image), "LANCZOS", Image.BICUBIC)
        small = img.resize((int(size), int(size)), resample)
        ctk_img = ctk.CTkImage(light_image=small, dark_image=small, size=(int(size), int(size)))
        _ICON_CACHE[key] = ctk_img
        return ctk_img
    except Exception:
        return None


def clear_icon_cache() -> None:
    _ICON_CACHE.clear()
