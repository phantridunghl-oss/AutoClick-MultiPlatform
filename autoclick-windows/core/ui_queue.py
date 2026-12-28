"""Adaptive thread-safe UI event queue that polls fast when active and relaxes when idle."""
from __future__ import annotations

import queue
import time
from typing import Callable, Optional

UI_POLL_ACTIVE_MS = 16
UI_POLL_IDLE_MS = 100
UI_POLL_BURST_HOLD_SEC = 0.5


class AdaptiveUIQueue:
    """Thread-safe callback queue polled on the Tk main thread with adaptive interval."""

    def __init__(
        self,
        active_ms: int = UI_POLL_ACTIVE_MS,
        idle_ms: int = UI_POLL_IDLE_MS,
        burst_hold_sec: float = UI_POLL_BURST_HOLD_SEC,
    ) -> None:
        self._queue: "queue.Queue[Callable[[], None]]" = queue.Queue()
        self.active_ms = max(1, int(active_ms))
        self.idle_ms = max(self.active_ms, int(idle_ms))
        self.burst_hold_sec = max(0.0, float(burst_hold_sec))
        self._last_activity_ts: float = time.perf_counter()

    def put_nowait(self, fn: Callable[[], None]) -> None:
        self._last_activity_ts = time.perf_counter()
        self._queue.put_nowait(fn)

    def drain(
        self,
        max_items: int = 200,
        on_error: Optional[Callable[[Exception], None]] = None,
    ) -> int:
        drained = 0
        for _ in range(max(1, int(max_items))):
            try:
                fn = self._queue.get_nowait()
            except queue.Empty:
                break
            drained += 1
            try:
                fn()
            except Exception as exc:
                if on_error is not None:
                    try:
                        on_error(exc)
                    except Exception:
                        pass
        if drained > 0:
            self._last_activity_ts = time.perf_counter()
        return drained

    def next_poll_ms(self, is_active: bool, now: Optional[float] = None) -> int:
        if is_active or not self._queue.empty():
            return self.active_ms
        ts = time.perf_counter() if now is None else now
        if (ts - self._last_activity_ts) < self.burst_hold_sec:
            return self.active_ms
        return self.idle_ms
