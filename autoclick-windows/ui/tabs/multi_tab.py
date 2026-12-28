"""Multi-Target tab UI module."""
from __future__ import annotations

import tkinter as tk
from typing import Callable, List, Optional

import customtkinter as ctk

from core.models import ActionType, AppConfig, TargetPoint
from ui.theme import (
    ACCENT_CYAN,
    ACCENT_CYAN_HOVER,
    ACCENT_RED,
    ACCENT_RED_HOVER,
    ACTION_TO_VI,
    BG_INPUT,
    BG_MAIN,
    BORDER_SUBTLE,
    BTN_SURFACE,
    BTN_SURFACE_HOVER,
    CTRL_HEIGHT,
    MOUSE_BTN_TO_VI,
    TEXT_PRIMARY,
    get_font,
)


class MultiTab:
    """Encapsulates widgets and list rendering for the Multi-Target / Macro tab."""

    def __init__(
        self,
        parent: ctk.CTkFrame,
        on_add: Callable[[], None],
        on_pick_add: Callable[[], None],
        on_toggle_record: Callable[[], None],
        on_edit: Callable[[], None],
        on_delete: Callable[[], None],
        on_move: Callable[[int], None],
        on_toggle_overlay: Callable[[], None],
    ) -> None:
        self.frame = parent

        btn_bar = ctk.CTkFrame(parent, fg_color="transparent")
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
            font=get_font("Segoe UI", 11, "bold"),
            command=on_add,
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
            font=get_font("Segoe UI", 11, "bold"),
            command=on_pick_add,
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
            font=get_font("Segoe UI", 11, "bold"),
            command=on_toggle_record,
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
            font=get_font("Segoe UI", 11, "bold"),
            command=on_edit,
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
            font=get_font("Segoe UI", 11, "bold"),
            command=on_delete,
        ).pack(side="left", padx=2)
        ctk.CTkButton(
            btn_bar,
            text="↓",
            width=26,
            height=CTRL_HEIGHT,
            corner_radius=7,
            fg_color=BTN_SURFACE,
            hover_color=BTN_SURFACE_HOVER,
            command=lambda: on_move(1),
        ).pack(side="right", padx=(2, 0))
        ctk.CTkButton(
            btn_bar,
            text="↑",
            width=26,
            height=CTRL_HEIGHT,
            corner_radius=7,
            fg_color=BTN_SURFACE,
            hover_color=BTN_SURFACE_HOVER,
            command=lambda: on_move(-1),
        ).pack(side="right", padx=2)

        list_wrap = ctk.CTkFrame(
            parent,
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
        self.lst_targets.bind("<Double-Button-1>", lambda _e: on_edit())

        overlay_row = ctk.CTkFrame(parent, fg_color="transparent")
        overlay_row.pack(fill="x", padx=6, pady=(0, 6))
        self.sw_target_overlay = ctk.CTkSwitch(
            overlay_row,
            text="Hiển thị tâm ngắm mờ (Overlay)",
            switch_width=32,
            switch_height=16,
            progress_color=ACCENT_CYAN,
            fg_color=BTN_SURFACE,
            text_color=TEXT_PRIMARY,
            font=get_font("Segoe UI", 11),
            command=on_toggle_overlay,
        )
        self.sw_target_overlay.pack(side="left", padx=2)

    def refresh_targets(self, targets: List[TargetPoint]) -> None:
        self.lst_targets.delete(0, "end")
        for idx, t in enumerate(targets, start=1):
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

    def get_selected_index(self) -> Optional[int]:
        sel = self.lst_targets.curselection()
        return int(sel[0]) if sel else None

    def select_index(self, idx: int) -> None:
        self.lst_targets.selection_set(idx)

    def set_recording_state(self, recording: bool) -> None:
        if recording:
            self.btn_record_macro.configure(
                text="⏹ Dừng (F9)",
                fg_color=ACCENT_RED,
                text_color="#FFFFFF",
            )
        else:
            self.btn_record_macro.configure(
                text="🔴 Ghi (F9)",
                fg_color="#3B1219",
                text_color="#FECACA",
            )

    def is_overlay_enabled(self) -> bool:
        return bool(self.sw_target_overlay.get())

    def toggle_overlay(self) -> None:
        if self.sw_target_overlay.get():
            self.sw_target_overlay.deselect()
        else:
            self.sw_target_overlay.select()

    def collect_config(self, cfg: AppConfig) -> None:
        cfg.show_target_overlay = bool(self.sw_target_overlay.get())

    def apply_config(self, cfg: AppConfig) -> None:
        if cfg.show_target_overlay:
            self.sw_target_overlay.select()
        else:
            self.sw_target_overlay.deselect()
        self.refresh_targets(cfg.targets)
