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
    StopCondition,
    StopConditionType,
    TargetPoint,
)
from .win32_input import Win32InputBackend, precise_sleep


class ClickEngine:
    """High-performance multi-mode AutoClick engine with Burst, Single, Multi-Target & Anti-Detection."""

    def __init__(
        self,
        backend: Optional[Win32InputBackend] = None,
        on_state_change: Optional[Callable[[bool, str], None]] = None,
        on_stats_update: Optional[Callable[[int, int], None]] = None,
    ) -> None:
        self.backend = backend or Win32InputBackend()
        self.on_state_change = on_state_change
        self.on_stats_update = on_stats_update

        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._worker: Optional[threading.Thread] = None
        self._running = False
        self._total_clicks = 0
        self._completed_cycles = 0

    @property
    def is_running(self) -> bool:
        return self._running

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
        return False

    def _perform_action(
        self,
        action: str,
        button: str,
        pos: Optional[Tuple[int, int]],
        hold_ms: int = 300,
        swipe_end: Optional[Tuple[int, int]] = None,
        swipe_duration_ms: int = 250,
    ) -> None:
        if action == ActionType.DOUBLE_CLICK.value:
            self.backend.double_click(button=button, pos=pos)
        elif action == ActionType.LONG_PRESS.value:
            self.backend.long_press(
                button=button,
                pos=pos,
                hold_ms=hold_ms,
                stop_checker=self._stop_event.is_set,
            )
        elif action == ActionType.SWIPE.value and swipe_end is not None:
            start = pos if pos is not None else self.backend.get_cursor_pos()
            self.backend.swipe(
                start_pos=start,
                end_pos=swipe_end,
                duration_ms=swipe_duration_ms,
                button=button,
                stop_checker=self._stop_event.is_set,
            )
        else:
            self.backend.click(button=button, pos=pos)

        self._total_clicks += 1

    def trigger_burst(self, config: AppConfig) -> bool:
        """Fire a one-shot Burst sequence of N clicks and automatically stop."""
        with self._lock:
            if self._running:
                return False
            self._stop_event.clear()
            self._total_clicks = 0
            self._completed_cycles = 0
            self._running = True
            self._worker = threading.Thread(
                target=self._run_burst_worker,
                args=(config,),
                daemon=True,
                name="AutoClick-BurstWorker",
            )
            self._worker.start()
            return True

    def start(self, config: AppConfig, force_mode: Optional[str] = None) -> bool:
        """Start continuous execution (Single, Multi-Target, or Hold-to-Auto Burst)."""
        mode = force_mode or config.active_mode
        if mode == ClickMode.BURST.value:
            return self.trigger_burst(config)

        with self._lock:
            if self._running:
                return False
            self._stop_event.clear()
            self._total_clicks = 0
            self._completed_cycles = 0
            self._running = True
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

    def start_hold_burst(self, config: AppConfig) -> bool:
        """Continuous high-speed burst loop while trigger key/button is held."""
        with self._lock:
            if self._running:
                return False
            self._stop_event.clear()
            self._total_clicks = 0
            self._completed_cycles = 0
            self._running = True
            self._worker = threading.Thread(
                target=self._run_hold_burst_worker,
                args=(config,),
                daemon=True,
                name="AutoClick-HoldBurstWorker",
            )
            self._worker.start()
            return True

    def stop(self) -> None:
        self._stop_event.set()
        worker = self._worker
        if worker and worker.is_alive() and worker is not threading.current_thread():
            worker.join(timeout=1.0)
        self._emit_state(False, "Đã dừng")

    def _run_burst_worker(self, config: AppConfig) -> None:
        burst = config.burst
        anti = config.anti_detection
        count = max(1, min(10000, burst.count))
        self._emit_state(True, f"Đang chạy Burst {count}x...")
        try:
            base_pos = (burst.fixed_x, burst.fixed_y) if burst.use_fixed_pos else None
            for i in range(count):
                if self._stop_event.is_set():
                    break
                pos = self._apply_pos_jitter(base_pos, anti)
                self._perform_action(action=burst.action, button=burst.button, pos=pos)
                if (i + 1) % 5 == 0 or i == count - 1:
                    self._emit_stats()
                if i < count - 1:
                    delay_s = self._apply_time_jitter_sec(burst.delay_ms, anti)
                    precise_sleep(delay_s, self._stop_event.is_set)
            self._completed_cycles = 1
            self._emit_stats()
        finally:
            self._emit_state(False, f"Hoàn thành Burst ({self._total_clicks} clicks)")

    def _run_hold_burst_worker(self, config: AppConfig) -> None:
        burst = config.burst
        anti = config.anti_detection
        self._emit_state(True, "Hold-to-Auto đang chạy...")
        try:
            base_pos = (burst.fixed_x, burst.fixed_y) if burst.use_fixed_pos else None
            while not self._stop_event.is_set():
                pos = self._apply_pos_jitter(base_pos, anti)
                self._perform_action(action=burst.action, button=burst.button, pos=pos)
                if self._total_clicks % 5 == 0:
                    self._emit_stats()
                delay_s = self._apply_time_jitter_sec(burst.delay_ms, anti)
                precise_sleep(delay_s, self._stop_event.is_set)
            self._emit_stats()
        finally:
            self._emit_state(False, f"Đã thả phím ({self._total_clicks} clicks)")

    def _run_single_worker(self, config: AppConfig) -> None:
        single = config.single
        stop_cfg = config.stop_condition
        anti = config.anti_detection
        start_time = time.perf_counter()
        self._emit_state(True, "Đang chạy Single Target...")
        try:
            base_pos = None if single.use_current_pos else (single.x, single.y)
            while not self._should_stop_condition(stop_cfg, self._completed_cycles, start_time):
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
            self._emit_state(False, f"Đã dừng ({self._total_clicks} clicks)")

    def _run_multi_worker(self, config: AppConfig) -> None:
        targets = list(config.targets)
        if not targets:
            self._emit_state(False, "Chưa có điểm mục tiêu nào!")
            return
        stop_cfg = config.stop_condition
        anti = config.anti_detection
        start_time = time.perf_counter()
        self._emit_state(True, f"Đang chạy kịch bản ({len(targets)} điểm)...")
        try:
            while not self._should_stop_condition(stop_cfg, self._completed_cycles, start_time):
                for point in targets:
                    if self._should_stop_condition(stop_cfg, self._completed_cycles, start_time):
                        break
                    self._execute_target_point(point, anti)
                self._completed_cycles += 1
                self._emit_stats()
        finally:
            self._emit_state(False, f"Đã dừng ({self._completed_cycles} chu kỳ, {self._total_clicks} clicks)")

    def _execute_target_point(self, point: TargetPoint, anti: AntiDetectionConfig) -> None:
        for _ in range(max(1, point.repeats)):
            if self._stop_event.is_set():
                return
            start_pos = self._apply_pos_jitter((point.x, point.y), anti)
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
            )
            self._emit_stats()
            delay_s = self._apply_time_jitter_sec(point.delay_ms, anti)
            precise_sleep(delay_s, self._stop_event.is_set)
