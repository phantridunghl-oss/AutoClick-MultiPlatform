"""Ultra-fast 1x1 pixel color sampler using mss for Pixel Color Trigger."""
from __future__ import annotations

import threading
from typing import Optional, Tuple

try:
    import mss
except Exception:  # pragma: no cover
    mss = None


RGB = Tuple[int, int, int]


def rgb_matches(color_a: RGB, color_b: RGB, tolerance: int = 15) -> bool:
    """Return True if every RGB channel is within ±tolerance."""
    tol = max(0, int(tolerance))
    return (
        abs(int(color_a[0]) - int(color_b[0])) <= tol
        and abs(int(color_a[1]) - int(color_b[1])) <= tol
        and abs(int(color_a[2]) - int(color_b[2])) <= tol
    )


def rgb_changed(baseline: RGB, current: RGB, tolerance: int = 15) -> bool:
    """Return True if current RGB differs from baseline beyond ±tolerance."""
    return not rgb_matches(baseline, current, tolerance=tolerance)


class PixelScanner:
    """Thread-safe wrapper around mss capturing a 1x1 screen region."""

    def __init__(self) -> None:
        self._local = threading.local()

    def _get_sct(self):
        sct = getattr(self._local, "sct", None)
        if sct is None and mss is not None:
            sct = mss.mss()
            self._local.sct = sct
        return sct

    def close(self) -> None:
        sct = getattr(self._local, "sct", None)
        if sct is not None:
            try:
                sct.close()
            except Exception:
                pass
            self._local.sct = None

    def grab_pixel(self, x: int, y: int) -> Optional[RGB]:
        if mss is None:
            return None
        region = {"left": int(x), "top": int(y), "width": 1, "height": 1}
        for attempt in range(2):
            try:
                sct = self._get_sct()
                if sct is None:
                    return None
                shot = sct.grab(region)
                # mss pixel() returns (R, G, B)
                r, g, b = shot.pixel(0, 0)
                return (int(r), int(g), int(b))
            except Exception:
                self.close()
                if attempt == 1:
                    return None
        return None
