from __future__ import annotations

import ctypes
import sys
import time
from typing import Optional, Tuple

from .models import MouseButton

IS_WINDOWS = sys.platform == "win32"

# Win32 SendInput constants
INPUT_MOUSE = 0
MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_MIDDLEDOWN = 0x0020
MOUSEEVENTF_MIDDLEUP = 0x0040
MOUSEEVENTF_ABSOLUTE = 0x8000
MOUSEEVENTF_VIRTUALDESK = 0x4000

SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79


if IS_WINDOWS:
    ULONG_PTR = ctypes.POINTER(ctypes.c_ulong)

    class POINT(ctypes.Structure):
        _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

    class MOUSEINPUT(ctypes.Structure):
        _fields_ = [
            ("dx", ctypes.c_long),
            ("dy", ctypes.c_long),
            ("mouseData", ctypes.c_ulong),
            ("dwFlags", ctypes.c_ulong),
            ("time", ctypes.c_ulong),
            ("dwExtraInfo", ULONG_PTR),
        ]

    class _INPUT_UNION(ctypes.Union):
        _fields_ = [("mi", MOUSEINPUT)]

    class INPUT(ctypes.Structure):
        _anonymous_ = ("_union",)
        _fields_ = [
            ("type", ctypes.c_ulong),
            ("_union", _INPUT_UNION),
        ]

    _user32 = ctypes.windll.user32
    _SendInput = _user32.SendInput
    _SendInput.argtypes = (ctypes.c_uint, ctypes.POINTER(INPUT), ctypes.c_int)
    _SendInput.restype = ctypes.c_uint

    # Enable DPI awareness so coordinates match physical screen pixels
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            _user32.SetProcessDPIAware()
        except Exception:
            pass


def precise_sleep(seconds: float, stop_checker=None) -> None:
    """High-precision hybrid sleep that stays responsive to stop signals."""
    if seconds <= 0:
        return
    deadline = time.perf_counter() + seconds
    while True:
        if stop_checker and stop_checker():
            return
        remaining = deadline - time.perf_counter()
        if remaining <= 0:
            return
        if remaining > 0.015:
            time.sleep(min(remaining - 0.005, 0.02))
        elif remaining > 0.002:
            time.sleep(0.001)
        else:
            # Short busy-wait spin for sub-millisecond accuracy
            while time.perf_counter() < deadline:
                if stop_checker and stop_checker():
                    return


class Win32InputBackend:
    """Ultra-low-latency Win32 SendInput mouse backend."""

    _BUTTON_FLAGS = {
        MouseButton.LEFT.value: (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP),
        MouseButton.RIGHT.value: (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP),
        MouseButton.MIDDLE.value: (MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP),
    }

    def get_cursor_pos(self) -> Tuple[int, int]:
        if not IS_WINDOWS:
            return (0, 0)
        pt = POINT()
        _user32.GetCursorPos(ctypes.byref(pt))
        return (int(pt.x), int(pt.y))

    def _to_absolute_coords(self, x: int, y: int) -> Tuple[int, int]:
        vx = _user32.GetSystemMetrics(SM_XVIRTUALSCREEN)
        vy = _user32.GetSystemMetrics(SM_YVIRTUALSCREEN)
        vw = max(1, _user32.GetSystemMetrics(SM_CXVIRTUALSCREEN))
        vh = max(1, _user32.GetSystemMetrics(SM_CYVIRTUALSCREEN))
        norm_x = int(((x - vx) * 65535) / max(1, vw - 1))
        norm_y = int(((y - vy) * 65535) / max(1, vh - 1))
        return norm_x, norm_y

    def _make_mouse_input(self, flags: int, dx: int = 0, dy: int = 0) -> INPUT:
        extra = ctypes.c_ulong(0)
        mi = MOUSEINPUT(
            dx=dx,
            dy=dy,
            mouseData=0,
            dwFlags=flags,
            time=0,
            dwExtraInfo=ctypes.pointer(extra),
        )
        return INPUT(type=INPUT_MOUSE, mi=mi)

    def move_to(self, x: int, y: int) -> None:
        if not IS_WINDOWS:
            return
        nx, ny = self._to_absolute_coords(x, y)
        inp = self._make_mouse_input(
            MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK,
            nx,
            ny,
        )
        _SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))

    def click(self, button: str = MouseButton.LEFT.value, pos: Optional[Tuple[int, int]] = None) -> None:
        if not IS_WINDOWS:
            return
        down_flag, up_flag = self._BUTTON_FLAGS.get(button, (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP))
        inputs = []
        if pos is not None:
            nx, ny = self._to_absolute_coords(pos[0], pos[1])
            inputs.append(
                self._make_mouse_input(
                    MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK,
                    nx,
                    ny,
                )
            )
        inputs.append(self._make_mouse_input(down_flag))
        inputs.append(self._make_mouse_input(up_flag))
        arr = (INPUT * len(inputs))(*inputs)
        _SendInput(len(inputs), arr, ctypes.sizeof(INPUT))

    def double_click(self, button: str = MouseButton.LEFT.value, pos: Optional[Tuple[int, int]] = None) -> None:
        self.click(button=button, pos=pos)
        precise_sleep(0.025)
        self.click(button=button, pos=pos)

    def long_press(
        self,
        button: str = MouseButton.LEFT.value,
        pos: Optional[Tuple[int, int]] = None,
        hold_ms: int = 300,
        stop_checker=None,
    ) -> None:
        if not IS_WINDOWS:
            precise_sleep(hold_ms / 1000.0, stop_checker)
            return
        down_flag, up_flag = self._BUTTON_FLAGS.get(button, (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP))
        if pos is not None:
            self.move_to(pos[0], pos[1])
        down_inp = self._make_mouse_input(down_flag)
        _SendInput(1, ctypes.byref(down_inp), ctypes.sizeof(INPUT))
        try:
            precise_sleep(max(10, hold_ms) / 1000.0, stop_checker)
        finally:
            up_inp = self._make_mouse_input(up_flag)
            _SendInput(1, ctypes.byref(up_inp), ctypes.sizeof(INPUT))

    def swipe(
        self,
        start_pos: Tuple[int, int],
        end_pos: Tuple[int, int],
        duration_ms: int = 250,
        button: str = MouseButton.LEFT.value,
        stop_checker=None,
    ) -> None:
        if not IS_WINDOWS:
            precise_sleep(duration_ms / 1000.0, stop_checker)
            return
        down_flag, up_flag = self._BUTTON_FLAGS.get(button, (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP))
        sx, sy = start_pos
        ex, ey = end_pos
        self.move_to(sx, sy)
        down_inp = self._make_mouse_input(down_flag)
        _SendInput(1, ctypes.byref(down_inp), ctypes.sizeof(INPUT))
        try:
            steps = max(5, min(60, duration_ms // 8))
            step_delay = (max(10, duration_ms) / 1000.0) / steps
            for i in range(1, steps + 1):
                if stop_checker and stop_checker():
                    break
                t = i / steps
                cx = int(round(sx + (ex - sx) * t))
                cy = int(round(sy + (ey - sy) * t))
                self.move_to(cx, cy)
                precise_sleep(step_delay, stop_checker)
        finally:
            up_inp = self._make_mouse_input(up_flag)
            _SendInput(1, ctypes.byref(up_inp), ctypes.sizeof(INPUT))
