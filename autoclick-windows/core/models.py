from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from enum import Enum
from pathlib import Path
from typing import List


class ClickMode(str, Enum):
    BURST = "burst"
    SINGLE = "single"
    MULTI = "multi"


class MouseButton(str, Enum):
    LEFT = "left"
    RIGHT = "right"
    MIDDLE = "middle"


class ActionType(str, Enum):
    SINGLE_CLICK = "single_click"
    DOUBLE_CLICK = "double_click"
    LONG_PRESS = "long_press"
    SWIPE = "swipe"
    KEY_PRESS = "key_press"
    SCROLL_UP = "scroll_up"
    SCROLL_DOWN = "scroll_down"


class BurstTriggerMode(str, Enum):
    PRESS_AND_BURST = "press_and_burst"
    HOLD_TO_AUTO = "hold_to_auto"


class StopConditionType(str, Enum):
    INFINITE = "infinite"
    CYCLES = "cycles"
    DURATION = "duration"
    MAX_CLICKS = "max_clicks"


class PixelTriggerMode(str, Enum):
    MATCH_COLOR = "match_color"
    COLOR_CHANGED = "color_changed"


@dataclass
class PixelTriggerConfig:
    enabled: bool = False
    x: int = 500
    y: int = 500
    target_r: int = 6
    target_g: int = 182
    target_b: int = 212
    tolerance: int = 15
    mode: str = PixelTriggerMode.MATCH_COLOR.value
    action_mode: str = "burst"  # "click" or "burst"
    poll_interval_ms: int = 25

    def clamp(self) -> "PixelTriggerConfig":
        self.x = max(0, int(self.x))
        self.y = max(0, int(self.y))
        self.target_r = max(0, min(255, int(self.target_r)))
        self.target_g = max(0, min(255, int(self.target_g)))
        self.target_b = max(0, min(255, int(self.target_b)))
        self.tolerance = max(0, min(100, int(self.tolerance)))
        self.poll_interval_ms = max(5, min(2000, int(self.poll_interval_ms)))
        if self.mode not in (PixelTriggerMode.MATCH_COLOR.value, PixelTriggerMode.COLOR_CHANGED.value):
            self.mode = PixelTriggerMode.MATCH_COLOR.value
        if self.action_mode not in ("click", "burst"):
            self.action_mode = "burst"
        return self

    @property
    def hex_color(self) -> str:
        return f"#{self.target_r:02X}{self.target_g:02X}{self.target_b:02X}"


@dataclass
class TargetPoint:
    x: int = 500
    y: int = 500
    action: str = ActionType.SINGLE_CLICK.value
    button: str = MouseButton.LEFT.value
    delay_ms: int = 100
    repeats: int = 1
    hold_ms: int = 300
    swipe_end_x: int = 700
    swipe_end_y: int = 500
    swipe_duration_ms: int = 250
    key_name: str = "Space"
    scroll_amount: int = 3
    label: str = ""

    def clamp(self) -> "TargetPoint":
        self.delay_ms = max(0, int(self.delay_ms))
        self.repeats = max(1, min(10000, int(self.repeats)))
        self.hold_ms = max(10, int(self.hold_ms))
        self.swipe_duration_ms = max(10, int(self.swipe_duration_ms))
        self.scroll_amount = max(1, min(100, int(self.scroll_amount)))
        self.key_name = str(self.key_name or "Space").strip() or "Space"
        return self


@dataclass
class AntiDetectionConfig:
    enabled: bool = False
    time_jitter_ms: int = 15
    pos_jitter_px: int = 3

    def clamp(self) -> "AntiDetectionConfig":
        self.time_jitter_ms = max(0, int(self.time_jitter_ms))
        self.pos_jitter_px = max(0, int(self.pos_jitter_px))
        return self


@dataclass
class StopCondition:
    mode: str = StopConditionType.INFINITE.value
    max_cycles: int = 100
    duration_seconds: int = 60
    max_clicks: int = 500

    def clamp(self) -> "StopCondition":
        self.max_cycles = max(1, int(self.max_cycles))
        self.duration_seconds = max(1, int(self.duration_seconds))
        self.max_clicks = max(1, int(self.max_clicks))
        return self


@dataclass
class WindowLockConfig:
    enabled: bool = False
    window_title: str = ""

    def clamp(self) -> "WindowLockConfig":
        self.window_title = str(self.window_title or "").strip()
        return self


@dataclass
class BurstConfig:
    count: int = 50
    delay_ms: int = 10
    trigger_mode: str = BurstTriggerMode.PRESS_AND_BURST.value
    button: str = MouseButton.LEFT.value
    action: str = ActionType.SINGLE_CLICK.value
    use_fixed_pos: bool = False
    fixed_x: int = 500
    fixed_y: int = 500

    def clamp(self) -> "BurstConfig":
        self.count = max(1, min(10000, int(self.count)))
        self.delay_ms = max(0, int(self.delay_ms))
        return self


@dataclass
class SingleTargetConfig:
    use_current_pos: bool = True
    x: int = 500
    y: int = 500
    button: str = MouseButton.LEFT.value
    action: str = ActionType.SINGLE_CLICK.value
    interval_ms: int = 50
    hold_ms: int = 200

    def clamp(self) -> "SingleTargetConfig":
        self.interval_ms = max(0, int(self.interval_ms))
        self.hold_ms = max(10, int(self.hold_ms))
        return self


_MODIFIER_ALIASES = {
    "CTRL_L": "CTRL",
    "CTRL_R": "CTRL",
    "CONTROL": "CTRL",
    "ALT_L": "ALT",
    "ALT_R": "ALT",
    "ALT_GR": "ALT",
    "SHIFT_L": "SHIFT",
    "SHIFT_R": "SHIFT",
    "CMD_L": "WIN",
    "CMD_R": "WIN",
    "CMD": "WIN",
}
_EMERGENCY_FALLBACKS = ("F8", "F7", "F10", "F11", "F12", "ESC")


def _canon_key(name: str) -> str:
    n = str(name or "").strip().upper().replace(" ", "")
    if n.startswith("MOUSE") and n[5:].isdigit():
        return n
    return _MODIFIER_ALIASES.get(n, n)


def is_valid_emergency_stop_hotkey(candidate: str, hotkey: str, burst_hotkey: str = "") -> bool:
    cand = _canon_key(candidate)
    if not cand:
        return False
    forbidden = {_canon_key(hotkey), _canon_key(burst_hotkey), "F9"}
    forbidden.discard("")
    return cand not in forbidden


def resolve_emergency_stop_hotkey(candidate: str, hotkey: str, burst_hotkey: str = "") -> str:
    if is_valid_emergency_stop_hotkey(candidate, hotkey, burst_hotkey):
        return str(candidate).strip()
    for fallback in _EMERGENCY_FALLBACKS:
        if is_valid_emergency_stop_hotkey(fallback, hotkey, burst_hotkey):
            return fallback
    return "ESC"


@dataclass
class AppConfig:
    active_mode: str = ClickMode.BURST.value
    hotkey: str = "F6"
    burst_hotkey: str = ""
    emergency_stop_hotkey: str = "F8"
    always_on_top: bool = True
    show_target_overlay: bool = True
    countdown_seconds: int = 0
    burst: BurstConfig = field(default_factory=BurstConfig)
    single: SingleTargetConfig = field(default_factory=SingleTargetConfig)
    targets: List[TargetPoint] = field(default_factory=list)
    stop_condition: StopCondition = field(default_factory=StopCondition)
    anti_detection: AntiDetectionConfig = field(default_factory=AntiDetectionConfig)
    window_lock: WindowLockConfig = field(default_factory=WindowLockConfig)
    pixel_trigger: PixelTriggerConfig = field(default_factory=PixelTriggerConfig)

    def normalize(self) -> "AppConfig":
        self.countdown_seconds = max(0, min(60, int(self.countdown_seconds)))
        self.emergency_stop_hotkey = resolve_emergency_stop_hotkey(
            self.emergency_stop_hotkey, self.hotkey, self.burst_hotkey
        )
        self.burst.clamp()
        self.single.clamp()
        self.stop_condition.clamp()
        self.anti_detection.clamp()
        self.window_lock.clamp()
        self.pixel_trigger.clamp()
        for t in self.targets:
            t.clamp()
        return self

    def to_dict(self) -> dict:
        return asdict(self)

    def save_json(self, path: str | Path) -> None:
        self.normalize()
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("w", encoding="utf-8") as f:
            json.dump(self.to_dict(), f, indent=2, ensure_ascii=False)

    @classmethod
    def from_dict(cls, data: dict) -> "AppConfig":
        burst_data = data.get("burst", {}) if isinstance(data.get("burst"), dict) else {}
        single_data = data.get("single", {}) if isinstance(data.get("single"), dict) else {}
        stop_data = data.get("stop_condition", {}) if isinstance(data.get("stop_condition"), dict) else {}
        anti_data = data.get("anti_detection", {}) if isinstance(data.get("anti_detection"), dict) else {}
        lock_data = data.get("window_lock", {}) if isinstance(data.get("window_lock"), dict) else {}
        pixel_data = data.get("pixel_trigger", {}) if isinstance(data.get("pixel_trigger"), dict) else {}
        targets_data = data.get("targets", []) if isinstance(data.get("targets"), list) else []

        cfg = cls(
            active_mode=data.get("active_mode", ClickMode.BURST.value),
            hotkey=str(data.get("hotkey", "F6") or "F6"),
            burst_hotkey=str(data.get("burst_hotkey", "") or ""),
            emergency_stop_hotkey=str(data.get("emergency_stop_hotkey", "F8") or "F8"),
            always_on_top=bool(data.get("always_on_top", True)),
            show_target_overlay=bool(data.get("show_target_overlay", True)),
            countdown_seconds=int(data.get("countdown_seconds", 0) or 0),
            burst=BurstConfig(**{k: v for k, v in burst_data.items() if k in BurstConfig.__dataclass_fields__}),
            single=SingleTargetConfig(**{k: v for k, v in single_data.items() if k in SingleTargetConfig.__dataclass_fields__}),
            targets=[
                TargetPoint(**{k: v for k, v in t.items() if k in TargetPoint.__dataclass_fields__})
                for t in targets_data
                if isinstance(t, dict)
            ],
            stop_condition=StopCondition(**{k: v for k, v in stop_data.items() if k in StopCondition.__dataclass_fields__}),
            anti_detection=AntiDetectionConfig(**{k: v for k, v in anti_data.items() if k in AntiDetectionConfig.__dataclass_fields__}),
            window_lock=WindowLockConfig(**{k: v for k, v in lock_data.items() if k in WindowLockConfig.__dataclass_fields__}),
            pixel_trigger=PixelTriggerConfig(**{k: v for k, v in pixel_data.items() if k in PixelTriggerConfig.__dataclass_fields__}),
        )
        return cfg.normalize()

    @classmethod
    def load_json(cls, path: str | Path) -> "AppConfig":
        with Path(path).open("r", encoding="utf-8") as f:
            data = json.load(f)
        return cls.from_dict(data)
