from __future__ import annotations

import tkinter as tk
from typing import Callable, List, Optional

import customtkinter as ctk


class MiniFloatingBar(ctk.CTkToplevel):
    """Ultra-slim semi-transparent 320x46px Cyber-Minimalist Mini Bar for Windows.

    Displays exactly 4 components:
        [Tên Profile ▾] | [▶ Bắt đầu] | [⚡ Burst] | [⛶ Mở rộng]
    """

    BAR_WIDTH = 320
    BAR_HEIGHT = 46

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
    ) -> None:
        super().__init__(parent)
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.attributes("-alpha", 0.90)
        self.configure(fg_color="#090D16")
        self.resizable(False, False)

        self._drag_x = 0
        self._drag_y = 0
        self._on_select_profile_name = on_select_profile_name
        self._on_select_profile = on_select_profile
        self._profile_names = list(profile_names or [active_profile_name])

        container = ctk.CTkFrame(
            self,
            width=self.BAR_WIDTH,
            height=self.BAR_HEIGHT,
            fg_color="#111827",
            border_width=1,
            border_color="#1F2937",
            corner_radius=14,
        )
        container.pack(fill="both", expand=True)
        container.pack_propagate(False)

        # Allow dragging from container background
        container.bind("<ButtonPress-1>", self._start_drag)
        container.bind("<B1-Motion>", self._do_drag)

        # 1. [Tên Profile ▾]
        self.cmb_profile = ctk.CTkOptionMenu(
            container,
            values=self._profile_names,
            width=96,
            height=30,
            corner_radius=9,
            fg_color="#090D16",
            button_color="#1F2937",
            button_hover_color="#334155",
            dropdown_fg_color="#111827",
            dropdown_hover_color="#1F2937",
            text_color="#F8FAFC",
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            command=self._handle_profile_pick,
        )
        self.cmb_profile.set(active_profile_name)
        self.cmb_profile.pack(side="left", padx=(6, 4), pady=7)

        self._add_divider(container)

        # 2. [▶ Bắt đầu]
        self.btn_play = ctk.CTkButton(
            container,
            text="▶ Bắt đầu",
            width=82,
            height=30,
            corner_radius=9,
            fg_color="#06B6D4",
            hover_color="#0891B2",
            text_color="#FFFFFF",
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            command=on_toggle_start,
        )
        self.btn_play.pack(side="left", padx=4, pady=7)

        self._add_divider(container)

        # 3. [⚡ Burst]
        self.btn_burst = ctk.CTkButton(
            container,
            text="⚡ Burst",
            width=68,
            height=30,
            corner_radius=9,
            fg_color="#F59E0B",
            hover_color="#D97706",
            text_color="#090D16",
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            command=on_fire_burst,
        )
        self.btn_burst.pack(side="left", padx=4, pady=7)

        self._add_divider(container)

        # 4. [⛶ Mở rộng]
        self.btn_expand = ctk.CTkButton(
            container,
            text="⛶",
            width=32,
            height=30,
            corner_radius=9,
            fg_color="#1E293B",
            hover_color="#334155",
            text_color="#F8FAFC",
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            command=on_expand,
        )
        self.btn_expand.pack(side="left", padx=(4, 6), pady=7)

        self.geometry(f"{self.BAR_WIDTH}x{self.BAR_HEIGHT}+80+80")
        self.withdraw()

    @staticmethod
    def _add_divider(parent: ctk.CTkFrame) -> None:
        div = ctk.CTkFrame(parent, width=1, height=22, fg_color="#1F2937", corner_radius=0)
        div.pack(side="left", pady=11)

    def _handle_profile_pick(self, name: str) -> None:
        if self._on_select_profile_name is not None:
            self._on_select_profile_name(name)
        elif self._on_select_profile is not None and name in self._profile_names:
            self._on_select_profile(self._profile_names.index(name))

    def _start_drag(self, event) -> None:
        self._drag_x = event.x
        self._drag_y = event.y

    def _do_drag(self, event) -> None:
        nx = self.winfo_x() + (event.x - self._drag_x)
        ny = self.winfo_y() + (event.y - self._drag_y)
        self.geometry(f"{self.BAR_WIDTH}x{self.BAR_HEIGHT}+{nx}+{ny}")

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
            self.btn_play.configure(
                text="■ Dừng",
                fg_color="#EF4444",
                hover_color="#DC2626",
                text_color="#FFFFFF",
            )
        else:
            self.btn_play.configure(
                text="▶ Bắt đầu",
                fg_color="#06B6D4",
                hover_color="#0891B2",
                text_color="#FFFFFF",
            )

        self.btn_burst.configure(text=f"⚡ {burst_count}x")

        if profile_names:
            self._profile_names = list(profile_names)
            self.cmb_profile.configure(values=self._profile_names)
        if active_profile_name:
            self.cmb_profile.set(active_profile_name)
        elif 0 <= active_profile_idx < len(self._profile_names):
            self.cmb_profile.set(self._profile_names[active_profile_idx])
