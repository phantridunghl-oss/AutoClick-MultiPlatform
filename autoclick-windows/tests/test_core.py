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
    WindowLockConfig,
)
from core.profiles import ProfileManager
from core.updater import is_newer_version


class MockBackend:
    def __init__(self, active_window_title: str = "MyGame") -> None:
        self.events = []
        self.active_window_title = active_window_title

    def get_cursor_pos(self):
        return (100, 200)

    def get_foreground_window_title(self) -> str:
        return self.active_window_title

    def click(self, button="left", pos=None):
        self.events.append(("click", button, pos))

    def double_click(self, button="left", pos=None):
        self.events.append(("double_click", button, pos))

    def long_press(self, button="left", pos=None, hold_ms=300, stop_checker=None):
        self.events.append(("long_press", button, pos, hold_ms))

    def swipe(self, start_pos, end_pos, duration_ms=250, button="left", stop_checker=None):
        self.events.append(("swipe", button, start_pos, end_pos, duration_ms))

    def key_press(self, key_name="Space"):
        self.events.append(("key_press", key_name))

    def scroll(self, direction="up", amount=3, pos=None):
        self.events.append(("scroll", direction, amount, pos))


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
                TargetPoint(action=ActionType.KEY_PRESS.value, key_name="Enter", delay_ms=10),
                TargetPoint(x=200, y=300, action=ActionType.SCROLL_DOWN.value, scroll_amount=5),
            ],
            stop_condition=StopCondition(mode=StopConditionType.MAX_CLICKS.value, max_cycles=3, max_clicks=42),
            anti_detection=AntiDetectionConfig(enabled=True, time_jitter_ms=5, pos_jitter_px=2),
            window_lock=WindowLockConfig(enabled=True, window_title="Roblox"),
        )
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "preset.json"
            cfg.save_json(p)
            loaded = AppConfig.load_json(p)
            self.assertEqual(loaded.hotkey, "Mouse4")
            self.assertEqual(loaded.burst.count, 100)
            self.assertEqual(len(loaded.targets), 4)
            self.assertEqual(loaded.targets[1].swipe_end_x, 150)
            self.assertEqual(loaded.targets[2].key_name, "Enter")
            self.assertEqual(loaded.targets[3].scroll_amount, 5)
            self.assertEqual(loaded.stop_condition.mode, StopConditionType.MAX_CLICKS.value)
            self.assertEqual(loaded.stop_condition.max_clicks, 42)
            self.assertTrue(loaded.anti_detection.enabled)
            self.assertTrue(loaded.window_lock.enabled)
            self.assertEqual(loaded.window_lock.window_title, "Roblox")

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

    def test_multi_target_hybrid_macro_actions(self):
        backend = MockBackend()
        engine = ClickEngine(backend=backend)
        cfg = AppConfig(
            active_mode=ClickMode.MULTI.value,
            targets=[
                TargetPoint(x=10, y=10, action=ActionType.SINGLE_CLICK.value, delay_ms=0, repeats=2),
                TargetPoint(x=20, y=20, action=ActionType.DOUBLE_CLICK.value, delay_ms=0, repeats=1),
                TargetPoint(x=30, y=30, action=ActionType.SWIPE.value, swipe_end_x=80, swipe_end_y=80, delay_ms=0, repeats=1),
                TargetPoint(action=ActionType.KEY_PRESS.value, key_name="Space", delay_ms=0, repeats=1),
                TargetPoint(x=40, y=40, action=ActionType.SCROLL_UP.value, scroll_amount=4, delay_ms=0, repeats=1),
                TargetPoint(x=50, y=50, action=ActionType.SCROLL_DOWN.value, scroll_amount=2, delay_ms=0, repeats=1),
            ],
            stop_condition=StopCondition(mode=StopConditionType.CYCLES.value, max_cycles=1),
        )
        self.assertTrue(engine.start(cfg))
        time.sleep(0.2)
        self.assertFalse(engine.is_running)
        self.assertEqual(len(backend.events), 7)
        self.assertEqual(backend.events[4], ("key_press", "Space"))
        self.assertEqual(backend.events[5], ("scroll", "up", 4, (40, 40)))
        self.assertEqual(backend.events[6], ("scroll", "down", 2, (50, 50)))

    def test_max_clicks_stop_condition(self):
        backend = MockBackend()
        engine = ClickEngine(backend=backend)
        cfg = AppConfig(
            active_mode=ClickMode.MULTI.value,
            targets=[
                TargetPoint(x=10, y=10, action=ActionType.SINGLE_CLICK.value, delay_ms=0, repeats=5),
            ],
            stop_condition=StopCondition(mode=StopConditionType.MAX_CLICKS.value, max_clicks=7),
        )
        self.assertTrue(engine.start(cfg))
        time.sleep(0.2)
        self.assertFalse(engine.is_running)
        self.assertEqual(len(backend.events), 7)
        self.assertEqual(engine.total_clicks, 7)

    def test_window_lock_pause_and_resume(self):
        backend = MockBackend(active_window_title="Browser")
        engine = ClickEngine(backend=backend)
        cfg = AppConfig(
            active_mode=ClickMode.BURST.value,
            burst=BurstConfig(count=5, delay_ms=0),
            window_lock=WindowLockConfig(enabled=True, window_title="Roblox"),
        )
        self.assertTrue(engine.trigger_burst(cfg))
        time.sleep(0.2)
        self.assertTrue(engine.is_running)
        self.assertEqual(len(backend.events), 0)

        backend.active_window_title = "Roblox - Game"
        time.sleep(0.35)
        self.assertFalse(engine.is_running)
        self.assertEqual(len(backend.events), 5)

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

    def test_profile_manager_crud_and_switch(self):
        with tempfile.TemporaryDirectory() as tmp:
            mgr = ProfileManager(Path(tmp) / "profiles.json")
            self.assertEqual(mgr.list_names(), ["Profile 1", "Profile 2", "Profile 3"])

            cfg1 = mgr.get_active_config()
            cfg1.burst.count = 77
            mgr.save_profile("Profile 1", cfg1)

            created = mgr.create_profile("Boss Farm")
            self.assertEqual(created, "Boss Farm")
            renamed = mgr.rename_profile("Boss Farm", "Raid Farm")
            self.assertEqual(renamed, "Raid Farm")
            self.assertIn("Raid Farm", mgr.list_names())

            switched = mgr.switch_by_index(0)
            self.assertIsNotNone(switched)
            self.assertEqual(switched[0], "Profile 1")
            self.assertEqual(switched[1].burst.count, 77)

            # Reload from disk
            reloaded = ProfileManager(Path(tmp) / "profiles.json")
            self.assertIn("Raid Farm", reloaded.list_names())
            self.assertEqual(reloaded.switch_to("Profile 1").burst.count, 77)

            reloaded.delete_profile("Raid Farm")
            self.assertNotIn("Raid Farm", reloaded.list_names())

    def test_updater_version_comparison(self):
        self.assertTrue(is_newer_version("v1.2.1", "1.2.0"))
        self.assertTrue(is_newer_version("v2.0.0", "1.2.0"))
        self.assertFalse(is_newer_version("v1.2.0", "1.2.0"))
        self.assertFalse(is_newer_version("v1.1.1", "1.2.0"))


class BindingTests(unittest.TestCase):
    def test_label_and_roundtrip(self):
        from core.hotkey_manager import format_binding_label, _canon
        from core.models import AppConfig
        self.assertEqual(format_binding_label("MOUSE4"), "Mouse 4")
        self.assertEqual(format_binding_label("MIDDLE"), "Chuột giữa")
        self.assertEqual(_canon("ctrl_l"), "CTRL")
        cfg = AppConfig(hotkey="'", burst_hotkey="MOUSE5")
        back = AppConfig.from_dict(cfg.to_dict())
        self.assertEqual((back.hotkey, back.burst_hotkey), ("'", "MOUSE5"))


if __name__ == "__main__":
    unittest.main()
