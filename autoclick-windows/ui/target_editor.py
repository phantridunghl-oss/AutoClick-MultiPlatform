"""Dialog for creating or editing a Multi-Target point."""
from __future__ import annotations

from tkinter import messagebox
from typing import Callable, Optional

import customtkinter as ctk

from core.models import ActionType, MouseButton, TargetPoint
from ui.icons import get_icon
from ui.theme import (
    ACCENT_CYAN,
    ACCENT_CYAN_HOVER,
    ACCENT_CYAN_TEXT,
    ACTION_TO_VI,
    ALL_ACTION_LABELS,
    BG_CARD,
    BG_MAIN,
    BTN_SURFACE,
    BTN_SURFACE_HOVER,
    CARD_RADIUS,
    CTRL_HEIGHT,
    MOUSE_BTN_LABELS,
    MOUSE_BTN_TO_VI,
    RADIUS,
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


class TargetEditorDialog(ctk.CTkToplevel):
    """Resizable dialog to create or edit a Multi-Target point."""

    def __init__(
        self,
        parent,
        point: Optional[TargetPoint],
        on_save: Callable[[TargetPoint], None],
        on_pick_request: Callable[[Callable[[int, int], None]], None],
    ) -> None:
        super().__init__(parent)
        self.title("Chỉnh sửa điểm" if point else "Thêm điểm mục tiêu")
        self.geometry("410x500")
        self.minsize(370, 420)
        self.resizable(True, True)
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
            border_width=0,
            corner_radius=CARD_RADIUS,
        )
        frame.pack(fill="both", expand=True, padx=10, pady=10)
        frame.grid_columnconfigure(0, weight=1, uniform="dlg")
        frame.grid_columnconfigure(1, weight=1, uniform="dlg")

        ico_target = get_icon("target", ACCENT_CYAN, 14)

        # Row 0: Label
        make_field_label(frame, "Tên ghi chú").grid(row=0, column=0, columnspan=2, sticky="w", padx=6, pady=(4, 2))
        self.ent_label = make_entry(frame, width=320, placeholder_text="VD: Nút Nhận")
        self.ent_label.insert(0, p.label)
        self.ent_label.grid(row=1, column=0, columnspan=2, sticky="ew", padx=6, pady=(0, 8))

        # Row 2: X, Y + Pick
        make_field_label(frame, "Tọa độ (X, Y)").grid(row=2, column=0, columnspan=2, sticky="w", padx=6, pady=(2, 2))
        xy_row = ctk.CTkFrame(frame, fg_color="transparent")
        xy_row.grid(row=3, column=0, columnspan=2, sticky="ew", padx=6, pady=(0, 8))
        self.ent_x = make_entry(xy_row, width=88, placeholder_text="X")
        self.ent_x.insert(0, str(p.x))
        self.ent_x.pack(side="left", padx=(0, 6))
        self.ent_y = make_entry(xy_row, width=88, placeholder_text="Y")
        self.ent_y.insert(0, str(p.y))
        self.ent_y.pack(side="left", padx=(0, 8))
        ctk.CTkButton(
            xy_row,
            text="Chọn điểm",
            image=ico_target,
            compound="left",
            height=CTRL_HEIGHT,
            corner_radius=RADIUS["sm"],
            fg_color=BTN_SURFACE,
            hover_color=BTN_SURFACE_HOVER,
            text_color=ACCENT_CYAN,
            font=get_font("Segoe UI", TYPOGRAPHY["caption"], "bold"),
            command=self._pick_start,
        ).pack(side="left", fill="x", expand=True)

        # Row 4: Action + Mouse Button
        make_field_label(frame, "Thao tác").grid(row=4, column=0, sticky="w", padx=6, pady=(2, 2))
        make_field_label(frame, "Nút chuột").grid(row=4, column=1, sticky="w", padx=6, pady=(2, 2))
        self.cmb_action = make_option_menu(frame, values=ALL_ACTION_LABELS, width=160)
        self.cmb_action.set(ACTION_TO_VI.get(p.action, ACTION_TO_VI[ActionType.SINGLE_CLICK.value]))
        self.cmb_action.grid(row=5, column=0, sticky="ew", padx=6, pady=(0, 8))
        self.cmb_button = make_option_menu(frame, values=MOUSE_BTN_LABELS, width=160)
        self.cmb_button.set(MOUSE_BTN_TO_VI.get(p.button, MOUSE_BTN_TO_VI[MouseButton.LEFT.value]))
        self.cmb_button.grid(row=5, column=1, sticky="ew", padx=6, pady=(0, 8))

        # Row 6: Delay + Repeats
        make_field_label(frame, "Độ trễ sau điểm (ms)").grid(row=6, column=0, sticky="w", padx=6, pady=(2, 2))
        make_field_label(frame, "Số lần lặp").grid(row=6, column=1, sticky="w", padx=6, pady=(2, 2))
        self.ent_delay = make_entry(frame, width=160)
        self.ent_delay.insert(0, str(p.delay_ms))
        self.ent_delay.grid(row=7, column=0, sticky="ew", padx=6, pady=(0, 8))
        self.ent_repeats = make_entry(frame, width=160)
        self.ent_repeats.insert(0, str(p.repeats))
        self.ent_repeats.grid(row=7, column=1, sticky="ew", padx=6, pady=(0, 8))

        # Row 8: Hold + Swipe duration
        make_field_label(frame, "Giữ Long Press (ms)").grid(row=8, column=0, sticky="w", padx=6, pady=(2, 2))
        make_field_label(frame, "Thời gian Swipe (ms)").grid(row=8, column=1, sticky="w", padx=6, pady=(2, 2))
        self.ent_hold = make_entry(frame, width=160)
        self.ent_hold.insert(0, str(p.hold_ms))
        self.ent_hold.grid(row=9, column=0, sticky="ew", padx=6, pady=(0, 8))
        self.ent_swipe_dur = make_entry(frame, width=160)
        self.ent_swipe_dur.insert(0, str(p.swipe_duration_ms))
        self.ent_swipe_dur.grid(row=9, column=1, sticky="ew", padx=6, pady=(0, 8))

        # Row 10: Swipe End X, Y + Pick
        make_field_label(frame, "Điểm cuối kéo thả").grid(row=10, column=0, columnspan=2, sticky="w", padx=6, pady=(2, 2))
        sxy_row = ctk.CTkFrame(frame, fg_color="transparent")
        sxy_row.grid(row=11, column=0, columnspan=2, sticky="ew", padx=6, pady=(0, 8))
        self.ent_sx = make_entry(sxy_row, width=88, placeholder_text="End X")
        self.ent_sx.insert(0, str(p.swipe_end_x))
        self.ent_sx.pack(side="left", padx=(0, 6))
        self.ent_sy = make_entry(sxy_row, width=88, placeholder_text="End Y")
        self.ent_sy.insert(0, str(p.swipe_end_y))
        self.ent_sy.pack(side="left", padx=(0, 8))
        ctk.CTkButton(
            sxy_row,
            text="Chọn cuối",
            image=ico_target,
            compound="left",
            height=CTRL_HEIGHT,
            corner_radius=RADIUS["sm"],
            fg_color=BTN_SURFACE,
            hover_color=BTN_SURFACE_HOVER,
            text_color=ACCENT_CYAN,
            font=get_font("Segoe UI", TYPOGRAPHY["caption"], "bold"),
            command=self._pick_end,
        ).pack(side="left", fill="x", expand=True)

        # Row 12: Key Press + Scroll amount
        make_field_label(frame, "Phím (Key Press)").grid(row=12, column=0, sticky="w", padx=6, pady=(2, 2))
        make_field_label(frame, "Nấc cuộn (Scroll)").grid(row=12, column=1, sticky="w", padx=6, pady=(2, 2))
        self.ent_key_name = make_entry(frame, width=160, placeholder_text="Space, Enter, A...")
        self.ent_key_name.insert(0, p.key_name)
        self.ent_key_name.grid(row=13, column=0, sticky="ew", padx=6, pady=(0, 10))
        self.ent_scroll_amount = make_entry(frame, width=160)
        self.ent_scroll_amount.insert(0, str(p.scroll_amount))
        self.ent_scroll_amount.grid(row=13, column=1, sticky="ew", padx=6, pady=(0, 10))

        btn_row = ctk.CTkFrame(frame, fg_color="transparent")
        btn_row.grid(row=14, column=0, columnspan=2, sticky="ew", padx=6, pady=(6, 4))
        ctk.CTkButton(
            btn_row,
            text="Lưu điểm",
            image=get_icon("check", ACCENT_CYAN_TEXT, 14),
            compound="left",
            height=34,
            corner_radius=RADIUS["sm"],
            fg_color=ACCENT_CYAN,
            hover_color=ACCENT_CYAN_HOVER,
            text_color=ACCENT_CYAN_TEXT,
            font=get_font("Segoe UI", TYPOGRAPHY["body"], "bold"),
            command=self._save,
        ).pack(side="left", expand=True, fill="x", padx=(0, 4))
        ctk.CTkButton(
            btn_row,
            text="Hủy",
            height=34,
            corner_radius=RADIUS["sm"],
            fg_color=BTN_SURFACE,
            hover_color=BTN_SURFACE_HOVER,
            text_color=TEXT_PRIMARY,
            font=get_font("Segoe UI", TYPOGRAPHY["body"], "bold"),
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
        set_entry(ex, str(x))
        set_entry(ey, str(y))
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
