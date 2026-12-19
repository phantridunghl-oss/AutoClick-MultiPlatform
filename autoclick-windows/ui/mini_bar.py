from __future__ import annotations

import tkinter as tk
from typing import Callable, List, Optional

import customtkinter as ctk


class MiniFloatingBar(ctk.CTkToplevel):
    """Compact always-on-top draggable Mini Floating Bar for Windows with P1/P2/P3 profile switcher."""

    def __init__(
        self,
        parent: tk.Misc,
        on_toggle_start: Callable[[], None],
        on_fire_burst: Callable[[], None],
        on_toggle_overlay: Callable[[], None],
        on_expand: Callable[[], None],
        on_select_profile: Optional[Callable[[int], None]] = None,
    ) -> None:
        super().__init__(parent)
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.attributes("-alpha", 0.94)
        self.configure(fg_color="#0F172A")

        self._drag_x = 0
        self._drag_y = 0

        container = ctk.CTkFrame(
            self,
            fg_color="#0F172A",
            border_width=1.5,
            border_color="#38BDF8",
            corner_radius=14,
        )
        container.pack(fill="both", expand=True, padx=1, pady=1)

        # Drag handle
        handle = ctk.CTkLabel(
            container,
            text="☰",
            width=26,
            text_color="#38BDF8",
            font=ctk.CTkFont(size=14, weight="bold"),
            cursor="fleur",
        )
        handle.pack(side="left", padx=(8, 4), pady=6)
        handle.bind("<ButtonPress-1>", self._start_drag)
        handle.bind("<B1-Motion>", self._do_drag)

        self.btn_play = ctk.CTkButton(
            container,
            text="▶",
            width=36,
            height=30,
            corner_radius=15,
            fg_color="#16a34a",
            hover_color="#15803d",
            command=on_toggle_start,
        )
        self.btn_play.pack(side="left", padx=3, pady=6)

        self.btn_burst = ctk.CTkButton(
            container,
            text="⚡50x",
            width=58,
            height=30,
            corner_radius=15,
            fg_color="#F59E0B",
            hover_color="#D97706",
            text_color="#0F172A",
            font=ctk.CTkFont(size=12, weight="bold"),
            command=on_fire_burst,
        )
        self.btn_burst.pack(side="left", padx=3, pady=6)

        # Quick profile switcher P1/P2/P3
        self.profile_btns: List[ctk.CTkButton] = []
        if on_select_profile is not None:
            for idx in range(3):
                btn = ctk.CTkButton(
                    container,
                    text=f"P{idx + 1}",
                    width=28,
                    height=28,
                    corner_radius=12,
                    fg_color="#334155",
                    hover_color="#475569",
                    font=ctk.CTkFont(size=11, weight="bold"),
                    command=lambda i=idx: on_select_profile(i),
                )
                btn.pack(side="left", padx=2, pady=6)
                self.profile_btns.append(btn)

        self.btn_overlay = ctk.CTkButton(
            container,
            text="🎯",
            width=34,
            height=30,
            corner_radius=15,
            fg_color="#334155",
            hover_color="#475569",
            command=on_toggle_overlay,
        )
        self.btn_overlay.pack(side="left", padx=3, pady=6)

        btn_expand = ctk.CTkButton(
            container,
            text="⤢",
            width=34,
            height=30,
            corner_radius=15,
            fg_color="#0284c7",
            hover_color="#0369a1",
            command=on_expand,
        )
        btn_expand.pack(side="left", padx=(3, 8), pady=6)

        # Default top-right-ish position
        self.geometry("+80+80")
        self.withdraw()

    def _start_drag(self, event) -> None:
        self._drag_x = event.x
        self._drag_y = event.y

    def _do_drag(self, event) -> None:
        nx = self.winfo_x() + (event.x - self._drag_x)
        ny = self.winfo_y() + (event.y - self._drag_y)
        self.geometry(f"+{nx}+{ny}")

    def update_state(
        self,
        running: bool,
        burst_count: int,
        overlay_on: bool,
        active_profile_idx: int = 0,
    ) -> None:
        if running:
            self.btn_play.configure(text="■", fg_color="#dc2626", hover_color="#b91c1c")
        else:
            self.btn_play.configure(text="▶", fg_color="#16a34a", hover_color="#15803d")
        self.btn_burst.configure(text=f"⚡{burst_count}x")
        self.btn_overlay.configure(
            fg_color="#0284c7" if overlay_on else "#334155",
            hover_color="#0369a1" if overlay_on else "#475569",
        )
        for idx, btn in enumerate(self.profile_btns):
            active = idx == active_profile_idx
            btn.configure(
                fg_color="#0284c7" if active else "#334155",
                hover_color="#0369a1" if active else "#475569",
            )
