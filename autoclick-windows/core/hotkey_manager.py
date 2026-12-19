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


def _normalize_key_name(key) -> str:
    if key is None:
        return ""
    if hasattr(key, "name") and key.name:
        return key.name.upper()
    if hasattr(key, "char") and key.char:
        return key.char.upper()
    return str(key).upper()


def _normalize_mouse_button(button) -> str:
    name = getattr(button, "name", str(button)).lower()
    if name in ("x1", "button8", "side1"):
        return "MOUSE4"
    if name in ("x2", "button9", "side2"):
        return "MOUSE5"
    return name.upper()


class HotkeyManager:
    """Global keyboard & mouse side-button listener supporting Press/Release and Screen Location Picker."""

    def __init__(
        self,
        hotkey: str = "F6",
        on_trigger_press: Optional[Callable[[], None]] = None,
        on_trigger_release: Optional[Callable[[], None]] = None,
    ) -> None:
        self._hotkey = hotkey.upper()
        self.on_trigger_press = on_trigger_press
        self.on_trigger_release = on_trigger_release

        self._kb_listener = None
        self._mouse_listener = None
        self._is_pressed = False
        self._pick_callback: Optional[Callable[[int, int], None]] = None
        self._lock = threading.Lock()

    def set_hotkey(self, hotkey: str) -> None:
        with self._lock:
            self._hotkey = hotkey.upper()
            self._is_pressed = False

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

    def _handle_key_press(self, key) -> None:
        name = _normalize_key_name(key)
        with self._lock:
            if name != self._hotkey or self._is_pressed:
                return
            self._is_pressed = True
        if self.on_trigger_press:
            self.on_trigger_press()

    def _handle_key_release(self, key) -> None:
        name = _normalize_key_name(key)
        with self._lock:
            if name != self._hotkey:
                return
            self._is_pressed = False
        if self.on_trigger_release:
            self.on_trigger_release()

    def _handle_mouse_click(self, x: int, y: int, button, pressed: bool) -> None:
        # Handle Pick Location mode first
        if pressed and getattr(button, "name", "") == "left":
            cb = None
            with self._lock:
                if self._pick_callback is not None:
                    cb = self._pick_callback
                    self._pick_callback = None
            if cb is not None:
                cb(int(x), int(y))
                return

        btn_name = _normalize_mouse_button(button)
        with self._lock:
            if btn_name != self._hotkey:
                return
            if pressed and not self._is_pressed:
                self._is_pressed = True
                action = self.on_trigger_press
            elif not pressed and self._is_pressed:
                self._is_pressed = False
                action = self.on_trigger_release
            else:
                return
        if action:
            action()
