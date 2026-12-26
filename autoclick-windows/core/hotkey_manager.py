from __future__ import annotations

import threading
from typing import Callable, Optional

try:
    from pynput import keyboard, mouse
except Exception:  # pragma: no cover - fallback when headless/testing without pynput
    keyboard = None
    mouse = None


SUPPORTED_HOTKEYS = [
    "F1", "F2", "F3", "F4", "F5", "F6", "F7", "F8", "F9", "F10", "F11", "F12",
    "Mouse4", "Mouse5",
]


_MODIFIER_ALIASES = {
    "CTRL_L": "CTRL", "CTRL_R": "CTRL", "CONTROL": "CTRL",
    "ALT_L": "ALT", "ALT_R": "ALT", "ALT_GR": "ALT",
    "SHIFT_L": "SHIFT", "SHIFT_R": "SHIFT",
    "CMD_L": "WIN", "CMD_R": "WIN", "CMD": "WIN",
}


def _normalize_key_name(key) -> str:
    if key is None:
        return ""
    if hasattr(key, "name") and key.name:
        name = key.name.upper()
    elif hasattr(key, "char") and key.char:
        name = key.char.upper()
    else:
        name = str(key).upper()
    return _MODIFIER_ALIASES.get(name, name)


def format_binding_label(name: str) -> str:
    """Human readable label for a stored binding, e.g. MOUSE4 -> 'Mouse 4'."""
    n = (name or "").strip().upper()
    if not n:
        return "Chưa gán"
    if n.startswith("MOUSE") and n[5:].isdigit():
        return f"Mouse {n[5:]}"
    if n == "MIDDLE":
        return "Chuột giữa"
    if n == "SPACE":
        return "Space"
    return n


def _is_ctrl_key(name: str) -> bool:
    return name in ("CTRL", "CTRL_L", "CTRL_R", "CONTROL")


def _canon(name: str) -> str:
    n = (name or "").strip().upper().replace(" ", "")
    if n.startswith("MOUSE") and n[5:].isdigit():
        return n
    return _MODIFIER_ALIASES.get(n, n)


def _extract_profile_index(key) -> Optional[int]:
    char = getattr(key, "char", None)
    if char in ("1", "2", "3"):
        return int(char) - 1
    vk = getattr(key, "vk", None)
    if vk in (49, 50, 51):
        return vk - 49
    return None


def _normalize_mouse_button(button) -> str:
    name = getattr(button, "name", str(button)).lower()
    if name in ("x1", "button8", "side1"):
        return "MOUSE4"
    if name in ("x2", "button9", "side2"):
        return "MOUSE5"
    return name.upper()


class HotkeyManager:
    """Global keyboard & mouse listener supporting trigger hotkey, Burst, F9 Macro Record, Ctrl+1/2/3, and Location Picker."""

    def __init__(
        self,
        hotkey: str = "F6",
        on_trigger_press: Optional[Callable[[], None]] = None,
        on_trigger_release: Optional[Callable[[], None]] = None,
        on_profile_hotkey: Optional[Callable[[int], None]] = None,
        burst_hotkey: str = "",
        on_burst_press: Optional[Callable[[], None]] = None,
        on_record_hotkey: Optional[Callable[[], None]] = None,
        emergency_stop_hotkey: str = "F8",
        on_emergency_stop: Optional[Callable[[], None]] = None,
    ) -> None:
        self._hotkey = _canon(hotkey)
        self._burst_hotkey = _canon(burst_hotkey)
        self._emergency_stop_hotkey = _canon(emergency_stop_hotkey)
        self.on_burst_press = on_burst_press
        self.on_record_hotkey = on_record_hotkey
        self.on_emergency_stop = on_emergency_stop
        self._bind_callback: Optional[Callable[[str], None]] = None
        self._swallow: Optional[str] = None
        self.on_trigger_press = on_trigger_press
        self.on_trigger_release = on_trigger_release
        self.on_profile_hotkey = on_profile_hotkey

        self._kb_listener = None
        self._mouse_listener = None
        self._is_pressed = False
        self._ctrl_pressed = False
        self._pick_callback: Optional[Callable[[int, int], None]] = None
        self._lock = threading.Lock()

    def set_hotkey(self, hotkey: str) -> None:
        with self._lock:
            self._hotkey = _canon(hotkey)
            self._is_pressed = False

    def set_burst_hotkey(self, hotkey: str) -> None:
        with self._lock:
            self._burst_hotkey = _canon(hotkey)

    def set_emergency_stop_hotkey(self, hotkey: str) -> None:
        with self._lock:
            self._emergency_stop_hotkey = _canon(hotkey)

    def request_bind(self, callback: Callable[[str], None]) -> None:
        """Capture the next key / mouse button (except left click). Triggers are suspended meanwhile."""
        with self._lock:
            self._bind_callback = callback
            self._is_pressed = False

    def cancel_bind(self) -> None:
        with self._lock:
            self._bind_callback = None

    @property
    def is_binding(self) -> bool:
        return self._bind_callback is not None

    def _try_capture(self, name: str) -> bool:
        with self._lock:
            cb = self._bind_callback
            if cb is None:
                return False
            self._bind_callback = None
            self._swallow = name
        cb(name)
        return True

    def request_pick_location(self, callback: Callable[[int, int], None]) -> None:
        """Capture the next left mouse click anywhere on screen and return (x, y)."""
        with self._lock:
            self._pick_callback = callback

    def cancel_pick_location(self) -> None:
        with self._lock:
            self._pick_callback = None

    def start(self) -> None:
        if keyboard is None or mouse is None:
            return
        self.stop()
        self._kb_listener = keyboard.Listener(
            on_press=self._handle_key_press,
            on_release=self._handle_key_release,
        )
        self._mouse_listener = mouse.Listener(on_click=self._handle_mouse_click)
        self._kb_listener.daemon = True
        self._mouse_listener.daemon = True
        self._kb_listener.start()
        self._mouse_listener.start()

    def stop(self) -> None:
        if self._kb_listener is not None:
            try:
                self._kb_listener.stop()
            except Exception:
                pass
            self._kb_listener = None
        if self._mouse_listener is not None:
            try:
                self._mouse_listener.stop()
            except Exception:
                pass
            self._mouse_listener = None
        self._ctrl_pressed = False

    def _handle_key_press(self, key) -> None:
        name = _normalize_key_name(key)
        if self._try_capture(name):
            return
        with self._lock:
            if self._swallow == name:
                return
            is_emergency = (
                bool(self._emergency_stop_hotkey)
                and name == self._emergency_stop_hotkey
                and name != self._hotkey
                and name != self._burst_hotkey
                and name != "F9"
            )
            emergency_cb = self.on_emergency_stop if is_emergency else None
        if is_emergency:
            if emergency_cb:
                emergency_cb()
            return
        if _is_ctrl_key(name):
            with self._lock:
                self._ctrl_pressed = True
            return

        profile_idx = _extract_profile_index(key)
        if profile_idx is not None:
            with self._lock:
                ctrl_down = self._ctrl_pressed
                cb = self.on_profile_hotkey
            if ctrl_down and cb is not None:
                cb(profile_idx)
                return

        if name == "F9" and name != self._hotkey and name != self._burst_hotkey:
            if self.on_record_hotkey:
                self.on_record_hotkey()
                return

        with self._lock:
            is_burst = bool(self._burst_hotkey) and name == self._burst_hotkey and name != self._hotkey
            if is_burst:
                burst_cb = self.on_burst_press
            elif name != self._hotkey or self._is_pressed:
                return
            else:
                self._is_pressed = True
        if is_burst:
            if burst_cb:
                burst_cb()
            return
        if self.on_trigger_press:
            self.on_trigger_press()

    def _handle_key_release(self, key) -> None:
        name = _normalize_key_name(key)
        with self._lock:
            if self._swallow == name:
                self._swallow = None
                return
        if _is_ctrl_key(name):
            with self._lock:
                self._ctrl_pressed = False
            return

        with self._lock:
            if name != self._hotkey:
                return
            self._is_pressed = False
        if self.on_trigger_release:
            self.on_trigger_release()

    def _handle_mouse_click(self, x: int, y: int, button, pressed: bool) -> None:
        btn_name = _normalize_mouse_button(button)
        if pressed and btn_name != "LEFT" and self._try_capture(btn_name):
            return
        with self._lock:
            if self._swallow == btn_name:
                if not pressed:
                    self._swallow = None
                return
            if self._bind_callback is not None:
                return
            is_emergency = (
                pressed
                and bool(self._emergency_stop_hotkey)
                and btn_name == self._emergency_stop_hotkey
                and btn_name != self._hotkey
                and btn_name != self._burst_hotkey
                and btn_name != "F9"
            )
            emergency_cb = self.on_emergency_stop if is_emergency else None
        if is_emergency:
            if emergency_cb:
                emergency_cb()
            return
        if pressed and getattr(button, "name", "") == "left":
            cb = None
            with self._lock:
                if self._pick_callback is not None:
                    cb = self._pick_callback
                    self._pick_callback = None
            if cb is not None:
                cb(int(x), int(y))
                return

        with self._lock:
            if pressed and self._burst_hotkey and btn_name == self._burst_hotkey and btn_name != self._hotkey:
                action = self.on_burst_press
            elif btn_name != self._hotkey:
                return
            elif pressed and not self._is_pressed:
                self._is_pressed = True
                action = self.on_trigger_press
            elif not pressed and self._is_pressed:
                self._is_pressed = False
                action = self.on_trigger_release
            else:
                return
        if action:
            action()
