import tempfile
import time
import unittest
from pathlib import Path

from core.engine import ClickEngine
from core.hotkey_manager import HotkeyManager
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
    is_valid_emergency_stop_hotkey,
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
        self.assertEqual(APP_VERSION, "1.5.0")
        self.assertTrue(is_newer_version("v1.5.0", "1.4.3"))
        self.assertTrue(is_newer_version("v1.4.3", "1.4.2"))
        self.assertTrue(is_newer_version("v1.4.2", "1.4.1"))
        self.assertTrue(is_newer_version("v1.4.1", "1.4.0"))
        self.assertTrue(is_newer_version("v2.0.0", "1.4.0"))
        self.assertFalse(is_newer_version("v1.5.0", "1.5.0"))
        self.assertFalse(is_newer_version("v1.3.0", "1.4.0"))

    def test_stop_non_blocking_and_rejects_start_while_worker_alive(self):
        import threading

        entered = threading.Event()
        release = threading.Event()

        class BlockingBackend(MockBackend):
            def click(self, button="left", pos=None):
                entered.set()
                release.wait(timeout=2.0)
                self.events.append(("click", button, pos))
                return True

        backend = BlockingBackend()
        engine = ClickEngine(backend=backend)
        cfg = AppConfig(
            active_mode=ClickMode.SINGLE.value,
            single=SingleTargetConfig(use_current_pos=True, interval_ms=0),
        )
        self.assertTrue(engine.start(cfg))
        self.assertTrue(entered.wait(timeout=1.0))

        t0 = time.perf_counter()
        engine.stop()
        elapsed = time.perf_counter() - t0
        self.assertLess(elapsed, 0.25)
        self.assertTrue(engine.has_live_worker)
        self.assertFalse(engine.start(cfg))
        self.assertFalse(engine.trigger_burst(cfg))
        self.assertFalse(engine.start_pixel_trigger(cfg))
        self.assertFalse(engine.start_hold_burst(cfg))

        release.set()
        deadline = time.perf_counter() + 1.0
        while engine.has_live_worker and time.perf_counter() < deadline:
            time.sleep(0.01)
        self.assertFalse(engine.has_live_worker)
        self.assertTrue(engine.start(cfg))
        engine.stop(wait=True, timeout=1.0)

    def test_anti_detection_current_pos_no_drift(self):
        class CursorTrackingBackend(MockBackend):
            def __init__(self, start_pos):
                super().__init__()
                self.cursor_pos = start_pos

            def get_cursor_pos(self):
                return self.cursor_pos

            def click(self, button="left", pos=None):
                if pos is not None:
                    self.cursor_pos = pos
                self.events.append(("click", button, self.cursor_pos))
                return True

        # Single mode (use_current_pos=True)
        single_backend = CursorTrackingBackend((500, 500))
        single_engine = ClickEngine(backend=single_backend)
        single_cfg = AppConfig(
            active_mode=ClickMode.SINGLE.value,
            single=SingleTargetConfig(use_current_pos=True, interval_ms=0),
            anti_detection=AntiDetectionConfig(enabled=True, time_jitter_ms=0, pos_jitter_px=5),
            stop_condition=StopCondition(mode=StopConditionType.MAX_CLICKS.value, max_clicks=40),
        )
        self.assertTrue(single_engine.start(single_cfg))
        deadline = time.perf_counter() + 2.0
        while single_engine.has_live_worker and time.perf_counter() < deadline:
            time.sleep(0.01)
        self.assertEqual(len(single_backend.events), 40)
        for _, _, (x, y) in single_backend.events:
            self.assertTrue(495 <= x <= 505, f"Single X drifted to {x}")
            self.assertTrue(495 <= y <= 505, f"Single Y drifted to {y}")

        # Burst mode (use_fixed_pos=False)
        burst_backend = CursorTrackingBackend((500, 500))
        burst_engine = ClickEngine(backend=burst_backend)
        burst_cfg = AppConfig(
            active_mode=ClickMode.BURST.value,
            burst=BurstConfig(count=40, delay_ms=0, use_fixed_pos=False),
            anti_detection=AntiDetectionConfig(enabled=True, time_jitter_ms=0, pos_jitter_px=5),
        )
        self.assertTrue(burst_engine.trigger_burst(burst_cfg))
        deadline = time.perf_counter() + 2.0
        while burst_engine.has_live_worker and time.perf_counter() < deadline:
            time.sleep(0.01)
        self.assertEqual(len(burst_backend.events), 40)
        for _, _, (x, y) in burst_backend.events:
            self.assertTrue(495 <= x <= 505, f"Burst X drifted to {x}")
            self.assertTrue(495 <= y <= 505, f"Burst Y drifted to {y}")

    def test_pixel_match_color_rising_edge_only(self):
        # Case 1: non-match -> match -> match -> non-match -> match -> match => exactly 2 triggers
        backend1 = MockBackend()
        scanner1 = MockPixelScanner(
            [
                (0, 0, 0),
                (6, 182, 212),
                (6, 182, 212),
                (6, 182, 212),
                (0, 0, 0),
                (6, 182, 212),
                (6, 182, 212),
            ]
        )
        engine1 = ClickEngine(backend=backend1, pixel_scanner=scanner1)
        cfg1 = AppConfig(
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
            stop_condition=StopCondition(mode=StopConditionType.INFINITE.value),
        )
        self.assertTrue(engine1.start_pixel_trigger(cfg1))
        time.sleep(0.45)
        engine1.stop(wait=True, timeout=1.0)
        self.assertEqual(len(backend1.events), 2)

        # Case 2: already matching from start => 0 triggers
        backend2 = MockBackend()
        scanner2 = MockPixelScanner([(6, 182, 212), (6, 182, 212), (6, 182, 212)])
        engine2 = ClickEngine(backend=backend2, pixel_scanner=scanner2)
        self.assertTrue(engine2.start_pixel_trigger(cfg1))
        time.sleep(0.25)
        engine2.stop(wait=True, timeout=1.0)
        self.assertEqual(len(backend2.events), 0)

    def test_macro_recorder_ignores_app_window_clicks(self):
        rec = MacroRecorder(should_ignore_point=lambda x, y: 0 <= x <= 430 and 0 <= y <= 470)
        rec._recording = True
        rec._last_event_ts = time.perf_counter()

        # Inside app window -> ignored
        rec._on_click(100, 100, "left", True)
        rec._on_click(100, 100, "left", False)
        # Outside app window -> recorded
        rec._on_click(800, 600, "left", True)
        rec._on_click(800, 600, "left", False)

        steps = rec.steps
        self.assertEqual(len(steps), 1)
        self.assertEqual((steps[0].x, steps[0].y), (800, 600))

    def test_send_input_blocked_does_not_increment_clicks_and_warns_admin(self):
        class BlockedBackend(MockBackend):
            def click(self, button="left", pos=None):
                return False

            def click_batch(self, count, button="left", pos=None):
                return 0

        warnings = []
        backend = BlockedBackend()
        engine = ClickEngine(backend=backend, on_input_blocked=lambda msg: warnings.append(msg))

        # Single mode
        single_cfg = AppConfig(
            active_mode=ClickMode.SINGLE.value,
            single=SingleTargetConfig(use_current_pos=True, interval_ms=0),
            stop_condition=StopCondition(mode=StopConditionType.CYCLES.value, max_cycles=3),
        )
        self.assertTrue(engine.start(single_cfg))
        deadline = time.perf_counter() + 1.0
        while engine.has_live_worker and time.perf_counter() < deadline:
            time.sleep(0.01)
        self.assertEqual(engine.total_clicks, 0)
        self.assertTrue(any("hãy chạy app bằng quyền admin" in w for w in warnings))

        # Burst batched mode must break cleanly without infinite loop
        warnings.clear()
        burst_cfg = AppConfig(
            active_mode=ClickMode.BURST.value,
            burst=BurstConfig(count=20, delay_ms=0),
        )
        self.assertTrue(engine.trigger_burst(burst_cfg))
        deadline = time.perf_counter() + 1.0
        while engine.has_live_worker and time.perf_counter() < deadline:
            time.sleep(0.01)
        self.assertFalse(engine.has_live_worker)
        self.assertEqual(engine.total_clicks, 0)
        self.assertTrue(any("hãy chạy app bằng quyền admin" in w for w in warnings))

    def test_uipi_admin_warning_pre_run_non_blocking_and_non_repeating(self):
        class AdminBackend(MockBackend):
            def __init__(self):
                super().__init__()
                self.checks = 0

            def is_foreground_window_requires_admin(self) -> bool:
                self.checks += 1
                return True

        warnings = []
        states = []
        backend = AdminBackend()
        engine = ClickEngine(
            backend=backend,
            on_state_change=lambda running, text: states.append((running, text)),
            on_input_blocked=lambda msg: warnings.append(msg),
        )
        cfg = AppConfig(
            active_mode=ClickMode.SINGLE.value,
            single=SingleTargetConfig(use_current_pos=True, interval_ms=0),
            stop_condition=StopCondition(mode=StopConditionType.MAX_CLICKS.value, max_clicks=10),
        )
        self.assertTrue(engine.start(cfg))
        deadline = time.perf_counter() + 2.0
        while engine.has_live_worker and time.perf_counter() < deadline:
            time.sleep(0.01)

        expected_msg = "Cửa sổ này chạy quyền admin, hãy chạy AutoClick bằng quyền admin"
        self.assertEqual(warnings, [expected_msg])
        self.assertEqual(len(backend.events), 10)
        self.assertEqual(engine.total_clicks, 10)
        self.assertTrue(states)
        self.assertFalse(states[-1][0])
        self.assertIn(expected_msg, states[-1][1])

    def test_uipi_admin_check_throttled_and_detects_mid_run_switch(self):
        # Part A: default 1.0s throttle prevents checking on every click
        class CountingBackend(MockBackend):
            def __init__(self):
                super().__init__()
                self.checks = 0
                self.requires_admin = False

            def is_foreground_window_requires_admin(self) -> bool:
                self.checks += 1
                return self.requires_admin

        backend_a = CountingBackend()
        engine_a = ClickEngine(backend=backend_a)
        cfg_a = AppConfig(
            active_mode=ClickMode.SINGLE.value,
            single=SingleTargetConfig(use_current_pos=True, interval_ms=0),
            stop_condition=StopCondition(mode=StopConditionType.MAX_CLICKS.value, max_clicks=30),
        )
        self.assertTrue(engine_a.start(cfg_a))
        deadline = time.perf_counter() + 2.0
        while engine_a.has_live_worker and time.perf_counter() < deadline:
            time.sleep(0.01)
        self.assertEqual(len(backend_a.events), 30)
        self.assertLessEqual(backend_a.checks, 2)

        # Part B: switching foreground window to Admin mid-run triggers warning once without blocking
        warnings = []
        backend_b = CountingBackend()
        engine_b = ClickEngine(backend=backend_b, on_input_blocked=lambda msg: warnings.append(msg))
        engine_b.UIPI_CHECK_INTERVAL_SEC = 0.03
        cfg_b = AppConfig(
            active_mode=ClickMode.SINGLE.value,
            single=SingleTargetConfig(use_current_pos=True, interval_ms=15),
            stop_condition=StopCondition(mode=StopConditionType.MAX_CLICKS.value, max_clicks=12),
        )
        self.assertTrue(engine_b.start(cfg_b))
        time.sleep(0.04)
        backend_b.requires_admin = True
        deadline = time.perf_counter() + 2.0
        while engine_b.has_live_worker and time.perf_counter() < deadline:
            time.sleep(0.01)
        self.assertEqual(len(backend_b.events), 12)
        self.assertEqual(warnings, [ClickEngine.ADMIN_REQUIRED_MSG])

    def test_emergency_stop_hotkey_model_compat_and_validation(self):
        # Default and roundtrip
        cfg_default = AppConfig()
        self.assertEqual(cfg_default.emergency_stop_hotkey, "F8")
        cfg_custom = AppConfig(emergency_stop_hotkey="F7")
        self.assertEqual(AppConfig.from_dict(cfg_custom.to_dict()).emergency_stop_hotkey, "F7")

        # Legacy JSON without emergency_stop_hotkey defaults to F8
        legacy = {"active_mode": "single", "hotkey": "F6"}
        self.assertEqual(AppConfig.from_dict(legacy).emergency_stop_hotkey, "F8")

        # Legacy JSON whose Start hotkey is already F8 gets resolved to a non-conflicting fallback
        legacy_conflict = {"active_mode": "single", "hotkey": "F8"}
        resolved = AppConfig.from_dict(legacy_conflict).emergency_stop_hotkey
        self.assertNotIn(resolved.upper(), ("F8", "F9"))
        self.assertTrue(resolved)

        # Validation rejects Start, Burst, and F9
        self.assertFalse(is_valid_emergency_stop_hotkey("F6", "F6", "MOUSE4"))
        self.assertFalse(is_valid_emergency_stop_hotkey("mouse4", "F6", "MOUSE4"))
        self.assertFalse(is_valid_emergency_stop_hotkey("F9", "F6", "MOUSE4"))
        self.assertFalse(is_valid_emergency_stop_hotkey("f9", "F6", ""))
        self.assertFalse(is_valid_emergency_stop_hotkey("", "F6", ""))
        self.assertTrue(is_valid_emergency_stop_hotkey("F8", "F6", "MOUSE4"))

    def test_emergency_stop_hotkey_manager_and_stops_all(self):
        class FakeKey:
            def __init__(self, name: str):
                self.name = name
                self.char = None

        events = []
        backend = MockBackend()
        engine = ClickEngine(backend=backend)
        rec = MacroRecorder(stop_key="F9", emergency_stop_key="F8")
        rec._recording = True
        rec._last_event_ts = time.perf_counter()

        def _emergency_stop():
            events.append("emergency")
            engine.stop()
            rec.stop()

        hm = HotkeyManager(
            hotkey="F6",
            burst_hotkey="F7",
            emergency_stop_hotkey="F8",
            on_trigger_press=lambda: events.append("trigger"),
            on_burst_press=lambda: events.append("burst"),
            on_emergency_stop=_emergency_stop,
        )

        # Start engine in infinite mode and press F8 even while trigger hotkey is held
        cfg = AppConfig(
            active_mode=ClickMode.SINGLE.value,
            single=SingleTargetConfig(use_current_pos=True, interval_ms=5),
            stop_condition=StopCondition(mode=StopConditionType.INFINITE.value),
        )
        self.assertTrue(engine.start(cfg))
        self.assertTrue(engine.is_running)

        hm._is_pressed = True
        hm._handle_key_press(FakeKey("f8"))

        self.assertEqual(events, ["emergency"])
        deadline = time.perf_counter() + 1.0
        while engine.has_live_worker and time.perf_counter() < deadline:
            time.sleep(0.01)
        self.assertFalse(engine.is_running)
        self.assertFalse(engine.has_live_worker)
        self.assertFalse(rec.is_recording)

        # Pressing F8 again never starts anything
        hm._handle_key_press(FakeKey("f8"))
        self.assertEqual(events, ["emergency", "emergency"])
        self.assertFalse(engine.is_running)
        self.assertFalse(engine.has_live_worker)

        # MacroRecorder stops on emergency_stop_key without recording F8 itself
        rec2 = MacroRecorder(stop_key="F9", emergency_stop_key="F8")
        rec2._recording = True
        rec2._last_event_ts = time.perf_counter()
        rec2._on_key_press(FakeKey("f8"))
        deadline = time.perf_counter() + 1.0
        while rec2.is_recording and time.perf_counter() < deadline:
            time.sleep(0.01)
        self.assertFalse(rec2.is_recording)
        self.assertEqual(rec2.steps, [])

    def test_adaptive_ui_queue_relaxes_when_idle_and_logs_errors(self):
        from core.ui_queue import UI_POLL_ACTIVE_MS, UI_POLL_IDLE_MS, AdaptiveUIQueue

        q = AdaptiveUIQueue(active_ms=UI_POLL_ACTIVE_MS, idle_ms=UI_POLL_IDLE_MS, burst_hold_sec=0.2)
        t0 = time.perf_counter()
        self.assertEqual(q.next_poll_ms(is_active=True, now=t0 + 5.0), UI_POLL_ACTIVE_MS)
        self.assertEqual(q.next_poll_ms(is_active=False, now=t0 + 0.05), UI_POLL_ACTIVE_MS)
        self.assertEqual(q.next_poll_ms(is_active=False, now=t0 + 0.5), UI_POLL_IDLE_MS)

        results = []
        errors = []
        q.put_nowait(lambda: results.append("first"))
        q.put_nowait(lambda: (_ for _ in ()).throw(RuntimeError("boom")))
        q.put_nowait(lambda: results.append("after_error"))
        # Non-empty queue stays on active polling interval
        self.assertEqual(q.next_poll_ms(is_active=False, now=time.perf_counter() + 5.0), UI_POLL_ACTIVE_MS)

        drained = q.drain(max_items=50, on_error=lambda e: errors.append(str(e)))
        self.assertEqual(drained, 3)
        self.assertEqual(results, ["first", "after_error"])
        self.assertEqual(errors, ["boom"])
        # Immediately after draining, stays active during burst hold then relaxes to idle
        now = time.perf_counter()
        self.assertEqual(q.next_poll_ms(is_active=False, now=now + 0.05), UI_POLL_ACTIVE_MS)
        self.assertEqual(q.next_poll_ms(is_active=False, now=now + 0.5), UI_POLL_IDLE_MS)

    def test_precise_sleep_10ms_accuracy_and_stop(self):
        import threading
        from core.win32_input import precise_sleep

        t0 = time.perf_counter()
        precise_sleep(0.010)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        self.assertGreaterEqual(elapsed_ms, 8.5)
        self.assertLess(elapsed_ms, 40.0)

        stop = threading.Event()
        stop.set()
        t1 = time.perf_counter()
        precise_sleep(1.0, stop_checker=stop.is_set)
        self.assertLess(time.perf_counter() - t1, 0.05)

    def test_design_tokens_sync_and_mini_bar_pos_persistence(self):
        import ast
        import json

        # 1. Verify root design_tokens.json matches ui/theme.py fallback verbatim
        tokens_path = Path(__file__).resolve().parent.parent.parent / "design_tokens.json"
        self.assertTrue(tokens_path.exists(), "design_tokens.json must exist at repo root")
        root_tokens = json.loads(tokens_path.read_text(encoding="utf-8"))

        theme_path = Path(__file__).resolve().parent.parent / "ui" / "theme.py"
        tree = ast.parse(theme_path.read_text(encoding="utf-8"))
        fallback = None
        for node in tree.body:
            target_id = None
            if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                target_id = node.targets[0].id
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                target_id = node.target.id
            if target_id == "_DEFAULT_TOKENS" and node.value is not None:
                fallback = ast.literal_eval(node.value)
                break
        self.assertIsNotNone(fallback, "_DEFAULT_TOKENS must be defined in ui/theme.py")
        self.assertEqual(fallback["colors"], root_tokens["colors"])
        self.assertEqual(fallback["spacing"], root_tokens["spacing"])
        self.assertEqual(fallback["radius"], root_tokens["radius"])
        self.assertEqual(fallback["typography"], root_tokens["typography"])
        self.assertEqual(fallback["touch"], root_tokens["touch"])
        self.assertEqual(fallback["animation"], root_tokens["animation"])

        # 2. Verify legacy profiles.json without ui_state loads cleanly and Mini Bar position persists
        with tempfile.TemporaryDirectory() as tmp:
            pfile = Path(tmp) / "profiles.json"
            pfile.write_text(
                json.dumps(
                    {
                        "active_profile": "Profile 1",
                        "profiles": {"Profile 1": AppConfig().to_dict()},
                    }
                ),
                encoding="utf-8",
            )
            mgr = ProfileManager(pfile)
            self.assertIsNone(mgr.get_mini_bar_pos())
            mgr.set_mini_bar_pos(240, 160)

            reloaded = ProfileManager(pfile)
            self.assertEqual(reloaded.get_mini_bar_pos(), (240, 160))
            self.assertEqual(reloaded.get_active_name(), "Profile 1")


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
