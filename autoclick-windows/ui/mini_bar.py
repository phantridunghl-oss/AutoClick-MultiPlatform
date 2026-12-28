"""Compact pill Mini Bar with vector icons, status dot, and persistent position."""
from __future__ import annotations

import tkinter as tk
from typing import Callable, List, Optional, Tuple

import customtkinter as ctk

from ui.icons import get_icon
from ui.theme import (
    ACCENT_AMBER,
    ACCENT_AMBER_HOVER,
    ACCENT_CYAN,
    ACCENT_CYAN_HOVER,
    ACCENT_CYAN_TEXT,
    ACCENT_GREEN,
    ACCENT_RED,
    ACCENT_RED_HOVER,
    BG_CARD,
    BG_INPUT,
    BG_MAIN,
    BORDER_SUBTLE,
    BTN_SURFACE,
    BTN_SURFACE_HOVER,
    RADIUS,
    TEXT_PRIMARY,
    TYPOGRAPHY,
    get_font,
)


class MiniFloatingBar(ctk.CTkToplevel):
    """Compact semi-transparent Mini Bar pill (304x44px) with persistent screen position.

    Components:
        [●] [Tên Profile ▾] | [Play/Stop] | [Bolt Nx] | [Expand]
    """

    BAR_WIDTH = 304
    BAR_HEIGHT = 44

    def __init__(
        self,
        parent: tk.Misc,
        on_toggle_start: Callable[[], None],
        on_fire_burst: Callable[[], None],
        on_expand: Callable[[], None],
        on_select_profile_name: Optional[Callable[[str], None]] = None,
        on_toggle_overlay: Optional[Callable[[], None]] = None,
        on_select_profile: Optional[Callable[[int], None]] = None,
        profile_names: Optional[List[str]] = None,
        active_profile_name: str = "Profile 1",
        initial_pos: Optional[Tuple[int, int]] = None,
        on_position_changed: Optional[Callable[[int, int], None]] = None,
    ) -> None:
        super().__init__(parent)
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.attributes("-alpha", 0.94)
        self.configure(fg_color=BG_MAIN)
        self.resizable(False, False)

        self._drag_x = 0
        self._drag_y = 0
        self._dragging = False
        self._on_select_profile_name = on_select_profile_name
        self._on_select_profile = on_select_profile
        self._on_position_changed = on_position_changed
        self._profile_names = list(profile_names or [active_profile_name])

        container = ctk.CTkFrame(
            self,
            width=self.BAR_WIDTH,
            height=self.BAR_HEIGHT,
            fg_color=BG_CARD,
            border_width=1,
            border_color=BORDER_SUBTLE,
            corner_radius=RADIUS["lg"],
        )
        container.pack(fill="both", expand=True)
        container.pack_propagate(False)

        # Allow dragging from container background or status dot
        container.bind("<ButtonPress-1>", self._start_drag)
        container.bind("<B1-Motion>", self._do_drag)
        container.bind("<ButtonRelease-1>", self._end_drag)

        # Status dot (green when running, red when stopped)
        self.status_dot = ctk.CTkFrame(
            container,
            width=8,
            height=8,
            corner_radius=4,
            fg_color=ACCENT_RED,
        )
        self.status_dot.pack(side="left", padx=(10, 4))
        self.status_dot.bind("<ButtonPress-1>", self._start_drag)
        self.status_dot.bind("<B1-Motion>", self._do_drag)
        self.status_dot.bind("<ButtonRelease-1>", self._end_drag)

        # 1. Profile selector
        self.cmb_profile = ctk.CTkOptionMenu(
            container,
            values=self._profile_names,
            width=88,
            height=28,
            corner_radius=RADIUS["sm"],
            fg_color=BG_INPUT,
            button_color=BTN_SURFACE,
            button_hover_color=BTN_SURFACE_HOVER,
            dropdown_fg_color=BG_CARD,
            dropdown_hover_color=BTN_SURFACE,
            text_color=TEXT_PRIMARY,
            font=get_font("Segoe UI", TYPOGRAPHY["caption"], "bold"),
            command=self._handle_profile_pick,
        )
        self.cmb_profile.set(active_profile_name)
        self.cmb_profile.pack(side="left", padx=(2, 4), pady=8)

        self._add_divider(container)

        # 2. Start / Stop
        self._ico_play = get_icon("play", ACCENT_CYAN_TEXT, 13)
        self._ico_stop = get_icon("stop", "#FFFFFF", 12)
        self._ico_bolt = get_icon("bolt", BG_MAIN, 13)
        self._ico_expand = get_icon("expand", TEXT_PRIMARY, 14)

        self.btn_play = ctk.CTkButton(
            container,
            text="Chạy" if self._ico_play is None else "Chạy",
            image=self._ico_play,
            compound="left",
            width=72,
            height=28,
            corner_radius=RADIUS["sm"],
            fg_color=ACCENT_CYAN,
            hover_color=ACCENT_CYAN_HOVER,
            text_color=ACCENT_CYAN_TEXT,
            font=get_font("Segoe UI", TYPOGRAPHY["caption"], "bold"),
            command=on_toggle_start,
        )
        self.btn_play.pack(side="left", padx=4, pady=8)

        # 3. Burst trigger
        self.btn_burst = ctk.CTkButton(
            container,
            text="50x",
            image=self._ico_bolt,
            compound="left",
            width=62,
            height=28,
            corner_radius=RADIUS["sm"],
            fg_color=ACCENT_AMBER,
            hover_color=ACCENT_AMBER_HOVER,
            text_color=BG_MAIN,
            font=get_font("Segoe UI", TYPOGRAPHY["caption"], "bold"),
            command=on_fire_burst,
        )
        self.btn_burst.pack(side="left", padx=(0, 4), pady=8)

        # 4. Expand back to main window
        self.btn_expand = ctk.CTkButton(
            container,
            text="" if self._ico_expand is not None else "Mở",
            image=self._ico_expand,
            width=30,
            height=28,
            corner_radius=RADIUS["sm"],
            fg_color=BTN_SURFACE,
            hover_color=BTN_SURFACE_HOVER,
            text_color=TEXT_PRIMARY,
            font=get_font("Segoe UI", TYPOGRAPHY["caption"], "bold"),
            command=on_expand,
        )
        self.btn_expand.pack(side="left", padx=(0, 8), pady=8)

        pos_x, pos_y = self._clamp_pos(initial_pos[0], initial_pos[1]) if initial_pos else (80, 80)
        self.geometry(f"{self.BAR_WIDTH}x{self.BAR_HEIGHT}+{pos_x}+{pos_y}")
        self.withdraw()

    def _clamp_pos(self, x: int, y: int) -> Tuple[int, int]:
        try:
            sw = int(self.winfo_screenwidth())
            sh = int(self.winfo_screenheight())
            max_x = max(0, sw - self.BAR_WIDTH)
            max_y = max(0, sh - self.BAR_HEIGHT)
            return max(0, min(int(x), max_x)), max(0, min(int(y), max_y))
        except Exception:
            return max(0, int(x)), max(0, int(y))

    @staticmethod
    def _add_divider(parent: ctk.CTkFrame) -> None:
        div = ctk.CTkFrame(parent, width=1, height=20, fg_color=BORDER_SUBTLE, corner_radius=0)
        div.pack(side="left", pady=12)

    def _handle_profile_pick(self, name: str) -> None:
        if self._on_select_profile_name is not None:
            self._on_select_profile_name(name)
        elif self._on_select_profile is not None and name in self._profile_names:
            self._on_select_profile(self._profile_names.index(name))

    def _start_drag(self, event) -> None:
        self._drag_x = event.x
        self._drag_y = event.y
        self._dragging = True

    def _do_drag(self, event) -> None:
        nx = self.winfo_x() + (event.x - self._drag_x)
        ny = self.winfo_y() + (event.y - self._drag_y)
        cx, cy = self._clamp_pos(nx, ny)
        self.geometry(f"{self.BAR_WIDTH}x{self.BAR_HEIGHT}+{cx}+{cy}")

    def _end_drag(self, _event) -> None:
        if not self._dragging:
            return
        self._dragging = False
        cx, cy = self._clamp_pos(self.winfo_x(), self.winfo_y())
        self.geometry(f"{self.BAR_WIDTH}x{self.BAR_HEIGHT}+{cx}+{cy}")
        if self._on_position_changed is not None:
            self._on_position_changed(cx, cy)

    def update_state(
        self,
        running: bool,
        burst_count: int,
        overlay_on: bool = False,
        active_profile_idx: int = 0,
        profile_names: Optional[List[str]] = None,
        active_profile_name: Optional[str] = None,
    ) -> None:
        if running:
            self.status_dot.configure(fg_color=ACCENT_GREEN)
            self.btn_play.configure(
                text="Dừng",
                image=self._ico_stop,
                fg_color=ACCENT_RED,
                hover_color=ACCENT_RED_HOVER,
                text_color="#FFFFFF",
            )
        else:
            self.status_dot.configure(fg_color=ACCENT_RED)
            self.btn_play.configure(
                text="Chạy",
                image=self._ico_play,
                fg_color=ACCENT_CYAN,
                hover_color=ACCENT_CYAN_HOVER,
                text_color=ACCENT_CYAN_TEXT,
            )

        self.btn_burst.configure(text=f"{burst_count}x")

        if profile_names:
            self._profile_names = list(profile_names)
            self.cmb_profile.configure(values=self._profile_names)
        if active_profile_name:
            self.cmb_profile.set(active_profile_name)
        elif 0 <= active_profile_idx < len(self._profile_names):
            self.cmb_profile.set(self._profile_names[active_profile_idx])
