"""Reproducible benchmark for AutoClicker-Win (startup, RAM, idle CPU, 10ms click CPU).

Works natively on Windows with real customtkinter, and falls back to a lightweight
tkinter-backed shim on headless Linux (e.g. under ``xvfb-run -a``) when customtkinter
is not installed.
"""
from __future__ import annotations

import json
import os
import statistics
import subprocess
import sys
import tempfile
import time
import types
from pathlib import Path
from typing import Any, Dict, List


def _install_ctk_shim_if_needed() -> bool:
    """Install a minimal tkinter-backed customtkinter shim only if missing."""
    try:
        import customtkinter  # noqa: F401
        return False
    except ModuleNotFoundError:
        pass

    import tkinter as tk
    from tkinter import font as tkfont
    from tkinter import ttk

    shim = types.ModuleType("customtkinter")
    shim.set_appearance_mode = lambda *_a, **_kw: None
    shim.set_default_color_theme = lambda *_a, **_kw: None
    shim.set_widget_scaling = lambda *_a, **_kw: None

    _CTK_ONLY_KEYS = {
        "fg_color", "bg_color", "border_color", "border_width", "corner_radius",
        "hover_color", "text_color", "text_color_disabled", "placeholder_text",
        "placeholder_text_color", "button_color", "button_hover_color",
        "dropdown_fg_color", "dropdown_hover_color", "switch_width", "switch_height",
        "progress_color", "checkbox_width", "checkbox_height", "radiobutton_width",
        "radiobutton_height", "selected_color", "selected_hover_color",
        "unselected_color", "unselected_hover_color", "values", "variable",
        "onvalue", "offvalue", "orientation", "mode", "indeterminate_speed",
    }

    def _clean_kwargs(kw: dict) -> dict:
        return {k: v for k, v in kw.items() if k not in _CTK_ONLY_KEYS}

    def _map_font(f: Any):
        if isinstance(f, CTkFont):
            return f._font
        return f

    class CTkFont:
        def __init__(self, family: str = "TkDefaultFont", size: int = 11, weight: str = "normal", **_kw) -> None:
            self.family = family
            self.size = size
            self.weight = weight
            self._font = tkfont.Font(family=family, size=size, weight=weight)

    class _WidgetMixin:
        def configure(self, **kw):
            kw.pop("require_redraw", None)
            if "font" in kw:
                kw["font"] = _map_font(kw["font"])
            clean = _clean_kwargs(kw)
            if clean:
                super().configure(**clean)

    class CTk(_WidgetMixin, tk.Tk):
        def __init__(self, *args, **kw) -> None:
            super().__init__(*args, **_clean_kwargs(kw))

    class CTkToplevel(_WidgetMixin, tk.Toplevel):
        def __init__(self, master=None, *args, **kw) -> None:
            super().__init__(master, *args, **_clean_kwargs(kw))

    class CTkFrame(_WidgetMixin, tk.Frame):
        def __init__(self, master=None, **kw) -> None:
            super().__init__(master, **_clean_kwargs(kw))

    class CTkScrollableFrame(_WidgetMixin, tk.Frame):
        def __init__(self, master=None, **kw) -> None:
            super().__init__(master, **_clean_kwargs(kw))

    class CTkLabel(_WidgetMixin, tk.Label):
        def __init__(self, master=None, **kw) -> None:
            if "font" in kw:
                kw["font"] = _map_font(kw["font"])
            super().__init__(master, **_clean_kwargs(kw))

    class CTkButton(_WidgetMixin, tk.Button):
        def __init__(self, master=None, **kw) -> None:
            if "font" in kw:
                kw["font"] = _map_font(kw["font"])
            super().__init__(master, **_clean_kwargs(kw))

    class CTkEntry(_WidgetMixin, tk.Entry):
        def __init__(self, master=None, **kw) -> None:
            kw.pop("height", None)
            if "font" in kw:
                kw["font"] = _map_font(kw["font"])
            super().__init__(master, **_clean_kwargs(kw))

    class CTkOptionMenu(_WidgetMixin, tk.Frame):
        def __init__(self, master=None, values=None, command=None, **_kw) -> None:
            super().__init__(master)
            self._values = list(values or [""])
            self._var = tk.StringVar(value=self._values[0] if self._values else "")
            self._command = command

        def get(self) -> str:
            return self._var.get()

        def set(self, val: str) -> None:
            self._var.set(val)

        def configure(self, **kw) -> None:
            if "values" in kw:
                self._values = list(kw.pop("values") or [""])
            super().configure(**kw)

    class CTkComboBox(CTkOptionMenu):
        pass

    class CTkSegmentedButton(_WidgetMixin, tk.Frame):
        def __init__(self, master=None, values=None, command=None, **_kw) -> None:
            super().__init__(master)
            self._values = list(values or [""])
            self._val = self._values[0] if self._values else ""
            self._command = command

        def set(self, val: str) -> None:
            self._val = val

        def get(self) -> str:
            return self._val

    class _ToggleMixin:
        def _init_toggle(self, initial: int = 0) -> None:
            self._state_val = int(initial)

        def get(self) -> int:
            return self._state_val

        def select(self) -> None:
            self._state_val = 1

        def deselect(self) -> None:
            self._state_val = 0

    class CTkCheckBox(_WidgetMixin, _ToggleMixin, tk.Checkbutton):
        def __init__(self, master=None, **kw) -> None:
            self._init_toggle(0)
            if "font" in kw:
                kw["font"] = _map_font(kw["font"])
            super().__init__(master, **_clean_kwargs(kw))

    class CTkSwitch(_WidgetMixin, _ToggleMixin, tk.Checkbutton):
        def __init__(self, master=None, **kw) -> None:
            self._init_toggle(0)
            if "font" in kw:
                kw["font"] = _map_font(kw["font"])
            super().__init__(master, **_clean_kwargs(kw))

    class CTkRadioButton(_WidgetMixin, tk.Radiobutton):
        def __init__(self, master=None, **kw) -> None:
            if "font" in kw:
                kw["font"] = _map_font(kw["font"])
            kw.pop("variable", None)
            kw.pop("value", None)
            super().__init__(master, **_clean_kwargs(kw))

    class CTkProgressBar(_WidgetMixin, ttk.Progressbar):
        def __init__(self, master=None, **kw) -> None:
            kw.pop("height", None)
            kw.pop("width", None)
            super().__init__(master, maximum=1.0, **_clean_kwargs(kw))

        def set(self, val: float) -> None:
            self.configure(value=float(val))

    class CTkInputDialog:
        def __init__(self, **_kw) -> None:
            pass

        def get_input(self) -> str:
            return ""

    shim.CTk = CTk
    shim.CTkToplevel = CTkToplevel
    shim.CTkFrame = CTkFrame
    shim.CTkScrollableFrame = CTkScrollableFrame
    shim.CTkLabel = CTkLabel
    shim.CTkButton = CTkButton
    shim.CTkEntry = CTkEntry
    shim.CTkOptionMenu = CTkOptionMenu
    shim.CTkComboBox = CTkComboBox
    shim.CTkSegmentedButton = CTkSegmentedButton
    shim.CTkCheckBox = CTkCheckBox
    shim.CTkSwitch = CTkSwitch
    shim.CTkRadioButton = CTkRadioButton
    shim.CTkProgressBar = CTkProgressBar
    shim.CTkFont = CTkFont
    shim.CTkInputDialog = CTkInputDialog
    sys.modules["customtkinter"] = shim
    return True


def _get_rss_mb() -> float:
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        counters = PROCESS_MEMORY_COUNTERS()
        counters.cb = ctypes.sizeof(counters)
        h = ctypes.windll.kernel32.GetCurrentProcess()
        if ctypes.windll.psapi.GetProcessMemoryInfo(h, ctypes.byref(counters), counters.cb):
            return counters.WorkingSetSize / (1024.0 * 1024.0)
        return 0.0
    status = Path("/proc/self/status")
    if status.exists():
        for line in status.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.startswith("VmRSS:"):
                kb = int(line.split()[1])
                return kb / 1024.0
    return 0.0


def _run_worker(app_dir: str, mode: str) -> Dict[str, Any]:
    sys.path.insert(0, app_dir)
    used_shim = _install_ctk_shim_if_needed()

    with tempfile.TemporaryDirectory() as tmp_home:
        os.environ["HOME"] = tmp_home
        os.environ["USERPROFILE"] = tmp_home

        t0 = time.perf_counter()
        from core.hotkey_manager import HotkeyManager
        from core.models import AppConfig, ClickMode, SingleTargetConfig, StopCondition, StopConditionType
        from ui.app import AutoClickerApp

        HotkeyManager.start = lambda self: None  # avoid headless pynput errors
        AutoClickerApp._check_for_updates = lambda self, silent=True: None  # avoid network

        poll_count = 0
        orig_cls_drain = AutoClickerApp._drain_ui_queue

        def _counting_drain(self_app):
            nonlocal poll_count
            poll_count += 1
            return orig_cls_drain(self_app)

        AutoClickerApp._drain_ui_queue = _counting_drain

        app = AutoClickerApp()
        app.update_idletasks()
        startup_ms = (time.perf_counter() - t0) * 1000.0

        if mode == "startup":
            rss_mb = _get_rss_mb()
            app._on_close()
            return {"used_shim": used_shim, "startup_ms": round(startup_ms, 2), "rss_mb": round(rss_mb, 2)}

        if mode == "idle":
            # Warmup 0.5s to let burst hold expire if adaptive polling is enabled
            app.after(500, lambda: None)
            warm_end = time.perf_counter() + 0.6
            while time.perf_counter() < warm_end:
                app.update()
                time.sleep(0.005)
            rss_mb = _get_rss_mb()

            poll_count = 0
            cpu0 = time.process_time()
            wall0 = time.perf_counter()
            end_wall = wall0 + 3.0
            app.after(3050, app.quit)
            app.mainloop()
            wall = max(0.001, time.perf_counter() - wall0)
            cpu = time.process_time() - cpu0
            cpu_pct = (cpu / wall) * 100.0
            polls_per_sec = poll_count / wall
            app._on_close()
            return {
                "used_shim": used_shim,
                "rss_mb": round(rss_mb, 2),
                "idle_cpu_pct": round(cpu_pct, 3),
                "idle_polls_per_sec": round(polls_per_sec, 2),
                "idle_wall_s": round(wall, 3),
            }

        if mode == "click10ms":
            class ZeroCostBackend:
                def __init__(self):
                    self.clicks = 0

                def get_cursor_pos(self):
                    return (500, 500)

                def get_foreground_window_title(self):
                    return "BenchGame"

                def is_foreground_window_requires_admin(self):
                    return False

                def click(self, button="left", pos=None):
                    self.clicks += 1
                    return True

            backend = ZeroCostBackend()
            app.engine.backend = backend
            cfg = AppConfig(
                active_mode=ClickMode.SINGLE.value,
                single=SingleTargetConfig(use_current_pos=True, interval_ms=10),
                stop_condition=StopCondition(mode=StopConditionType.INFINITE.value),
            )

            # Briefly verify UI tab switching & config roundtrip don't throw
            from ui.app import ALL_TABS
            for tab in ALL_TABS:
                app._show_tab(tab)
            _ = app._collect_config_from_ui()
            app._apply_config_to_ui()
            app._show_tab(ALL_TABS[0])
            app.update_idletasks()

            poll_count = 0
            cpu0 = time.process_time()
            wall0 = time.perf_counter()
            app.engine.start(cfg)
            app.after(2000, app.quit)
            app.mainloop()
            wall = max(0.001, time.perf_counter() - wall0)
            cpu = time.process_time() - cpu0
            app.engine.stop(wait=True, timeout=1.0)
            clicks = backend.clicks
            avg_interval_ms = (wall * 1000.0 / clicks) if clicks > 0 else 0.0
            polls_per_sec = poll_count / wall
            app._on_close()
            return {
                "used_shim": used_shim,
                "click_cpu_pct": round((cpu / wall) * 100.0, 3),
                "clicks_in_2s": clicks,
                "avg_interval_ms": round(avg_interval_ms, 2),
                "click_polls_per_sec": round(polls_per_sec, 2),
                "click_wall_s": round(wall, 3),
            }

        raise ValueError(f"Unknown mode: {mode}")


def _spawn_mode(app_dir: Path, mode: str) -> Dict[str, Any]:
    proc = subprocess.run(
        [sys.executable, __file__, "--worker", mode, "--app-dir", str(app_dir)],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"Worker {mode} failed (rc={proc.returncode}):\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}")
    last_line = [ln for ln in proc.stdout.strip().splitlines() if ln.strip()][-1]
    return json.loads(last_line)


def main() -> None:
    if "--worker" in sys.argv:
        idx = sys.argv.index("--worker")
        mode = sys.argv[idx + 1]
        d_idx = sys.argv.index("--app-dir")
        app_dir = sys.argv[d_idx + 1]
        print(json.dumps(_run_worker(app_dir, mode)))
        return

    default_app_dir = Path(__file__).resolve().parent.parent
    if not (default_app_dir / "ui" / "app.py").exists():
        default_app_dir = Path.cwd() / "autoclick-windows"
    if "--app-dir" in sys.argv:
        default_app_dir = Path(sys.argv[sys.argv.index("--app-dir") + 1]).resolve()

    out_path = None
    if "--out" in sys.argv:
        out_path = Path(sys.argv[sys.argv.index("--out") + 1])

    startups: List[float] = []
    used_shim = False
    for _ in range(5):
        res = _spawn_mode(default_app_dir, "startup")
        used_shim = res["used_shim"]
        startups.append(res["startup_ms"])

    idle_res = _spawn_mode(default_app_dir, "idle")
    click_res = _spawn_mode(default_app_dir, "click10ms")

    summary = {
        "platform": sys.platform,
        "python": sys.version.split()[0],
        "used_tkinter_shim": used_shim,
        "startup_ms_runs": startups,
        "startup_ms_median": round(statistics.median(startups), 2),
        "rss_mb": idle_res["rss_mb"],
        "idle_cpu_pct": idle_res["idle_cpu_pct"],
        "idle_polls_per_sec": idle_res["idle_polls_per_sec"],
        "click_cpu_pct": click_res["click_cpu_pct"],
        "clicks_in_2s": click_res["clicks_in_2s"],
        "avg_interval_ms": click_res["avg_interval_ms"],
        "click_polls_per_sec": click_res["click_polls_per_sec"],
    }
    text = json.dumps(summary, indent=2, ensure_ascii=False)
    print(text)
    if out_path is not None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
