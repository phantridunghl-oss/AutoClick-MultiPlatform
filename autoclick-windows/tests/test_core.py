import tempfile
import time
import unittest
from pathlib import Path

from core.engine import ClickEngine
from core.models import (
    ActionType,
    AntiDetectionConfig,
    AppConfig,
    BurstConfig,
    ClickMode,
    MouseButton,
    SingleTargetConfig,
    StopCondition,
    StopConditionType,
    TargetPoint,
)


class MockBackend:
    def __init__(self) -> None:
        self.events = []

    def get_cursor_pos(self):
        return (100, 200)

    def click(self, button="left", pos=None):
        self.events.append(("click", button, pos))

    def double_click(self, button="left", pos=None):
        self.events.append(("double_click", button, pos))

    def long_press(self, button="left", pos=None, hold_ms=300, stop_checker=None):
        self.events.append(("long_press", button, pos, hold_ms))

    def swipe(self, start_pos, end_pos, duration_ms=250, button="left", stop_checker=None):
        self.events.append(("swipe", button, start_pos, end_pos, duration_ms))


class TestAutoClickerCore(unittest.TestCase):
    def test_preset_json_roundtrip(self):
        cfg = AppConfig(
            active_mode=ClickMode.MULTI.value,
            hotkey="Mouse4",
            burst=BurstConfig(count=100, delay_ms=5, button=MouseButton.RIGHT.value),
            single=SingleTargetConfig(use_current_pos=False, x=300, y=400, interval_ms=20),
            targets=[
                TargetPoint(x=10, y=20, action=ActionType.SINGLE_CLICK.value, delay_ms=5, repeats=2),
                TargetPoint(x=50, y=60, action=ActionType.SWIPE.value, swipe_end_x=150, swipe_end_y=160),
            ],
            stop_condition=StopCondition(mode=StopConditionType.CYCLES.value, max_cycles=3),
            anti_detection=AntiDetectionConfig(enabled=True, time_jitter_ms=5, pos_jitter_px=2),
        )
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "preset.json"
            cfg.save_json(p)
            loaded = AppConfig.load_json(p)
            self.assertEqual(loaded.hotkey, "Mouse4")
            self.assertEqual(loaded.burst.count, 100)
            self.assertEqual(len(loaded.targets), 2)
            self.assertEqual(loaded.targets[1].swipe_end_x, 150)
            self.assertTrue(loaded.anti_detection.enabled)

    def test_burst_click_exact_count_zero_delay(self):
        backend = MockBackend()
        engine = ClickEngine(backend=backend)
        cfg = AppConfig(
            active_mode=ClickMode.BURST.value,
            burst=BurstConfig(count=50, delay_ms=0, button=MouseButton.LEFT.value),
        )
        self.assertTrue(engine.trigger_burst(cfg))
        time.sleep(0.15)
        self.assertFalse(engine.is_running)
        self.assertEqual(len(backend.events), 50)
        self.assertEqual(engine.total_clicks, 50)

    def test_multi_target_cycles_and_actions(self):
        backend = MockBackend()
        engine = ClickEngine(backend=backend)
        cfg = AppConfig(
            active_mode=ClickMode.MULTI.value,
            targets=[
                TargetPoint(x=10, y=10, action=ActionType.SINGLE_CLICK.value, delay_ms=0, repeats=2),
                TargetPoint(x=20, y=20, action=ActionType.DOUBLE_CLICK.value, delay_ms=0, repeats=1),
                TargetPoint(x=30, y=30, action=ActionType.SWIPE.value, swipe_end_x=80, swipe_end_y=80, delay_ms=0, repeats=1),
            ],
            stop_condition=StopCondition(mode=StopConditionType.CYCLES.value, max_cycles=2),
        )
        self.assertTrue(engine.start(cfg))
        time.sleep(0.2)
        self.assertFalse(engine.is_running)
        # 4 actions per cycle * 2 cycles = 8
        self.assertEqual(len(backend.events), 8)
        self.assertEqual(engine.completed_cycles, 2)

    def test_anti_detection_position_jitter_bounds(self):
        backend = MockBackend()
        engine = ClickEngine(backend=backend)
        cfg = AppConfig(
            active_mode=ClickMode.BURST.value,
            burst=BurstConfig(count=20, delay_ms=0, use_fixed_pos=True, fixed_x=500, fixed_y=500),
            anti_detection=AntiDetectionConfig(enabled=True, time_jitter_ms=0, pos_jitter_px=5),
        )
        engine.trigger_burst(cfg)
        time.sleep(0.15)
        self.assertEqual(len(backend.events), 20)
        for ev in backend.events:
            x, y = ev[2]
            self.assertTrue(495 <= x <= 505)
            self.assertTrue(495 <= y <= 505)


if __name__ == "__main__":
    unittest.main()
