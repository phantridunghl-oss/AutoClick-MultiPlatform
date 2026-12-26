from __future__ import annotations

import ctypes
import logging
import queue
import sys
import threading
import tkinter as tk
from logging.handlers import RotatingFileHandler
from pathlib import Path
from tkinter import filedialog, messagebox
from typing import Callable, Dict, List, Optional, Tuple

import customtkinter as ctk

try:
    import pystray
    from PIL import Image, ImageDraw
except Exception:  # pragma: no cover
    pystray = None
    Image = None
    ImageDraw = None

from core.engine import ClickEngine
from core.hotkey_manager import HotkeyManager, _canon, format_binding_label
from core.macro_recorder import MacroRecorder
from core.models import (
    ActionType,
    AppConfig,
    BurstTriggerMode,
    ClickMode,
    MouseButton,
    PixelTriggerMode,
    StopConditionType,
    TargetPoint,
    is_valid_emergency_stop_hotkey,
)
from core.pixel_scanner import PixelScanner
from core.profiles import ProfileManager
from core.updater import APP_VERSION, check_latest_release, open_release_page
from ui.mini_bar import MiniFloatingBar
from ui.overlay import CountdownOverlay, TargetOverlayManager

ctk.set_appearance_mode("Dark")
ctk.set_default_color_theme("blue")
ctk.set_widget_scaling(1.0)

# Compact Gaming Widget Cyber-Minimalist Palette (v1.4.2)
BG_MAIN = "#090D16"
BG_CARD = "#111827"
BG_INPUT = "#0B1120"
BORDER_SUBTLE = "#1E293B"
BORDER_INPUT = "#334155"

ACCENT_CYAN = "#06B6D4"
ACCENT_CYAN_HOVER = "#22D3EE"
ACCENT_AMBER = "#F59E0B"
ACCENT_AMBER_HOVER = "#FBBF24"
ACCENT_RED = "#EF4444"
ACCENT_RED_HOVER = "#F87171"
ACCENT_GREEN = "#22C55E"

BTN_SURFACE = "#1E293B"
BTN_SURFACE_HOVER = "#334155"
TEXT_PRIMARY = "#F8FAFC"
TEXT_SECONDARY = "#CBD5E1"
TEXT_MUTED = "#94A3B8"
CARD_RADIUS = 10
CTRL_HEIGHT = 28

# Tab names (Compact Gaming Widget)
TAB_BURST = "⚡ Burst"
TAB_SINGLE = "🖱 Single"
TAB_MULTI = "🎯 Multi"
TAB_PIXEL = "🎨 Màu"
TAB_SETTINGS = "⚙ Cài đặt"
ALL_TABS = [TAB_BURST, TAB_SINGLE, TAB_MULTI, TAB_PIXEL, TAB_SETTINGS]

# Human-friendly Vietnamese display labels <-> Canonical Enum values
MOUSE_BTN_TO_VI: Dict[str, str] = {
    MouseButton.LEFT.value: "Chuột trái",
    MouseButton.RIGHT.value: "Chuột phải",
    MouseButton.MIDDLE.value: "Chuột giữa",
}
VI_TO_MOUSE_BTN: Dict[str, str] = {v: k for k, v in MOUSE_BTN_TO_VI.items()}

ACTION_TO_VI: Dict[str, str] = {
    ActionType.SINGLE_CLICK.value: "Click đơn",
    ActionType.DOUBLE_CLICK.value: "Click đôi",
    ActionType.LONG_PRESS.value: "Giữ (Long Press)",
    ActionType.SWIPE.value: "Kéo thả (Swipe)",
    ActionType.KEY_PRESS.value: "Bấm phím",
    ActionType.SCROLL_UP.value: "Cuộn lên",
    ActionType.SCROLL_DOWN.value: "Cuộn xuống",
}
VI_TO_ACTION: Dict[str, str] = {v: k for k, v in ACTION_TO_VI.items()}

SINGLE_ACTION_LABELS = [
    ACTION_TO_VI[ActionType.SINGLE_CLICK.value],
    ACTION_TO_VI[ActionType.DOUBLE_CLICK.value],
    ACTION_TO_VI[ActionType.LONG_PRESS.value],
]
BURST_ACTION_LABELS = [
    ACTION_TO_VI[ActionType.SINGLE_CLICK.value],
    ACTION_TO_VI[ActionType.DOUBLE_CLICK.value],
]
ALL_ACTION_LABELS = [ACTION_TO_VI[a.value] for a in ActionType]
MOUSE_BTN_LABELS = [MOUSE_BTN_TO_VI[b.value] for b in MouseButton]

BURST_TRIGGER_TO_VI: Dict[str, str] = {
    BurstTriggerMode.PRESS_AND_BURST.value: "Bấm 1 lần → Xả N",
    BurstTriggerMode.HOLD_TO_AUTO.value: "Giữ chạy / Thả dừng",
}
VI_TO_BURST_TRIGGER: Dict[str, str] = {v: k for k, v in BURST_TRIGGER_TO_VI.items()}
BURST_TRIGGER_LABELS = list(BURST_TRIGGER_TO_VI.values())


def _resolve_asset_path(filename: str) -> Optional[Path]:
    """Locate bundled asset in both PyInstaller (--onedir) and development runs."""
    candidates: List[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "assets" / filename)
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        candidates.append(exe_dir / "assets" / filename)
        candidates.append(exe_dir / "_internal" / "assets" / filename)
    candidates.append(Path(__file__).resolve().parent.parent / "assets" / filename)
    for path in candidates:
        if path.exists():
            return path
    return None


def _load_tray_icon_image():
    if Image is None:
        return None
    png_path = _resolve_asset_path("app_icon.png")
    if png_path is not None:
        try:
            return Image.open(png_path).convert("RGBA").resize((64, 64))
        except Exception:
            pass
    img = Image.new("RGBA", (64, 64), (9, 13, 22, 255))
    draw = ImageDraw.Draw(img)
    draw.ellipse((8, 8, 56, 56), outline=(6, 182, 212, 255), width=4)
    draw.polygon([(35, 10), (20, 34), (31, 34), (27, 54), (44, 28), (33, 28)], fill=(245, 158, 11, 255))
    return img


def _setup_ui_logger(log_dir: Path) -> logging.Logger:
    logger = logging.getLogger("autoclicker.ui")
    logger.setLevel(logging.ERROR)
    logger.propagate = False
    if logger.handlers:
        return logger
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(
            log_dir / "ui_errors.log",
            maxBytes=512 * 1024,
            backupCount=2,
            encoding="utf-8",
        )
        handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
        logger.addHandler(handler)
    except Exception:
        pass
    return logger


def _make_entry(parent, width: int = 110, placeholder_text: str = "", height: int = CTRL_HEIGHT) -> ctk.CTkEntry:
    return ctk.CTkEntry(
        parent,
        width=width,
        height=height,
        corner_radius=8,
        fg_color=BG_INPUT,
        border_width=1,
        border_color=BORDER_INPUT,
        text_color=TEXT_PRIMARY,
        placeholder_text=placeholder_text,
        placeholder_text_color=TEXT_MUTED,
        font=ctk.CTkFont(family="Segoe UI", size=12),
    )


def _make_option_menu(
    parent,
    values: List[str],
    width: int = 130,
    height: int = CTRL_HEIGHT,
    font_size: int = 12,
    command=None,
) -> ctk.CTkOptionMenu:
    return ctk.CTkOptionMenu(
        parent,
        values=values,
        width=width,
        height=height,
        corner_radius=8,
        fg_color=BG_INPUT,
        button_color=BTN_SURFACE,
        button_hover_color=BTN_SURFACE_HOVER,
        dropdown_fg_color=BG_CARD,
        dropdown_hover_color=BTN_SURFACE,
        text_color=TEXT_PRIMARY,
        font=ctk.CTkFont(family="Segoe UI", size=font_size),
        command=command,
    )


def _make_field_label(parent, text: str) -> ctk.CTkLabel:
    return ctk.CTkLabel(
        parent,
        text=text,
        text_color=TEXT_MUTED,
        font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
        anchor="w",
    )


class TargetEditorDialog(ctk.CTkToplevel):
    """Compact dialog to create or edit a Multi-Target point."""

    def __init__(
        self,
        parent: "AutoClickerApp",
        point: Optional[TargetPoint],
        on_save,
        on_pick_request,
    ) -> None:
        super().__init__(parent)
        self.title("Chỉnh sửa điểm" if point else "Thêm điểm mục tiêu")
        self.geometry("390x470")
        self.resizable(False, False)
        self.configure(fg_color=BG_MAIN)
        self.attributes("-topmost", True)
        self.grab_set()

        self._parent_app = parent
        self.on_save = on_save
        self.on_pick_request = on_pick_request
        p = point or TargetPoint()

        frame = ctk.CTkScrollableFrame(
            self,
            fg_color=BG_CARD,
            border_width=1,
            border_color=BORDER_SUBTLE,
            corner_radius=CARD_RADIUS,
        )
        frame.pack(fill="both", expand=True, padx=8, pady=8)
        frame.grid_columnconfigure(0, weight=1, uniform="dlg")
        frame.grid_columnconfigure(1, weight=1, uniform="dlg")

        # Row 0: Label
        _make_field_label(frame, "Tên ghi chú").grid(row=0, column=0, columnspan=2, sticky="w", padx=6, pady=(4, 1))
        self.ent_label = _make_entry(frame, width=320, placeholder_text="VD: Nút Nhận")
        self.ent_label.insert(0, p.label)
        self.ent_label.grid(row=1, column=0, columnspan=2, sticky="ew", padx=6, pady=(0, 6))

        # Row 2: X, Y + Pick
        _make_field_label(frame, "Tọa độ (X, Y)").grid(row=2, column=0, columnspan=2, sticky="w", padx=6, pady=(2, 1))
        xy_row = ctk.CTkFrame(frame, fg_color="transparent")
        xy_row.grid(row=3, column=0, columnspan=2, sticky="ew", padx=6, pady=(0, 6))
        self.ent_x = _make_entry(xy_row, width=82, placeholder_text="X")
        self.ent_x.insert(0, str(p.x))
        self.ent_x.pack(side="left", padx=(0, 4))
        self.ent_y = _make_entry(xy_row, width=82, placeholder_text="Y")
        self.ent_y.insert(0, str(p.y))
        self.ent_y.pack(side="left", padx=(0, 6))
        ctk.CTkButton(
            xy_row,
            text="🎯 Pick",
            height=CTRL_HEIGHT,
            corner_radius=8,
            fg_color=BTN_SURFACE,
            hover_color=BTN_SURFACE_HOVER,
            text_color=ACCENT_CYAN,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            command=self._pick_start,
        ).pack(side="left", fill="x", expand=True)

        # Row 4: Action + Mouse Button
        _make_field_label(frame, "Thao tác").grid(row=4, column=0, sticky="w", padx=6, pady=(2, 1))
        _make_field_label(frame, "Nút chuột").grid(row=4, column=1, sticky="w", padx=6, pady=(2, 1))
        self.cmb_action = _make_option_menu(frame, values=ALL_ACTION_LABELS, width=160)
        self.cmb_action.set(ACTION_TO_VI.get(p.action, ACTION_TO_VI[ActionType.SINGLE_CLICK.value]))
        self.cmb_action.grid(row=5, column=0, sticky="ew", padx=6, pady=(0, 6))
        self.cmb_button = _make_option_menu(frame, values=MOUSE_BTN_LABELS, width=160)
        self.cmb_button.set(MOUSE_BTN_TO_VI.get(p.button, MOUSE_BTN_TO_VI[MouseButton.LEFT.value]))
        self.cmb_button.grid(row=5, column=1, sticky="ew", padx=6, pady=(0, 6))

        # Row 6: Delay + Repeats
        _make_field_label(frame, "Độ trễ sau điểm (ms)").grid(row=6, column=0, sticky="w", padx=6, pady=(2, 1))
        _make_field_label(frame, "Số lần lặp").grid(row=6, column=1, sticky="w", padx=6, pady=(2, 1))
        self.ent_delay = _make_entry(frame, width=160)
        self.ent_delay.insert(0, str(p.delay_ms))
        self.ent_delay.grid(row=7, column=0, sticky="ew", padx=6, pady=(0, 6))
        self.ent_repeats = _make_entry(frame, width=160)
        self.ent_repeats.insert(0, str(p.repeats))
        self.ent_repeats.grid(row=7, column=1, sticky="ew", padx=6, pady=(0, 6))

        # Row 8: Hold + Swipe duration
        _make_field_label(frame, "Giữ Long Press (ms)").grid(row=8, column=0, sticky="w", padx=6, pady=(2, 1))
        _make_field_label(frame, "Thời gian Swipe (ms)").grid(row=8, column=1, sticky="w", padx=6, pady=(2, 1))
        self.ent_hold = _make_entry(frame, width=160)
        self.ent_hold.insert(0, str(p.hold_ms))
        self.ent_hold.grid(row=9, column=0, sticky="ew", padx=6, pady=(0, 6))
        self.ent_swipe_dur = _make_entry(frame, width=160)
        self.ent_swipe_dur.insert(0, str(p.swipe_duration_ms))
        self.ent_swipe_dur.grid(row=9, column=1, sticky="ew", padx=6, pady=(0, 6))

        # Row 10: Swipe End X, Y + Pick
        _make_field_label(frame, "Điểm cuối Drag/Swipe").grid(row=10, column=0, columnspan=2, sticky="w", padx=6, pady=(2, 1))
        sxy_row = ctk.CTkFrame(frame, fg_color="transparent")
        sxy_row.grid(row=11, column=0, columnspan=2, sticky="ew", padx=6, pady=(0, 6))
        self.ent_sx = _make_entry(sxy_row, width=82, placeholder_text="End X")
        self.ent_sx.insert(0, str(p.swipe_end_x))
        self.ent_sx.pack(side="left", padx=(0, 4))
        self.ent_sy = _make_entry(sxy_row, width=82, placeholder_text="End Y")
        self.ent_sy.insert(0, str(p.swipe_end_y))
        self.ent_sy.pack(side="left", padx=(0, 6))
        ctk.CTkButton(
            sxy_row,
            text="🎯 Pick cuối",
            height=CTRL_HEIGHT,
            corner_radius=8,
            fg_color=BTN_SURFACE,
            hover_color=BTN_SURFACE_HOVER,
            text_color=ACCENT_CYAN,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            command=self._pick_end,
        ).pack(side="left", fill="x", expand=True)

        # Row 12: Key Press + Scroll amount
        _make_field_label(frame, "Phím (Key Press)").grid(row=12, column=0, sticky="w", padx=6, pady=(2, 1))
        _make_field_label(frame, "Nấc cuộn (Scroll)").grid(row=12, column=1, sticky="w", padx=6, pady=(2, 1))
        self.ent_key_name = _make_entry(frame, width=160, placeholder_text="Space, Enter, A...")
        self.ent_key_name.insert(0, p.key_name)
        self.ent_key_name.grid(row=13, column=0, sticky="ew", padx=6, pady=(0, 8))
        self.ent_scroll_amount = _make_entry(frame, width=160)
        self.ent_scroll_amount.insert(0, str(p.scroll_amount))
        self.ent_scroll_amount.grid(row=13, column=1, sticky="ew", padx=6, pady=(0, 8))

        btn_row = ctk.CTkFrame(frame, fg_color="transparent")
        btn_row.grid(row=14, column=0, columnspan=2, sticky="ew", padx=6, pady=(6, 4))
        ctk.CTkButton(
            btn_row,
            text="Lưu điểm",
            height=32,
            corner_radius=8,
            fg_color=ACCENT_CYAN,
            hover_color=ACCENT_CYAN_HOVER,
            text_color=BG_MAIN,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            command=self._save,
        ).pack(side="left", expand=True, fill="x", padx=(0, 4))
        ctk.CTkButton(
            btn_row,
            text="Hủy",
            height=32,
            corner_radius=8,
            fg_color=BTN_SURFACE,
            hover_color=BTN_SURFACE_HOVER,
            text_color=TEXT_PRIMARY,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            command=self.destroy,
        ).pack(side="left", expand=True, fill="x", padx=(4, 0))

    def _pick_start(self) -> None:
        self.withdraw()

        def _cb(x: int, y: int) -> None:
            self._parent_app._enqueue_ui(lambda: self._apply_picked(self.ent_x, self.ent_y, x, y))

        self.on_pick_request(_cb)

    def _pick_end(self) -> None:
        self.withdraw()

        def _cb(x: int, y: int) -> None:
            self._parent_app._enqueue_ui(lambda: self._apply_picked(self.ent_sx, self.ent_sy, x, y))

        self.on_pick_request(_cb)

    def _apply_picked(self, ex: ctk.CTkEntry, ey: ctk.CTkEntry, x: int, y: int) -> None:
        ex.delete(0, "end")
        ex.insert(0, str(x))
        ey.delete(0, "end")
        ey.insert(0, str(y))
        self.deiconify()
        self.lift()

    def _save(self) -> None:
        try:
            action_val = VI_TO_ACTION.get(self.cmb_action.get(), ActionType.SINGLE_CLICK.value)
            btn_val = VI_TO_MOUSE_BTN.get(self.cmb_button.get(), MouseButton.LEFT.value)
            pt = TargetPoint(
                x=int(self.ent_x.get()),
                y=int(self.ent_y.get()),
                action=action_val,
                button=btn_val,
                delay_ms=int(self.ent_delay.get()),
                repeats=int(self.ent_repeats.get()),
                hold_ms=int(self.ent_hold.get()),
                swipe_end_x=int(self.ent_sx.get()),
                swipe_end_y=int(self.ent_sy.get()),
                swipe_duration_ms=int(self.ent_swipe_dur.get()),
                key_name=self.ent_key_name.get().strip() or "Space",
                scroll_amount=int(self.ent_scroll_amount.get() or 3),
                label=self.ent_label.get().strip(),
            ).clamp()
        except ValueError:
            messagebox.showerror("Lỗi nhập liệu", "Vui lòng nhập số nguyên hợp lệ cho tọa độ và thông số.")
            return
        self.on_save(pt)
        self.destroy()


class AutoClickerApp(ctk.CTk):
    """Compact Gaming Widget Windows AutoClicker v1.4.2 (430x470)."""

    def __init__(self) -> None:
        super().__init__()
        self.title(f"AutoClicker v{APP_VERSION}")
        self.geometry("430x470")
        self.minsize(410, 440)
        self.configure(fg_color=BG_MAIN)
        self._apply_window_icon()

        self.profile_mgr = ProfileManager()
        self.config_data = self.profile_mgr.get_active_config()
        self.overlay_mgr = TargetOverlayManager(self)
        self.countdown_overlay = CountdownOverlay(self)
        self.pixel_scanner = PixelScanner()
        self.mini_bar: Optional[MiniFloatingBar] = None
        self.tray_icon = None
        self._tray_thread: Optional[threading.Thread] = None
        self._pending_update: Optional[dict] = None
        self._topmost_on = False
        self._active_tab = TAB_BURST
        self._tab_frames: Dict[str, ctk.CTkFrame] = {}

        # W1: thread-safe UI event queue polled exclusively on the main Tk thread
        self._ui_queue: "queue.Queue[Callable[[], None]]" = queue.Queue()
        self._ui_poll_after_id: Optional[str] = None
        self._closing = False
        self._ui_logger = _setup_ui_logger(self.profile_mgr.storage_path.parent)
        self._emergency_stop_value = self.config_data.emergency_stop_hotkey or "F8"

        # W4: thread-safe app window bounds / HWND tracking for MacroRecorder filter
        self._window_rect_lock = threading.Lock()
        self._app_hwnds: List[int] = []
        self._app_bounds_fallback: List[Tuple[int, int, int, int]] = []

        self.engine = ClickEngine(
            pixel_scanner=self.pixel_scanner,
            on_state_change=self._on_engine_state,
            on_stats_update=self._on_engine_stats,
            on_burst_progress=self._on_burst_progress,
            on_countdown=self._on_countdown_tick,
            on_input_blocked=self._on_input_blocked,
        )
        self.macro_recorder = MacroRecorder(
            stop_key="F9",
            on_step_recorded=self._on_macro_step_recorded,
            on_recording_stopped=self._on_macro_recording_stopped,
            should_ignore_point=self._is_point_in_app_window,
            emergency_stop_key=self._emergency_stop_value,
        )
        self.hotkeys = HotkeyManager(
            hotkey=self.config_data.hotkey,
            on_trigger_press=self._on_hotkey_press,
            on_trigger_release=self._on_hotkey_release,
            burst_hotkey=self.config_data.burst_hotkey,
            on_burst_press=lambda: self._enqueue_ui(lambda: self._fire_burst_now(from_mouse=False)),
            on_profile_hotkey=lambda idx: self._enqueue_ui(lambda i=idx: self._switch_profile_by_index(i)),
            on_record_hotkey=lambda: self._enqueue_ui(self._toggle_macro_recording),
            emergency_stop_hotkey=self._emergency_stop_value,
            on_emergency_stop=self._on_emergency_stop,
        )

        self._build_ui()
        self._refresh_profile_selector()
        self._apply_config_to_ui()
        self._refresh_app_window_rects()
        self.bind("<Configure>", lambda _e: self._refresh_app_window_rects())
        self.hotkeys.start()

        for idx in range(3):
            self.bind(f"<Control-Key-{idx + 1}>", lambda _e, i=idx: self._switch_profile_by_index(i))
        self.bind("<Control-s>", lambda _e: self._save_current_profile())

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._ui_poll_after_id = self.after(16, self._drain_ui_queue)
        self.after(1200, lambda: self._check_for_updates(silent=True))

    def _enqueue_ui(self, fn: Callable[[], None]) -> None:
        if self._closing:
            return
        try:
            self._ui_queue.put_nowait(fn)
        except Exception:
            pass

    def _drain_ui_queue(self) -> None:
        self._ui_poll_after_id = None
        if self._closing:
            return
        for _ in range(200):
            try:
                fn = self._ui_queue.get_nowait()
            except queue.Empty:
                break
            try:
                fn()
            except Exception:
                try:
                    self._ui_logger.exception("Unhandled exception in UI queue callback")
                except Exception:
                    pass
        if not self._closing:
            self._ui_poll_after_id = self.after(16, self._drain_ui_queue)

    def _refresh_app_window_rects(self) -> None:
        hwnds: List[int] = []
        bounds: List[Tuple[int, int, int, int]] = []
        windows = [self]
        if self.mini_bar is not None:
            windows.append(self.mini_bar)
        for win in windows:
            try:
                if not win.winfo_exists():
                    continue
                if sys.platform == "win32":
                    wid = win.winfo_id()
                    hwnd = ctypes.windll.user32.GetParent(wid) or wid
                    if hwnd:
                        hwnds.append(int(hwnd))
                if win.winfo_ismapped():
                    x1 = int(win.winfo_rootx())
                    y1 = int(win.winfo_rooty())
                    w = int(win.winfo_width())
                    h = int(win.winfo_height())
                    if w > 0 and h > 0:
                        bounds.append((x1, y1, x1 + w, y1 + h))
            except Exception:
                continue
        with self._window_rect_lock:
            self._app_hwnds = hwnds
            self._app_bounds_fallback = bounds

    def _is_point_in_app_window(self, x: int, y: int) -> bool:
        with self._window_rect_lock:
            hwnds = list(self._app_hwnds)
            bounds = list(self._app_bounds_fallback)
        if sys.platform == "win32" and hwnds:
            try:
                from ctypes import wintypes

                user32 = ctypes.windll.user32
                for hwnd in hwnds:
                    if not user32.IsWindowVisible(hwnd):
                        continue
                    rect = wintypes.RECT()
                    if user32.GetWindowRect(hwnd, ctypes.byref(rect)):
                        if rect.left <= x <= rect.right and rect.top <= y <= rect.bottom:
                            return True
                return False
            except Exception:
                pass
        for x1, y1, x2, y2 in bounds:
            if x1 <= x <= x2 and y1 <= y <= y2:
                return True
        return False

    def _uses_current_cursor(self, cfg: AppConfig, force_burst: bool = False) -> bool:
        if not force_burst and self._active_tab == TAB_PIXEL:
            return False
        mode = ClickMode.BURST.value if force_burst else cfg.active_mode
        if mode == ClickMode.SINGLE.value:
            return bool(cfg.single.use_current_pos)
        if mode == ClickMode.BURST.value:
            return not bool(cfg.burst.use_fixed_pos)
        return False

    def _with_mouse_safety_countdown(self, cfg: AppConfig, force_burst: bool = False) -> AppConfig:
        if cfg.countdown_seconds == 0 and self._uses_current_cursor(cfg, force_burst=force_burst):
            cloned = AppConfig.from_dict(cfg.to_dict())
            cloned.countdown_seconds = 3
            return cloned
        return cfg

    def _apply_window_icon(self) -> None:
        ico_path = _resolve_asset_path("app_icon.ico")
        if ico_path is not None and sys.platform == "win32":
            try:
                self.iconbitmap(default=str(ico_path))
                return
            except Exception:
                pass
        png_path = _resolve_asset_path("app_icon.png")
        if png_path is not None:
            try:
                icon_img = tk.PhotoImage(file=str(png_path))
                self.iconphoto(True, icon_img)
                self._icon_photo_ref = icon_img
            except Exception:
                pass

    # ------------------------------------------------------------------ UI Build
    def _build_ui(self) -> None:
        # 1. Compact Single-Row Header (height = 36px)
        top_bar = ctk.CTkFrame(
            self,
            height=36,
            fg_color=BG_CARD,
            border_width=1,
            border_color=BORDER_SUBTLE,
            corner_radius=CARD_RADIUS,
        )
        top_bar.pack(fill="x", padx=8, pady=(6, 4))
        top_bar.pack_propagate(False)
        self.top_bar = top_bar

        ctk.CTkLabel(
            top_bar,
            text=f"⚡ AutoClicker v{APP_VERSION}",
            text_color=TEXT_PRIMARY,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
        ).pack(side="left", padx=(8, 4))

        # Right-side action buttons: 📌 Top | 🗕 Mini | 🔄 Update
        self.btn_topmost = ctk.CTkButton(
            top_bar,
            text="📌 Top",
            width=48,
            height=24,
            corner_radius=7,
            fg_color=BTN_SURFACE,
            hover_color=BTN_SURFACE_HOVER,
            text_color=TEXT_SECONDARY,
            font=ctk.CTkFont(family="Segoe UI", size=10, weight="bold"),
            command=self._toggle_topmost,
        )
        self.btn_topmost.pack(side="right", padx=(2, 6))

        ctk.CTkButton(
            top_bar,
            text="🗕 Mini",
            width=50,
            height=24,
            corner_radius=7,
            fg_color=BTN_SURFACE,
            hover_color=BTN_SURFACE_HOVER,
            text_color=ACCENT_CYAN,
            font=ctk.CTkFont(family="Segoe UI", size=10, weight="bold"),
            command=self._enter_mini_bar,
        ).pack(side="right", padx=2)

        self.btn_check_update = ctk.CTkButton(
            top_bar,
            text="🔄",
            width=26,
            height=24,
            corner_radius=7,
            fg_color=BTN_SURFACE,
            hover_color=BTN_SURFACE_HOVER,
            text_color=TEXT_PRIMARY,
            font=ctk.CTkFont(family="Segoe UI", size=11),
            command=lambda: self._check_for_updates(silent=False),
        )
        self.btn_check_update.pack(side="right", padx=2)

        # Inline Profile Switcher + tiny '+' and '🗑' buttons
        ctk.CTkButton(
            top_bar,
            text="🗑",
            width=24,
            height=24,
            corner_radius=7,
            fg_color="#3B1219",
            hover_color=ACCENT_RED,
            text_color="#FECACA",
            font=ctk.CTkFont(family="Segoe UI", size=11),
            command=self._delete_current_profile,
        ).pack(side="right", padx=(1, 3))

        ctk.CTkButton(
            top_bar,
            text="+",
            width=24,
            height=24,
            corner_radius=7,
            fg_color=BTN_SURFACE,
            hover_color=ACCENT_CYAN,
            text_color=ACCENT_CYAN,
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            command=self._create_new_profile,
        ).pack(side="right", padx=1)

        self.cmb_profile = _make_option_menu(
            top_bar,
            values=self.profile_mgr.list_names(),
            width=82,
            height=24,
            font_size=11,
            command=self._on_profile_selected,
        )
        self.cmb_profile.pack(side="right", padx=(2, 2))

        # Hidden In-App Update Notification Banner
        self.update_banner = ctk.CTkFrame(
            self,
            height=30,
            corner_radius=8,
            fg_color="#0C2D3E",
            border_width=1,
            border_color=ACCENT_CYAN,
        )
        self.lbl_update_msg = ctk.CTkLabel(
            self.update_banner,
            text="",
            text_color="#E0F2FE",
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
        )
        self.lbl_update_msg.pack(side="left", padx=8, pady=3)
        self.btn_update_now = ctk.CTkButton(
            self.update_banner,
            text="Tải ngay",
            width=74,
            height=22,
            corner_radius=6,
            fg_color=ACCENT_AMBER,
            hover_color=ACCENT_AMBER_HOVER,
            text_color=BG_MAIN,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            command=self._start_update_download,
        )
        self.btn_update_now.pack(side="right", padx=6, pady=3)

        # 2. Combined Activation & Dual Hotkey Row (1 compact row, height=34 controls)
        ctrl_row = ctk.CTkFrame(
            self,
            fg_color=BG_CARD,
            border_width=1,
            border_color=BORDER_SUBTLE,
            corner_radius=CARD_RADIUS,
        )
        ctrl_row.pack(fill="x", padx=8, pady=(0, 4))
        ctrl_row.grid_columnconfigure(0, weight=11, uniform="act")
        ctrl_row.grid_columnconfigure(1, weight=9, uniform="act")
        ctrl_row.grid_columnconfigure(2, weight=10, uniform="act")

        self._hotkey_value = "F6"
        self._burst_hotkey_value = ""
        self._binding_target: Optional[str] = None
        self._bind_default_color = BG_INPUT

        self.btn_start_stop = ctk.CTkButton(
            ctrl_row,
            text="▶ BẮT ĐẦU",
            height=34,
            corner_radius=8,
            fg_color=ACCENT_CYAN,
            hover_color=ACCENT_CYAN_HOVER,
            text_color=BG_MAIN,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            command=self._toggle_start_stop,
        )
        self.btn_start_stop.grid(row=0, column=0, sticky="ew", padx=(6, 4), pady=5)

        self.btn_hotkey = ctk.CTkButton(
            ctrl_row,
            text="Auto: [ F6 ]",
            height=34,
            corner_radius=8,
            fg_color=BG_INPUT,
            hover_color=BTN_SURFACE_HOVER,
            border_width=1,
            border_color=BORDER_INPUT,
            text_color=ACCENT_CYAN,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            command=lambda: self._begin_bind("main"),
        )
        self.btn_hotkey.grid(row=0, column=1, sticky="ew", padx=2, pady=5)

        self.btn_burst_hotkey = ctk.CTkButton(
            ctrl_row,
            text="Burst: [ — ]",
            height=34,
            corner_radius=8,
            fg_color=BG_INPUT,
            hover_color=BTN_SURFACE_HOVER,
            border_width=1,
            border_color=BORDER_INPUT,
            text_color=ACCENT_AMBER,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            command=lambda: self._begin_bind("burst"),
        )
        self.btn_burst_hotkey.grid(row=0, column=2, sticky="ew", padx=(4, 6), pady=5)

        # 3. Slim Segmented Tab Selector (height=28)
        self.seg_tabs = ctk.CTkSegmentedButton(
            self,
            values=ALL_TABS,
            height=28,
            corner_radius=8,
            fg_color=BG_CARD,
            selected_color=ACCENT_CYAN,
            selected_hover_color=ACCENT_CYAN_HOVER,
            unselected_color=BG_CARD,
            unselected_hover_color=BTN_SURFACE,
            text_color=TEXT_PRIMARY,
            text_color_disabled=TEXT_MUTED,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            command=self._on_tab_changed,
        )
        self.seg_tabs.pack(fill="x", padx=8, pady=(0, 4))
        self.seg_tabs.set(TAB_BURST)

        # 4. Main Compact Tab Content Card
        self.tab_container = ctk.CTkFrame(
            self,
            fg_color=BG_CARD,
            border_width=1,
            border_color=BORDER_SUBTLE,
            corner_radius=CARD_RADIUS,
        )
        self.tab_container.pack(fill="both", expand=True, padx=8, pady=(0, 4))
        self.tab_container.grid_rowconfigure(0, weight=1)
        self.tab_container.grid_columnconfigure(0, weight=1)

        for name in ALL_TABS:
            frame = ctk.CTkFrame(self.tab_container, fg_color="transparent")
            frame.grid(row=0, column=0, sticky="nsew")
            self._tab_frames[name] = frame

        self.tab_burst = self._tab_frames[TAB_BURST]
        self.tab_single = self._tab_frames[TAB_SINGLE]
        self.tab_multi = self._tab_frames[TAB_MULTI]
        self.tab_pixel = self._tab_frames[TAB_PIXEL]
        self.tab_settings = self._tab_frames[TAB_SETTINGS]

        self._build_burst_tab()
        self._build_single_tab()
        self._build_multi_tab()
        self._build_pixel_tab()
        self._build_settings_tab()
        self._show_tab(TAB_BURST)

        # 5. Slim Bottom Status Bar (height = 24px)
        footer = ctk.CTkFrame(
            self,
            height=24,
            fg_color=BG_CARD,
            border_width=1,
            border_color=BORDER_SUBTLE,
            corner_radius=8,
        )
        footer.pack(fill="x", padx=8, pady=(0, 6))
        footer.pack_propagate(False)

        self.lbl_status = ctk.CTkLabel(
            footer,
            text="● Sẵn sàng",
            text_color=ACCENT_CYAN,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
        )
        self.lbl_status.pack(side="left", padx=8)

        self.lbl_stats = ctk.CTkLabel(
            footer,
            text="Clicks: 0 | Chu kỳ: 0",
            text_color=TEXT_SECONDARY,
            font=ctk.CTkFont(family="Consolas", size=11),
        )
        self.lbl_stats.pack(side="right", padx=8)

    # ------------------------------------------------------------ Tab Builders
    def _build_burst_tab(self) -> None:
        f = self.tab_burst
        f.grid_columnconfigure(0, weight=1, uniform="bcol")
        f.grid_columnconfigure(1, weight=1, uniform="bcol")

        # Row 0: Quick preset chips (10x | 50x | 100x) + Count input
        r0 = ctk.CTkFrame(f, fg_color="transparent")
        r0.grid(row=0, column=0, columnspan=2, sticky="ew", padx=8, pady=(8, 4))
        _make_field_label(r0, "Số lượng:").pack(side="left", padx=(0, 6))
        for n in (10, 50, 100):
            ctk.CTkButton(
                r0,
                text=f"{n}x",
                width=42,
                height=CTRL_HEIGHT,
                corner_radius=8,
                fg_color=BTN_SURFACE,
                hover_color=ACCENT_AMBER,
                text_color=TEXT_PRIMARY,
                font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
                command=lambda val=n: self._set_burst_count(val),
            ).pack(side="left", padx=2)
        self.ent_burst_count = _make_entry(r0, width=82, placeholder_text="50")
        self.ent_burst_count.pack(side="right", fill="x", expand=True, padx=(6, 0))

        # Row 1: Delay (ms) | Trigger mode
        _make_field_label(f, "Độ trễ giữa click (ms)").grid(row=1, column=0, sticky="w", padx=(8, 4), pady=(4, 1))
        _make_field_label(f, "Kiểu kích hoạt").grid(row=1, column=1, sticky="w", padx=(4, 8), pady=(4, 1))
        self.ent_burst_delay = _make_entry(f, width=160, placeholder_text="0")
        self.ent_burst_delay.grid(row=2, column=0, sticky="ew", padx=(8, 4), pady=(0, 4))
        self.cmb_burst_trigger = _make_option_menu(f, values=BURST_TRIGGER_LABELS, width=160)
        self.cmb_burst_trigger.grid(row=2, column=1, sticky="ew", padx=(4, 8), pady=(0, 4))

        # Row 2: Mouse Button | Fire Test Burst button
        _make_field_label(f, "Nút chuột").grid(row=3, column=0, sticky="w", padx=(8, 4), pady=(4, 1))
        _make_field_label(f, "Thao tác nhanh").grid(row=3, column=1, sticky="w", padx=(4, 8), pady=(4, 1))
        self.cmb_burst_btn = _make_option_menu(f, values=MOUSE_BTN_LABELS, width=160)
        self.cmb_burst_btn.grid(row=4, column=0, sticky="ew", padx=(8, 4), pady=(0, 4))
        ctk.CTkButton(
            f,
            text="⚡ Bắn thử",
            height=CTRL_HEIGHT,
            corner_radius=8,
            fg_color=ACCENT_AMBER,
            hover_color=ACCENT_AMBER_HOVER,
            text_color=BG_MAIN,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            command=self._fire_burst_now,
        ).grid(row=4, column=1, sticky="ew", padx=(4, 8), pady=(0, 4))

        # Row 3: Click Type | Fixed Pos toggle + X, Y + Pick
        _make_field_label(f, "Loại Click").grid(row=5, column=0, sticky="w", padx=(8, 4), pady=(4, 1))
        _make_field_label(f, "Vị trí bắn").grid(row=5, column=1, sticky="w", padx=(4, 8), pady=(4, 1))
        self.cmb_burst_action = _make_option_menu(f, values=BURST_ACTION_LABELS, width=160)
        self.cmb_burst_action.grid(row=6, column=0, sticky="ew", padx=(8, 4), pady=(0, 6))

        self.chk_burst_fixed = ctk.CTkCheckBox(
            f,
            text="Cố định tọa độ",
            checkbox_width=16,
            checkbox_height=16,
            fg_color=ACCENT_CYAN,
            hover_color=ACCENT_CYAN_HOVER,
            border_color=BORDER_INPUT,
            text_color=TEXT_PRIMARY,
            font=ctk.CTkFont(family="Segoe UI", size=12),
        )
        self.chk_burst_fixed.grid(row=6, column=1, sticky="w", padx=(4, 8), pady=(0, 6))

        # Row 4: Compact X, Y, Pick strip
        pos_strip = ctk.CTkFrame(f, fg_color=BG_INPUT, border_width=1, border_color=BORDER_SUBTLE, corner_radius=8)
        pos_strip.grid(row=7, column=0, columnspan=2, sticky="ew", padx=8, pady=(0, 6))
        ctk.CTkLabel(
            pos_strip,
            text="Tọa độ Burst:",
            text_color=TEXT_SECONDARY,
            font=ctk.CTkFont(family="Segoe UI", size=11),
        ).pack(side="left", padx=(8, 6), pady=5)
        self.ent_burst_x = _make_entry(pos_strip, width=66, placeholder_text="X")
        self.ent_burst_x.pack(side="left", padx=2, pady=4)
        self.ent_burst_y = _make_entry(pos_strip, width=66, placeholder_text="Y")
        self.ent_burst_y.pack(side="left", padx=2, pady=4)
        ctk.CTkButton(
            pos_strip,
            text="🎯 Pick",
            width=64,
            height=CTRL_HEIGHT,
            corner_radius=8,
            fg_color=BTN_SURFACE,
            hover_color=BTN_SURFACE_HOVER,
            text_color=ACCENT_CYAN,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            command=self._pick_burst_location,
        ).pack(side="right", padx=(4, 6), pady=4)

        # Row 5: Live Burst Progress Bar
        prog_row = ctk.CTkFrame(f, fg_color="transparent")
        prog_row.grid(row=8, column=0, columnspan=2, sticky="ew", padx=8, pady=(2, 6))
        self.burst_progress = ctk.CTkProgressBar(
            prog_row,
            height=8,
            corner_radius=5,
            fg_color=BG_INPUT,
            progress_color=ACCENT_AMBER,
        )
        self.burst_progress.set(0.0)
        self.burst_progress.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.lbl_burst_progress = ctk.CTkLabel(
            prog_row,
            text="0 / 0",
            width=62,
            anchor="e",
            text_color=TEXT_MUTED,
            font=ctk.CTkFont(family="Consolas", size=11, weight="bold"),
        )
        self.lbl_burst_progress.pack(side="right")

    def _build_single_tab(self) -> None:
        f = self.tab_single
        f.grid_columnconfigure(0, weight=1, uniform="scol")
        f.grid_columnconfigure(1, weight=1, uniform="scol")

        # Row 1: Interval (ms) | Long Press Hold (ms)
        _make_field_label(f, "Khoảng nghỉ (ms)").grid(row=0, column=0, sticky="w", padx=(8, 4), pady=(10, 2))
        _make_field_label(f, "Giữ Long Press (ms)").grid(row=0, column=1, sticky="w", padx=(4, 8), pady=(10, 2))
        self.ent_single_interval = _make_entry(f, width=160, placeholder_text="50")
        self.ent_single_interval.grid(row=1, column=0, sticky="ew", padx=(8, 4), pady=(0, 8))
        self.ent_single_hold = _make_entry(f, width=160, placeholder_text="200")
        self.ent_single_hold.grid(row=1, column=1, sticky="ew", padx=(4, 8), pady=(0, 8))

        # Row 2: Mouse Button (VI) | Action Type (VI)
        _make_field_label(f, "Nút chuột").grid(row=2, column=0, sticky="w", padx=(8, 4), pady=(2, 2))
        _make_field_label(f, "Thao tác").grid(row=2, column=1, sticky="w", padx=(4, 8), pady=(2, 2))
        self.cmb_single_btn = _make_option_menu(f, values=MOUSE_BTN_LABELS, width=160)
        self.cmb_single_btn.grid(row=3, column=0, sticky="ew", padx=(8, 4), pady=(0, 10))
        self.cmb_single_action = _make_option_menu(f, values=SINGLE_ACTION_LABELS, width=160)
        self.cmb_single_action.grid(row=3, column=1, sticky="ew", padx=(4, 8), pady=(0, 10))

        # Row 3: Position (Con trỏ / Tọa độ X, Y + Pick) on 1 single row
        _make_field_label(f, "Vị trí Click").grid(row=4, column=0, columnspan=2, sticky="w", padx=8, pady=(2, 2))
        pos_row = ctk.CTkFrame(f, fg_color=BG_INPUT, border_width=1, border_color=BORDER_SUBTLE, corner_radius=8)
        pos_row.grid(row=5, column=0, columnspan=2, sticky="ew", padx=8, pady=(0, 8))

        self.var_single_pos = tk.StringVar(value="current")
        ctk.CTkRadioButton(
            pos_row,
            text="Con trỏ",
            variable=self.var_single_pos,
            value="current",
            radiobutton_width=15,
            radiobutton_height=15,
            fg_color=ACCENT_CYAN,
            hover_color=ACCENT_CYAN_HOVER,
            border_color=BORDER_INPUT,
            text_color=TEXT_PRIMARY,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            width=72,
        ).pack(side="left", padx=(8, 4), pady=7)

        ctk.CTkRadioButton(
            pos_row,
            text="Tọa độ",
            variable=self.var_single_pos,
            value="fixed",
            radiobutton_width=15,
            radiobutton_height=15,
            fg_color=ACCENT_CYAN,
            hover_color=ACCENT_CYAN_HOVER,
            border_color=BORDER_INPUT,
            text_color=TEXT_PRIMARY,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            width=70,
        ).pack(side="left", padx=(2, 4), pady=7)

        self.ent_single_x = _make_entry(pos_row, width=54, placeholder_text="X")
        self.ent_single_x.pack(side="left", padx=2, pady=5)
        self.ent_single_y = _make_entry(pos_row, width=54, placeholder_text="Y")
        self.ent_single_y.pack(side="left", padx=2, pady=5)

        ctk.CTkButton(
            pos_row,
            text="🎯 Pick",
            width=60,
            height=CTRL_HEIGHT,
            corner_radius=8,
            fg_color=BTN_SURFACE,
            hover_color=BTN_SURFACE_HOVER,
            text_color=ACCENT_CYAN,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            command=self._pick_single_location,
        ).pack(side="right", padx=(4, 6), pady=5)

    def _build_multi_tab(self) -> None:
        f = self.tab_multi
        btn_bar = ctk.CTkFrame(f, fg_color="transparent")
        btn_bar.pack(fill="x", padx=6, pady=(6, 4))

        ctk.CTkButton(
            btn_bar,
            text="+ Thêm",
            width=54,
            height=CTRL_HEIGHT,
            corner_radius=7,
            fg_color=ACCENT_CYAN,
            hover_color=ACCENT_CYAN_HOVER,
            text_color=BG_MAIN,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            command=self._add_target,
        ).pack(side="left", padx=(0, 2))
        ctk.CTkButton(
            btn_bar,
            text="🎯 Pick",
            width=54,
            height=CTRL_HEIGHT,
            corner_radius=7,
            fg_color=BTN_SURFACE,
            hover_color=BTN_SURFACE_HOVER,
            text_color=ACCENT_CYAN,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            command=self._pick_and_add_target,
        ).pack(side="left", padx=2)
        self.btn_record_macro = ctk.CTkButton(
            btn_bar,
            text="🔴 Ghi (F9)",
            width=84,
            height=CTRL_HEIGHT,
            corner_radius=7,
            fg_color="#3B1219",
            hover_color=ACCENT_RED,
            border_width=1,
            border_color=ACCENT_RED,
            text_color="#FECACA",
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            command=self._toggle_macro_recording,
        )
        self.btn_record_macro.pack(side="left", padx=2)
        ctk.CTkButton(
            btn_bar,
            text="Sửa",
            width=38,
            height=CTRL_HEIGHT,
            corner_radius=7,
            fg_color=BTN_SURFACE,
            hover_color=BTN_SURFACE_HOVER,
            text_color=TEXT_PRIMARY,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            command=self._edit_selected_target,
        ).pack(side="left", padx=2)
        ctk.CTkButton(
            btn_bar,
            text="Xóa",
            width=38,
            height=CTRL_HEIGHT,
            corner_radius=7,
            fg_color=ACCENT_RED,
            hover_color=ACCENT_RED_HOVER,
            text_color="#FFFFFF",
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            command=self._delete_target,
        ).pack(side="left", padx=2)
        ctk.CTkButton(
            btn_bar,
            text="↓",
            width=26,
            height=CTRL_HEIGHT,
            corner_radius=7,
            fg_color=BTN_SURFACE,
            hover_color=BTN_SURFACE_HOVER,
            command=lambda: self._move_target(1),
        ).pack(side="right", padx=(2, 0))
        ctk.CTkButton(
            btn_bar,
            text="↑",
            width=26,
            height=CTRL_HEIGHT,
            corner_radius=7,
            fg_color=BTN_SURFACE,
            hover_color=BTN_SURFACE_HOVER,
            command=lambda: self._move_target(-1),
        ).pack(side="right", padx=2)

        list_wrap = ctk.CTkFrame(
            f,
            fg_color=BG_INPUT,
            border_width=1,
            border_color=BORDER_SUBTLE,
            corner_radius=8,
        )
        list_wrap.pack(fill="both", expand=True, padx=6, pady=(0, 4))

        self.lst_targets = tk.Listbox(
            list_wrap,
            bg=BG_INPUT,
            fg=TEXT_PRIMARY,
            selectbackground=ACCENT_CYAN,
            selectforeground=BG_MAIN,
            highlightthickness=0,
            borderwidth=0,
            activestyle="none",
            font=("Consolas", 9),
        )
        self.lst_targets.pack(fill="both", expand=True, padx=6, pady=6)
        self.lst_targets.bind("<Double-Button-1>", lambda _e: self._edit_selected_target())

        overlay_row = ctk.CTkFrame(f, fg_color="transparent")
        overlay_row.pack(fill="x", padx=6, pady=(0, 6))
        self.sw_target_overlay = ctk.CTkSwitch(
            overlay_row,
            text="Hiển thị tâm ngắm mờ (Overlay)",
            switch_width=32,
            switch_height=16,
            progress_color=ACCENT_CYAN,
            fg_color=BTN_SURFACE,
            text_color=TEXT_PRIMARY,
            font=ctk.CTkFont(family="Segoe UI", size=11),
            command=self._sync_target_overlay,
        )
        self.sw_target_overlay.pack(side="left", padx=2)

    def _build_pixel_tab(self) -> None:
        f = self.tab_pixel
        f.grid_columnconfigure(0, weight=1, uniform="pcol")
        f.grid_columnconfigure(1, weight=1, uniform="pcol")

        # Row 0: Sample Coordinate + Color Swatch Strip
        sample_row = ctk.CTkFrame(f, fg_color=BG_INPUT, border_width=1, border_color=BORDER_SUBTLE, corner_radius=8)
        sample_row.grid(row=0, column=0, columnspan=2, sticky="ew", padx=8, pady=(8, 6))

        self.ent_px_x = _make_entry(sample_row, width=54, placeholder_text="X")
        self.ent_px_x.pack(side="left", padx=(6, 3), pady=5)
        self.ent_px_y = _make_entry(sample_row, width=54, placeholder_text="Y")
        self.ent_px_y.pack(side="left", padx=(0, 5), pady=5)

        ctk.CTkButton(
            sample_row,
            text="🎨 Lấy mẫu",
            width=78,
            height=CTRL_HEIGHT,
            corner_radius=8,
            fg_color=BTN_SURFACE,
            hover_color=BTN_SURFACE_HOVER,
            text_color=ACCENT_CYAN,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            command=self._pick_pixel_sample,
        ).pack(side="left", padx=2, pady=5)

        self.lbl_pixel_rgb = ctk.CTkLabel(
            sample_row,
            text="#06B6D4",
            text_color=TEXT_PRIMARY,
            font=ctk.CTkFont(family="Consolas", size=11, weight="bold"),
        )
        self.lbl_pixel_rgb.pack(side="right", padx=(4, 8))
        self.pixel_swatch = ctk.CTkFrame(
            sample_row,
            width=22,
            height=22,
            corner_radius=6,
            fg_color=ACCENT_CYAN,
            border_width=1,
            border_color=TEXT_PRIMARY,
        )
        self.pixel_swatch.pack(side="right", padx=2, pady=6)

        # Row 1: Trigger Mode | Tolerance
        _make_field_label(f, "Chế độ kích hoạt").grid(row=1, column=0, sticky="w", padx=(8, 4), pady=(2, 2))
        _make_field_label(f, "Sai số màu (±RGB)").grid(row=1, column=1, sticky="w", padx=(4, 8), pady=(2, 2))
        self.cmb_px_mode = _make_option_menu(
            f,
            values=["Khớp màu mẫu (±RGB)", "Màu tại điểm thay đổi"],
            width=160,
        )
        self.cmb_px_mode.grid(row=2, column=0, sticky="ew", padx=(8, 4), pady=(0, 8))
        self.ent_px_tol = _make_entry(f, width=160, placeholder_text="15")
        self.ent_px_tol.grid(row=2, column=1, sticky="ew", padx=(4, 8), pady=(0, 8))

        # Row 2: Action | Toggle Scan Button
        _make_field_label(f, "Hành động khi khớp").grid(row=3, column=0, sticky="w", padx=(8, 4), pady=(2, 2))
        _make_field_label(f, "Điều khiển quét").grid(row=3, column=1, sticky="w", padx=(4, 8), pady=(2, 2))
        self.cmb_px_action = _make_option_menu(
            f,
            values=["Bắn Burst Click", "Click tại điểm quét"],
            width=160,
        )
        self.cmb_px_action.grid(row=4, column=0, sticky="ew", padx=(8, 4), pady=(0, 8))
        self.btn_pixel_trigger = ctk.CTkButton(
            f,
            text="🎨 Quét màu ngay",
            height=CTRL_HEIGHT,
            corner_radius=8,
            fg_color=ACCENT_CYAN,
            hover_color=ACCENT_CYAN_HOVER,
            text_color=BG_MAIN,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            command=self._toggle_pixel_trigger,
        )
        self.btn_pixel_trigger.grid(row=4, column=1, sticky="ew", padx=(4, 8), pady=(0, 8))

        ctk.CTkLabel(
            f,
            text="Quét 1×1 pixel tốc độ cao (mss) trên luồng riêng — không gây tụt FPS game.",
            text_color=TEXT_MUTED,
            font=ctk.CTkFont(family="Segoe UI", size=11),
            wraplength=370,
            justify="left",
        ).grid(row=5, column=0, columnspan=2, sticky="w", padx=8, pady=(2, 6))

    def _build_settings_tab(self) -> None:
        f = ctk.CTkScrollableFrame(self.tab_settings, fg_color="transparent")
        f.pack(fill="both", expand=True, padx=2, pady=2)
        f.grid_columnconfigure(0, weight=1, uniform="setcol")
        f.grid_columnconfigure(1, weight=1, uniform="setcol")

        # Card 1: Countdown + Stop Condition
        stop_box = ctk.CTkFrame(f, fg_color=BG_INPUT, border_width=1, border_color=BORDER_SUBTLE, corner_radius=8)
        stop_box.grid(row=0, column=0, columnspan=2, sticky="ew", padx=4, pady=(4, 5))
        stop_box.grid_columnconfigure(0, weight=1)
        stop_box.grid_columnconfigure(1, weight=1)

        cd_row = ctk.CTkFrame(stop_box, fg_color="transparent")
        cd_row.grid(row=0, column=0, columnspan=2, sticky="ew", padx=8, pady=(6, 4))
        ctk.CTkLabel(
            cd_row,
            text="⏳ Đếm ngược (0–60s)",
            text_color=ACCENT_AMBER,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
        ).pack(side="left")
        self.ent_countdown = _make_entry(cd_row, width=64, placeholder_text="0")
        self.ent_countdown.pack(side="right")

        self.var_stop_mode = tk.StringVar(value=StopConditionType.INFINITE.value)
        r_font = ctk.CTkFont(family="Segoe UI", size=11)

        ctk.CTkRadioButton(
            stop_box,
            text="Chạy vô hạn",
            variable=self.var_stop_mode,
            value=StopConditionType.INFINITE.value,
            radiobutton_width=14,
            radiobutton_height=14,
            fg_color=ACCENT_CYAN,
            hover_color=ACCENT_CYAN_HOVER,
            border_color=BORDER_INPUT,
            text_color=TEXT_PRIMARY,
            font=r_font,
        ).grid(row=1, column=0, sticky="w", padx=8, pady=3)

        cyc_row = ctk.CTkFrame(stop_box, fg_color="transparent")
        cyc_row.grid(row=1, column=1, sticky="ew", padx=(2, 8), pady=3)
        ctk.CTkRadioButton(
            cyc_row,
            text="Chu kỳ",
            variable=self.var_stop_mode,
            value=StopConditionType.CYCLES.value,
            radiobutton_width=14,
            radiobutton_height=14,
            fg_color=ACCENT_CYAN,
            hover_color=ACCENT_CYAN_HOVER,
            border_color=BORDER_INPUT,
            text_color=TEXT_PRIMARY,
            font=r_font,
            width=66,
        ).pack(side="left")
        self.ent_stop_cycles = _make_entry(cyc_row, width=62)
        self.ent_stop_cycles.pack(side="right")

        clk_row = ctk.CTkFrame(stop_box, fg_color="transparent")
        clk_row.grid(row=2, column=0, sticky="ew", padx=(8, 4), pady=(3, 6))
        ctk.CTkRadioButton(
            clk_row,
            text="Clicks",
            variable=self.var_stop_mode,
            value=StopConditionType.MAX_CLICKS.value,
            radiobutton_width=14,
            radiobutton_height=14,
            fg_color=ACCENT_CYAN,
            hover_color=ACCENT_CYAN_HOVER,
            border_color=BORDER_INPUT,
            text_color=TEXT_PRIMARY,
            font=r_font,
            width=62,
        ).pack(side="left")
        self.ent_stop_clicks = _make_entry(clk_row, width=62)
        self.ent_stop_clicks.pack(side="right")

        dur_row = ctk.CTkFrame(stop_box, fg_color="transparent")
        dur_row.grid(row=2, column=1, sticky="ew", padx=(2, 8), pady=(3, 6))
        ctk.CTkRadioButton(
            dur_row,
            text="Ph/G",
            variable=self.var_stop_mode,
            value=StopConditionType.DURATION.value,
            radiobutton_width=14,
            radiobutton_height=14,
            fg_color=ACCENT_CYAN,
            hover_color=ACCENT_CYAN_HOVER,
            border_color=BORDER_INPUT,
            text_color=TEXT_PRIMARY,
            font=r_font,
            width=54,
        ).pack(side="left")
        self.ent_stop_sec = _make_entry(dur_row, width=42, placeholder_text="G")
        self.ent_stop_sec.pack(side="right", padx=(2, 0))
        self.ent_stop_min = _make_entry(dur_row, width=42, placeholder_text="Ph")
        self.ent_stop_min.pack(side="right")

        # Card 2: Emergency Stop Hotkey
        emerg_box = ctk.CTkFrame(f, fg_color=BG_INPUT, border_width=1, border_color=BORDER_SUBTLE, corner_radius=8)
        emerg_box.grid(row=1, column=0, columnspan=2, sticky="ew", padx=4, pady=(0, 5))
        emerg_row = ctk.CTkFrame(emerg_box, fg_color="transparent")
        emerg_row.pack(fill="x", padx=8, pady=(6, 2))
        ctk.CTkLabel(
            emerg_row,
            text="🛑 Phím dừng khẩn cấp",
            text_color=ACCENT_RED,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
        ).pack(side="left")
        self.btn_emergency_hotkey = ctk.CTkButton(
            emerg_row,
            text=f"[ {format_binding_label(self._emergency_stop_value)} ]",
            width=110,
            height=CTRL_HEIGHT,
            corner_radius=8,
            fg_color=BG_CARD,
            hover_color=BTN_SURFACE_HOVER,
            border_width=1,
            border_color=ACCENT_RED,
            text_color=ACCENT_RED,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            command=lambda: self._begin_bind("emergency"),
        )
        self.btn_emergency_hotkey.pack(side="right")
        ctk.CTkLabel(
            emerg_box,
            text="Dừng ngay mọi tác vụ • Không trùng Start, Burst, F9",
            text_color=TEXT_MUTED,
            font=ctk.CTkFont(family="Segoe UI", size=10),
        ).pack(anchor="w", padx=8, pady=(0, 6))

        # Card 3: Anti-Detection (2-column jitter)
        anti_box = ctk.CTkFrame(f, fg_color=BG_INPUT, border_width=1, border_color=BORDER_SUBTLE, corner_radius=8)
        anti_box.grid(row=2, column=0, columnspan=2, sticky="ew", padx=4, pady=(0, 5))
        anti_box.grid_columnconfigure(0, weight=1, uniform="anti")
        anti_box.grid_columnconfigure(1, weight=1, uniform="anti")

        self.sw_anti = ctk.CTkSwitch(
            anti_box,
            text="Anti-Detection (Ngẫu nhiên hóa)",
            switch_width=32,
            switch_height=16,
            progress_color=ACCENT_CYAN,
            fg_color=BTN_SURFACE,
            text_color=TEXT_PRIMARY,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
        )
        self.sw_anti.grid(row=0, column=0, columnspan=2, sticky="w", padx=8, pady=(6, 4))

        _make_field_label(anti_box, "Lệch thời gian (±ms)").grid(row=1, column=0, sticky="w", padx=(8, 4))
        _make_field_label(anti_box, "Lệch tọa độ (±px)").grid(row=1, column=1, sticky="w", padx=(4, 8))
        self.ent_jitter_ms = _make_entry(anti_box, width=120)
        self.ent_jitter_ms.grid(row=2, column=0, sticky="ew", padx=(8, 4), pady=(1, 6))
        self.ent_jitter_px = _make_entry(anti_box, width=120)
        self.ent_jitter_px.grid(row=2, column=1, sticky="ew", padx=(4, 8), pady=(1, 6))

        # Card 4: Window Lock
        lock_box = ctk.CTkFrame(f, fg_color=BG_INPUT, border_width=1, border_color=BORDER_SUBTLE, corner_radius=8)
        lock_box.grid(row=3, column=0, columnspan=2, sticky="ew", padx=4, pady=(0, 5))
        self.sw_window_lock = ctk.CTkSwitch(
            lock_box,
            text="Khóa cửa sổ đích (Tự dừng khi Alt+Tab)",
            switch_width=32,
            switch_height=16,
            progress_color=ACCENT_CYAN,
            fg_color=BTN_SURFACE,
            text_color=TEXT_PRIMARY,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
        )
        self.sw_window_lock.pack(anchor="w", padx=8, pady=(6, 4))

        lock_row = ctk.CTkFrame(lock_box, fg_color="transparent")
        lock_row.pack(fill="x", padx=8, pady=(0, 6))
        self.cmb_window_title = ctk.CTkComboBox(
            lock_row,
            values=[""],
            height=CTRL_HEIGHT,
            corner_radius=8,
            fg_color=BG_CARD,
            border_color=BORDER_INPUT,
            button_color=BTN_SURFACE,
            button_hover_color=BTN_SURFACE_HOVER,
            dropdown_fg_color=BG_CARD,
            text_color=TEXT_PRIMARY,
            font=ctk.CTkFont(family="Segoe UI", size=11),
        )
        self.cmb_window_title.pack(side="left", fill="x", expand=True, padx=(0, 4))
        ctk.CTkButton(
            lock_row,
            text="🔄",
            width=30,
            height=CTRL_HEIGHT,
            corner_radius=8,
            fg_color=BTN_SURFACE,
            hover_color=BTN_SURFACE_HOVER,
            command=self._refresh_window_list,
        ).pack(side="right")

        # Card 5: Profile & Preset Quick Actions (2-column grid)
        ctk.CTkButton(
            f,
            text="💾 Lưu Profile",
            height=CTRL_HEIGHT,
            corner_radius=8,
            fg_color=BTN_SURFACE,
            hover_color=BTN_SURFACE_HOVER,
            text_color=ACCENT_GREEN,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            command=self._save_current_profile,
        ).grid(row=4, column=0, sticky="ew", padx=(4, 3), pady=(0, 4))
        ctk.CTkButton(
            f,
            text="✏ Đổi tên Profile",
            height=CTRL_HEIGHT,
            corner_radius=8,
            fg_color=BTN_SURFACE,
            hover_color=BTN_SURFACE_HOVER,
            text_color=TEXT_PRIMARY,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            command=self._rename_current_profile,
        ).grid(row=4, column=1, sticky="ew", padx=(3, 4), pady=(0, 4))

        ctk.CTkButton(
            f,
            text="💾 Xuất Preset JSON",
            height=CTRL_HEIGHT,
            corner_radius=8,
            fg_color=BTN_SURFACE,
            hover_color=BTN_SURFACE_HOVER,
            text_color=TEXT_PRIMARY,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            command=self._save_preset,
        ).grid(row=5, column=0, sticky="ew", padx=(4, 3), pady=(0, 4))
        ctk.CTkButton(
            f,
            text="📂 Nhập Preset JSON",
            height=CTRL_HEIGHT,
            corner_radius=8,
            fg_color=BTN_SURFACE,
            hover_color=BTN_SURFACE_HOVER,
            text_color=TEXT_PRIMARY,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            command=self._load_preset,
        ).grid(row=5, column=1, sticky="ew", padx=(3, 4), pady=(0, 4))

    # ------------------------------------------------------------ Tab Switching
    def _show_tab(self, name: str) -> None:
        if name not in self._tab_frames:
            return
        self._active_tab = name
        self.seg_tabs.set(name)
        self._tab_frames[name].tkraise()
        self._sync_target_overlay()

    def _on_tab_changed(self, value: str) -> None:
        self._show_tab(value)

    # ------------------------------------------------------------ Config Sync
    def _set_burst_count(self, val: int) -> None:
        self.ent_burst_count.delete(0, "end")
        self.ent_burst_count.insert(0, str(val))

    def _current_tab_mode(self) -> str:
        if self._active_tab == TAB_BURST:
            return ClickMode.BURST.value
        if self._active_tab == TAB_SINGLE:
            return ClickMode.SINGLE.value
        if self._active_tab == TAB_MULTI:
            return ClickMode.MULTI.value
        return self.config_data.active_mode

    def _collect_config_from_ui(self) -> AppConfig:
        cfg = self.config_data
        cfg.active_mode = self._current_tab_mode()
        cfg.hotkey = self._hotkey_value
        cfg.burst_hotkey = self._burst_hotkey_value
        cfg.emergency_stop_hotkey = self._emergency_stop_value
        cfg.always_on_top = self._topmost_on
        cfg.show_target_overlay = bool(self.sw_target_overlay.get())
        cfg.countdown_seconds = int(self.ent_countdown.get() or 0)

        # Burst
        cfg.burst.count = int(self.ent_burst_count.get() or 50)
        cfg.burst.delay_ms = int(self.ent_burst_delay.get() or 0)
        cfg.burst.trigger_mode = VI_TO_BURST_TRIGGER.get(
            self.cmb_burst_trigger.get(), BurstTriggerMode.PRESS_AND_BURST.value
        )
        cfg.burst.button = VI_TO_MOUSE_BTN.get(self.cmb_burst_btn.get(), MouseButton.LEFT.value)
        cfg.burst.action = VI_TO_ACTION.get(self.cmb_burst_action.get(), ActionType.SINGLE_CLICK.value)
        cfg.burst.use_fixed_pos = bool(self.chk_burst_fixed.get())
        cfg.burst.fixed_x = int(self.ent_burst_x.get() or 0)
        cfg.burst.fixed_y = int(self.ent_burst_y.get() or 0)

        # Single
        cfg.single.interval_ms = int(self.ent_single_interval.get() or 50)
        cfg.single.button = VI_TO_MOUSE_BTN.get(self.cmb_single_btn.get(), MouseButton.LEFT.value)
        cfg.single.action = VI_TO_ACTION.get(self.cmb_single_action.get(), ActionType.SINGLE_CLICK.value)
        cfg.single.hold_ms = int(self.ent_single_hold.get() or 200)
        cfg.single.use_current_pos = self.var_single_pos.get() == "current"
        cfg.single.x = int(self.ent_single_x.get() or 0)
        cfg.single.y = int(self.ent_single_y.get() or 0)

        # Pixel Trigger
        cfg.pixel_trigger.x = int(self.ent_px_x.get() or 500)
        cfg.pixel_trigger.y = int(self.ent_px_y.get() or 500)
        cfg.pixel_trigger.tolerance = int(self.ent_px_tol.get() or 15)
        cfg.pixel_trigger.mode = (
            PixelTriggerMode.COLOR_CHANGED.value
            if "thay đổi" in self.cmb_px_mode.get()
            else PixelTriggerMode.MATCH_COLOR.value
        )
        cfg.pixel_trigger.action_mode = "burst" if "Burst" in self.cmb_px_action.get() else "click"

        # Stop Condition
        cfg.stop_condition.mode = self.var_stop_mode.get()
        cfg.stop_condition.max_cycles = int(self.ent_stop_cycles.get() or 100)
        cfg.stop_condition.max_clicks = int(self.ent_stop_clicks.get() or 500)
        mins = int(self.ent_stop_min.get() or 0)
        secs = int(self.ent_stop_sec.get() or 0)
        cfg.stop_condition.duration_seconds = max(1, mins * 60 + secs)

        # Window Lock
        cfg.window_lock.enabled = bool(self.sw_window_lock.get())
        cfg.window_lock.window_title = self.cmb_window_title.get().strip()

        # Anti-Detection
        cfg.anti_detection.enabled = bool(self.sw_anti.get())
        cfg.anti_detection.time_jitter_ms = int(self.ent_jitter_ms.get() or 0)
        cfg.anti_detection.pos_jitter_px = int(self.ent_jitter_px.get() or 0)

        return cfg.normalize()

    def _apply_config_to_ui(self) -> None:
        cfg = self.config_data
        self._hotkey_value = cfg.hotkey or "F6"
        self._burst_hotkey_value = cfg.burst_hotkey or ""
        self._emergency_stop_value = cfg.emergency_stop_hotkey or "F8"
        self._refresh_bind_buttons()
        self._set_topmost(bool(cfg.always_on_top))

        self._set_entry(self.ent_countdown, str(cfg.countdown_seconds))

        # Burst
        self._set_entry(self.ent_burst_count, str(cfg.burst.count))
        self._set_entry(self.ent_burst_delay, str(cfg.burst.delay_ms))
        self.cmb_burst_trigger.set(
            BURST_TRIGGER_TO_VI.get(cfg.burst.trigger_mode, BURST_TRIGGER_TO_VI[BurstTriggerMode.PRESS_AND_BURST.value])
        )
        self.cmb_burst_btn.set(MOUSE_BTN_TO_VI.get(cfg.burst.button, MOUSE_BTN_TO_VI[MouseButton.LEFT.value]))
        self.cmb_burst_action.set(ACTION_TO_VI.get(cfg.burst.action, ACTION_TO_VI[ActionType.SINGLE_CLICK.value]))
        if cfg.burst.use_fixed_pos:
            self.chk_burst_fixed.select()
        else:
            self.chk_burst_fixed.deselect()
        self._set_entry(self.ent_burst_x, str(cfg.burst.fixed_x))
        self._set_entry(self.ent_burst_y, str(cfg.burst.fixed_y))

        # Single
        self._set_entry(self.ent_single_interval, str(cfg.single.interval_ms))
        self.cmb_single_btn.set(MOUSE_BTN_TO_VI.get(cfg.single.button, MOUSE_BTN_TO_VI[MouseButton.LEFT.value]))
        self.cmb_single_action.set(ACTION_TO_VI.get(cfg.single.action, ACTION_TO_VI[ActionType.SINGLE_CLICK.value]))
        self._set_entry(self.ent_single_hold, str(cfg.single.hold_ms))
        self.var_single_pos.set("current" if cfg.single.use_current_pos else "fixed")
        self._set_entry(self.ent_single_x, str(cfg.single.x))
        self._set_entry(self.ent_single_y, str(cfg.single.y))

        # Pixel Trigger
        px = cfg.pixel_trigger
        self._set_entry(self.ent_px_x, str(px.x))
        self._set_entry(self.ent_px_y, str(px.y))
        self._set_entry(self.ent_px_tol, str(px.tolerance))
        self.cmb_px_mode.set(
            "Màu tại điểm thay đổi" if px.mode == PixelTriggerMode.COLOR_CHANGED.value else "Khớp màu mẫu (±RGB)"
        )
        self.cmb_px_action.set("Bắn Burst Click" if px.action_mode == "burst" else "Click tại điểm quét")
        self._update_pixel_preview(px.target_r, px.target_g, px.target_b)

        # Stop
        self.var_stop_mode.set(cfg.stop_condition.mode)
        self._set_entry(self.ent_stop_cycles, str(cfg.stop_condition.max_cycles))
        self._set_entry(self.ent_stop_clicks, str(cfg.stop_condition.max_clicks))
        mins, secs = divmod(cfg.stop_condition.duration_seconds, 60)
        self._set_entry(self.ent_stop_min, str(mins))
        self._set_entry(self.ent_stop_sec, str(secs))

        # Window Lock
        if cfg.window_lock.enabled:
            self.sw_window_lock.select()
        else:
            self.sw_window_lock.deselect()
        self.cmb_window_title.set(cfg.window_lock.window_title)

        # Anti-Detection
        if cfg.anti_detection.enabled:
            self.sw_anti.select()
        else:
            self.sw_anti.deselect()
        self._set_entry(self.ent_jitter_ms, str(cfg.anti_detection.time_jitter_ms))
        self._set_entry(self.ent_jitter_px, str(cfg.anti_detection.pos_jitter_px))

        if cfg.show_target_overlay:
            self.sw_target_overlay.select()
        else:
            self.sw_target_overlay.deselect()

        self._refresh_target_list()
        self._update_start_button_label()

    def _update_pixel_preview(self, r: int, g: int, b: int) -> None:
        hex_code = f"#{r:02X}{g:02X}{b:02X}"
        self.pixel_swatch.configure(fg_color=hex_code)
        self.lbl_pixel_rgb.configure(text=hex_code)

    @staticmethod
    def _set_entry(entry: ctk.CTkEntry, text: str) -> None:
        entry.delete(0, "end")
        entry.insert(0, text)

    # ------------------------------------------------------------ Macro Recorder & Pixel Trigger
    def _toggle_macro_recording(self) -> None:
        if self.macro_recorder.is_recording:
            self.macro_recorder.stop()
            return
        if self.engine.is_running:
            self.engine.stop()
        self._refresh_app_window_rects()
        self.macro_recorder.start()
        self.btn_record_macro.configure(
            text="⏹ Dừng (F9)",
            fg_color=ACCENT_RED,
            text_color="#FFFFFF",
        )
        self.lbl_status.configure(
            text="● 🔴 Đang ghi thao tác... (F9 để dừng)",
            text_color=ACCENT_RED,
        )

    def _on_macro_step_recorded(self, _step: TargetPoint, count: int) -> None:
        self._enqueue_ui(
            lambda c=count: self.lbl_status.configure(
                text=f"● 🔴 Đang ghi: {c} bước (F9 dừng)",
                text_color=ACCENT_RED,
            )
        )

    def _on_macro_recording_stopped(self, recorded: List[TargetPoint]) -> None:
        def _finish() -> None:
            self.btn_record_macro.configure(
                text="🔴 Ghi (F9)",
                fg_color="#3B1219",
                text_color="#FECACA",
            )
            if recorded:
                self.config_data.targets.extend(recorded)
                self._refresh_target_list()
                self._show_tab(TAB_MULTI)
                self.lbl_status.configure(
                    text=f"● Đã ghi {len(recorded)} bước!",
                    text_color=ACCENT_GREEN,
                )
            else:
                self.lbl_status.configure(text="● Đã dừng ghi (0 bước)", text_color=ACCENT_CYAN)

        self._enqueue_ui(_finish)

    def _pick_pixel_sample(self) -> None:
        self.lbl_status.configure(text="● Click điểm cần quét màu...", text_color=ACCENT_AMBER)

        def _cb(x: int, y: int) -> None:
            rgb = self.pixel_scanner.grab_pixel(x, y)

            def _finish() -> None:
                self._set_entry(self.ent_px_x, str(x))
                self._set_entry(self.ent_px_y, str(y))
                if rgb is not None:
                    r, g, b = rgb
                    self.config_data.pixel_trigger.target_r = r
                    self.config_data.pixel_trigger.target_g = g
                    self.config_data.pixel_trigger.target_b = b
                    self._update_pixel_preview(r, g, b)
                    self.lbl_status.configure(
                        text=f"● Mẫu ({x},{y}) RGB({r},{g},{b})",
                        text_color=ACCENT_CYAN,
                    )
                else:
                    self.lbl_status.configure(
                        text=f"● Đã chọn ({x},{y})",
                        text_color=ACCENT_AMBER,
                    )

            self._enqueue_ui(_finish)

        self._request_pick_location(_cb)

    def _toggle_pixel_trigger(self) -> None:
        if self.engine.is_running:
            self.engine.stop()
            return
        try:
            cfg = self._collect_config_from_ui()
        except ValueError:
            messagebox.showerror("Lỗi", "Thông số quét màu không hợp lệ.")
            return
        if not self.engine.start_pixel_trigger(cfg) and self.engine.has_live_worker:
            self.lbl_status.configure(
                text="● Đang dừng tác vụ cũ, vui lòng thử lại...",
                text_color=ACCENT_AMBER,
            )

    # ------------------------------------------------------------ Target CRUD
    def _refresh_target_list(self) -> None:
        self.lst_targets.delete(0, "end")
        for idx, t in enumerate(self.config_data.targets, start=1):
            tag = f" [{t.label}]" if t.label else ""
            act_vi = ACTION_TO_VI.get(t.action, t.action)
            btn_vi = MOUSE_BTN_TO_VI.get(t.button, t.button)
            if t.action == ActionType.SWIPE.value:
                detail = f"({t.x},{t.y})→({t.swipe_end_x},{t.swipe_end_y})"
            elif t.action == ActionType.KEY_PRESS.value:
                detail = f"KEY[{t.key_name}]"
            elif t.action == ActionType.SCROLL_UP.value:
                detail = f"({t.x},{t.y}) ↑{t.scroll_amount}"
            elif t.action == ActionType.SCROLL_DOWN.value:
                detail = f"({t.x},{t.y}) ↓{t.scroll_amount}"
            else:
                detail = f"({t.x},{t.y})"
            self.lst_targets.insert(
                "end",
                f" #{idx}{tag} {detail} | {act_vi} | {btn_vi} | {t.delay_ms}ms x{t.repeats}",
            )
        self._sync_target_overlay()

    def _sync_target_overlay(self) -> None:
        show = (
            hasattr(self, "sw_target_overlay")
            and bool(self.sw_target_overlay.get())
            and self._active_tab == TAB_MULTI
        )
        self.overlay_mgr.sync(
            self.config_data.targets,
            visible=show,
            running=self.engine.is_running,
        )
        self._sync_mini_bar()

    def _add_target(self) -> None:
        def _on_save(pt: TargetPoint) -> None:
            self.config_data.targets.append(pt)
            self._refresh_target_list()

        TargetEditorDialog(self, None, _on_save, self._request_pick_location)

    def _pick_and_add_target(self) -> None:
        self.lbl_status.configure(text="● Click màn hình để thêm điểm...")

        def _cb(x: int, y: int) -> None:
            def _finish() -> None:
                self.config_data.targets.append(TargetPoint(x=x, y=y))
                self._refresh_target_list()
                self.lbl_status.configure(text=f"● Đã thêm ({x}, {y})")

            self._enqueue_ui(_finish)

        self._request_pick_location(_cb)

    def _edit_selected_target(self) -> None:
        sel = self.lst_targets.curselection()
        if not sel:
            return
        idx = sel[0]

        def _on_save(pt: TargetPoint) -> None:
            self.config_data.targets[idx] = pt
            self._refresh_target_list()

        TargetEditorDialog(self, self.config_data.targets[idx], _on_save, self._request_pick_location)

    def _delete_target(self) -> None:
        sel = self.lst_targets.curselection()
        if not sel:
            return
        del self.config_data.targets[sel[0]]
        self._refresh_target_list()

    def _move_target(self, delta: int) -> None:
        sel = self.lst_targets.curselection()
        if not sel:
            return
        idx = sel[0]
        new_idx = idx + delta
        if 0 <= new_idx < len(self.config_data.targets):
            items = self.config_data.targets
            items[idx], items[new_idx] = items[new_idx], items[idx]
            self._refresh_target_list()
            self.lst_targets.selection_set(new_idx)

    # ------------------------------------------------------------ Pick Location
    def _request_pick_location(self, callback) -> None:
        self.hotkeys.request_pick_location(callback)

    def _pick_single_location(self) -> None:
        self.lbl_status.configure(text="● Click chọn tọa độ Single...")

        def _cb(x: int, y: int) -> None:
            def _finish() -> None:
                self.var_single_pos.set("fixed")
                self._set_entry(self.ent_single_x, str(x))
                self._set_entry(self.ent_single_y, str(y))
                self.lbl_status.configure(text=f"● Đã chọn ({x}, {y})")

            self._enqueue_ui(_finish)

        self._request_pick_location(_cb)

    def _pick_burst_location(self) -> None:
        self.lbl_status.configure(text="● Click chọn tọa độ Burst...")

        def _cb(x: int, y: int) -> None:
            def _finish() -> None:
                self.chk_burst_fixed.select()
                self._set_entry(self.ent_burst_x, str(x))
                self._set_entry(self.ent_burst_y, str(y))
                self.lbl_status.configure(text=f"● Burst ({x}, {y})")

            self._enqueue_ui(_finish)

        self._request_pick_location(_cb)

    # ------------------------------------------------------------ Engine & Hotkeys
    def _refresh_bind_buttons(self) -> None:
        hk_main = format_binding_label(self._hotkey_value)
        hk_burst = format_binding_label(self._burst_hotkey_value) if self._burst_hotkey_value else "—"
        self.btn_hotkey.configure(
            text=f"Auto: [ {hk_main} ]",
            fg_color=self._bind_default_color,
            text_color=ACCENT_CYAN,
        )
        self.btn_burst_hotkey.configure(
            text=f"Burst: [ {hk_burst} ]",
            fg_color=self._bind_default_color,
            text_color=ACCENT_AMBER,
        )
        if hasattr(self, "btn_emergency_hotkey"):
            hk_emerg = format_binding_label(self._emergency_stop_value)
            self.btn_emergency_hotkey.configure(
                text=f"[ {hk_emerg} ]",
                fg_color=BG_CARD,
                text_color=ACCENT_RED,
            )
        self._update_start_button_label()

    def _begin_bind(self, target: str) -> None:
        if self.engine.is_running:
            self.engine.stop()
        self._binding_target = target
        if target == "main":
            btn = self.btn_hotkey
        elif target == "burst":
            btn = self.btn_burst_hotkey
        else:
            btn = self.btn_emergency_hotkey
        btn.configure(text="Nhấn phím...", fg_color=ACCENT_AMBER, text_color=BG_MAIN)
        self.hotkeys.request_bind(lambda name, t=target: self._enqueue_ui(lambda: self._finish_bind(t, name)))

    def _finish_bind(self, target: str, name: str) -> None:
        self._binding_target = None
        if target == "emergency":
            if not is_valid_emergency_stop_hotkey(name, self._hotkey_value, self._burst_hotkey_value):
                self._refresh_bind_buttons()
                messagebox.showwarning(
                    "Phím không hợp lệ",
                    "Phím dừng khẩn cấp không được trùng phím Start, phím Burst hoặc F9.",
                )
                return
            self._emergency_stop_value = name
            self.config_data.emergency_stop_hotkey = name
            self.hotkeys.set_emergency_stop_hotkey(name)
            self.macro_recorder.set_emergency_stop_key(name)
        elif target == "main":
            if _canon(name) == _canon(self._emergency_stop_value):
                self._refresh_bind_buttons()
                messagebox.showwarning(
                    "Trùng phím",
                    f"Phím {format_binding_label(name)} đang được dùng làm phím dừng khẩn cấp.",
                )
                return
            self._hotkey_value = name
            self.config_data.hotkey = name
            self.hotkeys.set_hotkey(name)
        else:
            if _canon(name) == _canon(self._emergency_stop_value):
                self._refresh_bind_buttons()
                messagebox.showwarning(
                    "Trùng phím",
                    f"Phím {format_binding_label(name)} đang được dùng làm phím dừng khẩn cấp.",
                )
                return
            self._burst_hotkey_value = name
            self.config_data.burst_hotkey = name
            self.hotkeys.set_burst_hotkey(name)
        self._refresh_bind_buttons()
        try:
            cfg = self._collect_config_from_ui()
            self.config_data = cfg
            self.profile_mgr.save_profile(self.profile_mgr.get_active_name(), cfg)
        except Exception:
            pass

    def _on_emergency_stop(self) -> None:
        # Stop engine immediately on the listener thread, then clean up recorder/UI on main thread.
        self.engine.stop()
        self._enqueue_ui(self._emergency_stop_all)

    def _emergency_stop_all(self) -> None:
        self.hotkeys.cancel_bind()
        self.hotkeys.cancel_pick_location()
        if self._binding_target is not None:
            self._binding_target = None
            self._refresh_bind_buttons()
        if self.macro_recorder.is_recording:
            self.macro_recorder.stop()
        self.engine.stop()
        self.countdown_overlay.hide()
        self._update_start_button_label(False)
        self._sync_mini_bar()
        label = format_binding_label(self._emergency_stop_value)
        self.lbl_status.configure(
            text=f"● 🛑 Đã dừng khẩn cấp ({label})",
            text_color=ACCENT_RED,
        )

    def _on_hotkey_press(self) -> None:
        self._enqueue_ui(self._handle_hotkey_press_ui)

    def _on_hotkey_release(self) -> None:
        self._enqueue_ui(self._handle_hotkey_release_ui)

    def _handle_hotkey_press_ui(self) -> None:
        try:
            cfg = self._collect_config_from_ui()
        except ValueError:
            self.lbl_status.configure(text="● Lỗi thông số nhập", text_color=ACCENT_RED)
            return

        if self._active_tab == TAB_PIXEL:
            self._toggle_pixel_trigger()
            return

        if cfg.active_mode == ClickMode.BURST.value:
            if cfg.burst.trigger_mode == BurstTriggerMode.HOLD_TO_AUTO.value:
                started = self.engine.start_hold_burst(cfg)
            else:
                if self.engine.is_running:
                    self.engine.stop()
                    return
                started = self.engine.trigger_burst(cfg)
        else:
            if self.engine.is_running:
                self.engine.stop()
                return
            started = self.engine.start(cfg)
        if not started and self.engine.has_live_worker:
            self.lbl_status.configure(
                text="● Đang dừng tác vụ cũ, vui lòng thử lại...",
                text_color=ACCENT_AMBER,
            )

    def _handle_hotkey_release_ui(self) -> None:
        if (
            self.config_data.active_mode == ClickMode.BURST.value
            and self.config_data.burst.trigger_mode == BurstTriggerMode.HOLD_TO_AUTO.value
            and self.engine.is_running
        ):
            self.engine.stop()

    def _fire_burst_now(self, from_mouse: bool = True) -> None:
        try:
            cfg = self._collect_config_from_ui()
        except ValueError:
            messagebox.showerror("Lỗi", "Kiểm tra lại số lượng Burst và độ trễ (ms).")
            return
        run_cfg = self._with_mouse_safety_countdown(cfg, force_burst=True) if from_mouse else cfg
        if not self.engine.trigger_burst(run_cfg) and self.engine.has_live_worker:
            self.lbl_status.configure(
                text="● Đang dừng tác vụ cũ, vui lòng thử lại...",
                text_color=ACCENT_AMBER,
            )

    def _toggle_start_stop(self) -> None:
        if self.engine.is_running:
            self.engine.stop()
            return
        try:
            cfg = self._collect_config_from_ui()
        except ValueError:
            messagebox.showerror("Lỗi", "Thông số nhập không hợp lệ.")
            return
        if self._active_tab == TAB_PIXEL:
            started = self.engine.start_pixel_trigger(cfg)
        else:
            run_cfg = self._with_mouse_safety_countdown(cfg, force_burst=False)
            started = self.engine.start(run_cfg)
        if not started and self.engine.has_live_worker:
            self.lbl_status.configure(
                text="● Đang dừng tác vụ cũ, vui lòng thử lại...",
                text_color=ACCENT_AMBER,
            )

    def _on_input_blocked(self, message: str) -> None:
        self._enqueue_ui(
            lambda m=message: self.lbl_status.configure(
                text=f"● ⚠ {m}",
                text_color=ACCENT_RED,
            )
        )

    def _on_engine_state(self, running: bool, status_text: str) -> None:
        def _update() -> None:
            is_warning = ("quyền admin" in status_text) or ("⚠" in status_text)
            color = ACCENT_RED if is_warning else (ACCENT_GREEN if running else ACCENT_CYAN)
            self.lbl_status.configure(
                text=f"● {status_text}",
                text_color=color,
            )
            self._update_start_button_label(running)
            if hasattr(self, "btn_pixel_trigger"):
                self.btn_pixel_trigger.configure(
                    text="■ Dừng quét màu" if running else "🎨 Quét màu ngay",
                    fg_color=ACCENT_RED if running else ACCENT_CYAN,
                    hover_color=ACCENT_RED_HOVER if running else ACCENT_CYAN_HOVER,
                    text_color="#FFFFFF" if running else BG_MAIN,
                )
            self._sync_target_overlay()

        self._enqueue_ui(_update)

    def _on_engine_stats(self, clicks: int, cycles: int) -> None:
        self._enqueue_ui(lambda: self.lbl_stats.configure(text=f"Clicks: {clicks} | Chu kỳ: {cycles}"))

    def _on_burst_progress(self, current: int, total: int) -> None:
        ratio = max(0.0, min(1.0, current / max(1, total)))

        def _update() -> None:
            self.burst_progress.set(ratio)
            self.lbl_burst_progress.configure(text=f"{current} / {total}")

        self._enqueue_ui(_update)

    def _on_countdown_tick(self, seconds_left: int) -> None:
        self._enqueue_ui(lambda s=seconds_left: self.countdown_overlay.show_number(s))

    def _update_start_button_label(self, running: Optional[bool] = None) -> None:
        is_run = self.engine.is_running if running is None else running
        if is_run:
            self.btn_start_stop.configure(
                text="■ DỪNG",
                fg_color=ACCENT_RED,
                hover_color=ACCENT_RED_HOVER,
                text_color="#FFFFFF",
            )
        else:
            self.btn_start_stop.configure(
                text="▶ BẮT ĐẦU",
                fg_color=ACCENT_CYAN,
                hover_color=ACCENT_CYAN_HOVER,
                text_color=BG_MAIN,
            )

    # ------------------------------------------------------------ Updater, Profiles & Window Lock
    def _check_for_updates(self, silent: bool = True) -> None:
        def _worker() -> None:
            try:
                info = check_latest_release(APP_VERSION)
            except Exception as exc:
                if not silent:
                    self._enqueue_ui(
                        lambda e=exc: messagebox.showwarning(
                            "Kiểm tra cập nhật", f"Không thể kiểm tra bản mới: {e}"
                        )
                    )
                return

            def _apply() -> None:
                if info["has_update"] and (info.get("html_url") or info.get("download_url")):
                    self._pending_update = info
                    self.lbl_update_msg.configure(text=f"🎉 Có bản mới {info['tag_name']}!")
                    self.btn_update_now.configure(state="normal", text="Tải ngay")
                    if not self.update_banner.winfo_manager():
                        self.update_banner.pack(fill="x", padx=8, pady=(0, 4), after=self.top_bar)
                elif not silent:
                    messagebox.showinfo(
                        "Kiểm tra cập nhật", f"Bạn đang dùng phiên bản mới nhất (v{APP_VERSION})."
                    )

            self._enqueue_ui(_apply)

        threading.Thread(target=_worker, daemon=True, name="AutoClick-UpdateCheck").start()

    def _start_update_download(self) -> None:
        if not self._pending_update:
            return
        url = self._pending_update.get("html_url") or self._pending_update.get("download_url") or ""
        try:
            open_release_page(url)
            tag = self._pending_update.get("tag_name", "")
            self.lbl_update_msg.configure(text=f"🌐 Đã mở trang tải {tag}!")
        except Exception as exc:
            messagebox.showerror("Lỗi cập nhật", f"Không thể mở trình duyệt: {exc}")

    def _refresh_profile_selector(self) -> None:
        names = self.profile_mgr.list_names()
        self.cmb_profile.configure(values=names)
        self.cmb_profile.set(self.profile_mgr.get_active_name())
        self._sync_mini_bar()

    def _on_profile_selected(self, name: str) -> None:
        try:
            self.config_data = self.profile_mgr.switch_to(name)
            self._apply_config_to_ui()
            self.hotkeys.set_hotkey(self.config_data.hotkey)
            self.hotkeys.set_burst_hotkey(self.config_data.burst_hotkey)
            self.hotkeys.set_emergency_stop_hotkey(self.config_data.emergency_stop_hotkey)
            self.macro_recorder.set_emergency_stop_key(self.config_data.emergency_stop_hotkey)
            self._sync_mini_bar()
            self.lbl_status.configure(text=f"● Profile: {name}")
        except Exception as exc:
            messagebox.showerror("Lỗi Profile", str(exc))

    def _switch_profile_by_index(self, index: int) -> None:
        res = self.profile_mgr.switch_by_index(index)
        if res is None:
            return
        name, cfg = res
        self.config_data = cfg
        self._refresh_profile_selector()
        self._apply_config_to_ui()
        self.hotkeys.set_hotkey(self.config_data.hotkey)
        self.hotkeys.set_burst_hotkey(self.config_data.burst_hotkey)
        self.hotkeys.set_emergency_stop_hotkey(self.config_data.emergency_stop_hotkey)
        self.macro_recorder.set_emergency_stop_key(self.config_data.emergency_stop_hotkey)
        self.lbl_status.configure(text=f"● Profile #{index + 1}: {name}")

    def _save_current_profile(self) -> None:
        try:
            cfg = self._collect_config_from_ui()
        except ValueError:
            messagebox.showerror("Lỗi", "Thông số nhập không hợp lệ.")
            return
        name = self.profile_mgr.get_active_name()
        self.profile_mgr.save_profile(name, cfg)
        self.lbl_status.configure(text=f"● Đã lưu: {name}", text_color=ACCENT_GREEN)

    def _create_new_profile(self) -> None:
        dlg = ctk.CTkInputDialog(text="Nhập tên profile mới:", title="Tạo Profile mới")
        name = (dlg.get_input() or "").strip()
        if not name:
            return
        try:
            cfg = self._collect_config_from_ui()
            self.profile_mgr.create_profile(name, cfg)
            self._refresh_profile_selector()
            self.lbl_status.configure(text=f"● Đã tạo: {name}")
        except Exception as exc:
            messagebox.showerror("Lỗi Profile", str(exc))

    def _rename_current_profile(self) -> None:
        old_name = self.profile_mgr.get_active_name()
        dlg = ctk.CTkInputDialog(text=f"Đổi tên profile '{old_name}' thành:", title="Đổi tên Profile")
        new_name = (dlg.get_input() or "").strip()
        if not new_name:
            return
        try:
            self.profile_mgr.rename_profile(old_name, new_name)
            self._refresh_profile_selector()
            self.lbl_status.configure(text=f"● Đã đổi tên: {new_name}")
        except Exception as exc:
            messagebox.showerror("Lỗi Profile", str(exc))

    def _delete_current_profile(self) -> None:
        cur = self.profile_mgr.get_active_name()
        try:
            next_name = self.profile_mgr.delete_profile(cur)
            self.config_data = self.profile_mgr.get_active_config()
            self._refresh_profile_selector()
            self._apply_config_to_ui()
            self.hotkeys.set_hotkey(self.config_data.hotkey)
            self.hotkeys.set_burst_hotkey(self.config_data.burst_hotkey)
            self.hotkeys.set_emergency_stop_hotkey(self.config_data.emergency_stop_hotkey)
            self.macro_recorder.set_emergency_stop_key(self.config_data.emergency_stop_hotkey)
            self.lbl_status.configure(text=f"● Đã xóa '{cur}' → '{next_name}'")
        except Exception as exc:
            messagebox.showwarning("Profile", str(exc))

    def _refresh_window_list(self) -> None:
        getter = getattr(self.engine.backend, "list_open_window_titles", None)
        titles = getter() if getter else []
        values = [""] + titles if titles else [self.cmb_window_title.get()]
        self.cmb_window_title.configure(values=values)
        self.lbl_status.configure(text=f"● Tìm thấy {len(titles)} cửa sổ")

    # ------------------------------------------------------------ Presets & Tray
    def _save_preset(self) -> None:
        try:
            cfg = self._collect_config_from_ui()
        except ValueError:
            messagebox.showerror("Lỗi", "Thông số nhập không hợp lệ.")
            return
        path = filedialog.asksaveasfilename(
            title="Lưu Preset JSON",
            defaultextension=".json",
            filetypes=[("JSON Preset", "*.json")],
        )
        if path:
            cfg.save_json(path)
            self.lbl_status.configure(text="● Đã xuất Preset JSON")

    def _load_preset(self) -> None:
        path = filedialog.askopenfilename(
            title="Tải Preset JSON",
            filetypes=[("JSON Preset", "*.json")],
        )
        if not path:
            return
        try:
            self.config_data = AppConfig.load_json(path)
            self._apply_config_to_ui()
            self.hotkeys.set_hotkey(self.config_data.hotkey)
            self.hotkeys.set_burst_hotkey(self.config_data.burst_hotkey)
            self.hotkeys.set_emergency_stop_hotkey(self.config_data.emergency_stop_hotkey)
            self.macro_recorder.set_emergency_stop_key(self.config_data.emergency_stop_hotkey)
            self.lbl_status.configure(text="● Đã nhập Preset JSON")
        except Exception as exc:
            messagebox.showerror("Lỗi tải Preset", str(exc))

    def _set_topmost(self, enabled: bool) -> None:
        self._topmost_on = enabled
        self.attributes("-topmost", enabled)
        if enabled:
            self.btn_topmost.configure(fg_color=ACCENT_CYAN, hover_color=ACCENT_CYAN_HOVER, text_color=BG_MAIN)
        else:
            self.btn_topmost.configure(fg_color=BTN_SURFACE, hover_color=BTN_SURFACE_HOVER, text_color=TEXT_SECONDARY)

    def _toggle_topmost(self) -> None:
        self._set_topmost(not self._topmost_on)

    def _enter_mini_bar(self) -> None:
        if self.mini_bar is None:
            self.mini_bar = MiniFloatingBar(
                self,
                on_toggle_start=self._toggle_start_stop,
                on_fire_burst=self._fire_burst_now,
                on_expand=self._exit_mini_bar,
                on_select_profile_name=self._on_profile_selected,
                on_toggle_overlay=self._toggle_overlay_from_mini,
                on_select_profile=self._switch_profile_by_index,
                profile_names=self.profile_mgr.list_names(),
                active_profile_name=self.profile_mgr.get_active_name(),
            )
            self.mini_bar.bind("<Configure>", lambda _e: self._refresh_app_window_rects())
        self._sync_mini_bar()
        self.withdraw()
        self.mini_bar.deiconify()
        self.mini_bar.lift()
        self._refresh_app_window_rects()

    def _exit_mini_bar(self) -> None:
        if self.mini_bar is not None:
            self.mini_bar.withdraw()
        self.deiconify()
        self.lift()
        self._refresh_app_window_rects()

    def _toggle_overlay_from_mini(self) -> None:
        if self.sw_target_overlay.get():
            self.sw_target_overlay.deselect()
        else:
            self.sw_target_overlay.select()
        self._sync_target_overlay()

    def _sync_mini_bar(self) -> None:
        if self.mini_bar is None:
            return
        try:
            count = int(self.ent_burst_count.get() or self.config_data.burst.count)
        except ValueError:
            count = self.config_data.burst.count
        self.mini_bar.update_state(
            running=self.engine.is_running,
            burst_count=count,
            overlay_on=bool(self.sw_target_overlay.get()),
            active_profile_idx=self.profile_mgr.get_active_index(),
            profile_names=self.profile_mgr.list_names(),
            active_profile_name=self.profile_mgr.get_active_name(),
        )

    def _minimize_to_tray(self) -> None:
        if pystray is None or Image is None:
            self.iconify()
            return
        self.withdraw()
        menu = pystray.Menu(
            pystray.MenuItem("Mở AutoClicker Pro", self._restore_from_tray, default=True),
            pystray.MenuItem("Dừng AutoClick", lambda _icon, _item: self.engine.stop()),
            pystray.MenuItem("Thoát", self._quit_from_tray),
        )
        self.tray_icon = pystray.Icon("AutoClickerPro", _load_tray_icon_image(), f"AutoClicker v{APP_VERSION}", menu)
        self._tray_thread = threading.Thread(target=self.tray_icon.run, daemon=True)
        self._tray_thread.start()

    def _restore_from_tray(self, _icon=None, _item=None) -> None:
        if self.tray_icon:
            self.tray_icon.stop()
            self.tray_icon = None
        self._enqueue_ui(lambda: (self.deiconify(), self.lift(), self._refresh_app_window_rects()))

    def _quit_from_tray(self, _icon=None, _item=None) -> None:
        if self.tray_icon:
            self.tray_icon.stop()
            self.tray_icon = None
        self._enqueue_ui(self._on_close)

    def _on_close(self) -> None:
        self._closing = True
        if self._ui_poll_after_id is not None:
            try:
                self.after_cancel(self._ui_poll_after_id)
            except Exception:
                pass
            self._ui_poll_after_id = None
        try:
            cfg = self._collect_config_from_ui()
            self.profile_mgr.save_profile(self.profile_mgr.get_active_name(), cfg)
        except Exception:
            pass
        if self.macro_recorder.is_recording:
            self.macro_recorder.stop()
        self.engine.stop(wait=True, timeout=0.5)
        self.overlay_mgr.clear()
        self.countdown_overlay.hide()
        if self.mini_bar is not None:
            try:
                self.mini_bar.destroy()
            except Exception:
                pass
        self.hotkeys.stop()
        if self.tray_icon:
            try:
                self.tray_icon.stop()
            except Exception:
                pass
        self.destroy()
