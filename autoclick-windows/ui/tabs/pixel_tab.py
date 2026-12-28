"""Pixel Color Trigger tab UI module."""
from __future__ import annotations

from typing import Callable, Optional, Tuple

import customtkinter as ctk

from core.models import AppConfig, PixelTriggerMode
from ui.icons import get_icon
from ui.theme import (
    ACCENT_CYAN,
    ACCENT_CYAN_HOVER,
    ACCENT_CYAN_TEXT,
    ACCENT_RED,
    ACCENT_RED_HOVER,
    BG_ELEVATED,
    BTN_SURFACE,
    BTN_SURFACE_HOVER,
    CTRL_HEIGHT,
    RADIUS,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TYPOGRAPHY,
    get_font,
    make_entry,
    make_field_label,
    make_option_menu,
    set_entry,
)


class PixelTab:
    """Encapsulates widgets and config sync for the Pixel Color Trigger tab."""

    def __init__(
        self,
        parent: ctk.CTkFrame,
        on_pick_sample: Callable[[], None],
        on_toggle_trigger: Callable[[], None],
    ) -> None:
        self.frame = parent
        parent.grid_columnconfigure(0, weight=1, uniform="pcol")
        parent.grid_columnconfigure(1, weight=1, uniform="pcol")

        self._ico_pick = get_icon("eyedropper", ACCENT_CYAN, 14)
        self._ico_scan = get_icon("eyedropper", ACCENT_CYAN_TEXT, 14)
        self._ico_stop = get_icon("stop", "#FFFFFF", 13)

        # Row 0: Sample Coordinate + Color Swatch Strip (flat tonal surface)
        sample_row = ctk.CTkFrame(parent, fg_color=BG_ELEVATED, border_width=0, corner_radius=RADIUS["sm"])
        sample_row.grid(row=0, column=0, columnspan=2, sticky="ew", padx=12, pady=(12, 8))

        self.ent_px_x = make_entry(sample_row, width=60, placeholder_text="X")
        self.ent_px_x.pack(side="left", padx=(8, 4), pady=6)
        self.ent_px_y = make_entry(sample_row, width=60, placeholder_text="Y")
        self.ent_px_y.pack(side="left", padx=(0, 6), pady=6)

        ctk.CTkButton(
            sample_row,
            text="Lấy mẫu",
            image=self._ico_pick,
            compound="left",
            width=92,
            height=CTRL_HEIGHT,
            corner_radius=RADIUS["sm"],
            fg_color=BTN_SURFACE,
            hover_color=BTN_SURFACE_HOVER,
            text_color=ACCENT_CYAN,
            font=get_font("Segoe UI", TYPOGRAPHY["caption"], "bold"),
            command=on_pick_sample,
        ).pack(side="left", padx=2, pady=6)

        self.lbl_pixel_rgb = ctk.CTkLabel(
            sample_row,
            text="#06B6D4",
            text_color=TEXT_PRIMARY,
            font=get_font("Consolas", TYPOGRAPHY["caption"], "bold"),
        )
        self.lbl_pixel_rgb.pack(side="right", padx=(4, 10))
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
        make_field_label(parent, "Chế độ kích hoạt").grid(row=1, column=0, sticky="w", padx=(12, 6), pady=(2, 2))
        make_field_label(parent, "Sai số màu (±RGB)").grid(row=1, column=1, sticky="w", padx=(6, 12), pady=(2, 2))
        self.cmb_px_mode = make_option_menu(
            parent,
            values=["Khớp màu mẫu (±RGB)", "Màu tại điểm thay đổi"],
            width=160,
        )
        self.cmb_px_mode.grid(row=2, column=0, sticky="ew", padx=(12, 6), pady=(0, 10))
        self.ent_px_tol = make_entry(parent, width=160, placeholder_text="15")
        self.ent_px_tol.grid(row=2, column=1, sticky="ew", padx=(6, 12), pady=(0, 10))

        # Row 2: Action | Toggle Scan Button
        make_field_label(parent, "Hành động khi khớp").grid(row=3, column=0, sticky="w", padx=(12, 6), pady=(2, 2))
        make_field_label(parent, "Điều khiển quét").grid(row=3, column=1, sticky="w", padx=(6, 12), pady=(2, 2))
        self.cmb_px_action = make_option_menu(
            parent,
            values=["Bắn Burst Click", "Click tại điểm quét"],
            width=160,
        )
        self.cmb_px_action.grid(row=4, column=0, sticky="ew", padx=(12, 6), pady=(0, 10))
        self.btn_pixel_trigger = ctk.CTkButton(
            parent,
            text="Quét màu ngay",
            image=self._ico_scan,
            compound="left",
            height=CTRL_HEIGHT,
            corner_radius=RADIUS["sm"],
            fg_color=ACCENT_CYAN,
            hover_color=ACCENT_CYAN_HOVER,
            text_color=ACCENT_CYAN_TEXT,
            font=get_font("Segoe UI", TYPOGRAPHY["body"], "bold"),
            command=on_toggle_trigger,
        )
        self.btn_pixel_trigger.grid(row=4, column=1, sticky="ew", padx=(6, 12), pady=(0, 10))

        ctk.CTkLabel(
            parent,
            text="Quét 1×1 pixel trên luồng riêng (mss) — không làm tụt FPS game.",
            text_color=TEXT_MUTED,
            font=get_font("Segoe UI", TYPOGRAPHY["caption"]),
            wraplength=390,
            justify="left",
        ).grid(row=5, column=0, columnspan=2, sticky="w", padx=12, pady=(2, 8))

    def set_sample(self, x: int, y: int, rgb: Optional[Tuple[int, int, int]]) -> None:
        set_entry(self.ent_px_x, str(x))
        set_entry(self.ent_px_y, str(y))
        if rgb is not None:
            self.update_preview(rgb[0], rgb[1], rgb[2])

    def update_preview(self, r: int, g: int, b: int) -> None:
        hex_code = f"#{r:02X}{g:02X}{b:02X}"
        self.pixel_swatch.configure(fg_color=hex_code)
        self.lbl_pixel_rgb.configure(text=hex_code)

    def set_running_state(self, running: bool) -> None:
        self.btn_pixel_trigger.configure(
            text="Dừng quét màu" if running else "Quét màu ngay",
            image=self._ico_stop if running else self._ico_scan,
            fg_color=ACCENT_RED if running else ACCENT_CYAN,
            hover_color=ACCENT_RED_HOVER if running else ACCENT_CYAN_HOVER,
            text_color="#FFFFFF" if running else ACCENT_CYAN_TEXT,
        )

    def collect_config(self, cfg: AppConfig) -> None:
        cfg.pixel_trigger.x = int(self.ent_px_x.get() or 500)
        cfg.pixel_trigger.y = int(self.ent_px_y.get() or 500)
        cfg.pixel_trigger.tolerance = int(self.ent_px_tol.get() or 15)
        cfg.pixel_trigger.mode = (
            PixelTriggerMode.COLOR_CHANGED.value
            if "thay đổi" in self.cmb_px_mode.get()
            else PixelTriggerMode.MATCH_COLOR.value
        )
        cfg.pixel_trigger.action_mode = "burst" if "Burst" in self.cmb_px_action.get() else "click"

    def apply_config(self, cfg: AppConfig) -> None:
        px = cfg.pixel_trigger
        set_entry(self.ent_px_x, str(px.x))
        set_entry(self.ent_px_y, str(px.y))
        set_entry(self.ent_px_tol, str(px.tolerance))
        self.cmb_px_mode.set(
            "Màu tại điểm thay đổi" if px.mode == PixelTriggerMode.COLOR_CHANGED.value else "Khớp màu mẫu (±RGB)"
        )
        self.cmb_px_action.set("Bắn Burst Click" if px.action_mode == "burst" else "Click tại điểm quét")
        self.update_preview(px.target_r, px.target_g, px.target_b)
