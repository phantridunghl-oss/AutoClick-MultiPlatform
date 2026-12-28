"""Single Target tab UI module."""
from __future__ import annotations

import tkinter as tk
from typing import Callable

import customtkinter as ctk

from core.models import ActionType, AppConfig, MouseButton
from ui.icons import get_icon
from ui.theme import (
    ACCENT_CYAN,
    ACCENT_CYAN_HOVER,
    ACTION_TO_VI,
    BG_ELEVATED,
    BORDER_INPUT,
    BTN_SURFACE,
    BTN_SURFACE_HOVER,
    CTRL_HEIGHT,
    MOUSE_BTN_LABELS,
    MOUSE_BTN_TO_VI,
    RADIUS,
    SINGLE_ACTION_LABELS,
    TEXT_PRIMARY,
    TYPOGRAPHY,
    VI_TO_ACTION,
    VI_TO_MOUSE_BTN,
    get_font,
    make_entry,
    make_field_label,
    make_option_menu,
    set_entry,
)


class SingleTab:
    """Encapsulates widgets and config sync for the Single Target tab."""

    def __init__(self, parent: ctk.CTkFrame, on_pick_location: Callable[[], None]) -> None:
        self.frame = parent
        parent.grid_columnconfigure(0, weight=1, uniform="scol")
        parent.grid_columnconfigure(1, weight=1, uniform="scol")

        # Row 1: Interval (ms) | Long Press Hold (ms)
        make_field_label(parent, "Khoảng nghỉ (ms)").grid(row=0, column=0, sticky="w", padx=(12, 6), pady=(14, 2))
        make_field_label(parent, "Giữ nhấn lâu (ms)").grid(row=0, column=1, sticky="w", padx=(6, 12), pady=(14, 2))
        self.ent_single_interval = make_entry(parent, width=160, placeholder_text="50")
        self.ent_single_interval.grid(row=1, column=0, sticky="ew", padx=(12, 6), pady=(0, 10))
        self.ent_single_hold = make_entry(parent, width=160, placeholder_text="200")
        self.ent_single_hold.grid(row=1, column=1, sticky="ew", padx=(6, 12), pady=(0, 10))

        # Row 2: Mouse Button (VI) | Action Type (VI)
        make_field_label(parent, "Nút chuột").grid(row=2, column=0, sticky="w", padx=(12, 6), pady=(2, 2))
        make_field_label(parent, "Thao tác").grid(row=2, column=1, sticky="w", padx=(6, 12), pady=(2, 2))
        self.cmb_single_btn = make_option_menu(parent, values=MOUSE_BTN_LABELS, width=160)
        self.cmb_single_btn.grid(row=3, column=0, sticky="ew", padx=(12, 6), pady=(0, 12))
        self.cmb_single_action = make_option_menu(parent, values=SINGLE_ACTION_LABELS, width=160)
        self.cmb_single_action.grid(row=3, column=1, sticky="ew", padx=(6, 12), pady=(0, 12))

        # Row 3: Position (Con trỏ / Tọa độ X, Y + Pick) on a flat tonal strip
        make_field_label(parent, "Vị trí click").grid(row=4, column=0, columnspan=2, sticky="w", padx=12, pady=(2, 2))
        pos_box = ctk.CTkFrame(parent, fg_color=BG_ELEVATED, border_width=0, corner_radius=RADIUS["sm"])
        pos_box.grid(row=5, column=0, columnspan=2, sticky="ew", padx=12, pady=(0, 10))

        self.var_single_pos = tk.StringVar(value="current")
        radio_row = ctk.CTkFrame(pos_box, fg_color="transparent")
        radio_row.pack(fill="x", padx=10, pady=(8, 4))
        ctk.CTkRadioButton(
            radio_row,
            text="Con trỏ hiện tại",
            variable=self.var_single_pos,
            value="current",
            radiobutton_width=16,
            radiobutton_height=16,
            fg_color=ACCENT_CYAN,
            hover_color=ACCENT_CYAN_HOVER,
            border_color=BORDER_INPUT,
            text_color=TEXT_PRIMARY,
            font=get_font("Segoe UI", TYPOGRAPHY["body"]),
        ).pack(side="left", padx=(0, 16))
        ctk.CTkRadioButton(
            radio_row,
            text="Tọa độ cố định",
            variable=self.var_single_pos,
            value="fixed",
            radiobutton_width=16,
            radiobutton_height=16,
            fg_color=ACCENT_CYAN,
            hover_color=ACCENT_CYAN_HOVER,
            border_color=BORDER_INPUT,
            text_color=TEXT_PRIMARY,
            font=get_font("Segoe UI", TYPOGRAPHY["body"]),
        ).pack(side="left")

        coord_row = ctk.CTkFrame(pos_box, fg_color="transparent")
        coord_row.pack(fill="x", padx=10, pady=(2, 8))
        self.ent_single_x = make_entry(coord_row, width=76, placeholder_text="X")
        self.ent_single_x.pack(side="left", padx=(0, 6))
        self.ent_single_y = make_entry(coord_row, width=76, placeholder_text="Y")
        self.ent_single_y.pack(side="left", padx=(0, 8))
        ctk.CTkButton(
            coord_row,
            text="Chọn điểm",
            image=get_icon("target", ACCENT_CYAN, 14),
            compound="left",
            height=CTRL_HEIGHT,
            corner_radius=RADIUS["sm"],
            fg_color=BTN_SURFACE,
            hover_color=BTN_SURFACE_HOVER,
            text_color=ACCENT_CYAN,
            font=get_font("Segoe UI", TYPOGRAPHY["caption"], "bold"),
            command=on_pick_location,
        ).pack(side="right", fill="x", expand=True)

    def set_fixed_pos(self, x: int, y: int) -> None:
        self.var_single_pos.set("fixed")
        set_entry(self.ent_single_x, str(x))
        set_entry(self.ent_single_y, str(y))

    def collect_config(self, cfg: AppConfig) -> None:
        cfg.single.interval_ms = int(self.ent_single_interval.get() or 50)
        cfg.single.button = VI_TO_MOUSE_BTN.get(self.cmb_single_btn.get(), MouseButton.LEFT.value)
        cfg.single.action = VI_TO_ACTION.get(self.cmb_single_action.get(), ActionType.SINGLE_CLICK.value)
        cfg.single.hold_ms = int(self.ent_single_hold.get() or 200)
        cfg.single.use_current_pos = self.var_single_pos.get() == "current"
        cfg.single.x = int(self.ent_single_x.get() or 0)
        cfg.single.y = int(self.ent_single_y.get() or 0)

    def apply_config(self, cfg: AppConfig) -> None:
        set_entry(self.ent_single_interval, str(cfg.single.interval_ms))
        self.cmb_single_btn.set(MOUSE_BTN_TO_VI.get(cfg.single.button, MOUSE_BTN_TO_VI[MouseButton.LEFT.value]))
        self.cmb_single_action.set(ACTION_TO_VI.get(cfg.single.action, ACTION_TO_VI[ActionType.SINGLE_CLICK.value]))
        set_entry(self.ent_single_hold, str(cfg.single.hold_ms))
        self.var_single_pos.set("current" if cfg.single.use_current_pos else "fixed")
        set_entry(self.ent_single_x, str(cfg.single.x))
        set_entry(self.ent_single_y, str(cfg.single.y))
