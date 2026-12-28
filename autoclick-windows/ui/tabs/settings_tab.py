"""Settings tab UI module with collapsible Advanced ('Nâng cao') drawer."""
from __future__ import annotations

import tkinter as tk
from typing import Callable, List

import customtkinter as ctk

from core.hotkey_manager import format_binding_label
from core.models import AppConfig, StopConditionType
from ui.icons import get_icon
from ui.theme import (
    ACCENT_AMBER,
    ACCENT_CYAN,
    ACCENT_CYAN_HOVER,
    ACCENT_GREEN,
    ACCENT_RED,
    BG_CARD,
    BG_ELEVATED,
    BG_INPUT,
    BORDER_INPUT,
    BTN_SURFACE,
    BTN_SURFACE_HOVER,
    CTRL_HEIGHT,
    RADIUS,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    TYPOGRAPHY,
    get_font,
    make_entry,
    make_field_label,
    set_entry,
)


class SettingsTab:
    """Encapsulates widgets and config sync for the Settings tab."""

    def __init__(
        self,
        parent: ctk.CTkFrame,
        initial_emergency_hotkey: str,
        on_bind_emergency: Callable[[], None],
        on_refresh_windows: Callable[[], None],
        on_save_profile: Callable[[], None],
        on_rename_profile: Callable[[], None],
        on_save_preset: Callable[[], None],
        on_load_preset: Callable[[], None],
    ) -> None:
        self.frame = parent
        self._advanced_expanded = False

        f = ctk.CTkScrollableFrame(parent, fg_color="transparent")
        f.pack(fill="both", expand=True, padx=4, pady=4)
        f.grid_columnconfigure(0, weight=1, uniform="setcol")
        f.grid_columnconfigure(1, weight=1, uniform="setcol")

        self._ico_chev_down = get_icon("chevron_down", TEXT_SECONDARY, 14)
        self._ico_chev_up = get_icon("chevron_up", TEXT_SECONDARY, 14)
        self._ico_sliders = get_icon("sliders", ACCENT_CYAN, 14)

        # Group 1: Countdown + Stop Condition (always visible, flat tonal surface)
        stop_box = ctk.CTkFrame(f, fg_color=BG_ELEVATED, border_width=0, corner_radius=RADIUS["sm"])
        stop_box.grid(row=0, column=0, columnspan=2, sticky="ew", padx=6, pady=(6, 8))
        stop_box.grid_columnconfigure(0, weight=1)
        stop_box.grid_columnconfigure(1, weight=1)

        cd_row = ctk.CTkFrame(stop_box, fg_color="transparent")
        cd_row.grid(row=0, column=0, columnspan=2, sticky="ew", padx=10, pady=(8, 4))
        ctk.CTkLabel(
            cd_row,
            text="Đếm ngược (0–60 giây)",
            text_color=ACCENT_AMBER,
            font=get_font("Segoe UI", TYPOGRAPHY["caption"], "bold"),
        ).pack(side="left")
        self.ent_countdown = make_entry(cd_row, width=68, placeholder_text="0")
        self.ent_countdown.pack(side="right")

        self.var_stop_mode = tk.StringVar(value=StopConditionType.INFINITE.value)
        r_font = get_font("Segoe UI", TYPOGRAPHY["caption"])

        ctk.CTkRadioButton(
            stop_box,
            text="Chạy vô hạn",
            variable=self.var_stop_mode,
            value=StopConditionType.INFINITE.value,
            radiobutton_width=15,
            radiobutton_height=15,
            fg_color=ACCENT_CYAN,
            hover_color=ACCENT_CYAN_HOVER,
            border_color=BORDER_INPUT,
            text_color=TEXT_PRIMARY,
            font=r_font,
        ).grid(row=1, column=0, sticky="w", padx=10, pady=4)

        cyc_row = ctk.CTkFrame(stop_box, fg_color="transparent")
        cyc_row.grid(row=1, column=1, sticky="ew", padx=(4, 10), pady=4)
        ctk.CTkRadioButton(
            cyc_row,
            text="Chu kỳ",
            variable=self.var_stop_mode,
            value=StopConditionType.CYCLES.value,
            radiobutton_width=15,
            radiobutton_height=15,
            fg_color=ACCENT_CYAN,
            hover_color=ACCENT_CYAN_HOVER,
            border_color=BORDER_INPUT,
            text_color=TEXT_PRIMARY,
            font=r_font,
            width=66,
        ).pack(side="left")
        self.ent_stop_cycles = make_entry(cyc_row, width=68)
        self.ent_stop_cycles.pack(side="right")

        clk_row = ctk.CTkFrame(stop_box, fg_color="transparent")
        clk_row.grid(row=2, column=0, sticky="ew", padx=(10, 4), pady=(4, 8))
        ctk.CTkRadioButton(
            clk_row,
            text="Số click",
            variable=self.var_stop_mode,
            value=StopConditionType.MAX_CLICKS.value,
            radiobutton_width=15,
            radiobutton_height=15,
            fg_color=ACCENT_CYAN,
            hover_color=ACCENT_CYAN_HOVER,
            border_color=BORDER_INPUT,
            text_color=TEXT_PRIMARY,
            font=r_font,
            width=70,
        ).pack(side="left")
        self.ent_stop_clicks = make_entry(clk_row, width=68)
        self.ent_stop_clicks.pack(side="right")

        dur_row = ctk.CTkFrame(stop_box, fg_color="transparent")
        dur_row.grid(row=2, column=1, sticky="ew", padx=(4, 10), pady=(4, 8))
        ctk.CTkRadioButton(
            dur_row,
            text="Thời lượng",
            variable=self.var_stop_mode,
            value=StopConditionType.DURATION.value,
            radiobutton_width=15,
            radiobutton_height=15,
            fg_color=ACCENT_CYAN,
            hover_color=ACCENT_CYAN_HOVER,
            border_color=BORDER_INPUT,
            text_color=TEXT_PRIMARY,
            font=r_font,
            width=82,
        ).pack(side="left")
        self.ent_stop_sec = make_entry(dur_row, width=42, placeholder_text="G")
        self.ent_stop_sec.pack(side="right", padx=(2, 0))
        self.ent_stop_min = make_entry(dur_row, width=42, placeholder_text="Ph")
        self.ent_stop_min.pack(side="right")

        # Group 2: Emergency Stop Hotkey (always visible)
        emerg_box = ctk.CTkFrame(f, fg_color=BG_ELEVATED, border_width=0, corner_radius=RADIUS["sm"])
        emerg_box.grid(row=1, column=0, columnspan=2, sticky="ew", padx=6, pady=(0, 8))
        emerg_row = ctk.CTkFrame(emerg_box, fg_color="transparent")
        emerg_row.pack(fill="x", padx=10, pady=(8, 2))
        ctk.CTkLabel(
            emerg_row,
            text="Phím dừng khẩn cấp",
            text_color=ACCENT_RED,
            font=get_font("Segoe UI", TYPOGRAPHY["caption"], "bold"),
        ).pack(side="left")
        self.btn_emergency_hotkey = ctk.CTkButton(
            emerg_row,
            text=f"[ {format_binding_label(initial_emergency_hotkey)} ]",
            width=112,
            height=CTRL_HEIGHT,
            corner_radius=RADIUS["sm"],
            fg_color=BG_INPUT,
            hover_color=BTN_SURFACE_HOVER,
            border_width=1,
            border_color=ACCENT_RED,
            text_color=ACCENT_RED,
            font=get_font("Segoe UI", TYPOGRAPHY["caption"], "bold"),
            command=on_bind_emergency,
        )
        self.btn_emergency_hotkey.pack(side="right")
        ctk.CTkLabel(
            emerg_box,
            text="Dừng ngay mọi tác vụ • Không trùng Start, Burst, F9",
            text_color=TEXT_MUTED,
            font=get_font("Segoe UI", 10),
        ).pack(anchor="w", padx=10, pady=(0, 8))

        # Collapsible Advanced Drawer toggle ("Nâng cao")
        self.btn_toggle_advanced = ctk.CTkButton(
            f,
            text="Nâng cao  (Ẩn)",
            image=self._ico_chev_down,
            compound="right",
            height=34,
            corner_radius=RADIUS["sm"],
            fg_color=BG_ELEVATED,
            hover_color=BTN_SURFACE,
            text_color=TEXT_SECONDARY,
            font=get_font("Segoe UI", TYPOGRAPHY["caption"], "bold"),
            anchor="w",
            command=self._toggle_advanced,
        )
        self.btn_toggle_advanced.grid(row=2, column=0, columnspan=2, sticky="ew", padx=6, pady=(0, 4))

        # Collapsible Advanced content (collapsed by default)
        self.advanced_frame = ctk.CTkFrame(f, fg_color="transparent")
        self.advanced_frame.grid_columnconfigure(0, weight=1, uniform="advcol")
        self.advanced_frame.grid_columnconfigure(1, weight=1, uniform="advcol")

        # Anti-Detection
        anti_box = ctk.CTkFrame(self.advanced_frame, fg_color=BG_ELEVATED, border_width=0, corner_radius=RADIUS["sm"])
        anti_box.grid(row=0, column=0, columnspan=2, sticky="ew", padx=0, pady=(2, 8))
        anti_box.grid_columnconfigure(0, weight=1, uniform="anti")
        anti_box.grid_columnconfigure(1, weight=1, uniform="anti")

        self.sw_anti = ctk.CTkSwitch(
            anti_box,
            text="Chống phát hiện (Ngẫu nhiên hóa)",
            switch_width=34,
            switch_height=18,
            progress_color=ACCENT_CYAN,
            fg_color=BTN_SURFACE,
            text_color=TEXT_PRIMARY,
            font=get_font("Segoe UI", TYPOGRAPHY["caption"], "bold"),
        )
        self.sw_anti.grid(row=0, column=0, columnspan=2, sticky="w", padx=10, pady=(8, 4))

        make_field_label(anti_box, "Lệch thời gian (±ms)").grid(row=1, column=0, sticky="w", padx=(10, 4))
        make_field_label(anti_box, "Lệch tọa độ (±px)").grid(row=1, column=1, sticky="w", padx=(4, 10))
        self.ent_jitter_ms = make_entry(anti_box, width=120)
        self.ent_jitter_ms.grid(row=2, column=0, sticky="ew", padx=(10, 4), pady=(2, 8))
        self.ent_jitter_px = make_entry(anti_box, width=120)
        self.ent_jitter_px.grid(row=2, column=1, sticky="ew", padx=(4, 10), pady=(2, 8))

        # Window Lock
        lock_box = ctk.CTkFrame(self.advanced_frame, fg_color=BG_ELEVATED, border_width=0, corner_radius=RADIUS["sm"])
        lock_box.grid(row=1, column=0, columnspan=2, sticky="ew", padx=0, pady=(0, 8))
        self.sw_window_lock = ctk.CTkSwitch(
            lock_box,
            text="Khóa cửa sổ đích (Tự dừng khi Alt+Tab)",
            switch_width=34,
            switch_height=18,
            progress_color=ACCENT_CYAN,
            fg_color=BTN_SURFACE,
            text_color=TEXT_PRIMARY,
            font=get_font("Segoe UI", TYPOGRAPHY["caption"], "bold"),
        )
        self.sw_window_lock.pack(anchor="w", padx=10, pady=(8, 4))

        lock_row = ctk.CTkFrame(lock_box, fg_color="transparent")
        lock_row.pack(fill="x", padx=10, pady=(0, 8))
        self.cmb_window_title = ctk.CTkComboBox(
            lock_row,
            values=[""],
            height=CTRL_HEIGHT,
            corner_radius=RADIUS["sm"],
            fg_color=BG_INPUT,
            border_color=BORDER_INPUT,
            button_color=BTN_SURFACE,
            button_hover_color=BTN_SURFACE_HOVER,
            dropdown_fg_color=BG_CARD,
            text_color=TEXT_PRIMARY,
            font=get_font("Segoe UI", TYPOGRAPHY["caption"]),
        )
        self.cmb_window_title.pack(side="left", fill="x", expand=True, padx=(0, 6))
        ctk.CTkButton(
            lock_row,
            text="" if get_icon("refresh", TEXT_PRIMARY, 14) is not None else "Tải",
            image=get_icon("refresh", TEXT_PRIMARY, 14),
            width=34,
            height=CTRL_HEIGHT,
            corner_radius=RADIUS["sm"],
            fg_color=BTN_SURFACE,
            hover_color=BTN_SURFACE_HOVER,
            command=on_refresh_windows,
        ).pack(side="right")

        # Profile & Preset actions
        ctk.CTkButton(
            self.advanced_frame,
            text="Lưu Profile",
            image=get_icon("save", ACCENT_GREEN, 14),
            compound="left",
            height=CTRL_HEIGHT,
            corner_radius=RADIUS["sm"],
            fg_color=BTN_SURFACE,
            hover_color=BTN_SURFACE_HOVER,
            text_color=ACCENT_GREEN,
            font=get_font("Segoe UI", TYPOGRAPHY["caption"], "bold"),
            command=on_save_profile,
        ).grid(row=2, column=0, sticky="ew", padx=(0, 3), pady=(0, 6))
        ctk.CTkButton(
            self.advanced_frame,
            text="Đổi tên Profile",
            image=get_icon("edit", TEXT_PRIMARY, 14),
            compound="left",
            height=CTRL_HEIGHT,
            corner_radius=RADIUS["sm"],
            fg_color=BTN_SURFACE,
            hover_color=BTN_SURFACE_HOVER,
            text_color=TEXT_PRIMARY,
            font=get_font("Segoe UI", TYPOGRAPHY["caption"], "bold"),
            command=on_rename_profile,
        ).grid(row=2, column=1, sticky="ew", padx=(3, 0), pady=(0, 6))

        ctk.CTkButton(
            self.advanced_frame,
            text="Xuất Preset JSON",
            image=get_icon("save", TEXT_PRIMARY, 14),
            compound="left",
            height=CTRL_HEIGHT,
            corner_radius=RADIUS["sm"],
            fg_color=BTN_SURFACE,
            hover_color=BTN_SURFACE_HOVER,
            text_color=TEXT_PRIMARY,
            font=get_font("Segoe UI", TYPOGRAPHY["caption"], "bold"),
            command=on_save_preset,
        ).grid(row=3, column=0, sticky="ew", padx=(0, 3), pady=(0, 6))
        ctk.CTkButton(
            self.advanced_frame,
            text="Nhập Preset JSON",
            image=get_icon("folder", TEXT_PRIMARY, 14),
            compound="left",
            height=CTRL_HEIGHT,
            corner_radius=RADIUS["sm"],
            fg_color=BTN_SURFACE,
            hover_color=BTN_SURFACE_HOVER,
            text_color=TEXT_PRIMARY,
            font=get_font("Segoe UI", TYPOGRAPHY["caption"], "bold"),
            command=on_load_preset,
        ).grid(row=3, column=1, sticky="ew", padx=(3, 0), pady=(0, 6))

        self._sync_advanced_ui()

    def _toggle_advanced(self) -> None:
        self._advanced_expanded = not self._advanced_expanded
        self._sync_advanced_ui()

    def _sync_advanced_ui(self) -> None:
        if self._advanced_expanded:
            self.advanced_frame.grid(row=3, column=0, columnspan=2, sticky="ew", padx=6, pady=(0, 6))
            self.btn_toggle_advanced.configure(
                text="Nâng cao  (Đang mở)",
                image=self._ico_chev_up,
            )
        else:
            self.advanced_frame.grid_forget()
            self.btn_toggle_advanced.configure(
                text="Nâng cao  (Chống phát hiện, Khóa cửa sổ, Preset)",
                image=self._ico_chev_down,
            )

    def set_emergency_hotkey_label(self, text: str, fg_color: str, text_color: str) -> None:
        self.btn_emergency_hotkey.configure(text=text, fg_color=fg_color, text_color=text_color)

    def set_window_titles(self, titles: List[str]) -> None:
        values = [""] + titles if titles else [self.cmb_window_title.get()]
        self.cmb_window_title.configure(values=values)

    def get_window_title(self) -> str:
        return self.cmb_window_title.get().strip()

    def collect_config(self, cfg: AppConfig) -> None:
        cfg.countdown_seconds = int(self.ent_countdown.get() or 0)
        cfg.stop_condition.mode = self.var_stop_mode.get()
        cfg.stop_condition.max_cycles = int(self.ent_stop_cycles.get() or 100)
        cfg.stop_condition.max_clicks = int(self.ent_stop_clicks.get() or 500)
        mins = int(self.ent_stop_min.get() or 0)
        secs = int(self.ent_stop_sec.get() or 0)
        cfg.stop_condition.duration_seconds = max(1, mins * 60 + secs)

        cfg.window_lock.enabled = bool(self.sw_window_lock.get())
        cfg.window_lock.window_title = self.cmb_window_title.get().strip()

        cfg.anti_detection.enabled = bool(self.sw_anti.get())
        cfg.anti_detection.time_jitter_ms = int(self.ent_jitter_ms.get() or 0)
        cfg.anti_detection.pos_jitter_px = int(self.ent_jitter_px.get() or 0)

    def apply_config(self, cfg: AppConfig) -> None:
        set_entry(self.ent_countdown, str(cfg.countdown_seconds))
        self.var_stop_mode.set(cfg.stop_condition.mode)
        set_entry(self.ent_stop_cycles, str(cfg.stop_condition.max_cycles))
        set_entry(self.ent_stop_clicks, str(cfg.stop_condition.max_clicks))
        mins, secs = divmod(cfg.stop_condition.duration_seconds, 60)
        set_entry(self.ent_stop_min, str(mins))
        set_entry(self.ent_stop_sec, str(secs))

        if cfg.window_lock.enabled:
            self.sw_window_lock.select()
        else:
            self.sw_window_lock.deselect()
        self.cmb_window_title.set(cfg.window_lock.window_title)

        if cfg.anti_detection.enabled:
            self.sw_anti.select()
        else:
            self.sw_anti.deselect()
        set_entry(self.ent_jitter_ms, str(cfg.anti_detection.time_jitter_ms))
        set_entry(self.ent_jitter_px, str(cfg.anti_detection.pos_jitter_px))
