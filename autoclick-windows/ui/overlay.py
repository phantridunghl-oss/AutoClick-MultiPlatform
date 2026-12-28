from __future__ import annotations

import ctypes
import sys
import tkinter as tk
from typing import List, Optional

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
        self._last_key: Optional[tuple] = None
        self._last_running: Optional[bool] = None

    def clear(self) -> None:
        for win in self._windows:
            try:
                win.destroy()
            except Exception:
                pass
        self._windows.clear()
        self._last_key = None
        self._last_running = None

    def sync(self, targets: List[TargetPoint], visible: bool, running: bool) -> None:
        if not visible or not targets:
            if self._windows:
                self.clear()
            else:
                self._last_key = (False, ())
                self._last_running = running
            return

        key = (True, tuple((int(t.x), int(t.y)) for t in targets))
        if (
            self._last_key == key
            and len(self._windows) == len(targets)
            and all(win.winfo_exists() for win in self._windows)
        ):
            if self._last_running != running:
                self.set_running(running)
            return

        self.clear()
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
                    width=2.2,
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
        self._last_key = key
        self._last_running = running

    def set_running(self, running: bool) -> None:
        alpha = self.RUNNING_ALPHA if running else self.IDLE_ALPHA
        for win in self._windows:
            try:
                win.attributes("-alpha", alpha)
            except Exception:
                pass
        self._last_running = running


class CountdownOverlay:
    """Click-through large centered countdown overlay (0-60s) before auto-clicking begins."""

    SIZE = 156

    def __init__(self, root: tk.Misc) -> None:
        self._root = root
        self._win: Optional[tk.Toplevel] = None
        self._canvas: Optional[tk.Canvas] = None
        self._text_id: Optional[int] = None

    def show_number(self, seconds_left: int) -> None:
        if seconds_left <= 0:
            self.hide()
            return
        if self._win is None or not self._win.winfo_exists():
            win = tk.Toplevel(self._root)
            win.overrideredirect(True)
            win.attributes("-topmost", True)
            win.attributes("-alpha", 0.92)
            win.configure(bg=CHROMA_KEY)
            if IS_WINDOWS:
                win.attributes("-transparentcolor", CHROMA_KEY)

            sw = win.winfo_screenwidth()
            sh = win.winfo_screenheight()
            x = max(0, (sw - self.SIZE) // 2)
            y = max(0, (sh - self.SIZE) // 2)
            win.geometry(f"{self.SIZE}x{self.SIZE}+{x}+{y}")

            canvas = tk.Canvas(
                win,
                width=self.SIZE,
                height=self.SIZE,
                bg=CHROMA_KEY,
                highlightthickness=0,
                bd=0,
            )
            canvas.pack(fill="both", expand=True)
            canvas.create_oval(
                6,
                6,
                self.SIZE - 6,
                self.SIZE - 6,
                fill="#090D16",
                outline="#06B6D4",
                width=4,
            )
            canvas.create_oval(
                14,
                14,
                self.SIZE - 14,
                self.SIZE - 14,
                fill="#0F172A",
                outline="#1E293B",
                width=2,
            )
            text_id = canvas.create_text(
                self.SIZE // 2,
                self.SIZE // 2,
                text=str(seconds_left),
                fill="#F59E0B",
                font=("Segoe UI", 52, "bold"),
            )
            _apply_click_through(win)
            self._win = win
            self._canvas = canvas
            self._text_id = text_id
        else:
            if self._canvas is not None and self._text_id is not None:
                self._canvas.itemconfigure(self._text_id, text=str(seconds_left))

    def hide(self) -> None:
        if self._win is not None:
            try:
                self._win.destroy()
            except Exception:
                pass
            self._win = None
            self._canvas = None
            self._text_id = None
