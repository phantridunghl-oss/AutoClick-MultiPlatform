from __future__ import annotations

import random
import threading
import time
from typing import Callable, Optional, Tuple

from .models import (
    ActionType,
    AntiDetectionConfig,
    AppConfig,
    ClickMode,
    PixelTriggerMode,
    StopCondition,
    StopConditionType,
    TargetPoint,
)
from .pixel_scanner import PixelScanner, rgb_changed, rgb_matches
from .win32_input import Win32InputBackend, precise_sleep


class ClickEngine:
    """Zero-Lag multi-mode AutoClick engine with Batched Burst, Pixel Color Trigger, Countdown & Window Lock."""

    INPUT_BLOCKED_MSG = "Input bị chặn — hãy chạy app bằng quyền admin"
    ADMIN_REQUIRED_MSG = "Cửa sổ này chạy quyền admin, hãy chạy AutoClick bằng quyền admin"
    UIPI_CHECK_INTERVAL_SEC = 1.0

    def __init__(
        self,
        backend: Optional[Win32InputBackend] = None,
        pixel_scanner: Optional[PixelScanner] = None,
        on_state_change: Optional[Callable[[bool, str], None]] = None,
        on_stats_update: Optional[Callable[[int, int], None]] = None,
        on_burst_progress: Optional[Callable[[int, int], None]] = None,
        on_countdown: Optional[Callable[[int], None]] = None,
        on_input_blocked: Optional[Callable[[str], None]] = None,
    ) -> None:
        self.backend = backend or Win32InputBackend()
        self.pixel_scanner = pixel_scanner or PixelScanner()
        self.on_state_change = on_state_change
        self.on_stats_update = on_stats_update
        self.on_burst_progress = on_burst_progress
        self.on_countdown = on_countdown
        self.on_input_blocked = on_input_blocked

        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._worker: Optional[threading.Thread] = None
        self._running = False
        self._blocked_notified = False
        self._uipi_warned = False
        self._last_uipi_check_ts: float = 0.0
        self._total_clicks = 0
        self._completed_cycles = 0

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def has_live_worker(self) -> bool:
        worker = self._worker
        return worker is not None and worker.is_alive()

    @property
    def total_clicks(self) -> int:
        return self._total_clicks

    @property
    def completed_cycles(self) -> int:
        return self._completed_cycles

    def _emit_state(self, running: bool, status_text: str) -> None:
        self._running = running
        if self.on_state_change:
            try:
                self.on_state_change(running, status_text)
            except Exception:
                pass

    def _emit_stats(self) -> None:
        if self.on_stats_update:
            try:
                self.on_stats_update(self._total_clicks, self._completed_cycles)
            except Exception:
                pass

    def _emit_burst_progress(self, current: int, total: int) -> None:
        if self.on_burst_progress:
            try:
                self.on_burst_progress(current, total)
            except Exception:
                pass

    def _emit_countdown(self, seconds_left: int) -> None:
        if self.on_countdown:
            try:
                self.on_countdown(seconds_left)
            except Exception:
                pass

    def _handle_input_blocked(self) -> None:
        if not self._blocked_notified:
            self._blocked_notified = True
            self._emit_state(self._running, f"⚠ {self.INPUT_BLOCKED_MSG}")
            if self.on_input_blocked:
                try:
                    self.on_input_blocked(self.INPUT_BLOCKED_MSG)
                except Exception:
                    pass

    def _check_foreground_elevation(self, force: bool = False) -> bool:
        checker = getattr(self.backend, "is_foreground_window_requires_admin", None)
        if checker is None:
            return False
        now = time.perf_counter()
        if not force and (now - self._last_uipi_check_ts) < self.UIPI_CHECK_INTERVAL_SEC:
            return False
        self._last_uipi_check_ts = now
        try:
            requires_admin = bool(checker())
        except Exception:
            requires_admin = False
        if requires_admin:
            if not self._uipi_warned:
                self._uipi_warned = True
                self._emit_state(self._running, f"⚠ {self.ADMIN_REQUIRED_MSG}")
                if self.on_input_blocked:
                    try:
                        self.on_input_blocked(self.ADMIN_REQUIRED_MSG)
                    except Exception:
                        pass
            return True
        return False

    def _active_status_text(self, resume_status: str) -> str:
        if self._uipi_warned:
            return f"⚠ {self.ADMIN_REQUIRED_MSG}"
        return resume_status

    def _run_countdown(self, seconds: int) -> bool:
        """Run an interruptible countdown before executing. Returns False if stopped."""
        sec = max(0, min(60, int(seconds)))
        if sec <= 0:
            return True
        try:
            for remaining in range(sec, 0, -1):
                if self._stop_event.is_set():
                    return False
                self._emit_countdown(remaining)
                if not self._uipi_warned:
                    self._emit_state(True, f"⏳ Bắt đầu sau {remaining}s...")
                precise_sleep(1.0, self._stop_event.is_set)
            return not self._stop_event.is_set()
        finally:
            self._emit_countdown(0)

    def _apply_pos_jitter(
        self, pos: Optional[Tuple[int, int]], anti: AntiDetectionConfig
    ) -> Optional[Tuple[int, int]]:
        if pos is None:
            if not anti.enabled or anti.pos_jitter_px <= 0:
                return None
            cx, cy = self.backend.get_cursor_pos()
            dx = random.randint(-anti.pos_jitter_px, anti.pos_jitter_px)
            dy = random.randint(-anti.pos_jitter_px, anti.pos_jitter_px)
            return (cx + dx, cy + dy)
        if not anti.enabled or anti.pos_jitter_px <= 0:
            return pos
        dx = random.randint(-anti.pos_jitter_px, anti.pos_jitter_px)
        dy = random.randint(-anti.pos_jitter_px, anti.pos_jitter_px)
        return (pos[0] + dx, pos[1] + dy)

    def _apply_time_jitter_sec(self, base_ms: int, anti: AntiDetectionConfig) -> float:
        if base_ms <= 0 and (not anti.enabled or anti.time_jitter_ms <= 0):
            return 0.0
        jitter = 0
        if anti.enabled and anti.time_jitter_ms > 0:
            jitter = random.randint(-anti.time_jitter_ms, anti.time_jitter_ms)
        return max(0, base_ms + jitter) / 1000.0

    def _should_stop_condition(
        self, stop_cfg: StopCondition, cycles_done: int, start_time: float
    ) -> bool:
        if self._stop_event.is_set():
            return True
        if stop_cfg.mode == StopConditionType.CYCLES.value:
            return cycles_done >= stop_cfg.max_cycles
        if stop_cfg.mode == StopConditionType.DURATION.value:
            return (time.perf_counter() - start_time) >= stop_cfg.duration_seconds
        if stop_cfg.mode == StopConditionType.MAX_CLICKS.value:
            return self._total_clicks >= stop_cfg.max_clicks
        return False

    def _is_target_window_active(self, config: AppConfig) -> bool:
        lock_cfg = config.window_lock
        if not lock_cfg.enabled or not lock_cfg.window_title.strip():
            return True
        getter = getattr(self.backend, "get_foreground_window_title", None)
        if getter is None:
            return True
        current_title = getter() or ""
        return lock_cfg.window_title.strip().lower() in current_title.lower()

    def _wait_for_target_window(self, config: AppConfig, resume_status: str) -> bool:
        if self._is_target_window_active(config):
            return True
        self._emit_state(True, f"⏸ Tạm dừng (đợi cửa sổ: {config.window_lock.window_title})")
        while not self._stop_event.is_set():
            if self._is_target_window_active(config):
                self._emit_state(True, self._active_status_text(resume_status))
                return True
            precise_sleep(0.15, self._stop_event.is_set)
        return False

    def _perform_action(
        self,
        action: str,
        button: str,
        pos: Optional[Tuple[int, int]],
        hold_ms: int = 300,
        swipe_end: Optional[Tuple[int, int]] = None,
        swipe_duration_ms: int = 250,
        key_name: str = "Space",
        scroll_amount: int = 3,
    ) -> bool:
        if action == ActionType.DOUBLE_CLICK.value:
            res = self.backend.double_click(button=button, pos=pos)
        elif action == ActionType.LONG_PRESS.value:
            res = self.backend.long_press(
                button=button,
                pos=pos,
                hold_ms=hold_ms,
                stop_checker=self._stop_event.is_set,
            )
        elif action == ActionType.SWIPE.value and swipe_end is not None:
            start = pos if pos is not None else self.backend.get_cursor_pos()
            res = self.backend.swipe(
                start_pos=start,
                end_pos=swipe_end,
                duration_ms=swipe_duration_ms,
                button=button,
                stop_checker=self._stop_event.is_set,
            )
        elif action == ActionType.KEY_PRESS.value:
            res = self.backend.key_press(key_name=key_name)
        elif action == ActionType.SCROLL_UP.value:
            res = self.backend.scroll(direction="up", amount=scroll_amount, pos=pos)
        elif action == ActionType.SCROLL_DOWN.value:
            res = self.backend.scroll(direction="down", amount=scroll_amount, pos=pos)
        else:
            res = self.backend.click(button=button, pos=pos)

        if res is False:
            self._handle_input_blocked()
            return False

        self._total_clicks += 1
        return True

    def _reset_run_state(self) -> None:
        self._stop_event.clear()
        self._blocked_notified = False
        self._uipi_warned = False
        self._last_uipi_check_ts = 0.0
        self._total_clicks = 0
        self._completed_cycles = 0
        self._running = True

    def trigger_burst(self, config: AppConfig, skip_countdown: bool = False) -> bool:
        """Fire a one-shot Burst sequence of N clicks (batched SendInput for 0-5ms) and stop."""
        with self._lock:
            if self._running or self.has_live_worker:
                return False
            self._reset_run_state()
            self._worker = threading.Thread(
                target=self._run_burst_worker,
                args=(config, skip_countdown),
                daemon=True,
                name="AutoClick-BurstWorker",
            )
            self._worker.start()
            return True

    def start(self, config: AppConfig, force_mode: Optional[str] = None) -> bool:
        """Start continuous execution (Single, Multi-Target, or Burst)."""
        mode = force_mode or config.active_mode
        if mode == ClickMode.BURST.value:
            return self.trigger_burst(config)

        with self._lock:
            if self._running or self.has_live_worker:
                return False
            self._reset_run_state()
            target_fn = (
                self._run_multi_worker
                if mode == ClickMode.MULTI.value
                else self._run_single_worker
            )
            self._worker = threading.Thread(
                target=target_fn,
                args=(config,),
                daemon=True,
                name=f"AutoClick-{mode}Worker",
            )
            self._worker.start()
            return True

    def start_pixel_trigger(self, config: AppConfig) -> bool:
        """Start background Pixel Color Trigger watcher using mss 1x1 capture."""
        with self._lock:
            if self._running or self.has_live_worker:
                return False
            self._reset_run_state()
            self._worker = threading.Thread(
                target=self._run_pixel_trigger_worker,
                args=(config,),
                daemon=True,
                name="AutoClick-PixelTriggerWorker",
            )
            self._worker.start()
            return True

    def start_hold_burst(self, config: AppConfig) -> bool:
        """Continuous high-speed burst loop while trigger key/button is held."""
        with self._lock:
            if self._running or self.has_live_worker:
                return False
            self._reset_run_state()
            self._worker = threading.Thread(
                target=self._run_hold_burst_worker,
                args=(config,),
                daemon=True,
                name="AutoClick-HoldBurstWorker",
            )
            self._worker.start()
            return True

    def stop(self, wait: bool = False, timeout: float = 1.0) -> None:
        with self._lock:
            self._stop_event.set()
            worker = self._worker
            self._running = False
        if wait and worker and worker.is_alive() and worker is not threading.current_thread():
            worker.join(timeout=timeout)
        self._emit_countdown(0)
        self._emit_burst_progress(0, 1)
        self._emit_state(False, "Đã dừng")

    def _execute_burst_sequence(self, config: AppConfig, resume_status: str) -> None:
        burst = config.burst
        anti = config.anti_detection
        count = max(1, min(10000, burst.count))
        # Anchor current cursor once at start so Anti-Detection jitter does not drift (W2)
        if burst.use_fixed_pos:
            base_pos: Optional[Tuple[int, int]] = (burst.fixed_x, burst.fixed_y)
        elif anti.enabled and anti.pos_jitter_px > 0:
            base_pos = self.backend.get_cursor_pos()
        else:
            base_pos = None
        batch_fn = getattr(self.backend, "click_batch", None)
        can_batch = (
            batch_fn is not None
            and burst.delay_ms <= 5
            and burst.action == ActionType.SINGLE_CLICK.value
            and not anti.enabled
        )

        self._emit_burst_progress(0, count)
        done = 0
        if can_batch:
            chunk_cap = 25 if burst.delay_ms == 0 else 5
            while done < count:
                if self._stop_event.is_set():
                    break
                if not self._wait_for_target_window(config, resume_status):
                    break
                self._check_foreground_elevation(force=False)
                chunk = min(chunk_cap, count - done)
                sent = batch_fn(chunk, button=burst.button, pos=base_pos)
                if sent <= 0:
                    self._handle_input_blocked()
                    break
                done += sent
                self._total_clicks += sent
                self._emit_stats()
                self._emit_burst_progress(done, count)
                if done < count and burst.delay_ms > 0:
                    precise_sleep((burst.delay_ms * chunk) / 1000.0, self._stop_event.is_set)
        else:
            for i in range(count):
                if self._stop_event.is_set():
                    break
                if not self._wait_for_target_window(config, resume_status):
                    break
                self._check_foreground_elevation(force=False)
                pos = self._apply_pos_jitter(base_pos, anti)
                self._perform_action(action=burst.action, button=burst.button, pos=pos)
                done = i + 1
                if done % 5 == 0 or done == count:
                    self._emit_stats()
                    self._emit_burst_progress(done, count)
                if i < count - 1:
                    delay_s = self._apply_time_jitter_sec(burst.delay_ms, anti)
                    precise_sleep(delay_s, self._stop_event.is_set)

    def _run_burst_worker(self, config: AppConfig, skip_countdown: bool = False) -> None:
        burst = config.burst
        count = max(1, min(10000, burst.count))
        resume_status = f"Đang chạy Burst {count}x..."
        try:
            self._check_foreground_elevation(force=True)
            if not skip_countdown and not self._run_countdown(config.countdown_seconds):
                return
            self._check_foreground_elevation(force=True)
            self._emit_state(True, self._active_status_text(resume_status))
            self._execute_burst_sequence(config, resume_status)
            self._completed_cycles = 1
            self._emit_stats()
        finally:
            if self._uipi_warned:
                self._emit_state(False, f"⚠ {self.ADMIN_REQUIRED_MSG}")
            elif self._blocked_notified and self._total_clicks == 0:
                self._emit_state(False, f"⚠ {self.INPUT_BLOCKED_MSG}")
            else:
                self._emit_state(False, f"Hoàn thành Burst ({self._total_clicks} clicks)")

    def _run_hold_burst_worker(self, config: AppConfig) -> None:
        burst = config.burst
        anti = config.anti_detection
        resume_status = "Hold-to-Auto đang chạy..."
        self._check_foreground_elevation(force=True)
        self._emit_state(True, self._active_status_text(resume_status))
        batch_fn = getattr(self.backend, "click_batch", None)
        can_batch = (
            batch_fn is not None
            and burst.delay_ms <= 5
            and burst.action == ActionType.SINGLE_CLICK.value
            and not anti.enabled
        )
        try:
            if burst.use_fixed_pos:
                base_pos: Optional[Tuple[int, int]] = (burst.fixed_x, burst.fixed_y)
            elif anti.enabled and anti.pos_jitter_px > 0:
                base_pos = self.backend.get_cursor_pos()
            else:
                base_pos = None
            while not self._stop_event.is_set():
                if not self._wait_for_target_window(config, resume_status):
                    break
                self._check_foreground_elevation(force=False)
                if can_batch:
                    sent = batch_fn(4, button=burst.button, pos=base_pos)
                    if sent <= 0:
                        self._handle_input_blocked()
                        precise_sleep(0.1, self._stop_event.is_set)
                        continue
                    self._total_clicks += sent
                    self._emit_stats()
                    if burst.delay_ms > 0:
                        precise_sleep((burst.delay_ms * sent) / 1000.0, self._stop_event.is_set)
                else:
                    pos = self._apply_pos_jitter(base_pos, anti)
                    self._perform_action(action=burst.action, button=burst.button, pos=pos)
                    if self._total_clicks % 5 == 0:
                        self._emit_stats()
                    delay_s = self._apply_time_jitter_sec(burst.delay_ms, anti)
                    precise_sleep(delay_s, self._stop_event.is_set)
            self._emit_stats()
        finally:
            if self._uipi_warned:
                self._emit_state(False, f"⚠ {self.ADMIN_REQUIRED_MSG}")
            elif self._blocked_notified and self._total_clicks == 0:
                self._emit_state(False, f"⚠ {self.INPUT_BLOCKED_MSG}")
            else:
                self._emit_state(False, f"Đã thả phím ({self._total_clicks} clicks)")

    def _run_single_worker(self, config: AppConfig) -> None:
        single = config.single
        stop_cfg = config.stop_condition
        anti = config.anti_detection
        resume_status = "Đang chạy Single Target..."
        try:
            self._check_foreground_elevation(force=True)
            if not self._run_countdown(config.countdown_seconds):
                return
            self._check_foreground_elevation(force=True)
            start_time = time.perf_counter()
            self._emit_state(True, self._active_status_text(resume_status))
            if single.use_current_pos:
                base_pos: Optional[Tuple[int, int]] = (
                    self.backend.get_cursor_pos()
                    if (anti.enabled and anti.pos_jitter_px > 0)
                    else None
                )
            else:
                base_pos = (single.x, single.y)
            while not self._should_stop_condition(stop_cfg, self._completed_cycles, start_time):
                if not self._wait_for_target_window(config, resume_status):
                    break
                self._check_foreground_elevation(force=False)
                pos = self._apply_pos_jitter(base_pos, anti)
                self._perform_action(
                    action=single.action,
                    button=single.button,
                    pos=pos,
                    hold_ms=single.hold_ms,
                )
                self._completed_cycles += 1
                if self._completed_cycles % 5 == 0 or single.interval_ms >= 50:
                    self._emit_stats()
                delay_s = self._apply_time_jitter_sec(single.interval_ms, anti)
                precise_sleep(delay_s, self._stop_event.is_set)
            self._emit_stats()
        finally:
            if self._uipi_warned:
                self._emit_state(False, f"⚠ {self.ADMIN_REQUIRED_MSG}")
            elif self._blocked_notified and self._total_clicks == 0:
                self._emit_state(False, f"⚠ {self.INPUT_BLOCKED_MSG}")
            else:
                self._emit_state(False, f"Đã dừng ({self._total_clicks} clicks)")

    def _run_multi_worker(self, config: AppConfig) -> None:
        targets = list(config.targets)
        if not targets:
            self._emit_state(False, "Chưa có điểm mục tiêu nào!")
            return
        stop_cfg = config.stop_condition
        anti = config.anti_detection
        resume_status = f"Đang chạy kịch bản ({len(targets)} điểm)..."
        try:
            self._check_foreground_elevation(force=True)
            if not self._run_countdown(config.countdown_seconds):
                return
            self._check_foreground_elevation(force=True)
            start_time = time.perf_counter()
            self._emit_state(True, self._active_status_text(resume_status))
            while not self._should_stop_condition(stop_cfg, self._completed_cycles, start_time):
                for point in targets:
                    if self._should_stop_condition(stop_cfg, self._completed_cycles, start_time):
                        break
                    if not self._wait_for_target_window(config, resume_status):
                        return
                    self._check_foreground_elevation(force=False)
                    self._execute_target_point(config, point, anti, stop_cfg, start_time, resume_status)
                self._completed_cycles += 1
                self._emit_stats()
        finally:
            if self._uipi_warned:
                self._emit_state(False, f"⚠ {self.ADMIN_REQUIRED_MSG}")
            elif self._blocked_notified and self._total_clicks == 0:
                self._emit_state(False, f"⚠ {self.INPUT_BLOCKED_MSG}")
            else:
                self._emit_state(False, f"Đã dừng ({self._completed_cycles} chu kỳ, {self._total_clicks} clicks)")

    def _run_pixel_trigger_worker(self, config: AppConfig) -> None:
        px = config.pixel_trigger
        stop_cfg = config.stop_condition
        target_rgb = (px.target_r, px.target_g, px.target_b)
        resume_status = f"🎨 Đang quét màu ({px.x}, {px.y})..."
        try:
            self._check_foreground_elevation(force=True)
            if not self._run_countdown(config.countdown_seconds):
                return
            self._check_foreground_elevation(force=True)
            start_time = time.perf_counter()
            self._emit_state(True, self._active_status_text(resume_status))
            baseline = self.pixel_scanner.grab_pixel(px.x, px.y)
            was_matching = baseline is not None and rgb_matches(baseline, target_rgb, px.tolerance)
            if baseline is None:
                baseline = target_rgb

            poll_sec = max(0.005, px.poll_interval_ms / 1000.0)
            while not self._should_stop_condition(stop_cfg, self._completed_cycles, start_time):
                if not self._wait_for_target_window(config, resume_status):
                    break
                self._check_foreground_elevation(force=False)
                current = self.pixel_scanner.grab_pixel(px.x, px.y)
                if current is not None:
                    if px.mode == PixelTriggerMode.COLOR_CHANGED.value:
                        triggered = rgb_changed(baseline, current, px.tolerance)
                    else:
                        is_match = rgb_matches(current, target_rgb, px.tolerance)
                        triggered = is_match and not was_matching
                        was_matching = is_match
                    if triggered:
                        if px.action_mode == "burst":
                            self._execute_burst_sequence(config, resume_status)
                        else:
                            self._perform_action(
                                action=ActionType.SINGLE_CLICK.value,
                                button=config.burst.button,
                                pos=(px.x, px.y),
                            )
                        self._completed_cycles += 1
                        self._emit_stats()
                        if px.mode == PixelTriggerMode.COLOR_CHANGED.value:
                            baseline = current
                        precise_sleep(max(0.08, poll_sec), self._stop_event.is_set)
                        continue
                precise_sleep(poll_sec, self._stop_event.is_set)
        finally:
            if self._uipi_warned:
                self._emit_state(False, f"⚠ {self.ADMIN_REQUIRED_MSG}")
            elif self._blocked_notified and self._total_clicks == 0:
                self._emit_state(False, f"⚠ {self.INPUT_BLOCKED_MSG}")
            else:
                self._emit_state(False, f"Đã dừng quét màu ({self._total_clicks} clicks)")

    def _execute_target_point(
        self,
        config: AppConfig,
        point: TargetPoint,
        anti: AntiDetectionConfig,
        stop_cfg: Optional[StopCondition] = None,
        start_time: float = 0.0,
        resume_status: str = "Đang chạy kịch bản...",
    ) -> None:
        for _ in range(max(1, point.repeats)):
            if stop_cfg is not None and self._should_stop_condition(stop_cfg, self._completed_cycles, start_time):
                return
            if self._stop_event.is_set():
                return
            if not self._wait_for_target_window(config, resume_status):
                return
            self._check_foreground_elevation(force=False)
            start_pos = (
                None
                if point.action == ActionType.KEY_PRESS.value
                else self._apply_pos_jitter((point.x, point.y), anti)
            )
            end_pos = (
                self._apply_pos_jitter((point.swipe_end_x, point.swipe_end_y), anti)
                if point.action == ActionType.SWIPE.value
                else None
            )
            self._perform_action(
                action=point.action,
                button=point.button,
                pos=start_pos,
                hold_ms=point.hold_ms,
                swipe_end=end_pos,
                swipe_duration_ms=point.swipe_duration_ms,
                key_name=point.key_name,
                scroll_amount=point.scroll_amount,
            )
            self._emit_stats()
            delay_s = self._apply_time_jitter_sec(point.delay_ms, anti)
            precise_sleep(delay_s, self._stop_event.is_set)
