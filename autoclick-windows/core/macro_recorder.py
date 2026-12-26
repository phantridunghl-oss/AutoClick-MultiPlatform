"""Live Macro Recorder using pynput to capture real clicks, drags, and key presses with timing."""
from __future__ import annotations

import math
import threading
import time
from typing import Callable, List, Optional, Tuple

from .models import ActionType, MouseButton, TargetPoint, _canon_key

try:
    from pynput import keyboard, mouse
except Exception:  # pragma: no cover
    keyboard = None
    mouse = None


class MacroRecorder:
    """Records live mouse clicks, drags (swipes), and keyboard presses into TargetPoint steps."""

    DRAG_THRESHOLD_PX = 12

    def __init__(
        self,
        stop_key: str = "F9",
        on_step_recorded: Optional[Callable[[TargetPoint, int], None]] = None,
        on_recording_stopped: Optional[Callable[[List[TargetPoint]], None]] = None,
        should_ignore_point: Optional[Callable[[int, int], bool]] = None,
        emergency_stop_key: str = "F8",
    ) -> None:
        self.stop_key = stop_key.upper()
        self.emergency_stop_key = _canon_key(emergency_stop_key)
        self.on_step_recorded = on_step_recorded
        self.on_recording_stopped = on_recording_stopped
        self.should_ignore_point = should_ignore_point

        self._lock = threading.Lock()
        self._recording = False
        self._steps: List[TargetPoint] = []
        self._last_event_ts: float = 0.0
        self._down_info: Optional[Tuple[int, int, str, float]] = None
        self._mouse_listener = None
        self._key_listener = None

    def set_emergency_stop_key(self, key: str) -> None:
        self.emergency_stop_key = _canon_key(key)

    @property
    def is_recording(self) -> bool:
        return self._recording

    @property
    def steps(self) -> List[TargetPoint]:
        with self._lock:
            return list(self._steps)

    def start(self) -> bool:
        with self._lock:
            if self._recording:
                return False
            self._steps.clear()
            self._down_info = None
            self._last_event_ts = time.perf_counter()
            self._recording = True

        if mouse is not None and keyboard is not None:
            self._mouse_listener = mouse.Listener(on_click=self._on_click)
            self._key_listener = keyboard.Listener(on_press=self._on_key_press)
            self._mouse_listener.daemon = True
            self._key_listener.daemon = True
            self._mouse_listener.start()
            self._key_listener.start()
        return True

    def stop(self) -> List[TargetPoint]:
        with self._lock:
            if not self._recording:
                return list(self._steps)
            self._recording = False
            recorded = list(self._steps)

        if self._mouse_listener is not None:
            try:
                self._mouse_listener.stop()
            except Exception:
                pass
            self._mouse_listener = None
        if self._key_listener is not None:
            try:
                self._key_listener.stop()
            except Exception:
                pass
            self._key_listener = None

        if self.on_recording_stopped:
            try:
                self.on_recording_stopped(recorded)
            except Exception:
                pass
        return recorded

    def _append_step(self, step: TargetPoint, now: float) -> None:
        with self._lock:
            if not self._recording:
                return
            if self._steps:
                elapsed_ms = max(10, int(round((now - self._last_event_ts) * 1000)))
                self._steps[-1].delay_ms = elapsed_ms
            self._steps.append(step.clamp())
            self._last_event_ts = now
            count = len(self._steps)

        if self.on_step_recorded:
            try:
                self.on_step_recorded(step, count)
            except Exception:
                pass

    def record_manual_click(self, x: int, y: int, button: str = MouseButton.LEFT.value) -> None:
        """Helper for deterministic testing or programmatic recording."""
        now = time.perf_counter()
        step = TargetPoint(
            x=int(x),
            y=int(y),
            action=ActionType.SINGLE_CLICK.value,
            button=button,
            delay_ms=100,
            repeats=1,
            label="Rec Click",
        )
        self._append_step(step, now)

    def record_manual_drag(
        self,
        sx: int,
        sy: int,
        ex: int,
        ey: int,
        duration_ms: int = 250,
        button: str = MouseButton.LEFT.value,
    ) -> None:
        now = time.perf_counter()
        step = TargetPoint(
            x=int(sx),
            y=int(sy),
            action=ActionType.SWIPE.value,
            button=button,
            delay_ms=100,
            repeats=1,
            swipe_end_x=int(ex),
            swipe_end_y=int(ey),
            swipe_duration_ms=max(20, int(duration_ms)),
            label="Rec Drag",
        )
        self._append_step(step, now)

    def record_manual_key(self, key_name: str) -> None:
        now = time.perf_counter()
        step = TargetPoint(
            action=ActionType.KEY_PRESS.value,
            key_name=key_name,
            delay_ms=100,
            repeats=1,
            label=f"Rec {key_name}",
        )
        self._append_step(step, now)

    @staticmethod
    def _map_mouse_button(btn) -> str:
        name = str(getattr(btn, "name", btn)).lower()
        if "right" in name:
            return MouseButton.RIGHT.value
        if "middle" in name:
            return MouseButton.MIDDLE.value
        return MouseButton.LEFT.value

    @staticmethod
    def _map_key_name(key) -> str:
        if hasattr(key, "char") and key.char:
            return str(key.char).upper()
        name = str(getattr(key, "name", "") or "").upper()
        aliases = {
            "SPACE": "Space",
            "ENTER": "Enter",
            "RETURN": "Enter",
            "TAB": "Tab",
            "ESC": "Esc",
            "BACKSPACE": "Backspace",
            "DELETE": "Delete",
            "UP": "Up",
            "DOWN": "Down",
            "LEFT": "Left",
            "RIGHT": "Right",
            "SHIFT": "Shift",
            "SHIFT_L": "Shift",
            "SHIFT_R": "Shift",
            "CTRL": "Ctrl",
            "CTRL_L": "Ctrl",
            "CTRL_R": "Ctrl",
            "ALT": "Alt",
            "ALT_L": "Alt",
            "ALT_R": "Alt",
        }
        if name in aliases:
            return aliases[name]
        if name.startswith("F") and name[1:].isdigit():
            return name
        return name or ""

    def _is_ignored_point(self, x: int, y: int) -> bool:
        if self.should_ignore_point is None:
            return False
        try:
            return bool(self.should_ignore_point(int(x), int(y)))
        except Exception:
            return False

    @staticmethod
    def _normalize_mouse_btn_token(btn) -> str:
        name = getattr(btn, "name", str(btn)).lower()
        if name in ("x1", "button8", "side1"):
            return "MOUSE4"
        if name in ("x2", "button9", "side2"):
            return "MOUSE5"
        return name.upper()

    def _on_click(self, x: int, y: int, button, pressed: bool) -> None:
        if not self._recording:
            return
        if self.emergency_stop_key and self._normalize_mouse_btn_token(button) == self.emergency_stop_key:
            self._down_info = None
            if pressed:
                threading.Thread(target=self.stop, daemon=True).start()
            return
        btn_val = self._map_mouse_button(button)
        now = time.perf_counter()
        if pressed:
            if self._is_ignored_point(x, y):
                self._down_info = None
                return
            self._down_info = (int(x), int(y), btn_val, now)
            return

        if self._down_info is None:
            return
        sx, sy, down_btn, down_ts = self._down_info
        self._down_info = None
        dist = math.hypot(int(x) - sx, int(y) - sy)
        if dist < self.DRAG_THRESHOLD_PX and self._is_ignored_point(x, y):
            return
        dur_ms = max(20, int(round((now - down_ts) * 1000)))
        if dist >= self.DRAG_THRESHOLD_PX:
            step = TargetPoint(
                x=sx,
                y=sy,
                action=ActionType.SWIPE.value,
                button=down_btn,
                delay_ms=100,
                repeats=1,
                swipe_end_x=int(x),
                swipe_end_y=int(y),
                swipe_duration_ms=dur_ms,
                label="Rec Drag",
            )
        else:
            step = TargetPoint(
                x=int(x),
                y=int(y),
                action=ActionType.SINGLE_CLICK.value,
                button=down_btn,
                delay_ms=100,
                repeats=1,
                label="Rec Click",
            )
        self._append_step(step, now)

    def _on_key_press(self, key) -> None:
        if not self._recording:
            return
        key_name = self._map_key_name(key)
        if not key_name:
            return
        if key_name.upper() == self.stop_key or (
            self.emergency_stop_key and _canon_key(key_name) == self.emergency_stop_key
        ):
            # Stop recording cleanly on F9 or emergency stop key without recording the key itself
            threading.Thread(target=self.stop, daemon=True).start()
            return
        self.record_manual_key(key_name)
