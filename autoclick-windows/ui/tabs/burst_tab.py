"""Burst tab UI module."""
from __future__ import annotations

from typing import Callable

import customtkinter as ctk

from core.models import ActionType, AppConfig, BurstTriggerMode, MouseButton
from ui.icons import get_icon
from ui.theme import (
    ACCENT_AMBER,
    ACCENT_AMBER_HOVER,
    ACCENT_CYAN,
    ACCENT_CYAN_HOVER,
    ACTION_TO_VI,
    BG_ELEVATED,
    BG_INPUT,
    BG_MAIN,
    BORDER_INPUT,
    BTN_SURFACE,
    BTN_SURFACE_HOVER,
    BURST_ACTION_LABELS,
    BURST_TRIGGER_LABELS,
    BURST_TRIGGER_TO_VI,
    CTRL_HEIGHT,
    MOUSE_BTN_LABELS,
    MOUSE_BTN_TO_VI,
    RADIUS,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    TYPOGRAPHY,
    VI_TO_ACTION,
    VI_TO_BURST_TRIGGER,
    VI_TO_MOUSE_BTN,
    get_font,
    make_entry,
    make_field_label,
    make_option_menu,
    set_entry,
)


class BurstTab:
    """Encapsulates widgets and config sync for the Burst Click tab."""

    def __init__(
        self,
        parent: ctk.CTkFrame,
        on_fire_burst: Callable[[], None],
        on_pick_location: Callable[[], None],
    ) -> None:
        self.frame = parent
        parent.grid_columnconfigure(0, weight=1, uniform="bcol")
        parent.grid_columnconfigure(1, weight=1, uniform="bcol")

        # Row 0: Quick preset chips (10x | 50x | 100x) + Count input
        r0 = ctk.CTkFrame(parent, fg_color="transparent")
        r0.grid(row=0, column=0, columnspan=2, sticky="ew", padx=12, pady=(12, 6))
        make_field_label(r0, "Số lượng").pack(side="left", padx=(0, 8))
        for n in (10, 50, 100):
            ctk.CTkButton(
                r0,
                text=f"{n}x",
                width=46,
                height=CTRL_HEIGHT,
                corner_radius=RADIUS["sm"],
                fg_color=BG_ELEVATED,
                hover_color=ACCENT_AMBER,
                text_color=TEXT_PRIMARY,
                font=get_font("Segoe UI", TYPOGRAPHY["caption"], "bold"),
                command=lambda val=n: self.set_count(val),
            ).pack(side="left", padx=2)
        self.ent_burst_count = make_entry(r0, width=82, placeholder_text="50")
        self.ent_burst_count.pack(side="right", fill="x", expand=True, padx=(8, 0))

        # Row 1: Delay (ms) | Trigger mode
        make_field_label(parent, "Độ trễ giữa click (ms)").grid(row=1, column=0, sticky="w", padx=(12, 6), pady=(4, 2))
        make_field_label(parent, "Kiểu kích hoạt").grid(row=1, column=1, sticky="w", padx=(6, 12), pady=(4, 2))
        self.ent_burst_delay = make_entry(parent, width=160, placeholder_text="0")
        self.ent_burst_delay.grid(row=2, column=0, sticky="ew", padx=(12, 6), pady=(0, 6))
        self.cmb_burst_trigger = make_option_menu(parent, values=BURST_TRIGGER_LABELS, width=160)
        self.cmb_burst_trigger.grid(row=2, column=1, sticky="ew", padx=(6, 12), pady=(0, 6))

        # Row 2: Mouse Button | Fire Test Burst button
        make_field_label(parent, "Nút chuột").grid(row=3, column=0, sticky="w", padx=(12, 6), pady=(4, 2))
        make_field_label(parent, "Thao tác nhanh").grid(row=3, column=1, sticky="w", padx=(6, 12), pady=(4, 2))
        self.cmb_burst_btn = make_option_menu(parent, values=MOUSE_BTN_LABELS, width=160)
        self.cmb_burst_btn.grid(row=4, column=0, sticky="ew", padx=(12, 6), pady=(0, 6))
        ctk.CTkButton(
            parent,
            text="Bắn thử",
            image=get_icon("bolt", BG_MAIN, 14),
            compound="left",
            height=CTRL_HEIGHT,
            corner_radius=RADIUS["sm"],
            fg_color=ACCENT_AMBER,
            hover_color=ACCENT_AMBER_HOVER,
            text_color=BG_MAIN,
            font=get_font("Segoe UI", TYPOGRAPHY["body"], "bold"),
            command=on_fire_burst,
        ).grid(row=4, column=1, sticky="ew", padx=(6, 12), pady=(0, 6))

        # Row 3: Click Type | Fixed Pos toggle
        make_field_label(parent, "Loại click").grid(row=5, column=0, sticky="w", padx=(12, 6), pady=(4, 2))
        make_field_label(parent, "Vị trí bắn").grid(row=5, column=1, sticky="w", padx=(6, 12), pady=(4, 2))
        self.cmb_burst_action = make_option_menu(parent, values=BURST_ACTION_LABELS, width=160)
        self.cmb_burst_action.grid(row=6, column=0, sticky="ew", padx=(12, 6), pady=(0, 8))

        self.chk_burst_fixed = ctk.CTkCheckBox(
            parent,
            text="Cố định tọa độ",
            checkbox_width=18,
            checkbox_height=18,
            fg_color=ACCENT_CYAN,
            hover_color=ACCENT_CYAN_HOVER,
            border_color=BORDER_INPUT,
            text_color=TEXT_PRIMARY,
            font=get_font("Segoe UI", TYPOGRAPHY["body"]),
        )
        self.chk_burst_fixed.grid(row=6, column=1, sticky="w", padx=(6, 12), pady=(0, 8))

        # Row 4: Flat tonal coordinate strip (no border clutter)
        pos_strip = ctk.CTkFrame(parent, fg_color=BG_ELEVATED, border_width=0, corner_radius=RADIUS["sm"])
        pos_strip.grid(row=7, column=0, columnspan=2, sticky="ew", padx=12, pady=(0, 8))
        ctk.CTkLabel(
            pos_strip,
            text="Tọa độ",
            text_color=TEXT_SECONDARY,
            font=get_font("Segoe UI", TYPOGRAPHY["caption"], "bold"),
        ).pack(side="left", padx=(10, 8), pady=6)
        self.ent_burst_x = make_entry(pos_strip, width=68, placeholder_text="X")
        self.ent_burst_x.pack(side="left", padx=2, pady=6)
        self.ent_burst_y = make_entry(pos_strip, width=68, placeholder_text="Y")
        self.ent_burst_y.pack(side="left", padx=(4, 2), pady=6)
        ctk.CTkButton(
            pos_strip,
            text="Chọn điểm",
            image=get_icon("target", ACCENT_CYAN, 14),
            compound="left",
            width=96,
            height=CTRL_HEIGHT,
            corner_radius=RADIUS["sm"],
            fg_color=BTN_SURFACE,
            hover_color=BTN_SURFACE_HOVER,
            text_color=ACCENT_CYAN,
            font=get_font("Segoe UI", TYPOGRAPHY["caption"], "bold"),
            command=on_pick_location,
        ).pack(side="right", padx=(4, 6), pady=6)

        # Row 5: Live Burst Progress Bar
        prog_row = ctk.CTkFrame(parent, fg_color="transparent")
        prog_row.grid(row=8, column=0, columnspan=2, sticky="ew", padx=12, pady=(2, 10))
        self.burst_progress = ctk.CTkProgressBar(
            prog_row,
            height=8,
            corner_radius=4,
            fg_color=BG_INPUT,
            progress_color=ACCENT_AMBER,
        )
        self.burst_progress.set(0.0)
        self.burst_progress.pack(side="left", fill="x", expand=True, padx=(0, 10))
        self.lbl_burst_progress = ctk.CTkLabel(
            prog_row,
            text="0 / 0",
            width=64,
            anchor="e",
            text_color=TEXT_MUTED,
            font=get_font("Consolas", TYPOGRAPHY["caption"], "bold"),
        )
        self.lbl_burst_progress.pack(side="right")

    def set_count(self, val: int) -> None:
        set_entry(self.ent_burst_count, str(val))

    def set_fixed_pos(self, x: int, y: int) -> None:
        self.chk_burst_fixed.select()
        set_entry(self.ent_burst_x, str(x))
        set_entry(self.ent_burst_y, str(y))

    def update_progress(self, current: int, total: int) -> None:
        ratio = max(0.0, min(1.0, current / max(1, total)))
        self.burst_progress.set(ratio)
        self.lbl_burst_progress.configure(text=f"{current} / {total}")

    def get_burst_count(self, fallback: int) -> int:
        try:
            return int(self.ent_burst_count.get() or fallback)
        except ValueError:
            return fallback

    def collect_config(self, cfg: AppConfig) -> None:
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

    def apply_config(self, cfg: AppConfig) -> None:
        set_entry(self.ent_burst_count, str(cfg.burst.count))
        set_entry(self.ent_burst_delay, str(cfg.burst.delay_ms))
        self.cmb_burst_trigger.set(
            BURST_TRIGGER_TO_VI.get(cfg.burst.trigger_mode, BURST_TRIGGER_TO_VI[BurstTriggerMode.PRESS_AND_BURST.value])
        )
        self.cmb_burst_btn.set(MOUSE_BTN_TO_VI.get(cfg.burst.button, MOUSE_BTN_TO_VI[MouseButton.LEFT.value]))
        self.cmb_burst_action.set(ACTION_TO_VI.get(cfg.burst.action, ACTION_TO_VI[ActionType.SINGLE_CLICK.value]))
        if cfg.burst.use_fixed_pos:
            self.chk_burst_fixed.select()
        else:
            self.chk_burst_fixed.deselect()
        set_entry(self.ent_burst_x, str(cfg.burst.fixed_x))
        set_entry(self.ent_burst_y, str(cfg.burst.fixed_y))
