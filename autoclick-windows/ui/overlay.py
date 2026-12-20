from __future__ import annotations

import ctypes
import sys
import tkinter as tk
from typing import List

from core.models import TargetPoint

IS_WINDOWS = sys.platform == "win32"

GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_NOACTIVATE = 0x08000000
WS_EX_TOOLWINDOW = 0x00000080

MARKER_SIZE = 44
CHROMA_KEY = "#010203"


def _apply_click_through(window: tk.Toplevel) -> None:
    """Apply Win32 WS_EX_TRANSPARENT | WS_EX_LAYERED so all mouse clicks pass straight through."""
    if not IS_WINDOWS:
        return
    try:
        window.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(window.winfo_id())
        if not hwnd:
            hwnd = window.winfo_id()
        style = ctypes.windll.user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        new_style = style | WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW
        ctypes.windll.user32.SetWindowLongW(hwnd, GWL_EXSTYLE, new_style)
    except Exception:
        pass


class TargetOverlayManager:
    """Manages click-through, auto-fading cyber double-ring target overlays on Windows."""

    IDLE_ALPHA = 0.80
    RUNNING_ALPHA = 0.28

    def __init__(self, root: tk.Misc) -> None:
        self._root = root
        self._windows: List[tk.Toplevel] = []

    def clear(self) -> None:
        for win in self._windows:
            try:
                win.destroy()
            except Exception:
                pass
        self._windows.clear()

    def sync(self, targets: List[TargetPoint], visible: bool, running: bool) -> None:
        self.clear()
        if not visible or not targets:
            return

        alpha = self.RUNNING_ALPHA if running else self.IDLE_ALPHA
        half = MARKER_SIZE // 2

        for idx, pt in enumerate(targets, start=1):
            try:
                win = tk.Toplevel(self._root)
                win.overrideredirect(True)
                win.attributes("-topmost", True)
                win.attributes("-alpha", alpha)
                win.configure(bg=CHROMA_KEY)
                if IS_WINDOWS:
                    win.attributes("-transparentcolor", CHROMA_KEY)

                x = max(0, int(pt.x) - half)
                y = max(0, int(pt.y) - half)
                win.geometry(f"{MARKER_SIZE}x{MARKER_SIZE}+{x}+{y}")

                canvas = tk.Canvas(
                    win,
                    width=MARKER_SIZE,
                    height=MARKER_SIZE,
                    bg=CHROMA_KEY,
                    highlightthickness=0,
                    bd=0,
                )
                canvas.pack(fill="both", expand=True)

                # Outer glowing cyan ring
                outer_color = "#06B6D4" if not running else "#F8FAFC"
                canvas.create_oval(
                    2,
                    2,
                    MARKER_SIZE - 2,
                    MARKER_SIZE - 2,
                    fill="",
                    outline=outer_color,
                    width=2.0,
                )
                # Inner dark core ring
                canvas.create_oval(
                    7,
                    7,
                    MARKER_SIZE - 7,
                    MARKER_SIZE - 7,
                    fill="#0F172A",
                    outline="#334155",
                    width=1.0,
                )
                canvas.create_text(
                    half,
                    half,
                    text=str(idx),
                    fill="#F8FAFC",
                    font=("Segoe UI", 11, "bold"),
                )

                _apply_click_through(win)
                self._windows.append(win)
            except Exception:
                continue

    def set_running(self, running: bool) -> None:
        alpha = self.RUNNING_ALPHA if running else self.IDLE_ALPHA
        for win in self._windows:
            try:
                win.attributes("-alpha", alpha)
            except Exception:
                pass
