"""Multi-Target tab UI module."""
from __future__ import annotations

import tkinter as tk
from typing import Callable, List, Optional

import customtkinter as ctk

from core.models import ActionType, AppConfig, TargetPoint
from ui.icons import get_icon
from ui.theme import (
    ACCENT_CYAN,
    ACCENT_CYAN_HOVER,
    ACCENT_CYAN_TEXT,
    ACCENT_RED,
    ACCENT_RED_BG,
    ACCENT_RED_HOVER,
    ACTION_TO_VI,
    BG_INPUT,
    BG_MAIN,
    BTN_SURFACE,
    BTN_SURFACE_HOVER,
    CTRL_HEIGHT,
    MOUSE_BTN_TO_VI,
    RADIUS,
    TEXT_PRIMARY,
    TYPOGRAPHY,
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

        self._ico_record = get_icon("record", "#FECACA", 14)
        self._ico_stop_rec = get_icon("stop", "#FFFFFF", 13)

        btn_bar = ctk.CTkFrame(parent, fg_color="transparent")
        btn_bar.pack(fill="x", padx=10, pady=(10, 6))

        ctk.CTkButton(
            btn_bar,
            text="Thêm",
            image=get_icon("plus", ACCENT_CYAN_TEXT, 14),
            compound="left",
            width=66,
            height=CTRL_HEIGHT,
            corner_radius=RADIUS["sm"],
            fg_color=ACCENT_CYAN,
            hover_color=ACCENT_CYAN_HOVER,
            text_color=ACCENT_CYAN_TEXT,
            font=get_font("Segoe UI", TYPOGRAPHY["caption"], "bold"),
            command=on_add,
        ).pack(side="left", padx=(0, 3))
        ctk.CTkButton(
            btn_bar,
            text="Chọn",
            image=get_icon("target", ACCENT_CYAN, 14),
            compound="left",
            width=64,
            height=CTRL_HEIGHT,
            corner_radius=RADIUS["sm"],
            fg_color=BTN_SURFACE,
            hover_color=BTN_SURFACE_HOVER,
            text_color=ACCENT_CYAN,
            font=get_font("Segoe UI", TYPOGRAPHY["caption"], "bold"),
            command=on_pick_add,
        ).pack(side="left", padx=3)
        self.btn_record_macro = ctk.CTkButton(
            btn_bar,
            text="Ghi (F9)",
            image=self._ico_record,
            compound="left",
            width=84,
            height=CTRL_HEIGHT,
            corner_radius=RADIUS["sm"],
            fg_color=ACCENT_RED_BG,
            hover_color=ACCENT_RED,
            border_width=1,
            border_color=ACCENT_RED,
            text_color="#FECACA",
            font=get_font("Segoe UI", TYPOGRAPHY["caption"], "bold"),
            command=on_toggle_record,
        )
        self.btn_record_macro.pack(side="left", padx=3)

        ctk.CTkButton(
            btn_bar,
            text="",
            image=get_icon("edit", TEXT_PRIMARY, 14),
            width=32,
            height=CTRL_HEIGHT,
            corner_radius=RADIUS["sm"],
            fg_color=BTN_SURFACE,
            hover_color=BTN_SURFACE_HOVER,
            command=on_edit,
        ).pack(side="left", padx=2)
        ctk.CTkButton(
            btn_bar,
            text="",
            image=get_icon("trash", "#FFFFFF", 14),
            width=32,
            height=CTRL_HEIGHT,
            corner_radius=RADIUS["sm"],
            fg_color=ACCENT_RED_BG,
            hover_color=ACCENT_RED_HOVER,
            command=on_delete,
        ).pack(side="left", padx=2)

        ctk.CTkButton(
            btn_bar,
            text="" if get_icon("arrow_down", TEXT_PRIMARY, 14) is not None else "↓",
            image=get_icon("arrow_down", TEXT_PRIMARY, 14),
            width=30,
            height=CTRL_HEIGHT,
            corner_radius=RADIUS["sm"],
            fg_color=BTN_SURFACE,
            hover_color=BTN_SURFACE_HOVER,
            command=lambda: on_move(1),
        ).pack(side="right", padx=(2, 0))
        ctk.CTkButton(
            btn_bar,
            text="" if get_icon("arrow_up", TEXT_PRIMARY, 14) is not None else "↑",
            image=get_icon("arrow_up", TEXT_PRIMARY, 14),
            width=30,
            height=CTRL_HEIGHT,
            corner_radius=RADIUS["sm"],
            fg_color=BTN_SURFACE,
            hover_color=BTN_SURFACE_HOVER,
            command=lambda: on_move(-1),
        ).pack(side="right", padx=2)

        list_wrap = ctk.CTkFrame(
            parent,
            fg_color=BG_INPUT,
            border_width=0,
            corner_radius=RADIUS["sm"],
        )
        list_wrap.pack(fill="both", expand=True, padx=10, pady=(0, 6))

        self.lst_targets = tk.Listbox(
            list_wrap,
            bg=BG_INPUT,
            fg=TEXT_PRIMARY,
            selectbackground=ACCENT_CYAN,
            selectforeground=BG_MAIN,
            highlightthickness=0,
            borderwidth=0,
            activestyle="none",
            font=("Consolas", 10),
        )
        self.lst_targets.pack(fill="both", expand=True, padx=8, pady=8)
        self.lst_targets.bind("<Double-Button-1>", lambda _e: on_edit())

        overlay_row = ctk.CTkFrame(parent, fg_color="transparent")
        overlay_row.pack(fill="x", padx=10, pady=(0, 10))
        self.sw_target_overlay = ctk.CTkSwitch(
            overlay_row,
            text="Hiện tâm ngắm mờ trên màn hình",
            switch_width=34,
            switch_height=18,
            progress_color=ACCENT_CYAN,
            fg_color=BTN_SURFACE,
            text_color=TEXT_PRIMARY,
            font=get_font("Segoe UI", TYPOGRAPHY["caption"]),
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
                detail = f"({t.x},{t.y})->({t.swipe_end_x},{t.swipe_end_y})"
            elif t.action == ActionType.KEY_PRESS.value:
                detail = f"KEY[{t.key_name}]"
            elif t.action == ActionType.SCROLL_UP.value:
                detail = f"({t.x},{t.y}) Up {t.scroll_amount}"
            elif t.action == ActionType.SCROLL_DOWN.value:
                detail = f"({t.x},{t.y}) Down {t.scroll_amount}"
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
                text="Dừng (F9)",
                image=self._ico_stop_rec,
                fg_color=ACCENT_RED,
                text_color="#FFFFFF",
            )
        else:
            self.btn_record_macro.configure(
                text="Ghi (F9)",
                image=self._ico_record,
                fg_color=ACCENT_RED_BG,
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
