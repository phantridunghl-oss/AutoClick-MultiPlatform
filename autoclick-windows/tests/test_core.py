import tempfile
import time
import unittest
from pathlib import Path

from core.engine import ClickEngine
from core.macro_recorder import MacroRecorder
from core.models import (
    ActionType,
    AntiDetectionConfig,
    AppConfig,
    BurstConfig,
    ClickMode,
    MouseButton,
    PixelTriggerConfig,
    PixelTriggerMode,
    SingleTargetConfig,
    StopCondition,
    StopConditionType,
    TargetPoint,
    WindowLockConfig,
)
from core.pixel_scanner import rgb_changed, rgb_matches
from core.profiles import ProfileManager
from core.updater import APP_VERSION, is_newer_version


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

    def click_batch(self, count, button="left", pos=None):
        for _ in range(count):
            self.events.append(("click", button, pos))
        return count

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


class MockPixelScanner:
    def __init__(self, sequence):
        self._seq = list(sequence)
        self._idx = 0

    def grab_pixel(self, x, y):
        if not self._seq:
            return None
        val = self._seq[min(self._idx, len(self._seq) - 1)]
        self._idx += 1
        return val


class TestAutoClickerCore(unittest.TestCase):
    def test_preset_json_roundtrip(self):
        cfg = AppConfig(
            active_mode=ClickMode.MULTI.value,
            hotkey="Mouse4",
            countdown_seconds=5,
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
            pixel_trigger=PixelTriggerConfig(
                enabled=True,
                x=640,
                y=360,
                target_r=245,
                target_g=158,
                target_b=11,
                tolerance=15,
                mode=PixelTriggerMode.COLOR_CHANGED.value,
                action_mode="click",
            ),
        )
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "preset.json"
            cfg.save_json(p)
            loaded = AppConfig.load_json(p)
            self.assertEqual(loaded.hotkey, "Mouse4")
            self.assertEqual(loaded.countdown_seconds, 5)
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
            self.assertEqual(loaded.pixel_trigger.hex_color, "#F59E0B")
            self.assertEqual(loaded.pixel_trigger.mode, PixelTriggerMode.COLOR_CHANGED.value)

    def test_burst_click_exact_count_zero_delay_batched(self):
        backend = MockBackend()
        progress_updates = []
        engine = ClickEngine(
            backend=backend,
            on_burst_progress=lambda cur, tot: progress_updates.append((cur, tot)),
        )
        cfg = AppConfig(
            active_mode=ClickMode.BURST.value,
            burst=BurstConfig(count=50, delay_ms=0, button=MouseButton.LEFT.value),
        )
        self.assertTrue(engine.trigger_burst(cfg))
        time.sleep(0.15)
        self.assertFalse(engine.is_running)
        self.assertEqual(len(backend.events), 50)
        self.assertEqual(engine.total_clicks, 50)
        self.assertIn((50, 50), progress_updates)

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

    def test_pixel_color_match_and_trigger(self):
        self.assertTrue(rgb_matches((100, 150, 200), (112, 140, 215), tolerance=15))
        self.assertFalse(rgb_matches((100, 150, 200), (120, 150, 200), tolerance=15))
        self.assertTrue(rgb_changed((10, 10, 10), (40, 10, 10), tolerance=15))

        backend = MockBackend()
        scanner = MockPixelScanner([(0, 0, 0), (6, 182, 212)])
        engine = ClickEngine(backend=backend, pixel_scanner=scanner)
        cfg = AppConfig(
            pixel_trigger=PixelTriggerConfig(
                enabled=True,
                x=300,
                y=400,
                target_r=6,
                target_g=182,
                target_b=212,
                tolerance=15,
                mode=PixelTriggerMode.MATCH_COLOR.value,
                action_mode="click",
                poll_interval_ms=10,
            ),
            stop_condition=StopCondition(mode=StopConditionType.CYCLES.value, max_cycles=1),
        )
        self.assertTrue(engine.start_pixel_trigger(cfg))
        time.sleep(0.25)
        self.assertFalse(engine.is_running)
        self.assertEqual(len(backend.events), 1)
        self.assertEqual(backend.events[0], ("click", "left", (300, 400)))

    def test_macro_recorder_manual_sequence(self):
        rec = MacroRecorder()
        rec._recording = True
        rec._last_event_ts = time.perf_counter()
        rec.record_manual_click(100, 200)
        time.sleep(0.03)
        rec.record_manual_drag(100, 200, 300, 400, duration_ms=120)
        time.sleep(0.02)
        rec.record_manual_key("Space")
        steps = rec.steps
        self.assertEqual(len(steps), 3)
        self.assertEqual(steps[0].action, ActionType.SINGLE_CLICK.value)
        self.assertGreaterEqual(steps[0].delay_ms, 10)
        self.assertEqual(steps[1].action, ActionType.SWIPE.value)
        self.assertEqual((steps[1].swipe_end_x, steps[1].swipe_end_y), (300, 400))
        self.assertEqual(steps[2].action, ActionType.KEY_PRESS.value)
        self.assertEqual(steps[2].key_name, "Space")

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

            reloaded = ProfileManager(Path(tmp) / "profiles.json")
            self.assertIn("Raid Farm", reloaded.list_names())
            self.assertEqual(reloaded.switch_to("Profile 1").burst.count, 77)

            reloaded.delete_profile("Raid Farm")
            self.assertNotIn("Raid Farm", reloaded.list_names())

    def test_updater_version_comparison(self):
        self.assertEqual(APP_VERSION, "1.4.1")
        self.assertTrue(is_newer_version("v1.4.1", "1.4.0"))
        self.assertTrue(is_newer_version("v2.0.0", "1.4.0"))
        self.assertFalse(is_newer_version("v1.4.0", "1.4.0"))
        self.assertFalse(is_newer_version("v1.3.0", "1.4.0"))


class BindingTests(unittest.TestCase):
    def test_label_and_roundtrip(self):
        from core.hotkey_manager import _canon, format_binding_label
        from core.models import AppConfig

        self.assertEqual(format_binding_label("MOUSE4"), "Mouse 4")
        self.assertEqual(format_binding_label("MIDDLE"), "Chuột giữa")
        self.assertEqual(_canon("ctrl_l"), "CTRL")
        cfg = AppConfig(hotkey="'", burst_hotkey="MOUSE5")
        back = AppConfig.from_dict(cfg.to_dict())
        self.assertEqual((back.hotkey, back.burst_hotkey), ("'", "MOUSE5"))


if __name__ == "__main__":
    unittest.main()
