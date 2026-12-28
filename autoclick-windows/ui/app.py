from __future__ import annotations

import ctypes
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox
from typing import Callable, Dict, List, Optional, Tuple

import customtkinter as ctk

from core.engine import ClickEngine
from core.hotkey_manager import HotkeyManager, _canon, format_binding_label
from core.macro_recorder import MacroRecorder
from core.models import (
    AppConfig,
    BurstTriggerMode,
    ClickMode,
    TargetPoint,
    is_valid_emergency_stop_hotkey,
)
from core.pixel_scanner import PixelScanner
from core.profiles import ProfileManager
from core.ui_queue import AdaptiveUIQueue
from core.updater import APP_VERSION, check_latest_release, open_release_page
from ui.icons import get_icon
from ui.mini_bar import MiniFloatingBar
from ui.overlay import CountdownOverlay, TargetOverlayManager
from ui.tabs import BurstTab, MultiTab, PixelTab, SettingsTab, SingleTab
from ui.target_editor import TargetEditorDialog
from ui.theme import (
    ACCENT_AMBER,
    ACCENT_AMBER_BG,
    ACCENT_AMBER_HOVER,
    ACCENT_CYAN,
    ACCENT_CYAN_HOVER,
    ACCENT_CYAN_TEXT,
    ACCENT_GREEN,
    ACCENT_GREEN_BG,
    ACCENT_RED,
    ACCENT_RED_BG,
    ACCENT_RED_HOVER,
    ALL_TABS,
    BG_CARD,
    BG_ELEVATED,
    BG_INPUT,
    BG_MAIN,
    BORDER_INPUT,
    BORDER_SUBTLE,
    BTN_SURFACE,
    BTN_SURFACE_HOVER,
    CARD_RADIUS,
    RADIUS,
    TAB_BURST,
    TAB_MULTI,
    TAB_PIXEL,
    TAB_SETTINGS,
    TAB_SINGLE,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    TYPOGRAPHY,
    get_font,
    load_tray_icon_image,
    make_option_menu,
    resolve_asset_path,
    setup_ui_logger,
)

ctk.set_appearance_mode("Dark")
ctk.set_default_color_theme("blue")
ctk.set_widget_scaling(1.0)


class AutoClickerApp(ctk.CTk):
    """Control-Panel Windows AutoClicker v1.5.0 (resizable, DPI-friendly)."""

    def __init__(self) -> None:
        super().__init__()
        self.title(f"AutoClicker v{APP_VERSION}")
        self.geometry("470x540")
        self.minsize(430, 480)
        self.resizable(True, True)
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

        # W1 + v1.5: adaptive thread-safe UI event queue polled exclusively on the main Tk thread
        self._ui_queue = AdaptiveUIQueue()
        self._ui_poll_after_id: Optional[str] = None
        self._closing = False
        self._ui_logger = setup_ui_logger(self.profile_mgr.storage_path.parent)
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
        self._ui_poll_after_id = self.after(self._ui_queue.active_ms, self._drain_ui_queue)
        self.after(1200, lambda: self._check_for_updates(silent=True))

    def _enqueue_ui(self, fn: Callable[[], None]) -> None:
        if self._closing:
            return
        try:
            self._ui_queue.put_nowait(fn)
        except Exception:
            pass

    def _log_ui_error(self, _exc: Exception) -> None:
        try:
            self._ui_logger.exception("Unhandled exception in UI queue callback")
        except Exception:
            pass

    def _drain_ui_queue(self) -> None:
        self._ui_poll_after_id = None
        if self._closing:
            return
        self._ui_queue.drain(max_items=200, on_error=self._log_ui_error)
        if not self._closing:
            is_active = (
                self.engine.is_running
                or self.engine.has_live_worker
                or self.macro_recorder.is_recording
                or self.hotkeys.is_binding
            )
            delay_ms = self._ui_queue.next_poll_ms(is_active)
            self._ui_poll_after_id = self.after(delay_ms, self._drain_ui_queue)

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
        ico_path = resolve_asset_path("app_icon.ico")
        if ico_path is not None and sys.platform == "win32":
            try:
                self.iconbitmap(default=str(ico_path))
                return
            except Exception:
                pass
        png_path = resolve_asset_path("app_icon.png")
        if png_path is not None:
            try:
                icon_img = tk.PhotoImage(file=str(png_path))
                self.iconphoto(True, icon_img)
                self._icon_photo_ref = icon_img
            except Exception:
                pass

    # ------------------------------------------------------------------ UI Build
    def _build_ui(self) -> None:
        # Cache header/hero vector icons
        self._ico_brand = get_icon("bolt", ACCENT_CYAN, 18)
        self._ico_play_hero = get_icon("play", ACCENT_CYAN_TEXT, 16)
        self._ico_stop_hero = get_icon("stop", "#FFFFFF", 15)
        self._ico_status_idle = get_icon("stop", TEXT_MUTED, 11)
        self._ico_status_running = get_icon("play", ACCENT_GREEN, 11)
        self._ico_status_stopped = get_icon("error", ACCENT_RED, 12)
        self._ico_status_warning = get_icon("warning", ACCENT_AMBER, 12)

        # 1. Borderless Header Bar
        top_bar = ctk.CTkFrame(self, height=42, fg_color="transparent")
        top_bar.pack(fill="x", padx=12, pady=(10, 6))
        top_bar.pack_propagate(False)
        self.top_bar = top_bar

        brand_box = ctk.CTkFrame(top_bar, fg_color="transparent")
        brand_box.pack(side="left")
        if self._ico_brand is not None:
            ctk.CTkLabel(brand_box, text="", image=self._ico_brand).pack(side="left", padx=(0, 6))
        ctk.CTkLabel(
            brand_box,
            text="AutoClicker",
            text_color=TEXT_PRIMARY,
            font=get_font("Segoe UI", TYPOGRAPHY["title"], "bold"),
        ).pack(side="left")
        ctk.CTkLabel(
            brand_box,
            text=f"v{APP_VERSION}",
            text_color=TEXT_MUTED,
            font=get_font("Segoe UI", TYPOGRAPHY["caption"], "bold"),
        ).pack(side="left", padx=(6, 0), pady=(2, 0))

        self.btn_topmost = ctk.CTkButton(
            top_bar,
            text="" if get_icon("pin", TEXT_SECONDARY, 14) is not None else "Ghim",
            image=get_icon("pin", TEXT_SECONDARY, 14),
            width=30,
            height=28,
            corner_radius=RADIUS["sm"],
            fg_color=BG_CARD,
            hover_color=BTN_SURFACE_HOVER,
            text_color=TEXT_SECONDARY,
            font=get_font("Segoe UI", 10, "bold"),
            command=self._toggle_topmost,
        )
        self.btn_topmost.pack(side="right", padx=(3, 0))

        ctk.CTkButton(
            top_bar,
            text="" if get_icon("minimize", ACCENT_CYAN, 14) is not None else "Mini",
            image=get_icon("minimize", ACCENT_CYAN, 14),
            width=30,
            height=28,
            corner_radius=RADIUS["sm"],
            fg_color=BG_CARD,
            hover_color=BTN_SURFACE_HOVER,
            text_color=ACCENT_CYAN,
            font=get_font("Segoe UI", 10, "bold"),
            command=self._enter_mini_bar,
        ).pack(side="right", padx=3)

        self.btn_check_update = ctk.CTkButton(
            top_bar,
            text="" if get_icon("refresh", TEXT_SECONDARY, 14) is not None else "Mới",
            image=get_icon("refresh", TEXT_SECONDARY, 14),
            width=30,
            height=28,
            corner_radius=RADIUS["sm"],
            fg_color=BG_CARD,
            hover_color=BTN_SURFACE_HOVER,
            text_color=TEXT_SECONDARY,
            command=lambda: self._check_for_updates(silent=False),
        )
        self.btn_check_update.pack(side="right", padx=3)

        ctk.CTkButton(
            top_bar,
            text="" if get_icon("trash", "#FECACA", 13) is not None else "Xóa",
            image=get_icon("trash", "#FECACA", 13),
            width=28,
            height=28,
            corner_radius=RADIUS["sm"],
            fg_color=ACCENT_RED_BG,
            hover_color=ACCENT_RED,
            command=self._delete_current_profile,
        ).pack(side="right", padx=(2, 6))

        ctk.CTkButton(
            top_bar,
            text="" if get_icon("plus", ACCENT_CYAN, 14) is not None else "+",
            image=get_icon("plus", ACCENT_CYAN, 14),
            width=28,
            height=28,
            corner_radius=RADIUS["sm"],
            fg_color=BG_CARD,
            hover_color=BTN_SURFACE_HOVER,
            text_color=ACCENT_CYAN,
            command=self._create_new_profile,
        ).pack(side="right", padx=2)

        self.cmb_profile = make_option_menu(
            top_bar,
            values=self.profile_mgr.list_names(),
            width=96,
            height=28,
            font_size=TYPOGRAPHY["caption"],
            command=self._on_profile_selected,
        )
        self.cmb_profile.pack(side="right", padx=(2, 2))

        # Hidden In-App Update Notification Banner
        self.update_banner = ctk.CTkFrame(
            self,
            height=34,
            corner_radius=RADIUS["sm"],
            fg_color="#0C2D3E",
            border_width=0,
        )
        self.lbl_update_msg = ctk.CTkLabel(
            self.update_banner,
            text="",
            text_color="#E0F2FE",
            font=get_font("Segoe UI", TYPOGRAPHY["caption"], "bold"),
        )
        self.lbl_update_msg.pack(side="left", padx=10, pady=4)
        self.btn_update_now = ctk.CTkButton(
            self.update_banner,
            text="Tải ngay",
            width=76,
            height=24,
            corner_radius=6,
            fg_color=ACCENT_AMBER,
            hover_color=ACCENT_AMBER_HOVER,
            text_color=BG_MAIN,
            font=get_font("Segoe UI", TYPOGRAPHY["caption"], "bold"),
            command=self._start_update_download,
        )
        self.btn_update_now.pack(side="right", padx=8, pady=4)

        # 2. Hero Control Panel (Status badge + Click counter + Primary CTA + Hotkey chips)
        hero = ctk.CTkFrame(
            self,
            fg_color=BG_CARD,
            border_width=0,
            corner_radius=CARD_RADIUS,
        )
        hero.pack(fill="x", padx=12, pady=(0, 8))

        status_row = ctk.CTkFrame(hero, fg_color="transparent")
        status_row.pack(fill="x", padx=12, pady=(12, 8))

        self.status_badge = ctk.CTkFrame(
            status_row,
            fg_color=BG_ELEVATED,
            corner_radius=RADIUS["sm"],
        )
        self.status_badge.pack(side="left")

        self.lbl_status_icon = ctk.CTkLabel(
            self.status_badge,
            text="",
            image=self._ico_status_idle,
        )
        if self._ico_status_idle is not None:
            self.lbl_status_icon.pack(side="left", padx=(8, 0), pady=4)

        self.lbl_status = ctk.CTkLabel(
            self.status_badge,
            text="Đã dừng • Sẵn sàng",
            text_color=TEXT_SECONDARY,
            font=get_font("Segoe UI", TYPOGRAPHY["caption"], "bold"),
        )
        self.lbl_status.pack(side="left", padx=(6, 10), pady=4)

        self.lbl_stats = ctk.CTkLabel(
            status_row,
            text="0 click • 0 chu kỳ",
            text_color=TEXT_MUTED,
            font=get_font("Consolas", TYPOGRAPHY["caption"], "bold"),
        )
        self.lbl_stats.pack(side="right", pady=4)

        self._hotkey_value = "F6"
        self._burst_hotkey_value = ""
        self._binding_target: Optional[str] = None
        self._bind_default_color = BG_INPUT

        self.btn_start_stop = ctk.CTkButton(
            hero,
            text="BẮT ĐẦU",
            image=self._ico_play_hero,
            compound="left",
            height=42,
            corner_radius=RADIUS["sm"],
            fg_color=ACCENT_CYAN,
            hover_color=ACCENT_CYAN_HOVER,
            text_color=ACCENT_CYAN_TEXT,
            font=get_font("Segoe UI", 14, "bold"),
            command=self._toggle_start_stop,
        )
        self.btn_start_stop.pack(fill="x", padx=12, pady=(0, 8))

        hk_row = ctk.CTkFrame(hero, fg_color="transparent")
        hk_row.pack(fill="x", padx=12, pady=(0, 12))
        hk_row.grid_columnconfigure(0, weight=1, uniform="hk")
        hk_row.grid_columnconfigure(1, weight=1, uniform="hk")
        hk_row.grid_columnconfigure(2, weight=1, uniform="hk")

        self.btn_hotkey = ctk.CTkButton(
            hk_row,
            text="Chạy: F6",
            height=28,
            corner_radius=RADIUS["sm"],
            fg_color=BG_INPUT,
            hover_color=BTN_SURFACE_HOVER,
            border_width=1,
            border_color=BORDER_SUBTLE,
            text_color=ACCENT_CYAN,
            font=get_font("Segoe UI", TYPOGRAPHY["caption"], "bold"),
            command=lambda: self._begin_bind("main"),
        )
        self.btn_hotkey.grid(row=0, column=0, sticky="ew", padx=(0, 4))

        self.btn_burst_hotkey = ctk.CTkButton(
            hk_row,
            text="Burst: —",
            height=28,
            corner_radius=RADIUS["sm"],
            fg_color=BG_INPUT,
            hover_color=BTN_SURFACE_HOVER,
            border_width=1,
            border_color=BORDER_SUBTLE,
            text_color=ACCENT_AMBER,
            font=get_font("Segoe UI", TYPOGRAPHY["caption"], "bold"),
            command=lambda: self._begin_bind("burst"),
        )
        self.btn_burst_hotkey.grid(row=0, column=1, sticky="ew", padx=2)

        self.btn_emerg_chip = ctk.CTkButton(
            hk_row,
            text="Khẩn: F8",
            height=28,
            corner_radius=RADIUS["sm"],
            fg_color=BG_INPUT,
            hover_color=BTN_SURFACE_HOVER,
            border_width=1,
            border_color=BORDER_SUBTLE,
            text_color=ACCENT_RED,
            font=get_font("Segoe UI", TYPOGRAPHY["caption"], "bold"),
            command=lambda: self._begin_bind("emergency"),
        )
        self.btn_emerg_chip.grid(row=0, column=2, sticky="ew", padx=(4, 0))

        # 3. Flat Segmented Tab Selector (no rebuild/flicker on switch)
        self.seg_tabs = ctk.CTkSegmentedButton(
            self,
            values=ALL_TABS,
            height=34,
            corner_radius=RADIUS["sm"],
            fg_color=BG_CARD,
            selected_color=ACCENT_CYAN,
            selected_hover_color=ACCENT_CYAN_HOVER,
            unselected_color=BG_CARD,
            unselected_hover_color=BG_ELEVATED,
            text_color=TEXT_PRIMARY,
            text_color_disabled=TEXT_MUTED,
            font=get_font("Segoe UI", TYPOGRAPHY["body"], "bold"),
            command=self._on_tab_changed,
        )
        self.seg_tabs.pack(fill="x", padx=12, pady=(0, 8))
        self.seg_tabs.set(TAB_BURST)

        # 4. Main Flat Tab Content Card
        self.tab_container = ctk.CTkFrame(
            self,
            fg_color=BG_CARD,
            border_width=0,
            corner_radius=CARD_RADIUS,
        )
        self.tab_container.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        self.tab_container.grid_rowconfigure(0, weight=1)
        self.tab_container.grid_columnconfigure(0, weight=1)

        for name in ALL_TABS:
            frame = ctk.CTkFrame(self.tab_container, fg_color="transparent")
            frame.grid(row=0, column=0, sticky="nsew")
            self._tab_frames[name] = frame

        self.burst_tab = BurstTab(
            self._tab_frames[TAB_BURST],
            on_fire_burst=self._fire_burst_now,
            on_pick_location=self._pick_burst_location,
        )
        self.single_tab = SingleTab(
            self._tab_frames[TAB_SINGLE],
            on_pick_location=self._pick_single_location,
        )
        self.multi_tab = MultiTab(
            self._tab_frames[TAB_MULTI],
            on_add=self._add_target,
            on_pick_add=self._pick_and_add_target,
            on_toggle_record=self._toggle_macro_recording,
            on_edit=self._edit_selected_target,
            on_delete=self._delete_target,
            on_move=self._move_target,
            on_toggle_overlay=self._sync_target_overlay,
        )
        self.pixel_tab = PixelTab(
            self._tab_frames[TAB_PIXEL],
            on_pick_sample=self._pick_pixel_sample,
            on_toggle_trigger=self._toggle_pixel_trigger,
        )
        self.settings_tab = SettingsTab(
            self._tab_frames[TAB_SETTINGS],
            initial_emergency_hotkey=self._emergency_stop_value,
            on_bind_emergency=lambda: self._begin_bind("emergency"),
            on_refresh_windows=self._refresh_window_list,
            on_save_profile=self._save_current_profile,
            on_rename_profile=self._rename_current_profile,
            on_save_preset=self._save_preset,
            on_load_preset=self._load_preset,
        )
        self._show_tab(TAB_BURST)

    def _set_status(self, kind: str, text: str) -> None:
        """Update the Hero semantic status badge with consistent color + vector icon + text."""
        if kind == "running":
            bg, fg, ico = ACCENT_GREEN_BG, ACCENT_GREEN, self._ico_status_running
        elif kind == "stopped":
            bg, fg, ico = ACCENT_RED_BG, ACCENT_RED, self._ico_status_stopped
        elif kind == "warning":
            bg, fg, ico = ACCENT_AMBER_BG, ACCENT_AMBER, self._ico_status_warning
        else:
            bg, fg, ico = BG_ELEVATED, TEXT_SECONDARY, self._ico_status_idle
        self.status_badge.configure(fg_color=bg)
        self.lbl_status.configure(text=text, text_color=fg)
        if ico is not None:
            self.lbl_status_icon.configure(image=ico)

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

        self.burst_tab.collect_config(cfg)
        self.single_tab.collect_config(cfg)
        self.multi_tab.collect_config(cfg)
        self.pixel_tab.collect_config(cfg)
        self.settings_tab.collect_config(cfg)
        return cfg.normalize()

    def _apply_config_to_ui(self) -> None:
        cfg = self.config_data
        self._hotkey_value = cfg.hotkey or "F6"
        self._burst_hotkey_value = cfg.burst_hotkey or ""
        self._emergency_stop_value = cfg.emergency_stop_hotkey or "F8"
        self._refresh_bind_buttons()
        self._set_topmost(bool(cfg.always_on_top))

        self.burst_tab.apply_config(cfg)
        self.single_tab.apply_config(cfg)
        self.multi_tab.apply_config(cfg)
        self.pixel_tab.apply_config(cfg)
        self.settings_tab.apply_config(cfg)

        self._sync_target_overlay()
        self._update_start_button_label()

    # ------------------------------------------------------------ Macro Recorder & Pixel Trigger
    def _toggle_macro_recording(self) -> None:
        if self.macro_recorder.is_recording:
            self.macro_recorder.stop()
            return
        if self.engine.is_running:
            self.engine.stop()
        self._refresh_app_window_rects()
        self.macro_recorder.start()
        self.multi_tab.set_recording_state(True)
        self._set_status("stopped", "Đang ghi thao tác (F9 để dừng)")

    def _on_macro_step_recorded(self, _step: TargetPoint, count: int) -> None:
        self._enqueue_ui(lambda c=count: self._set_status("stopped", f"Đang ghi: {c} bước (F9 dừng)"))

    def _on_macro_recording_stopped(self, recorded: List[TargetPoint]) -> None:
        def _finish() -> None:
            self.multi_tab.set_recording_state(False)
            if recorded:
                self.config_data.targets.extend(recorded)
                self._refresh_target_list()
                self._show_tab(TAB_MULTI)
                self._set_status("running", f"Đã ghi {len(recorded)} bước")
            else:
                self._set_status("idle", "Đã dừng ghi (0 bước)")

        self._enqueue_ui(_finish)

    def _pick_pixel_sample(self) -> None:
        self._set_status("warning", "Click điểm cần quét màu...")

        def _cb(x: int, y: int) -> None:
            rgb = self.pixel_scanner.grab_pixel(x, y)

            def _finish() -> None:
                self.pixel_tab.set_sample(x, y, rgb)
                if rgb is not None:
                    r, g, b = rgb
                    self.config_data.pixel_trigger.target_r = r
                    self.config_data.pixel_trigger.target_g = g
                    self.config_data.pixel_trigger.target_b = b
                    self._set_status("idle", f"Mẫu ({x},{y}) RGB({r},{g},{b})")
                else:
                    self._set_status("warning", f"Đã chọn ({x},{y})")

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
            self._set_status("warning", "Đang dừng tác vụ cũ, vui lòng thử lại...")

    # ------------------------------------------------------------ Target CRUD
    def _refresh_target_list(self) -> None:
        self.multi_tab.refresh_targets(self.config_data.targets)
        self._sync_target_overlay()

    def _sync_target_overlay(self) -> None:
        show = (
            hasattr(self, "multi_tab")
            and self.multi_tab.is_overlay_enabled()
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
        self._set_status("warning", "Click màn hình để thêm điểm...")

        def _cb(x: int, y: int) -> None:
            def _finish() -> None:
                self.config_data.targets.append(TargetPoint(x=x, y=y))
                self._refresh_target_list()
                self._set_status("idle", f"Đã thêm ({x}, {y})")

            self._enqueue_ui(_finish)

        self._request_pick_location(_cb)

    def _edit_selected_target(self) -> None:
        idx = self.multi_tab.get_selected_index()
        if idx is None:
            return

        def _on_save(pt: TargetPoint) -> None:
            self.config_data.targets[idx] = pt
            self._refresh_target_list()

        TargetEditorDialog(self, self.config_data.targets[idx], _on_save, self._request_pick_location)

    def _delete_target(self) -> None:
        idx = self.multi_tab.get_selected_index()
        if idx is None:
            return
        del self.config_data.targets[idx]
        self._refresh_target_list()

    def _move_target(self, delta: int) -> None:
        idx = self.multi_tab.get_selected_index()
        if idx is None:
            return
        new_idx = idx + delta
        if 0 <= new_idx < len(self.config_data.targets):
            items = self.config_data.targets
            items[idx], items[new_idx] = items[new_idx], items[idx]
            self._refresh_target_list()
            self.multi_tab.select_index(new_idx)

    # ------------------------------------------------------------ Pick Location
    def _request_pick_location(self, callback) -> None:
        self.hotkeys.request_pick_location(callback)

    def _pick_single_location(self) -> None:
        self._set_status("warning", "Click chọn tọa độ...")

        def _cb(x: int, y: int) -> None:
            def _finish() -> None:
                self.single_tab.set_fixed_pos(x, y)
                self._set_status("idle", f"Đã chọn ({x}, {y})")

            self._enqueue_ui(_finish)

        self._request_pick_location(_cb)

    def _pick_burst_location(self) -> None:
        self._set_status("warning", "Click chọn tọa độ Burst...")

        def _cb(x: int, y: int) -> None:
            def _finish() -> None:
                self.burst_tab.set_fixed_pos(x, y)
                self._set_status("idle", f"Burst ({x}, {y})")

            self._enqueue_ui(_finish)

        self._request_pick_location(_cb)

    # ------------------------------------------------------------ Engine & Hotkeys
    def _refresh_bind_buttons(self) -> None:
        hk_main = format_binding_label(self._hotkey_value)
        hk_burst = format_binding_label(self._burst_hotkey_value) if self._burst_hotkey_value else "—"
        hk_emerg = format_binding_label(self._emergency_stop_value)
        self.btn_hotkey.configure(
            text=f"Chạy: {hk_main}",
            fg_color=self._bind_default_color,
            text_color=ACCENT_CYAN,
        )
        self.btn_burst_hotkey.configure(
            text=f"Burst: {hk_burst}",
            fg_color=self._bind_default_color,
            text_color=ACCENT_AMBER,
        )
        if hasattr(self, "btn_emerg_chip"):
            self.btn_emerg_chip.configure(
                text=f"Khẩn: {hk_emerg}",
                fg_color=self._bind_default_color,
                text_color=ACCENT_RED,
            )
        if hasattr(self, "settings_tab"):
            self.settings_tab.set_emergency_hotkey_label(
                text=f"[ {hk_emerg} ]",
                fg_color=BG_INPUT,
                text_color=ACCENT_RED,
            )
        self._update_start_button_label()

    def _begin_bind(self, target: str) -> None:
        if self.engine.is_running:
            self.engine.stop()
        self._binding_target = target
        if target == "main":
            self.btn_hotkey.configure(text="Nhấn phím...", fg_color=ACCENT_AMBER, text_color=BG_MAIN)
        elif target == "burst":
            self.btn_burst_hotkey.configure(text="Nhấn phím...", fg_color=ACCENT_AMBER, text_color=BG_MAIN)
        else:
            if hasattr(self, "btn_emerg_chip"):
                self.btn_emerg_chip.configure(text="Nhấn phím...", fg_color=ACCENT_AMBER, text_color=BG_MAIN)
            self.settings_tab.set_emergency_hotkey_label(
                text="Nhấn phím...",
                fg_color=ACCENT_AMBER,
                text_color=BG_MAIN,
            )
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
        self._set_status("stopped", f"Đã dừng khẩn cấp ({label})")

    def _on_hotkey_press(self) -> None:
        self._enqueue_ui(self._handle_hotkey_press_ui)

    def _on_hotkey_release(self) -> None:
        self._enqueue_ui(self._handle_hotkey_release_ui)

    def _handle_hotkey_press_ui(self) -> None:
        try:
            cfg = self._collect_config_from_ui()
        except ValueError:
            self._set_status("stopped", "Lỗi thông số nhập")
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
            self._set_status("warning", "Đang dừng tác vụ cũ, vui lòng thử lại...")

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
            self._set_status("warning", "Đang dừng tác vụ cũ, vui lòng thử lại...")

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
            self._set_status("warning", "Đang dừng tác vụ cũ, vui lòng thử lại...")

    def _on_input_blocked(self, message: str) -> None:
        self._enqueue_ui(lambda m=message: self._set_status("warning", m))

    def _on_engine_state(self, running: bool, status_text: str) -> None:
        def _update() -> None:
            is_warning = ("quyền admin" in status_text) or ("⚠" in status_text)
            clean_text = status_text.replace("⚠", "").strip()
            kind = "warning" if is_warning else ("running" if running else "idle")
            self._set_status(kind, clean_text)
            self._update_start_button_label(running)
            if hasattr(self, "pixel_tab"):
                self.pixel_tab.set_running_state(running)
            self._sync_target_overlay()

        self._enqueue_ui(_update)

    def _on_engine_stats(self, clicks: int, cycles: int) -> None:
        self._enqueue_ui(lambda: self.lbl_stats.configure(text=f"{clicks} click • {cycles} chu kỳ"))

    def _on_burst_progress(self, current: int, total: int) -> None:
        self._enqueue_ui(lambda c=current, t=total: self.burst_tab.update_progress(c, t))

    def _on_countdown_tick(self, seconds_left: int) -> None:
        self._enqueue_ui(lambda s=seconds_left: self.countdown_overlay.show_number(s))

    def _update_start_button_label(self, running: Optional[bool] = None) -> None:
        is_run = self.engine.is_running if running is None else running
        if is_run:
            self.btn_start_stop.configure(
                text="DỪNG",
                image=self._ico_stop_hero,
                fg_color=ACCENT_RED,
                hover_color=ACCENT_RED_HOVER,
                text_color="#FFFFFF",
            )
        else:
            self.btn_start_stop.configure(
                text="BẮT ĐẦU",
                image=self._ico_play_hero,
                fg_color=ACCENT_CYAN,
                hover_color=ACCENT_CYAN_HOVER,
                text_color=ACCENT_CYAN_TEXT,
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
                    self.lbl_update_msg.configure(text=f"Có bản mới {info['tag_name']}")
                    self.btn_update_now.configure(state="normal", text="Tải ngay")
                    if not self.update_banner.winfo_manager():
                        self.update_banner.pack(fill="x", padx=12, pady=(0, 6), after=self.top_bar)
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
            self.lbl_update_msg.configure(text=f"Đã mở trang tải {tag}")
        except Exception as exc:
            messagebox.showerror("Lỗi cập nhật", f"Không thể mở trình duyệt: {exc}")

    def _refresh_profile_selector(self) -> None:
        names = self.profile_mgr.list_names()
        self.cmb_profile.configure(values=names)
        self.cmb_profile.set(self.profile_mgr.get_active_name())
        self._sync_mini_bar()

    def _sync_active_hotkeys(self) -> None:
        self.hotkeys.set_hotkey(self.config_data.hotkey)
        self.hotkeys.set_burst_hotkey(self.config_data.burst_hotkey)
        self.hotkeys.set_emergency_stop_hotkey(self.config_data.emergency_stop_hotkey)
        self.macro_recorder.set_emergency_stop_key(self.config_data.emergency_stop_hotkey)

    def _on_profile_selected(self, name: str) -> None:
        try:
            self.config_data = self.profile_mgr.switch_to(name)
            self._apply_config_to_ui()
            self._sync_active_hotkeys()
            self._sync_mini_bar()
            self._set_status("idle", f"Profile: {name}")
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
        self._sync_active_hotkeys()
        self._set_status("idle", f"Profile #{index + 1}: {name}")

    def _save_current_profile(self) -> None:
        try:
            cfg = self._collect_config_from_ui()
        except ValueError:
            messagebox.showerror("Lỗi", "Thông số nhập không hợp lệ.")
            return
        name = self.profile_mgr.get_active_name()
        self.profile_mgr.save_profile(name, cfg)
        self._set_status("running", f"Đã lưu: {name}")

    def _create_new_profile(self) -> None:
        dlg = ctk.CTkInputDialog(text="Nhập tên profile mới:", title="Tạo Profile mới")
        name = (dlg.get_input() or "").strip()
        if not name:
            return
        try:
            cfg = self._collect_config_from_ui()
            self.profile_mgr.create_profile(name, cfg)
            self._refresh_profile_selector()
            self._set_status("idle", f"Đã tạo: {name}")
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
            self._set_status("idle", f"Đã đổi tên: {new_name}")
        except Exception as exc:
            messagebox.showerror("Lỗi Profile", str(exc))

    def _delete_current_profile(self) -> None:
        cur = self.profile_mgr.get_active_name()
        try:
            next_name = self.profile_mgr.delete_profile(cur)
            self.config_data = self.profile_mgr.get_active_config()
            self._refresh_profile_selector()
            self._apply_config_to_ui()
            self._sync_active_hotkeys()
            self._set_status("idle", f"Đã xóa '{cur}' → '{next_name}'")
        except Exception as exc:
            messagebox.showwarning("Profile", str(exc))

    def _refresh_window_list(self) -> None:
        getter = getattr(self.engine.backend, "list_open_window_titles", None)
        titles = getter() if getter else []
        self.settings_tab.set_window_titles(titles)
        self._set_status("idle", f"Tìm thấy {len(titles)} cửa sổ")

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
            self._set_status("running", "Đã xuất Preset JSON")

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
            self._sync_active_hotkeys()
            self._set_status("running", "Đã nhập Preset JSON")
        except Exception as exc:
            messagebox.showerror("Lỗi tải Preset", str(exc))

    def _set_topmost(self, enabled: bool) -> None:
        self._topmost_on = enabled
        self.attributes("-topmost", enabled)
        if enabled:
            self.btn_topmost.configure(
                fg_color=ACCENT_CYAN,
                hover_color=ACCENT_CYAN_HOVER,
                text_color=ACCENT_CYAN_TEXT,
                image=get_icon("pin", ACCENT_CYAN_TEXT, 14),
            )
        else:
            self.btn_topmost.configure(
                fg_color=BG_CARD,
                hover_color=BTN_SURFACE_HOVER,
                text_color=TEXT_SECONDARY,
                image=get_icon("pin", TEXT_SECONDARY, 14),
            )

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
                initial_pos=self.profile_mgr.get_mini_bar_pos(),
                on_position_changed=self.profile_mgr.set_mini_bar_pos,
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
        self.multi_tab.toggle_overlay()
        self._sync_target_overlay()

    def _sync_mini_bar(self) -> None:
        if self.mini_bar is None:
            return
        count = self.burst_tab.get_burst_count(self.config_data.burst.count)
        self.mini_bar.update_state(
            running=self.engine.is_running,
            burst_count=count,
            overlay_on=self.multi_tab.is_overlay_enabled(),
            active_profile_idx=self.profile_mgr.get_active_index(),
            profile_names=self.profile_mgr.list_names(),
            active_profile_name=self.profile_mgr.get_active_name(),
        )

    def _minimize_to_tray(self) -> None:
        try:
            import pystray
        except Exception:  # pragma: no cover
            self.iconify()
            return
        icon_img = load_tray_icon_image()
        if icon_img is None:
            self.iconify()
            return
        self.withdraw()
        menu = pystray.Menu(
            pystray.MenuItem("Mở AutoClicker Pro", self._restore_from_tray, default=True),
            pystray.MenuItem("Dừng AutoClick", lambda _icon, _item: self.engine.stop()),
            pystray.MenuItem("Thoát", self._quit_from_tray),
        )
        self.tray_icon = pystray.Icon("AutoClickerPro", icon_img, f"AutoClicker v{APP_VERSION}", menu)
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
        self.pixel_scanner.close()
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
