"""Settings tab UI module."""
from __future__ import annotations

import tkinter as tk
from typing import Callable, List

import customtkinter as ctk

from core.hotkey_manager import format_binding_label
from core.models import AppConfig, StopConditionType
from ui.theme import (
    ACCENT_AMBER,
    ACCENT_CYAN,
    ACCENT_CYAN_HOVER,
    ACCENT_GREEN,
    ACCENT_RED,
    BG_CARD,
    BG_INPUT,
    BORDER_INPUT,
    BORDER_SUBTLE,
    BTN_SURFACE,
    BTN_SURFACE_HOVER,
    CTRL_HEIGHT,
    TEXT_MUTED,
    TEXT_PRIMARY,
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
        f = ctk.CTkScrollableFrame(parent, fg_color="transparent")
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
            font=get_font("Segoe UI", 11, "bold"),
        ).pack(side="left")
        self.ent_countdown = make_entry(cd_row, width=64, placeholder_text="0")
        self.ent_countdown.pack(side="right")

        self.var_stop_mode = tk.StringVar(value=StopConditionType.INFINITE.value)
        r_font = get_font("Segoe UI", 11)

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
        self.ent_stop_cycles = make_entry(cyc_row, width=62)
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
        self.ent_stop_clicks = make_entry(clk_row, width=62)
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
        self.ent_stop_sec = make_entry(dur_row, width=42, placeholder_text="G")
        self.ent_stop_sec.pack(side="right", padx=(2, 0))
        self.ent_stop_min = make_entry(dur_row, width=42, placeholder_text="Ph")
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
            font=get_font("Segoe UI", 11, "bold"),
        ).pack(side="left")
        self.btn_emergency_hotkey = ctk.CTkButton(
            emerg_row,
            text=f"[ {format_binding_label(initial_emergency_hotkey)} ]",
            width=110,
            height=CTRL_HEIGHT,
            corner_radius=8,
            fg_color=BG_CARD,
            hover_color=BTN_SURFACE_HOVER,
            border_width=1,
            border_color=ACCENT_RED,
            text_color=ACCENT_RED,
            font=get_font("Segoe UI", 11, "bold"),
            command=on_bind_emergency,
        )
        self.btn_emergency_hotkey.pack(side="right")
        ctk.CTkLabel(
            emerg_box,
            text="Dừng ngay mọi tác vụ • Không trùng Start, Burst, F9",
            text_color=TEXT_MUTED,
            font=get_font("Segoe UI", 10),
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
            font=get_font("Segoe UI", 11, "bold"),
        )
        self.sw_anti.grid(row=0, column=0, columnspan=2, sticky="w", padx=8, pady=(6, 4))

        make_field_label(anti_box, "Lệch thời gian (±ms)").grid(row=1, column=0, sticky="w", padx=(8, 4))
        make_field_label(anti_box, "Lệch tọa độ (±px)").grid(row=1, column=1, sticky="w", padx=(4, 8))
        self.ent_jitter_ms = make_entry(anti_box, width=120)
        self.ent_jitter_ms.grid(row=2, column=0, sticky="ew", padx=(8, 4), pady=(1, 6))
        self.ent_jitter_px = make_entry(anti_box, width=120)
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
            font=get_font("Segoe UI", 11, "bold"),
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
            font=get_font("Segoe UI", 11),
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
            command=on_refresh_windows,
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
            font=get_font("Segoe UI", 11, "bold"),
            command=on_save_profile,
        ).grid(row=4, column=0, sticky="ew", padx=(4, 3), pady=(0, 4))
        ctk.CTkButton(
            f,
            text="✏ Đổi tên Profile",
            height=CTRL_HEIGHT,
            corner_radius=8,
            fg_color=BTN_SURFACE,
            hover_color=BTN_SURFACE_HOVER,
            text_color=TEXT_PRIMARY,
            font=get_font("Segoe UI", 11, "bold"),
            command=on_rename_profile,
        ).grid(row=4, column=1, sticky="ew", padx=(3, 4), pady=(0, 4))

        ctk.CTkButton(
            f,
            text="💾 Xuất Preset JSON",
            height=CTRL_HEIGHT,
            corner_radius=8,
            fg_color=BTN_SURFACE,
            hover_color=BTN_SURFACE_HOVER,
            text_color=TEXT_PRIMARY,
            font=get_font("Segoe UI", 11, "bold"),
            command=on_save_preset,
        ).grid(row=5, column=0, sticky="ew", padx=(4, 3), pady=(0, 4))
        ctk.CTkButton(
            f,
            text="📂 Nhập Preset JSON",
            height=CTRL_HEIGHT,
            corner_radius=8,
            fg_color=BTN_SURFACE,
            hover_color=BTN_SURFACE_HOVER,
            text_color=TEXT_PRIMARY,
            font=get_font("Segoe UI", 11, "bold"),
            command=on_load_preset,
        ).grid(row=5, column=1, sticky="ew", padx=(3, 4), pady=(0, 4))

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
