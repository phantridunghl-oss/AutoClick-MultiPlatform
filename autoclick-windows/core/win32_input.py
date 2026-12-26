from __future__ import annotations

import ctypes
import sys
import time
from typing import List, Optional, Tuple

from .models import MouseButton

IS_WINDOWS = sys.platform == "win32"

# Win32 SendInput constants
INPUT_MOUSE = 0
INPUT_KEYBOARD = 1

MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_MIDDLEDOWN = 0x0020
MOUSEEVENTF_MIDDLEUP = 0x0040
MOUSEEVENTF_WHEEL = 0x0800
MOUSEEVENTF_ABSOLUTE = 0x8000
MOUSEEVENTF_VIRTUALDESK = 0x4000

WHEEL_DELTA = 120
KEYEVENTF_KEYUP = 0x0002

SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
TOKEN_QUERY = 0x0008
TokenElevation = 20
ERROR_ACCESS_DENIED = 5

VK_MAP = {
    "SPACE": 0x20,
    "ENTER": 0x0D,
    "RETURN": 0x0D,
    "TAB": 0x09,
    "ESC": 0x1B,
    "ESCAPE": 0x1B,
    "BACKSPACE": 0x08,
    "DELETE": 0x2E,
    "UP": 0x26,
    "DOWN": 0x28,
    "LEFT": 0x25,
    "RIGHT": 0x27,
    "SHIFT": 0x10,
    "CTRL": 0x11,
    "CONTROL": 0x11,
    "ALT": 0x12,
    "F1": 0x70,
    "F2": 0x71,
    "F3": 0x72,
    "F4": 0x73,
    "F5": 0x74,
    "F6": 0x75,
    "F7": 0x76,
    "F8": 0x77,
    "F9": 0x78,
    "F10": 0x79,
    "F11": 0x7A,
    "F12": 0x7B,
}
for _ch in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789":
    VK_MAP[_ch] = ord(_ch)


def resolve_vk_code(key_name: str) -> int:
    normalized = str(key_name or "SPACE").strip().upper()
    if normalized in VK_MAP:
        return VK_MAP[normalized]
    if len(normalized) == 1:
        return ord(normalized)
    return VK_MAP["SPACE"]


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

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [
            ("wVk", ctypes.c_ushort),
            ("wScan", ctypes.c_ushort),
            ("dwFlags", ctypes.c_ulong),
            ("time", ctypes.c_ulong),
            ("dwExtraInfo", ULONG_PTR),
        ]

    class HARDWAREINPUT(ctypes.Structure):
        _fields_ = [
            ("uMsg", ctypes.c_ulong),
            ("wParamL", ctypes.c_ushort),
            ("wParamH", ctypes.c_ushort),
        ]

    class _INPUT_UNION(ctypes.Union):
        _fields_ = [
            ("mi", MOUSEINPUT),
            ("ki", KEYBDINPUT),
            ("hi", HARDWAREINPUT),
        ]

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

    _WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_long)

    _user32_le = ctypes.WinDLL("user32", use_last_error=True)
    _kernel32_le = ctypes.WinDLL("kernel32", use_last_error=True)
    _advapi32_le = ctypes.WinDLL("advapi32", use_last_error=True)

    _user32_le.GetForegroundWindow.argtypes = ()
    _user32_le.GetForegroundWindow.restype = ctypes.c_void_p
    _user32_le.GetWindowThreadProcessId.argtypes = (ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong))
    _user32_le.GetWindowThreadProcessId.restype = ctypes.c_ulong

    _kernel32_le.GetCurrentProcess.argtypes = ()
    _kernel32_le.GetCurrentProcess.restype = ctypes.c_void_p
    _kernel32_le.GetCurrentProcessId.argtypes = ()
    _kernel32_le.GetCurrentProcessId.restype = ctypes.c_ulong
    _kernel32_le.OpenProcess.argtypes = (ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong)
    _kernel32_le.OpenProcess.restype = ctypes.c_void_p
    _kernel32_le.CloseHandle.argtypes = (ctypes.c_void_p,)
    _kernel32_le.CloseHandle.restype = ctypes.c_int

    _advapi32_le.OpenProcessToken.argtypes = (ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(ctypes.c_void_p))
    _advapi32_le.OpenProcessToken.restype = ctypes.c_int
    _advapi32_le.GetTokenInformation.argtypes = (
        ctypes.c_void_p,
        ctypes.c_int,
        ctypes.c_void_p,
        ctypes.c_ulong,
        ctypes.POINTER(ctypes.c_ulong),
    )
    _advapi32_le.GetTokenInformation.restype = ctypes.c_int

    # Enable DPI awareness so coordinates match physical screen pixels
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            _user32.SetProcessDPIAware()
        except Exception:
            pass


def precise_sleep(seconds: float, stop_checker=None) -> None:
    """High-precision hybrid sleep using perf_counter that stays responsive to stop signals."""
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
            while time.perf_counter() < deadline:
                if stop_checker and stop_checker():
                    return


class Win32InputBackend:
    """Ultra-low-latency Win32 SendInput mouse, keyboard & batched burst backend."""

    _BUTTON_FLAGS = {
        MouseButton.LEFT.value: (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP),
        MouseButton.RIGHT.value: (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP),
        MouseButton.MIDDLE.value: (MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP),
    }

    def __init__(self) -> None:
        self._self_elevated: Optional[bool] = None

    def is_current_process_elevated(self) -> bool:
        if not IS_WINDOWS:
            return False
        if self._self_elevated is not None:
            return self._self_elevated
        token = ctypes.c_void_p()
        elevated = False
        try:
            h_self = _kernel32_le.GetCurrentProcess()
            if _advapi32_le.OpenProcessToken(h_self, TOKEN_QUERY, ctypes.byref(token)):
                try:
                    elevation = ctypes.c_ulong(0)
                    ret_len = ctypes.c_ulong(0)
                    if _advapi32_le.GetTokenInformation(
                        token,
                        TokenElevation,
                        ctypes.byref(elevation),
                        ctypes.sizeof(elevation),
                        ctypes.byref(ret_len),
                    ):
                        elevated = bool(elevation.value != 0)
                finally:
                    _kernel32_le.CloseHandle(token)
        except Exception:
            elevated = False
        self._self_elevated = elevated
        return elevated

    def is_foreground_window_requires_admin(self) -> bool:
        """Return True if foreground window belongs to an elevated process while we are not elevated."""
        if not IS_WINDOWS or self.is_current_process_elevated():
            return False
        try:
            hwnd = _user32_le.GetForegroundWindow()
            if not hwnd:
                return False
            pid = ctypes.c_ulong(0)
            _user32_le.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value == 0 or pid.value == _kernel32_le.GetCurrentProcessId():
                return False

            h_proc = _kernel32_le.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, 0, pid.value)
            if not h_proc:
                return ctypes.get_last_error() == ERROR_ACCESS_DENIED
            try:
                token = ctypes.c_void_p()
                if not _advapi32_le.OpenProcessToken(h_proc, TOKEN_QUERY, ctypes.byref(token)):
                    return ctypes.get_last_error() == ERROR_ACCESS_DENIED
                try:
                    elevation = ctypes.c_ulong(0)
                    ret_len = ctypes.c_ulong(0)
                    if not _advapi32_le.GetTokenInformation(
                        token,
                        TokenElevation,
                        ctypes.byref(elevation),
                        ctypes.sizeof(elevation),
                        ctypes.byref(ret_len),
                    ):
                        return ctypes.get_last_error() == ERROR_ACCESS_DENIED
                    return bool(elevation.value != 0)
                finally:
                    _kernel32_le.CloseHandle(token)
            finally:
                _kernel32_le.CloseHandle(h_proc)
        except Exception:
            return False

    def get_cursor_pos(self) -> Tuple[int, int]:
        if not IS_WINDOWS:
            return (0, 0)
        pt = POINT()
        _user32.GetCursorPos(ctypes.byref(pt))
        return (int(pt.x), int(pt.y))

    def get_foreground_window_title(self) -> str:
        if not IS_WINDOWS:
            return ""
        hwnd = _user32.GetForegroundWindow()
        if not hwnd:
            return ""
        length = _user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return ""
        buf = ctypes.create_unicode_buffer(length + 1)
        _user32.GetWindowTextW(hwnd, buf, length + 1)
        return buf.value.strip()

    def list_open_window_titles(self) -> List[str]:
        if not IS_WINDOWS:
            return []
        titles: List[str] = []

        def _enum_cb(hwnd, _lparam):
            try:
                if _user32.IsWindowVisible(hwnd):
                    length = _user32.GetWindowTextLengthW(hwnd)
                    if length > 0:
                        buf = ctypes.create_unicode_buffer(length + 1)
                        _user32.GetWindowTextW(hwnd, buf, length + 1)
                        title = buf.value.strip()
                        if title:
                            titles.append(title)
            except Exception:
                pass
            return True

        cb = _WNDENUMPROC(_enum_cb)
        _user32.EnumWindows(cb, 0)
        return sorted(set(titles))

    def _to_absolute_coords(self, x: int, y: int) -> Tuple[int, int]:
        vx = _user32.GetSystemMetrics(SM_XVIRTUALSCREEN)
        vy = _user32.GetSystemMetrics(SM_YVIRTUALSCREEN)
        vw = max(1, _user32.GetSystemMetrics(SM_CXVIRTUALSCREEN))
        vh = max(1, _user32.GetSystemMetrics(SM_CYVIRTUALSCREEN))
        norm_x = int(((x - vx) * 65535) / max(1, vw - 1))
        norm_y = int(((y - vy) * 65535) / max(1, vh - 1))
        return norm_x, norm_y

    def _make_mouse_input(self, flags: int, dx: int = 0, dy: int = 0, mouse_data: int = 0) -> INPUT:
        extra = ctypes.c_ulong(0)
        mi = MOUSEINPUT(
            dx=dx,
            dy=dy,
            mouseData=ctypes.c_ulong(mouse_data & 0xFFFFFFFF),
            dwFlags=flags,
            time=0,
            dwExtraInfo=ctypes.pointer(extra),
        )
        return INPUT(type=INPUT_MOUSE, mi=mi)

    def _make_key_input(self, vk: int, key_up: bool = False) -> INPUT:
        extra = ctypes.c_ulong(0)
        ki = KEYBDINPUT(
            wVk=vk,
            wScan=0,
            dwFlags=KEYEVENTF_KEYUP if key_up else 0,
            time=0,
            dwExtraInfo=ctypes.pointer(extra),
        )
        return INPUT(type=INPUT_KEYBOARD, ki=ki)

    def move_to(self, x: int, y: int) -> bool:
        if not IS_WINDOWS:
            return True
        nx, ny = self._to_absolute_coords(x, y)
        inp = self._make_mouse_input(
            MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK,
            nx,
            ny,
        )
        return _SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT)) == 1

    def click(self, button: str = MouseButton.LEFT.value, pos: Optional[Tuple[int, int]] = None) -> bool:
        if not IS_WINDOWS:
            return True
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
        return _SendInput(len(inputs), arr, ctypes.sizeof(INPUT)) == len(inputs)

    def click_batch(
        self,
        count: int,
        button: str = MouseButton.LEFT.value,
        pos: Optional[Tuple[int, int]] = None,
    ) -> int:
        """Send multiple clicks in a single Win32 SendInput batch to eliminate mouse/FPS stutter."""
        n = max(1, int(count))
        if not IS_WINDOWS:
            return n
        down_flag, up_flag = self._BUTTON_FLAGS.get(button, (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP))
        inputs: List[INPUT] = []
        if pos is not None:
            nx, ny = self._to_absolute_coords(pos[0], pos[1])
            inputs.append(
                self._make_mouse_input(
                    MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK,
                    nx,
                    ny,
                )
            )
        for _ in range(n):
            inputs.append(self._make_mouse_input(down_flag))
            inputs.append(self._make_mouse_input(up_flag))
        arr = (INPUT * len(inputs))(*inputs)
        sent_events = int(_SendInput(len(inputs), arr, ctypes.sizeof(INPUT)))
        offset = 1 if pos is not None else 0
        return max(0, (sent_events - offset) // 2)

    def double_click(self, button: str = MouseButton.LEFT.value, pos: Optional[Tuple[int, int]] = None) -> bool:
        ok1 = self.click(button=button, pos=pos)
        if not ok1:
            return False
        precise_sleep(0.025)
        return self.click(button=button, pos=pos)

    def key_press(self, key_name: str = "Space") -> bool:
        if not IS_WINDOWS:
            return True
        vk = resolve_vk_code(key_name)
        inputs = [self._make_key_input(vk, key_up=False), self._make_key_input(vk, key_up=True)]
        arr = (INPUT * len(inputs))(*inputs)
        return _SendInput(len(inputs), arr, ctypes.sizeof(INPUT)) == len(inputs)

    def scroll(
        self,
        direction: str = "up",
        amount: int = 3,
        pos: Optional[Tuple[int, int]] = None,
    ) -> bool:
        if not IS_WINDOWS:
            return True
        if pos is not None and not self.move_to(pos[0], pos[1]):
            return False
        delta = WHEEL_DELTA * max(1, int(amount))
        if direction == "down":
            delta = -delta
        inp = self._make_mouse_input(MOUSEEVENTF_WHEEL, mouse_data=delta)
        return _SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT)) == 1

    def long_press(
        self,
        button: str = MouseButton.LEFT.value,
        pos: Optional[Tuple[int, int]] = None,
        hold_ms: int = 300,
        stop_checker=None,
    ) -> bool:
        if not IS_WINDOWS:
            precise_sleep(hold_ms / 1000.0, stop_checker)
            return True
        down_flag, up_flag = self._BUTTON_FLAGS.get(button, (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP))
        if pos is not None:
            self.move_to(pos[0], pos[1])
        down_inp = self._make_mouse_input(down_flag)
        if _SendInput(1, ctypes.byref(down_inp), ctypes.sizeof(INPUT)) != 1:
            return False
        try:
            precise_sleep(max(10, hold_ms) / 1000.0, stop_checker)
        finally:
            up_inp = self._make_mouse_input(up_flag)
            _SendInput(1, ctypes.byref(up_inp), ctypes.sizeof(INPUT))
        return True

    def swipe(
        self,
        start_pos: Tuple[int, int],
        end_pos: Tuple[int, int],
        duration_ms: int = 250,
        button: str = MouseButton.LEFT.value,
        stop_checker=None,
    ) -> bool:
        if not IS_WINDOWS:
            precise_sleep(duration_ms / 1000.0, stop_checker)
            return True
        down_flag, up_flag = self._BUTTON_FLAGS.get(button, (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP))
        sx, sy = start_pos
        ex, ey = end_pos
        self.move_to(sx, sy)
        down_inp = self._make_mouse_input(down_flag)
        if _SendInput(1, ctypes.byref(down_inp), ctypes.sizeof(INPUT)) != 1:
            return False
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
        return True
