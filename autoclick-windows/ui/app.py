from __future__ import annotations

import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox
from typing import List, Optional

import customtkinter as ctk

try:
    import pystray
    from PIL import Image, ImageDraw
except Exception:  # pragma: no cover
    pystray = None
    Image = None
    ImageDraw = None

from core.engine import ClickEngine
from core.hotkey_manager import HotkeyManager, format_binding_label
from core.macro_recorder import MacroRecorder
from core.models import (
    ActionType,
    AppConfig,
    BurstTriggerMode,
    ClickMode,
    MouseButton,
    PixelTriggerMode,
    StopConditionType,
    TargetPoint,
)
from core.pixel_scanner import PixelScanner
from core.profiles import ProfileManager
from core.updater import APP_VERSION, check_latest_release, open_release_page
from ui.mini_bar import MiniFloatingBar
from ui.overlay import CountdownOverlay, TargetOverlayManager

ctk.set_appearance_mode("Dark")
ctk.set_default_color_theme("blue")

# Polished Cyber-Minimalist Dark Mode Palette (v1.4.0)
BG_MAIN = "#090D16"
BG_CARD = "#111827"
BG_INPUT = "#0B1120"
BORDER_SUBTLE = "#1E293B"
BORDER_INPUT = "#334155"

ACCENT_CYAN = "#06B6D4"
ACCENT_CYAN_HOVER = "#22D3EE"
ACCENT_AMBER = "#F59E0B"
ACCENT_AMBER_HOVER = "#FBBF24"
ACCENT_RED = "#EF4444"
ACCENT_RED_HOVER = "#F87171"
ACCENT_GREEN = "#22C55E"

BTN_SURFACE = "#1E293B"
BTN_SURFACE_HOVER = "#334155"
TEXT_PRIMARY = "#F8FAFC"
TEXT_SECONDARY = "#CBD5E1"
TEXT_MUTED = "#94A3B8"
CARD_RADIUS = 12


def _resolve_asset_path(filename: str) -> Optional[Path]:
    """Locate bundled asset in both PyInstaller (--onedir) and development runs."""
    candidates: List[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "assets" / filename)
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        candidates.append(exe_dir / "assets" / filename)
        candidates.append(exe_dir / "_internal" / "assets" / filename)
    candidates.append(Path(__file__).resolve().parent.parent / "assets" / filename)
    for path in candidates:
        if path.exists():
            return path
    return None


def _load_tray_icon_image():
    if Image is None:
        return None
    png_path = _resolve_asset_path("app_icon.png")
    if png_path is not None:
        try:
            return Image.open(png_path).convert("RGBA").resize((64, 64))
        except Exception:
            pass
    img = Image.new("RGBA", (64, 64), (9, 13, 22, 255))
    draw = ImageDraw.Draw(img)
    draw.ellipse((8, 8, 56, 56), outline=(6, 182, 212, 255), width=4)
    draw.polygon([(35, 10), (20, 34), (31, 34), (27, 54), (44, 28), (33, 28)], fill=(245, 158, 11, 255))
    return img


def _make_entry(parent, width: int = 130, placeholder_text: str = "") -> ctk.CTkEntry:
    return ctk.CTkEntry(
        parent,
        width=width,
        height=32,
        corner_radius=CARD_RADIUS,
        fg_color=BG_INPUT,
        border_width=1,
        border_color=BORDER_INPUT,
        text_color=TEXT_PRIMARY,
        placeholder_text=placeholder_text,
        placeholder_text_color=TEXT_MUTED,
        font=ctk.CTkFont(family="Segoe UI", size=12),
    )


def _make_option_menu(parent, values, width: int = 160, command=None) -> ctk.CTkOptionMenu:
    return ctk.CTkOptionMenu(
        parent,
        values=values,
        width=width,
        height=32,
        corner_radius=CARD_RADIUS,
        fg_color=BG_INPUT,
        button_color=BTN_SURFACE,
        button_hover_color=BTN_SURFACE_HOVER,
        dropdown_fg_color=BG_CARD,
        dropdown_hover_color=BTN_SURFACE,
        text_color=TEXT_PRIMARY,
        font=ctk.CTkFont(family="Segoe UI", size=12),
        command=command,
    )


class TargetEditorDialog(ctk.CTkToplevel):
    """Cyber-Minimalist dialog to create or edit a Multi-Target point."""

    def __init__(
        self,
        parent: "AutoClickerApp",
        point: Optional[TargetPoint],
        on_save,
        on_pick_request,
    ) -> None:
        super().__init__(parent)
        self.title("Chỉnh sửa điểm mục tiêu" if point else "Thêm điểm mục tiêu")
        self.geometry("430x580")
        self.resizable(False, False)
        self.configure(fg_color=BG_MAIN)
        self.attributes("-topmost", True)
        self.grab_set()

        self.on_save = on_save
        self.on_pick_request = on_pick_request
        p = point or TargetPoint()

        frame = ctk.CTkScrollableFrame(
            self,
            fg_color=BG_CARD,
            border_width=1,
            border_color=BORDER_SUBTLE,
            corner_radius=CARD_RADIUS,
        )
        frame.pack(fill="both", expand=True, padx=14, pady=14)
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_columnconfigure(1, weight=0)
        frame.grid_columnconfigure(2, weight=0)

        lbl_font = ctk.CTkFont(family="Segoe UI", size=12)

        ctk.CTkLabel(frame, text="Tên ghi chú (tùy chọn)", text_color=TEXT_SECONDARY, font=lbl_font).grid(
            row=0, column=0, sticky="w", padx=(6, 8), pady=6
        )
        self.ent_label = _make_entry(frame, width=180, placeholder_text="VD: Nút Nhận")
        self.ent_label.insert(0, p.label)
        self.ent_label.grid(row=0, column=1, columnspan=2, sticky="e", padx=(0, 6), pady=6)

        ctk.CTkLabel(frame, text="Tọa độ (X, Y)", text_color=TEXT_SECONDARY, font=lbl_font).grid(
            row=1, column=0, sticky="w", padx=(6, 8), pady=6
        )
        self.ent_x = _make_entry(frame, width=84)
        self.ent_x.insert(0, str(p.x))
        self.ent_x.grid(row=1, column=1, sticky="e", padx=(0, 6), pady=6)
        self.ent_y = _make_entry(frame, width=84)
        self.ent_y.insert(0, str(p.y))
        self.ent_y.grid(row=1, column=2, sticky="e", padx=(0, 6), pady=6)

        ctk.CTkButton(
            frame,
            text="🎯 Pick tọa độ",
            height=30,
            corner_radius=CARD_RADIUS,
            fg_color=BTN_SURFACE,
            hover_color=BTN_SURFACE_HOVER,
            text_color=ACCENT_CYAN,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            command=self._pick_start,
        ).grid(row=2, column=1, columnspan=2, sticky="ew", padx=(0, 6), pady=(0, 8))

        ctk.CTkLabel(frame, text="Thao tác", text_color=TEXT_SECONDARY, font=lbl_font).grid(
            row=3, column=0, sticky="w", padx=(6, 8), pady=6
        )
        self.cmb_action = _make_option_menu(frame, values=[a.value for a in ActionType], width=180)
        self.cmb_action.set(p.action)
        self.cmb_action.grid(row=3, column=1, columnspan=2, sticky="e", padx=(0, 6), pady=6)

        ctk.CTkLabel(frame, text="Nút chuột", text_color=TEXT_SECONDARY, font=lbl_font).grid(
            row=4, column=0, sticky="w", padx=(6, 8), pady=6
        )
        self.cmb_button = _make_option_menu(frame, values=[b.value for b in MouseButton], width=180)
        self.cmb_button.set(p.button)
        self.cmb_button.grid(row=4, column=1, columnspan=2, sticky="e", padx=(0, 6), pady=6)

        ctk.CTkLabel(frame, text="Độ trễ sau điểm (ms)", text_color=TEXT_SECONDARY, font=lbl_font).grid(
            row=5, column=0, sticky="w", padx=(6, 8), pady=6
        )
        self.ent_delay = _make_entry(frame, width=180)
        self.ent_delay.insert(0, str(p.delay_ms))
        self.ent_delay.grid(row=5, column=1, columnspan=2, sticky="e", padx=(0, 6), pady=6)

        ctk.CTkLabel(frame, text="Số lần lặp", text_color=TEXT_SECONDARY, font=lbl_font).grid(
            row=6, column=0, sticky="w", padx=(6, 8), pady=6
        )
        self.ent_repeats = _make_entry(frame, width=180)
        self.ent_repeats.insert(0, str(p.repeats))
        self.ent_repeats.grid(row=6, column=1, columnspan=2, sticky="e", padx=(0, 6), pady=6)

        ctk.CTkLabel(frame, text="Giữ Long Press (ms)", text_color=TEXT_SECONDARY, font=lbl_font).grid(
            row=7, column=0, sticky="w", padx=(6, 8), pady=6
        )
        self.ent_hold = _make_entry(frame, width=180)
        self.ent_hold.insert(0, str(p.hold_ms))
        self.ent_hold.grid(row=7, column=1, columnspan=2, sticky="e", padx=(0, 6), pady=6)

        ctk.CTkLabel(frame, text="Điểm cuối Drag/Swipe", text_color=TEXT_SECONDARY, font=lbl_font).grid(
            row=8, column=0, sticky="w", padx=(6, 8), pady=6
        )
        self.ent_sx = _make_entry(frame, width=84)
        self.ent_sx.insert(0, str(p.swipe_end_x))
        self.ent_sx.grid(row=8, column=1, sticky="e", padx=(0, 6), pady=6)
        self.ent_sy = _make_entry(frame, width=84)
        self.ent_sy.insert(0, str(p.swipe_end_y))
        self.ent_sy.grid(row=8, column=2, sticky="e", padx=(0, 6), pady=6)

        ctk.CTkButton(
            frame,
            text="🎯 Pick điểm cuối Drag/Swipe",
            height=30,
            corner_radius=CARD_RADIUS,
            fg_color=BTN_SURFACE,
            hover_color=BTN_SURFACE_HOVER,
            text_color=ACCENT_CYAN,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            command=self._pick_end,
        ).grid(row=9, column=1, columnspan=2, sticky="ew", padx=(0, 6), pady=(0, 8))

        ctk.CTkLabel(frame, text="Thời gian Drag/Swipe (ms)", text_color=TEXT_SECONDARY, font=lbl_font).grid(
            row=10, column=0, sticky="w", padx=(6, 8), pady=6
        )
        self.ent_swipe_dur = _make_entry(frame, width=180)
        self.ent_swipe_dur.insert(0, str(p.swipe_duration_ms))
        self.ent_swipe_dur.grid(row=10, column=1, columnspan=2, sticky="e", padx=(0, 6), pady=6)

        ctk.CTkLabel(frame, text="Phím (Key Press)", text_color=TEXT_SECONDARY, font=lbl_font).grid(
            row=11, column=0, sticky="w", padx=(6, 8), pady=6
        )
        self.ent_key_name = _make_entry(frame, width=180, placeholder_text="Space, Enter, A, F1...")
        self.ent_key_name.insert(0, p.key_name)
        self.ent_key_name.grid(row=11, column=1, columnspan=2, sticky="e", padx=(0, 6), pady=6)

        ctk.CTkLabel(frame, text="Số nấc cuộn (Scroll)", text_color=TEXT_SECONDARY, font=lbl_font).grid(
            row=12, column=0, sticky="w", padx=(6, 8), pady=6
        )
        self.ent_scroll_amount = _make_entry(frame, width=180)
        self.ent_scroll_amount.insert(0, str(p.scroll_amount))
        self.ent_scroll_amount.grid(row=12, column=1, columnspan=2, sticky="e", padx=(0, 6), pady=6)

        btn_row = ctk.CTkFrame(frame, fg_color="transparent")
        btn_row.grid(row=13, column=0, columnspan=3, sticky="ew", padx=6, pady=(16, 4))
        ctk.CTkButton(
            btn_row,
            text="Lưu điểm",
            height=36,
            corner_radius=CARD_RADIUS,
            fg_color=ACCENT_CYAN,
            hover_color=ACCENT_CYAN_HOVER,
            text_color=BG_MAIN,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            command=self._save,
        ).pack(side="left", expand=True, fill="x", padx=(0, 6))
        ctk.CTkButton(
            btn_row,
            text="Hủy",
            height=36,
            corner_radius=CARD_RADIUS,
            fg_color=BTN_SURFACE,
            hover_color=BTN_SURFACE_HOVER,
            text_color=TEXT_PRIMARY,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            command=self.destroy,
        ).pack(side="left", expand=True, fill="x", padx=(6, 0))

    def _pick_start(self) -> None:
        self.withdraw()

        def _cb(x: int, y: int) -> None:
            self.after(0, lambda: self._apply_picked(self.ent_x, self.ent_y, x, y))

        self.on_pick_request(_cb)

    def _pick_end(self) -> None:
        self.withdraw()

        def _cb(x: int, y: int) -> None:
            self.after(0, lambda: self._apply_picked(self.ent_sx, self.ent_sy, x, y))

        self.on_pick_request(_cb)

    def _apply_picked(self, ex: ctk.CTkEntry, ey: ctk.CTkEntry, x: int, y: int) -> None:
        ex.delete(0, "end")
        ex.insert(0, str(x))
        ey.delete(0, "end")
        ey.insert(0, str(y))
        self.deiconify()
        self.lift()

    def _save(self) -> None:
        try:
            pt = TargetPoint(
                x=int(self.ent_x.get()),
                y=int(self.ent_y.get()),
                action=self.cmb_action.get(),
                button=self.cmb_button.get(),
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


class AutoClickerApp(ctk.CTk):
    """Polished Cyber-Minimalist Dark Mode Windows AutoClicker v1.4.0."""

    def __init__(self) -> None:
        super().__init__()
        self.title(f"AutoClicker Pro v{APP_VERSION} — Windows")
        self.geometry("580x785")
        self.minsize(540, 720)
        self.configure(fg_color=BG_MAIN)
        self._apply_window_icon()

        self.profile_mgr = ProfileManager()
        self.config_data = self.profile_mgr.get_active_config()
        self.overlay_mgr = TargetOverlayManager(self)
        self.countdown_overlay = CountdownOverlay(self)
        self.pixel_scanner = PixelScanner()
        self.mini_bar: Optional[MiniFloatingBar] = None
        self.tray_icon = None
        self._tray_thread: Optional[threading.Thread] = None
        self._pending_update: Optional[dict] = None
        self._updating = False

        self.engine = ClickEngine(
            pixel_scanner=self.pixel_scanner,
            on_state_change=self._on_engine_state,
            on_stats_update=self._on_engine_stats,
            on_burst_progress=self._on_burst_progress,
            on_countdown=self._on_countdown_tick,
        )
        self.macro_recorder = MacroRecorder(
            stop_key="F9",
            on_step_recorded=self._on_macro_step_recorded,
            on_recording_stopped=self._on_macro_recording_stopped,
        )
        self.hotkeys = HotkeyManager(
            hotkey=self.config_data.hotkey,
            on_trigger_press=self._on_hotkey_press,
            on_trigger_release=self._on_hotkey_release,
            burst_hotkey=self.config_data.burst_hotkey,
            on_burst_press=lambda: self.after(0, self._fire_burst_now),
            on_profile_hotkey=lambda idx: self.after(0, lambda i=idx: self._switch_profile_by_index(i)),
            on_record_hotkey=lambda: self.after(0, self._toggle_macro_recording),
        )

        self._build_ui()
        self._refresh_profile_selector()
        self._apply_config_to_ui()
        self.hotkeys.start()

        for idx in range(3):
            self.bind(f"<Control-Key-{idx + 1}>", lambda _e, i=idx: self._switch_profile_by_index(i))

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(1200, lambda: self._check_for_updates(silent=True))

    def _apply_window_icon(self) -> None:
        ico_path = _resolve_asset_path("app_icon.ico")
        if ico_path is not None and sys.platform == "win32":
            try:
                self.iconbitmap(default=str(ico_path))
                return
            except Exception:
                pass
        png_path = _resolve_asset_path("app_icon.png")
        if png_path is not None:
            try:
                icon_img = tk.PhotoImage(file=str(png_path))
                self.iconphoto(True, icon_img)
                self._icon_photo_ref = icon_img
            except Exception:
                pass

    # ------------------------------------------------------------------ UI Build
    def _build_ui(self) -> None:
        # 1. Minimalist Header Bar
        top_bar = ctk.CTkFrame(
            self,
            fg_color=BG_CARD,
            border_width=1,
            border_color=BORDER_SUBTLE,
            corner_radius=CARD_RADIUS,
        )
        top_bar.pack(fill="x", padx=14, pady=(12, 6))
        self.top_bar = top_bar

        brand_box = ctk.CTkFrame(top_bar, fg_color="transparent")
        brand_box.pack(side="left", padx=12, pady=9)

        ctk.CTkLabel(
            brand_box,
            text="⚡ AutoClicker Pro",
            text_color=TEXT_PRIMARY,
            font=ctk.CTkFont(family="Segoe UI", size=15, weight="bold"),
        ).pack(side="left")

        version_badge = ctk.CTkFrame(
            brand_box,
            fg_color="#0E293B",
            border_width=1,
            border_color=ACCENT_CYAN,
            corner_radius=8,
        )
        version_badge.pack(side="left", padx=(8, 0))
        ctk.CTkLabel(
            version_badge,
            text=f"v{APP_VERSION}",
            text_color=ACCENT_CYAN,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
        ).pack(padx=7, pady=1)

        self.sw_topmost = ctk.CTkSwitch(
            top_bar,
            text="Top",
            command=self._toggle_topmost,
            width=64,
            switch_width=34,
            switch_height=18,
            progress_color=ACCENT_CYAN,
            fg_color=BTN_SURFACE,
            button_color=TEXT_PRIMARY,
            text_color=TEXT_SECONDARY,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
        )
        self.sw_topmost.pack(side="right", padx=(4, 12), pady=9)

        ctk.CTkButton(
            top_bar,
            text="⏷",
            width=32,
            height=30,
            corner_radius=CARD_RADIUS,
            fg_color=BTN_SURFACE,
            hover_color=BTN_SURFACE_HOVER,
            text_color=TEXT_SECONDARY,
            font=ctk.CTkFont(size=12, weight="bold"),
            command=self._minimize_to_tray,
        ).pack(side="right", padx=3, pady=9)

        ctk.CTkButton(
            top_bar,
            text="↙ Mini",
            width=64,
            height=30,
            corner_radius=CARD_RADIUS,
            fg_color=BTN_SURFACE,
            hover_color=BTN_SURFACE_HOVER,
            text_color=ACCENT_CYAN,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            command=self._enter_mini_bar,
        ).pack(side="right", padx=3, pady=9)

        self.btn_check_update = ctk.CTkButton(
            top_bar,
            text="🔄 Cập nhật",
            width=92,
            height=30,
            corner_radius=CARD_RADIUS,
            fg_color=BTN_SURFACE,
            hover_color=BTN_SURFACE_HOVER,
            text_color=TEXT_PRIMARY,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            command=lambda: self._check_for_updates(silent=False),
        )
        self.btn_check_update.pack(side="right", padx=3, pady=9)

        # Hidden In-App Update Notification Banner
        self.update_banner = ctk.CTkFrame(
            self,
            corner_radius=CARD_RADIUS,
            fg_color="#0C2D3E",
            border_width=1,
            border_color=ACCENT_CYAN,
        )
        self.lbl_update_msg = ctk.CTkLabel(
            self.update_banner,
            text="",
            text_color="#E0F2FE",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
        )
        self.lbl_update_msg.pack(side="left", padx=12, pady=7)
        self.btn_update_now = ctk.CTkButton(
            self.update_banner,
            text="Cập nhật ngay",
            width=112,
            height=28,
            corner_radius=CARD_RADIUS,
            fg_color=ACCENT_AMBER,
            hover_color=ACCENT_AMBER_HOVER,
            text_color=BG_MAIN,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            command=self._start_update_download,
        )
        self.btn_update_now.pack(side="right", padx=10, pady=6)

        # 2. Prominent Activation & Dual Hotkey Status Card
        ctrl_card = ctk.CTkFrame(
            self,
            fg_color=BG_CARD,
            border_width=1,
            border_color=BORDER_SUBTLE,
            corner_radius=CARD_RADIUS,
        )
        ctrl_card.pack(fill="x", padx=14, pady=6)

        self._hotkey_value = "F6"
        self._burst_hotkey_value = ""
        self._binding_target: Optional[str] = None
        self._bind_default_color = BG_CARD

        self.btn_start_stop = ctk.CTkButton(
            ctrl_card,
            text="▶ BẮT ĐẦU (F6)",
            height=42,
            corner_radius=CARD_RADIUS,
            fg_color=ACCENT_CYAN,
            hover_color=ACCENT_CYAN_HOVER,
            text_color=BG_MAIN,
            font=ctk.CTkFont(family="Segoe UI", size=14, weight="bold"),
            command=self._toggle_start_stop,
        )
        self.btn_start_stop.pack(fill="x", padx=12, pady=(12, 10))

        hk_grid = ctk.CTkFrame(ctrl_card, fg_color="transparent")
        hk_grid.pack(fill="x", padx=12, pady=(0, 12))
        hk_grid.grid_columnconfigure(0, weight=1, uniform="hk")
        hk_grid.grid_columnconfigure(1, weight=1, uniform="hk")

        hk_auto_card = ctk.CTkFrame(
            hk_grid,
            fg_color=BG_INPUT,
            border_width=1,
            border_color=BORDER_SUBTLE,
            corner_radius=CARD_RADIUS,
        )
        hk_auto_card.grid(row=0, column=0, sticky="ew", padx=(0, 6))
        ctk.CTkLabel(
            hk_auto_card,
            text="Bật / Tắt Auto",
            text_color=TEXT_SECONDARY,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
        ).pack(side="left", padx=(10, 6), pady=8)
        self.btn_hotkey = ctk.CTkButton(
            hk_auto_card,
            text="[ F6 ]",
            width=96,
            height=28,
            corner_radius=8,
            fg_color=BG_CARD,
            hover_color=BTN_SURFACE_HOVER,
            border_width=1,
            border_color=BORDER_INPUT,
            text_color=ACCENT_CYAN,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            command=lambda: self._begin_bind("main"),
        )
        self.btn_hotkey.pack(side="right", padx=8, pady=6)

        hk_burst_card = ctk.CTkFrame(
            hk_grid,
            fg_color=BG_INPUT,
            border_width=1,
            border_color=BORDER_SUBTLE,
            corner_radius=CARD_RADIUS,
        )
        hk_burst_card.grid(row=0, column=1, sticky="ew", padx=(6, 0))
        ctk.CTkLabel(
            hk_burst_card,
            text="Bắn Burst",
            text_color=TEXT_SECONDARY,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
        ).pack(side="left", padx=(10, 6), pady=8)
        self.btn_burst_hotkey = ctk.CTkButton(
            hk_burst_card,
            text="[ Chưa gán ]",
            width=96,
            height=28,
            corner_radius=8,
            fg_color=BG_CARD,
            hover_color=BTN_SURFACE_HOVER,
            border_width=1,
            border_color=BORDER_INPUT,
            text_color=ACCENT_AMBER,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            command=lambda: self._begin_bind("burst"),
        )
        self.btn_burst_hotkey.pack(side="right", padx=8, pady=6)

        # 3. Multi-Profile Switcher Card
        profile_bar = ctk.CTkFrame(
            self,
            fg_color=BG_CARD,
            border_width=1,
            border_color=BORDER_SUBTLE,
            corner_radius=CARD_RADIUS,
        )
        profile_bar.pack(fill="x", padx=14, pady=(2, 6))
        self.profile_bar = profile_bar

        ctk.CTkLabel(
            profile_bar,
            text="Profile (Ctrl+1/2/3)",
            text_color=TEXT_SECONDARY,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
        ).pack(side="left", padx=(12, 8), pady=8)
        self.cmb_profile = _make_option_menu(
            profile_bar,
            values=self.profile_mgr.list_names(),
            width=160,
            command=self._on_profile_selected,
        )
        self.cmb_profile.pack(side="left", padx=4, pady=8)

        ctk.CTkButton(
            profile_bar,
            text="🗑",
            width=32,
            height=30,
            corner_radius=CARD_RADIUS,
            fg_color=ACCENT_RED,
            hover_color=ACCENT_RED_HOVER,
            text_color="#FFFFFF",
            command=self._delete_current_profile,
        ).pack(side="right", padx=(3, 10), pady=8)
        ctk.CTkButton(
            profile_bar,
            text="✏",
            width=32,
            height=30,
            corner_radius=CARD_RADIUS,
            fg_color=BTN_SURFACE,
            hover_color=BTN_SURFACE_HOVER,
            text_color=TEXT_PRIMARY,
            command=self._rename_current_profile,
        ).pack(side="right", padx=3, pady=8)
        ctk.CTkButton(
            profile_bar,
            text="＋",
            width=32,
            height=30,
            corner_radius=CARD_RADIUS,
            fg_color=ACCENT_CYAN,
            hover_color=ACCENT_CYAN_HOVER,
            text_color=BG_MAIN,
            font=ctk.CTkFont(size=14, weight="bold"),
            command=self._create_new_profile,
        ).pack(side="right", padx=3, pady=8)
        ctk.CTkButton(
            profile_bar,
            text="💾",
            width=32,
            height=30,
            corner_radius=CARD_RADIUS,
            fg_color=BTN_SURFACE,
            hover_color=BTN_SURFACE_HOVER,
            text_color=ACCENT_GREEN,
            command=self._save_current_profile,
        ).pack(side="right", padx=3, pady=8)

        # 4. Main Tabbed Workspace Card
        self.tabs = ctk.CTkTabview(
            self,
            corner_radius=CARD_RADIUS,
            fg_color=BG_CARD,
            border_width=1,
            border_color=BORDER_SUBTLE,
            segmented_button_fg_color=BG_INPUT,
            segmented_button_selected_color=ACCENT_CYAN,
            segmented_button_selected_hover_color=ACCENT_CYAN_HOVER,
            segmented_button_unselected_color=BG_INPUT,
            segmented_button_unselected_hover_color=BTN_SURFACE,
            text_color=TEXT_PRIMARY,
            command=self._sync_target_overlay,
        )
        self.tabs.pack(fill="both", expand=True, padx=14, pady=(2, 6))

        self.tab_burst = self.tabs.add("Burst Click")
        self.tab_single = self.tabs.add("Single")
        self.tab_multi = self.tabs.add("Multi-Target")
        self.tab_pixel = self.tabs.add("🎨 Quét màu")
        self.tab_settings = self.tabs.add("Cài đặt")

        self._build_burst_tab()
        self._build_single_tab()
        self._build_multi_tab()
        self._build_pixel_tab()
        self._build_settings_tab()

        # 5. Footer Status Bar
        footer = ctk.CTkFrame(
            self,
            fg_color=BG_CARD,
            border_width=1,
            border_color=BORDER_SUBTLE,
            corner_radius=CARD_RADIUS,
            height=38,
        )
        footer.pack(fill="x", padx=14, pady=(2, 12))
        self.lbl_status = ctk.CTkLabel(
            footer,
            text="● Sẵn sàng",
            text_color=ACCENT_CYAN,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
        )
        self.lbl_status.pack(side="left", padx=12, pady=7)
        self.lbl_stats = ctk.CTkLabel(
            footer,
            text="Clicks: 0  |  Chu kỳ: 0",
            text_color=TEXT_SECONDARY,
            font=ctk.CTkFont(family="Consolas", size=12),
        )
        self.lbl_stats.pack(side="right", padx=12, pady=7)

    def _build_burst_tab(self) -> None:
        f = self.tab_burst
        lbl_font = ctk.CTkFont(family="Segoe UI", size=12)

        q_row = ctk.CTkFrame(f, fg_color="transparent")
        q_row.pack(fill="x", padx=12, pady=(8, 6))
        ctk.CTkLabel(
            q_row,
            text="1 Click = N Click (Zero-Lag Batch 0–5ms)",
            text_color=ACCENT_AMBER,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
        ).pack(side="left")
        for n in (100, 50, 10):
            ctk.CTkButton(
                q_row,
                text=f"{n}x",
                width=54,
                height=28,
                corner_radius=CARD_RADIUS,
                fg_color=BTN_SURFACE,
                hover_color=ACCENT_AMBER,
                text_color=TEXT_PRIMARY,
                font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
                command=lambda val=n: self._set_burst_count(val),
            ).pack(side="right", padx=3)

        grid = ctk.CTkFrame(f, fg_color=BG_INPUT, border_width=1, border_color=BORDER_SUBTLE, corner_radius=CARD_RADIUS)
        grid.pack(fill="x", padx=12, pady=6)
        grid.grid_columnconfigure(0, weight=1)
        grid.grid_columnconfigure(1, weight=0)

        ctk.CTkLabel(grid, text="Số lượng Burst (1–10.000)", text_color=TEXT_SECONDARY, font=lbl_font).grid(
            row=0, column=0, sticky="w", padx=12, pady=(10, 6)
        )
        self.ent_burst_count = _make_entry(grid, width=210)
        self.ent_burst_count.grid(row=0, column=1, sticky="e", padx=12, pady=(10, 6))

        ctk.CTkLabel(grid, text="Độ trễ giữa các click (ms)", text_color=TEXT_SECONDARY, font=lbl_font).grid(
            row=1, column=0, sticky="w", padx=12, pady=6
        )
        self.ent_burst_delay = _make_entry(grid, width=210)
        self.ent_burst_delay.grid(row=1, column=1, sticky="e", padx=12, pady=6)

        ctk.CTkLabel(grid, text="Kiểu kích hoạt (Trigger)", text_color=TEXT_SECONDARY, font=lbl_font).grid(
            row=2, column=0, sticky="w", padx=12, pady=6
        )
        self.cmb_burst_trigger = _make_option_menu(
            grid,
            values=[
                "Press & Burst (Bấm 1 lần -> xả N)",
                "Hold to Auto (Giữ chạy, thả dừng)",
            ],
            width=210,
        )
        self.cmb_burst_trigger.grid(row=2, column=1, sticky="e", padx=12, pady=6)

        ctk.CTkLabel(grid, text="Nút chuột", text_color=TEXT_SECONDARY, font=lbl_font).grid(
            row=3, column=0, sticky="w", padx=12, pady=6
        )
        self.cmb_burst_btn = _make_option_menu(grid, values=[b.value for b in MouseButton], width=210)
        self.cmb_burst_btn.grid(row=3, column=1, sticky="e", padx=12, pady=6)

        ctk.CTkLabel(grid, text="Loại Click", text_color=TEXT_SECONDARY, font=lbl_font).grid(
            row=4, column=0, sticky="w", padx=12, pady=(6, 10)
        )
        self.cmb_burst_action = _make_option_menu(
            grid,
            values=[ActionType.SINGLE_CLICK.value, ActionType.DOUBLE_CLICK.value],
            width=210,
        )
        self.cmb_burst_action.grid(row=4, column=1, sticky="e", padx=12, pady=(6, 10))

        pos_row = ctk.CTkFrame(f, fg_color=BG_INPUT, border_width=1, border_color=BORDER_SUBTLE, corner_radius=CARD_RADIUS)
        pos_row.pack(fill="x", padx=12, pady=6)
        self.chk_burst_fixed = ctk.CTkCheckBox(
            pos_row,
            text="Cố định tọa độ",
            fg_color=ACCENT_CYAN,
            hover_color=ACCENT_CYAN_HOVER,
            border_color=BORDER_INPUT,
            text_color=TEXT_PRIMARY,
            font=lbl_font,
        )
        self.chk_burst_fixed.pack(side="left", padx=12, pady=9)

        ctk.CTkButton(
            pos_row,
            text="🎯 Pick",
            width=74,
            height=30,
            corner_radius=CARD_RADIUS,
            fg_color=BTN_SURFACE,
            hover_color=BTN_SURFACE_HOVER,
            text_color=ACCENT_CYAN,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            command=self._pick_burst_location,
        ).pack(side="right", padx=(4, 12), pady=8)
        self.ent_burst_y = _make_entry(pos_row, width=68, placeholder_text="Y")
        self.ent_burst_y.pack(side="right", padx=4, pady=8)
        self.ent_burst_x = _make_entry(pos_row, width=68, placeholder_text="X")
        self.ent_burst_x.pack(side="right", padx=4, pady=8)

        ctk.CTkButton(
            f,
            text="⚡ BẮN BURST NGAY BÂY GIỜ",
            height=40,
            corner_radius=CARD_RADIUS,
            fg_color=ACCENT_AMBER,
            hover_color=ACCENT_AMBER_HOVER,
            text_color=BG_MAIN,
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            command=self._fire_burst_now,
        ).pack(fill="x", padx=12, pady=(8, 6))

        # Live Burst Progress Bar
        prog_row = ctk.CTkFrame(f, fg_color="transparent")
        prog_row.pack(fill="x", padx=12, pady=(2, 6))
        self.burst_progress = ctk.CTkProgressBar(
            prog_row,
            height=10,
            corner_radius=6,
            fg_color=BG_INPUT,
            progress_color=ACCENT_AMBER,
        )
        self.burst_progress.set(0.0)
        self.burst_progress.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.lbl_burst_progress = ctk.CTkLabel(
            prog_row,
            text="0 / 0",
            width=66,
            anchor="e",
            text_color=TEXT_MUTED,
            font=ctk.CTkFont(family="Consolas", size=11, weight="bold"),
        )
        self.lbl_burst_progress.pack(side="right")

    def _build_single_tab(self) -> None:
        f = self.tab_single
        lbl_font = ctk.CTkFont(family="Segoe UI", size=12)

        grid = ctk.CTkFrame(f, fg_color=BG_INPUT, border_width=1, border_color=BORDER_SUBTLE, corner_radius=CARD_RADIUS)
        grid.pack(fill="x", padx=12, pady=(10, 8))
        grid.grid_columnconfigure(0, weight=1)
        grid.grid_columnconfigure(1, weight=0)

        ctk.CTkLabel(grid, text="Khoảng nghỉ (ms)", text_color=TEXT_SECONDARY, font=lbl_font).grid(
            row=0, column=0, sticky="w", padx=12, pady=(12, 7)
        )
        self.ent_single_interval = _make_entry(grid, width=210)
        self.ent_single_interval.grid(row=0, column=1, sticky="e", padx=12, pady=(12, 7))

        ctk.CTkLabel(grid, text="Nút chuột", text_color=TEXT_SECONDARY, font=lbl_font).grid(
            row=1, column=0, sticky="w", padx=12, pady=7
        )
        self.cmb_single_btn = _make_option_menu(grid, values=[b.value for b in MouseButton], width=210)
        self.cmb_single_btn.grid(row=1, column=1, sticky="e", padx=12, pady=7)

        ctk.CTkLabel(grid, text="Thao tác", text_color=TEXT_SECONDARY, font=lbl_font).grid(
            row=2, column=0, sticky="w", padx=12, pady=7
        )
        self.cmb_single_action = _make_option_menu(
            grid,
            values=[
                ActionType.SINGLE_CLICK.value,
                ActionType.DOUBLE_CLICK.value,
                ActionType.LONG_PRESS.value,
            ],
            width=210,
        )
        self.cmb_single_action.grid(row=2, column=1, sticky="e", padx=12, pady=7)

        ctk.CTkLabel(grid, text="Giữ Long Press (ms)", text_color=TEXT_SECONDARY, font=lbl_font).grid(
            row=3, column=0, sticky="w", padx=12, pady=(7, 12)
        )
        self.ent_single_hold = _make_entry(grid, width=210)
        self.ent_single_hold.grid(row=3, column=1, sticky="e", padx=12, pady=(7, 12))

        self.var_single_pos = tk.StringVar(value="current")
        pos_frame = ctk.CTkFrame(f, fg_color=BG_INPUT, border_width=1, border_color=BORDER_SUBTLE, corner_radius=CARD_RADIUS)
        pos_frame.pack(fill="x", padx=12, pady=6)

        ctk.CTkRadioButton(
            pos_frame,
            text="Tại vị trí con trỏ hiện tại",
            variable=self.var_single_pos,
            value="current",
            fg_color=ACCENT_CYAN,
            hover_color=ACCENT_CYAN_HOVER,
            border_color=BORDER_INPUT,
            text_color=TEXT_PRIMARY,
            font=lbl_font,
        ).pack(anchor="w", padx=12, pady=(12, 8))

        fixed_row = ctk.CTkFrame(pos_frame, fg_color="transparent")
        fixed_row.pack(fill="x", padx=12, pady=(0, 12))
        ctk.CTkRadioButton(
            fixed_row,
            text="Tọa độ cố định",
            variable=self.var_single_pos,
            value="fixed",
            fg_color=ACCENT_CYAN,
            hover_color=ACCENT_CYAN_HOVER,
            border_color=BORDER_INPUT,
            text_color=TEXT_PRIMARY,
            font=lbl_font,
        ).pack(side="left")

        ctk.CTkButton(
            fixed_row,
            text="🎯 Pick",
            width=82,
            height=30,
            corner_radius=CARD_RADIUS,
            fg_color=BTN_SURFACE,
            hover_color=BTN_SURFACE_HOVER,
            text_color=ACCENT_CYAN,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            command=self._pick_single_location,
        ).pack(side="right", padx=(4, 0))
        self.ent_single_y = _make_entry(fixed_row, width=68, placeholder_text="Y")
        self.ent_single_y.pack(side="right", padx=4)
        self.ent_single_x = _make_entry(fixed_row, width=68, placeholder_text="X")
        self.ent_single_x.pack(side="right", padx=4)

    def _build_multi_tab(self) -> None:
        f = self.tab_multi
        btn_bar = ctk.CTkFrame(f, fg_color="transparent")
        btn_bar.pack(fill="x", padx=8, pady=(8, 4))

        ctk.CTkButton(
            btn_bar,
            text="+ Thêm",
            width=72,
            height=30,
            corner_radius=CARD_RADIUS,
            fg_color=ACCENT_CYAN,
            hover_color=ACCENT_CYAN_HOVER,
            text_color=BG_MAIN,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            command=self._add_target,
        ).pack(side="left", padx=2)
        ctk.CTkButton(
            btn_bar,
            text="🎯 Pick",
            width=72,
            height=30,
            corner_radius=CARD_RADIUS,
            fg_color=BTN_SURFACE,
            hover_color=BTN_SURFACE_HOVER,
            text_color=ACCENT_CYAN,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            command=self._pick_and_add_target,
        ).pack(side="left", padx=2)
        self.btn_record_macro = ctk.CTkButton(
            btn_bar,
            text="🔴 Ghi thao tác (F9)",
            width=142,
            height=30,
            corner_radius=CARD_RADIUS,
            fg_color="#3B1219",
            hover_color=ACCENT_RED,
            border_width=1,
            border_color=ACCENT_RED,
            text_color="#FECACA",
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            command=self._toggle_macro_recording,
        )
        self.btn_record_macro.pack(side="left", padx=3)
        ctk.CTkButton(
            btn_bar,
            text="Sửa",
            width=48,
            height=30,
            corner_radius=CARD_RADIUS,
            fg_color=BTN_SURFACE,
            hover_color=BTN_SURFACE_HOVER,
            text_color=TEXT_PRIMARY,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            command=self._edit_selected_target,
        ).pack(side="left", padx=2)
        ctk.CTkButton(
            btn_bar,
            text="Xóa",
            width=48,
            height=30,
            corner_radius=CARD_RADIUS,
            fg_color=ACCENT_RED,
            hover_color=ACCENT_RED_HOVER,
            text_color="#FFFFFF",
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            command=self._delete_target,
        ).pack(side="left", padx=2)
        ctk.CTkButton(
            btn_bar,
            text="↓",
            width=30,
            height=30,
            corner_radius=CARD_RADIUS,
            fg_color=BTN_SURFACE,
            hover_color=BTN_SURFACE_HOVER,
            command=lambda: self._move_target(1),
        ).pack(side="right", padx=2)
        ctk.CTkButton(
            btn_bar,
            text="↑",
            width=30,
            height=30,
            corner_radius=CARD_RADIUS,
            fg_color=BTN_SURFACE,
            hover_color=BTN_SURFACE_HOVER,
            command=lambda: self._move_target(-1),
        ).pack(side="right", padx=2)

        list_wrap = ctk.CTkFrame(
            f,
            fg_color=BG_INPUT,
            border_width=1,
            border_color=BORDER_SUBTLE,
            corner_radius=CARD_RADIUS,
        )
        list_wrap.pack(fill="both", expand=True, padx=8, pady=(4, 8))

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
        self.lst_targets.bind("<Double-Button-1>", lambda _e: self._edit_selected_target())

        overlay_row = ctk.CTkFrame(f, fg_color="transparent")
        overlay_row.pack(fill="x", padx=8, pady=(0, 6))
        self.sw_target_overlay = ctk.CTkSwitch(
            overlay_row,
            text="Hiển thị tâm ngắm mờ (Click-Through Overlay)",
            progress_color=ACCENT_CYAN,
            fg_color=BTN_SURFACE,
            text_color=TEXT_PRIMARY,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            command=self._sync_target_overlay,
        )
        self.sw_target_overlay.pack(side="left", padx=4)

    def _build_pixel_tab(self) -> None:
        f = self.tab_pixel
        lbl_font = ctk.CTkFont(family="Segoe UI", size=12)

        grid = ctk.CTkFrame(f, fg_color=BG_INPUT, border_width=1, border_color=BORDER_SUBTLE, corner_radius=CARD_RADIUS)
        grid.pack(fill="x", padx=12, pady=(10, 8))
        grid.grid_columnconfigure(0, weight=1)
        grid.grid_columnconfigure(1, weight=0)

        ctk.CTkLabel(grid, text="Tọa độ điểm quét (X, Y)", text_color=TEXT_SECONDARY, font=lbl_font).grid(
            row=0, column=0, sticky="w", padx=12, pady=(10, 6)
        )
        coord_box = ctk.CTkFrame(grid, fg_color="transparent")
        coord_box.grid(row=0, column=1, sticky="e", padx=12, pady=(10, 6))
        self.ent_px_x = _make_entry(coord_box, width=68, placeholder_text="X")
        self.ent_px_x.pack(side="left", padx=(0, 4))
        self.ent_px_y = _make_entry(coord_box, width=68, placeholder_text="Y")
        self.ent_px_y.pack(side="left", padx=(0, 6))
        ctk.CTkButton(
            coord_box,
            text="🎨 Lấy mẫu",
            width=86,
            height=30,
            corner_radius=CARD_RADIUS,
            fg_color=BTN_SURFACE,
            hover_color=BTN_SURFACE_HOVER,
            text_color=ACCENT_CYAN,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            command=self._pick_pixel_sample,
        ).pack(side="left")

        ctk.CTkLabel(grid, text="Màu mục tiêu (RGB / Hex)", text_color=TEXT_SECONDARY, font=lbl_font).grid(
            row=1, column=0, sticky="w", padx=12, pady=6
        )
        color_box = ctk.CTkFrame(grid, fg_color="transparent")
        color_box.grid(row=1, column=1, sticky="e", padx=12, pady=6)
        self.pixel_swatch = ctk.CTkFrame(
            color_box,
            width=28,
            height=28,
            corner_radius=8,
            fg_color=ACCENT_CYAN,
            border_width=1,
            border_color=TEXT_PRIMARY,
        )
        self.pixel_swatch.pack(side="left", padx=(0, 8))
        self.lbl_pixel_rgb = ctk.CTkLabel(
            color_box,
            text="#06B6D4 (6, 182, 212)",
            text_color=TEXT_PRIMARY,
            font=ctk.CTkFont(family="Consolas", size=12, weight="bold"),
        )
        self.lbl_pixel_rgb.pack(side="left")

        ctk.CTkLabel(grid, text="Chế độ kích hoạt", text_color=TEXT_SECONDARY, font=lbl_font).grid(
            row=2, column=0, sticky="w", padx=12, pady=6
        )
        self.cmb_px_mode = _make_option_menu(
            grid,
            values=[
                "Khớp màu mẫu (±RGB)",
                "Màu tại điểm đó thay đổi",
            ],
            width=210,
        )
        self.cmb_px_mode.grid(row=2, column=1, sticky="e", padx=12, pady=6)

        ctk.CTkLabel(grid, text="Sai số màu (±RGB, mặc định 15)", text_color=TEXT_SECONDARY, font=lbl_font).grid(
            row=3, column=0, sticky="w", padx=12, pady=6
        )
        self.ent_px_tol = _make_entry(grid, width=210)
        self.ent_px_tol.grid(row=3, column=1, sticky="e", padx=12, pady=6)

        ctk.CTkLabel(grid, text="Hành động khi kích hoạt", text_color=TEXT_SECONDARY, font=lbl_font).grid(
            row=4, column=0, sticky="w", padx=12, pady=(6, 10)
        )
        self.cmb_px_action = _make_option_menu(
            grid,
            values=["Bắn Burst Click", "Click 1 lần tại điểm quét"],
            width=210,
        )
        self.cmb_px_action.grid(row=4, column=1, sticky="e", padx=12, pady=(6, 10))

        self.btn_pixel_trigger = ctk.CTkButton(
            f,
            text="🎨 BẮT ĐẦU QUÉT MÀU ĐIỂM ẢNH",
            height=42,
            corner_radius=CARD_RADIUS,
            fg_color=ACCENT_CYAN,
            hover_color=ACCENT_CYAN_HOVER,
            text_color=BG_MAIN,
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            command=self._toggle_pixel_trigger,
        )
        self.btn_pixel_trigger.pack(fill="x", padx=12, pady=(8, 6))

        ctk.CTkLabel(
            f,
            text="Sử dụng công nghệ chụp siêu tốc 1x1 pixel (mss) trên luồng riêng — không gây giật game.",
            text_color=TEXT_MUTED,
            font=ctk.CTkFont(family="Segoe UI", size=11),
        ).pack(anchor="w", padx=14, pady=(2, 6))

    def _build_settings_tab(self) -> None:
        f = ctk.CTkScrollableFrame(self.tab_settings, fg_color="transparent")
        f.pack(fill="both", expand=True, padx=2, pady=2)
        lbl_font = ctk.CTkFont(family="Segoe UI", size=12)

        # Countdown Card (0 - 60s)
        cd_box = ctk.CTkFrame(f, fg_color=BG_INPUT, border_width=1, border_color=BORDER_SUBTLE, corner_radius=CARD_RADIUS)
        cd_box.pack(fill="x", padx=8, pady=6)
        cd_row = ctk.CTkFrame(cd_box, fg_color="transparent")
        cd_row.pack(fill="x", padx=12, pady=10)
        ctk.CTkLabel(
            cd_row,
            text="⏳ Đếm ngược trước khi chạy (0–60 giây)",
            text_color=ACCENT_AMBER,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
        ).pack(side="left")
        self.ent_countdown = _make_entry(cd_row, width=90, placeholder_text="0")
        self.ent_countdown.pack(side="right")

        # Stop Condition Card
        stop_box = ctk.CTkFrame(f, fg_color=BG_INPUT, border_width=1, border_color=BORDER_SUBTLE, corner_radius=CARD_RADIUS)
        stop_box.pack(fill="x", padx=8, pady=6)
        ctk.CTkLabel(
            stop_box,
            text="Điều kiện dừng (Single / Multi / Quét màu)",
            text_color=ACCENT_CYAN,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
        ).pack(anchor="w", padx=12, pady=(10, 6))

        self.var_stop_mode = tk.StringVar(value=StopConditionType.INFINITE.value)
        ctk.CTkRadioButton(
            stop_box,
            text="Chạy vô hạn cho đến khi tắt",
            variable=self.var_stop_mode,
            value=StopConditionType.INFINITE.value,
            fg_color=ACCENT_CYAN,
            hover_color=ACCENT_CYAN_HOVER,
            border_color=BORDER_INPUT,
            text_color=TEXT_PRIMARY,
            font=lbl_font,
        ).pack(anchor="w", padx=12, pady=5)

        cyc_row = ctk.CTkFrame(stop_box, fg_color="transparent")
        cyc_row.pack(fill="x", padx=12, pady=5)
        ctk.CTkRadioButton(
            cyc_row,
            text="Dừng sau số chu kỳ",
            variable=self.var_stop_mode,
            value=StopConditionType.CYCLES.value,
            fg_color=ACCENT_CYAN,
            hover_color=ACCENT_CYAN_HOVER,
            border_color=BORDER_INPUT,
            text_color=TEXT_PRIMARY,
            font=lbl_font,
        ).pack(side="left")
        self.ent_stop_cycles = _make_entry(cyc_row, width=100)
        self.ent_stop_cycles.pack(side="right")

        clicks_row = ctk.CTkFrame(stop_box, fg_color="transparent")
        clicks_row.pack(fill="x", padx=12, pady=5)
        ctk.CTkRadioButton(
            clicks_row,
            text="Dừng sau tổng lượt click (Max Clicks)",
            variable=self.var_stop_mode,
            value=StopConditionType.MAX_CLICKS.value,
            fg_color=ACCENT_CYAN,
            hover_color=ACCENT_CYAN_HOVER,
            border_color=BORDER_INPUT,
            text_color=TEXT_PRIMARY,
            font=lbl_font,
        ).pack(side="left")
        self.ent_stop_clicks = _make_entry(clicks_row, width=100)
        self.ent_stop_clicks.pack(side="right")

        dur_row = ctk.CTkFrame(stop_box, fg_color="transparent")
        dur_row.pack(fill="x", padx=12, pady=(5, 12))
        ctk.CTkRadioButton(
            dur_row,
            text="Dừng sau (phút / giây)",
            variable=self.var_stop_mode,
            value=StopConditionType.DURATION.value,
            fg_color=ACCENT_CYAN,
            hover_color=ACCENT_CYAN_HOVER,
            border_color=BORDER_INPUT,
            text_color=TEXT_PRIMARY,
            font=lbl_font,
        ).pack(side="left")
        self.ent_stop_sec = _make_entry(dur_row, width=64, placeholder_text="Giây")
        self.ent_stop_sec.pack(side="right", padx=(6, 0))
        self.ent_stop_min = _make_entry(dur_row, width=64, placeholder_text="Phút")
        self.ent_stop_min.pack(side="right")

        # Window Lock Card
        lock_box = ctk.CTkFrame(f, fg_color=BG_INPUT, border_width=1, border_color=BORDER_SUBTLE, corner_radius=CARD_RADIUS)
        lock_box.pack(fill="x", padx=8, pady=6)
        self.sw_window_lock = ctk.CTkSwitch(
            lock_box,
            text="Khóa cửa sổ đích (Tự tạm dừng khi Alt+Tab)",
            progress_color=ACCENT_CYAN,
            fg_color=BTN_SURFACE,
            text_color=TEXT_PRIMARY,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
        )
        self.sw_window_lock.pack(anchor="w", padx=12, pady=(10, 6))

        lock_row = ctk.CTkFrame(lock_box, fg_color="transparent")
        lock_row.pack(fill="x", padx=12, pady=(2, 12))
        ctk.CTkLabel(lock_row, text="Cửa sổ:", text_color=TEXT_SECONDARY, font=lbl_font).pack(
            side="left", padx=(0, 8)
        )
        self.cmb_window_title = ctk.CTkComboBox(
            lock_row,
            values=[""],
            width=260,
            height=32,
            corner_radius=CARD_RADIUS,
            fg_color=BG_CARD,
            border_color=BORDER_INPUT,
            button_color=BTN_SURFACE,
            button_hover_color=BTN_SURFACE_HOVER,
            dropdown_fg_color=BG_CARD,
            text_color=TEXT_PRIMARY,
        )
        self.cmb_window_title.pack(side="left", fill="x", expand=True, padx=4)
        ctk.CTkButton(
            lock_row,
            text="🔄",
            width=36,
            height=32,
            corner_radius=CARD_RADIUS,
            fg_color=BTN_SURFACE,
            hover_color=BTN_SURFACE_HOVER,
            command=self._refresh_window_list,
        ).pack(side="left", padx=(4, 0))

        # Anti-Detection Card
        anti_box = ctk.CTkFrame(f, fg_color=BG_INPUT, border_width=1, border_color=BORDER_SUBTLE, corner_radius=CARD_RADIUS)
        anti_box.pack(fill="x", padx=8, pady=6)
        self.sw_anti = ctk.CTkSwitch(
            anti_box,
            text="Anti-Detection (Ngẫu nhiên hóa)",
            progress_color=ACCENT_CYAN,
            fg_color=BTN_SURFACE,
            text_color=TEXT_PRIMARY,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
        )
        self.sw_anti.pack(anchor="w", padx=12, pady=(10, 6))

        anti_row = ctk.CTkFrame(anti_box, fg_color="transparent")
        anti_row.pack(fill="x", padx=12, pady=(2, 12))
        ctk.CTkLabel(anti_row, text="Lệch thời gian (±ms)", text_color=TEXT_SECONDARY, font=lbl_font).pack(
            side="left"
        )
        self.ent_jitter_ms = _make_entry(anti_row, width=72)
        self.ent_jitter_ms.pack(side="left", padx=(8, 16))
        self.ent_jitter_px = _make_entry(anti_row, width=72)
        self.ent_jitter_px.pack(side="right")
        ctk.CTkLabel(anti_row, text="Tọa độ (±px)", text_color=TEXT_SECONDARY, font=lbl_font).pack(
            side="right", padx=(0, 8)
        )

        # Preset Save / Load Card
        preset_box = ctk.CTkFrame(f, fg_color=BG_INPUT, border_width=1, border_color=BORDER_SUBTLE, corner_radius=CARD_RADIUS)
        preset_box.pack(fill="x", padx=8, pady=6)
        ctk.CTkLabel(
            preset_box,
            text="Kịch bản Preset (JSON)",
            text_color=ACCENT_CYAN,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
        ).pack(anchor="w", padx=12, pady=(10, 6))
        p_row = ctk.CTkFrame(preset_box, fg_color="transparent")
        p_row.pack(fill="x", padx=12, pady=(2, 12))
        ctk.CTkButton(
            p_row,
            text="💾 Lưu Preset JSON",
            height=34,
            corner_radius=CARD_RADIUS,
            fg_color=BTN_SURFACE,
            hover_color=BTN_SURFACE_HOVER,
            text_color=TEXT_PRIMARY,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            command=self._save_preset,
        ).pack(side="left", expand=True, fill="x", padx=(0, 6))
        ctk.CTkButton(
            p_row,
            text="📂 Tải Preset JSON",
            height=34,
            corner_radius=CARD_RADIUS,
            fg_color=BTN_SURFACE,
            hover_color=BTN_SURFACE_HOVER,
            text_color=TEXT_PRIMARY,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            command=self._load_preset,
        ).pack(side="left", expand=True, fill="x", padx=(6, 0))

    # ------------------------------------------------------------ Config Sync
    def _set_burst_count(self, val: int) -> None:
        self.ent_burst_count.delete(0, "end")
        self.ent_burst_count.insert(0, str(val))

    def _current_tab_mode(self) -> str:
        tab = self.tabs.get()
        if tab == "Burst Click":
            return ClickMode.BURST.value
        if tab == "Single":
            return ClickMode.SINGLE.value
        if tab == "Multi-Target":
            return ClickMode.MULTI.value
        return self.config_data.active_mode

    def _collect_config_from_ui(self) -> AppConfig:
        cfg = self.config_data
        cfg.active_mode = self._current_tab_mode()
        cfg.hotkey = self._hotkey_value
        cfg.burst_hotkey = self._burst_hotkey_value
        cfg.always_on_top = bool(self.sw_topmost.get())
        cfg.show_target_overlay = bool(self.sw_target_overlay.get())
        cfg.countdown_seconds = int(self.ent_countdown.get() or 0)

        # Burst
        cfg.burst.count = int(self.ent_burst_count.get() or 50)
        cfg.burst.delay_ms = int(self.ent_burst_delay.get() or 0)
        cfg.burst.trigger_mode = (
            BurstTriggerMode.HOLD_TO_AUTO.value
            if "Hold" in self.cmb_burst_trigger.get()
            else BurstTriggerMode.PRESS_AND_BURST.value
        )
        cfg.burst.button = self.cmb_burst_btn.get()
        cfg.burst.action = self.cmb_burst_action.get()
        cfg.burst.use_fixed_pos = bool(self.chk_burst_fixed.get())
        cfg.burst.fixed_x = int(self.ent_burst_x.get() or 0)
        cfg.burst.fixed_y = int(self.ent_burst_y.get() or 0)

        # Single
        cfg.single.interval_ms = int(self.ent_single_interval.get() or 50)
        cfg.single.button = self.cmb_single_btn.get()
        cfg.single.action = self.cmb_single_action.get()
        cfg.single.hold_ms = int(self.ent_single_hold.get() or 200)
        cfg.single.use_current_pos = self.var_single_pos.get() == "current"
        cfg.single.x = int(self.ent_single_x.get() or 0)
        cfg.single.y = int(self.ent_single_y.get() or 0)

        # Pixel Trigger
        cfg.pixel_trigger.x = int(self.ent_px_x.get() or 500)
        cfg.pixel_trigger.y = int(self.ent_px_y.get() or 500)
        cfg.pixel_trigger.tolerance = int(self.ent_px_tol.get() or 15)
        cfg.pixel_trigger.mode = (
            PixelTriggerMode.COLOR_CHANGED.value
            if "thay đổi" in self.cmb_px_mode.get()
            else PixelTriggerMode.MATCH_COLOR.value
        )
        cfg.pixel_trigger.action_mode = (
            "burst" if "Burst" in self.cmb_px_action.get() else "click"
        )

        # Stop Condition
        cfg.stop_condition.mode = self.var_stop_mode.get()
        cfg.stop_condition.max_cycles = int(self.ent_stop_cycles.get() or 100)
        cfg.stop_condition.max_clicks = int(self.ent_stop_clicks.get() or 500)
        mins = int(self.ent_stop_min.get() or 0)
        secs = int(self.ent_stop_sec.get() or 0)
        cfg.stop_condition.duration_seconds = max(1, mins * 60 + secs)

        # Window Lock
        cfg.window_lock.enabled = bool(self.sw_window_lock.get())
        cfg.window_lock.window_title = self.cmb_window_title.get().strip()

        # Anti-Detection
        cfg.anti_detection.enabled = bool(self.sw_anti.get())
        cfg.anti_detection.time_jitter_ms = int(self.ent_jitter_ms.get() or 0)
        cfg.anti_detection.pos_jitter_px = int(self.ent_jitter_px.get() or 0)

        return cfg.normalize()

    def _apply_config_to_ui(self) -> None:
        cfg = self.config_data
        self._hotkey_value = cfg.hotkey or "F6"
        self._burst_hotkey_value = cfg.burst_hotkey or ""
        self._refresh_bind_buttons()
        if cfg.always_on_top:
            self.sw_topmost.select()
        else:
            self.sw_topmost.deselect()
        self._toggle_topmost()

        self._set_entry(self.ent_countdown, str(cfg.countdown_seconds))

        # Burst
        self._set_entry(self.ent_burst_count, str(cfg.burst.count))
        self._set_entry(self.ent_burst_delay, str(cfg.burst.delay_ms))
        self.cmb_burst_trigger.set(
            "Hold to Auto (Giữ chạy, thả dừng)"
            if cfg.burst.trigger_mode == BurstTriggerMode.HOLD_TO_AUTO.value
            else "Press & Burst (Bấm 1 lần -> xả N)"
        )
        self.cmb_burst_btn.set(cfg.burst.button)
        self.cmb_burst_action.set(cfg.burst.action)
        if cfg.burst.use_fixed_pos:
            self.chk_burst_fixed.select()
        else:
            self.chk_burst_fixed.deselect()
        self._set_entry(self.ent_burst_x, str(cfg.burst.fixed_x))
        self._set_entry(self.ent_burst_y, str(cfg.burst.fixed_y))

        # Single
        self._set_entry(self.ent_single_interval, str(cfg.single.interval_ms))
        self.cmb_single_btn.set(cfg.single.button)
        self.cmb_single_action.set(cfg.single.action)
        self._set_entry(self.ent_single_hold, str(cfg.single.hold_ms))
        self.var_single_pos.set("current" if cfg.single.use_current_pos else "fixed")
        self._set_entry(self.ent_single_x, str(cfg.single.x))
        self._set_entry(self.ent_single_y, str(cfg.single.y))

        # Pixel Trigger
        px = cfg.pixel_trigger
        self._set_entry(self.ent_px_x, str(px.x))
        self._set_entry(self.ent_px_y, str(px.y))
        self._set_entry(self.ent_px_tol, str(px.tolerance))
        self.cmb_px_mode.set(
            "Màu tại điểm đó thay đổi"
            if px.mode == PixelTriggerMode.COLOR_CHANGED.value
            else "Khớp màu mẫu (±RGB)"
        )
        self.cmb_px_action.set(
            "Bắn Burst Click" if px.action_mode == "burst" else "Click 1 lần tại điểm quét"
        )
        self._update_pixel_preview(px.target_r, px.target_g, px.target_b)

        # Stop
        self.var_stop_mode.set(cfg.stop_condition.mode)
        self._set_entry(self.ent_stop_cycles, str(cfg.stop_condition.max_cycles))
        self._set_entry(self.ent_stop_clicks, str(cfg.stop_condition.max_clicks))
        mins, secs = divmod(cfg.stop_condition.duration_seconds, 60)
        self._set_entry(self.ent_stop_min, str(mins))
        self._set_entry(self.ent_stop_sec, str(secs))

        # Window Lock
        if cfg.window_lock.enabled:
            self.sw_window_lock.select()
        else:
            self.sw_window_lock.deselect()
        self.cmb_window_title.set(cfg.window_lock.window_title)

        # Anti-Detection
        if cfg.anti_detection.enabled:
            self.sw_anti.select()
        else:
            self.sw_anti.deselect()
        self._set_entry(self.ent_jitter_ms, str(cfg.anti_detection.time_jitter_ms))
        self._set_entry(self.ent_jitter_px, str(cfg.anti_detection.pos_jitter_px))

        if cfg.show_target_overlay:
            self.sw_target_overlay.select()
        else:
            self.sw_target_overlay.deselect()

        self._refresh_target_list()
        self._update_start_button_label()

    def _update_pixel_preview(self, r: int, g: int, b: int) -> None:
        hex_code = f"#{r:02X}{g:02X}{b:02X}"
        self.pixel_swatch.configure(fg_color=hex_code)
        self.lbl_pixel_rgb.configure(text=f"{hex_code} ({r}, {g}, {b})")

    @staticmethod
    def _set_entry(entry: ctk.CTkEntry, text: str) -> None:
        entry.delete(0, "end")
        entry.insert(0, text)

    # ------------------------------------------------------------ Macro Recorder & Pixel Trigger
    def _toggle_macro_recording(self) -> None:
        if self.macro_recorder.is_recording:
            self.macro_recorder.stop()
            return
        if self.engine.is_running:
            self.engine.stop()
        self.macro_recorder.start()
        self.btn_record_macro.configure(
            text="⏹ Dừng ghi (F9)",
            fg_color=ACCENT_RED,
            text_color="#FFFFFF",
        )
        self.lbl_status.configure(
            text="● 🔴 Đang ghi thao tác (Click / Kéo thả / Phím)... Nhấn F9 để dừng",
            text_color=ACCENT_RED,
        )

    def _on_macro_step_recorded(self, _step: TargetPoint, count: int) -> None:
        self.after(
            0,
            lambda c=count: self.lbl_status.configure(
                text=f"● 🔴 Đang ghi... Đã ghi {c} bước (Nhấn F9 để dừng)",
                text_color=ACCENT_RED,
            ),
        )

    def _on_macro_recording_stopped(self, recorded: List[TargetPoint]) -> None:
        def _finish() -> None:
            self.btn_record_macro.configure(
                text="🔴 Ghi thao tác (F9)",
                fg_color="#3B1219",
                text_color="#FECACA",
            )
            if recorded:
                self.config_data.targets.extend(recorded)
                self._refresh_target_list()
                self.tabs.set("Multi-Target")
                self.lbl_status.configure(
                    text=f"● Đã ghi {len(recorded)} bước vào Multi-Target!",
                    text_color=ACCENT_GREEN,
                )
            else:
                self.lbl_status.configure(text="● Đã dừng ghi (0 bước)", text_color=ACCENT_CYAN)

        self.after(0, _finish)

    def _pick_pixel_sample(self) -> None:
        self.lbl_status.configure(text="● Click chuột trái vào điểm cần quét màu...", text_color=ACCENT_AMBER)

        def _cb(x: int, y: int) -> None:
            rgb = self.pixel_scanner.grab_pixel(x, y)

            def _finish() -> None:
                self._set_entry(self.ent_px_x, str(x))
                self._set_entry(self.ent_px_y, str(y))
                if rgb is not None:
                    r, g, b = rgb
                    self.config_data.pixel_trigger.target_r = r
                    self.config_data.pixel_trigger.target_g = g
                    self.config_data.pixel_trigger.target_b = b
                    self._update_pixel_preview(r, g, b)
                    self.lbl_status.configure(
                        text=f"● Đã lấy mẫu màu ({x}, {y}) = RGB({r},{g},{b})",
                        text_color=ACCENT_CYAN,
                    )
                else:
                    self.lbl_status.configure(
                        text=f"● Đã chọn tọa độ ({x}, {y}) (chưa đọc được pixel)",
                        text_color=ACCENT_AMBER,
                    )

            self.after(0, _finish)

        self._request_pick_location(_cb)

    def _toggle_pixel_trigger(self) -> None:
        if self.engine.is_running:
            self.engine.stop()
            return
        try:
            cfg = self._collect_config_from_ui()
        except ValueError:
            messagebox.showerror("Lỗi", "Thông số quét màu không hợp lệ.")
            return
        self.engine.start_pixel_trigger(cfg)

    # ------------------------------------------------------------ Target CRUD
    def _refresh_target_list(self) -> None:
        self.lst_targets.delete(0, "end")
        for idx, t in enumerate(self.config_data.targets, start=1):
            tag = f" [{t.label}]" if t.label else ""
            if t.action == ActionType.SWIPE.value:
                detail = f"({t.x},{t.y}) -> ({t.swipe_end_x},{t.swipe_end_y})"
            elif t.action == ActionType.KEY_PRESS.value:
                detail = f"KEY[{t.key_name}]"
            elif t.action == ActionType.SCROLL_UP.value:
                detail = f"({t.x},{t.y}) SCROLL ↑{t.scroll_amount}"
            elif t.action == ActionType.SCROLL_DOWN.value:
                detail = f"({t.x},{t.y}) SCROLL ↓{t.scroll_amount}"
            else:
                detail = f"({t.x},{t.y})"
            self.lst_targets.insert(
                "end",
                f" #{idx}{tag} {detail} | {t.action} | {t.button} | {t.delay_ms}ms | x{t.repeats}",
            )
        self._sync_target_overlay()

    def _sync_target_overlay(self) -> None:
        show = (
            hasattr(self, "sw_target_overlay")
            and bool(self.sw_target_overlay.get())
            and self.tabs.get() == "Multi-Target"
        )
        self.overlay_mgr.sync(
            self.config_data.targets,
            visible=show,
            running=self.engine.is_running,
        )
        self._sync_mini_bar()

    def _add_target(self) -> None:
        def _on_save(pt: TargetPoint) -> None:
            self.config_data.targets.append(pt)
            self._refresh_target_list()

        TargetEditorDialog(self, None, _on_save, self._request_pick_location)

    def _pick_and_add_target(self) -> None:
        self.lbl_status.configure(text="● Click vào bất kỳ vị trí nào trên màn hình để thêm điểm...")

        def _cb(x: int, y: int) -> None:
            def _finish() -> None:
                self.config_data.targets.append(TargetPoint(x=x, y=y))
                self._refresh_target_list()
                self.lbl_status.configure(text=f"● Đã thêm điểm ({x}, {y})")

            self.after(0, _finish)

        self._request_pick_location(_cb)

    def _edit_selected_target(self) -> None:
        sel = self.lst_targets.curselection()
        if not sel:
            return
        idx = sel[0]

        def _on_save(pt: TargetPoint) -> None:
            self.config_data.targets[idx] = pt
            self._refresh_target_list()

        TargetEditorDialog(self, self.config_data.targets[idx], _on_save, self._request_pick_location)

    def _delete_target(self) -> None:
        sel = self.lst_targets.curselection()
        if not sel:
            return
        del self.config_data.targets[sel[0]]
        self._refresh_target_list()

    def _move_target(self, delta: int) -> None:
        sel = self.lst_targets.curselection()
        if not sel:
            return
        idx = sel[0]
        new_idx = idx + delta
        if 0 <= new_idx < len(self.config_data.targets):
            items = self.config_data.targets
            items[idx], items[new_idx] = items[new_idx], items[idx]
            self._refresh_target_list()
            self.lst_targets.selection_set(new_idx)

    # ------------------------------------------------------------ Pick Location
    def _request_pick_location(self, callback) -> None:
        self.hotkeys.request_pick_location(callback)

    def _pick_single_location(self) -> None:
        self.lbl_status.configure(text="● Click chuột trái vào vị trí cần lấy tọa độ...")

        def _cb(x: int, y: int) -> None:
            def _finish() -> None:
                self.var_single_pos.set("fixed")
                self._set_entry(self.ent_single_x, str(x))
                self._set_entry(self.ent_single_y, str(y))
                self.lbl_status.configure(text=f"● Đã chọn tọa độ ({x}, {y})")

            self.after(0, _finish)

        self._request_pick_location(_cb)

    def _pick_burst_location(self) -> None:
        self.lbl_status.configure(text="● Click chuột trái vào vị trí cần Burst...")

        def _cb(x: int, y: int) -> None:
            def _finish() -> None:
                self.chk_burst_fixed.select()
                self._set_entry(self.ent_burst_x, str(x))
                self._set_entry(self.ent_burst_y, str(y))
                self.lbl_status.configure(text=f"● Đã chọn tọa độ Burst ({x}, {y})")

            self.after(0, _finish)

        self._request_pick_location(_cb)

    # ------------------------------------------------------------ Engine & Hotkeys
    def _refresh_bind_buttons(self) -> None:
        self.btn_hotkey.configure(
            text=f"[ {format_binding_label(self._hotkey_value)} ]",
            fg_color=self._bind_default_color,
            text_color=ACCENT_CYAN,
        )
        self.btn_burst_hotkey.configure(
            text=f"[ {format_binding_label(self._burst_hotkey_value)} ]",
            fg_color=self._bind_default_color,
            text_color=ACCENT_AMBER,
        )
        self._update_start_button_label()

    def _begin_bind(self, target: str) -> None:
        if self.engine.is_running:
            self.engine.stop()
        self._binding_target = target
        btn = self.btn_hotkey if target == "main" else self.btn_burst_hotkey
        btn.configure(text="Nhấn phím...", fg_color=ACCENT_AMBER, text_color=BG_MAIN)
        self.hotkeys.request_bind(lambda name, t=target: self.after(0, lambda: self._finish_bind(t, name)))

    def _finish_bind(self, target: str, name: str) -> None:
        self._binding_target = None
        if target == "main":
            self._hotkey_value = name
            self.config_data.hotkey = name
            self.hotkeys.set_hotkey(name)
        else:
            self._burst_hotkey_value = name
            self.config_data.burst_hotkey = name
            self.hotkeys.set_burst_hotkey(name)
        self._refresh_bind_buttons()
        try:
            cfg = self._collect_config_from_ui()
            self.config_data = cfg
            self.profile_mgr.save_profile(self.profile_mgr.get_active_name(), cfg)
        except Exception:
            pass

    def _on_hotkey_press(self) -> None:
        self.after(0, self._handle_hotkey_press_ui)

    def _on_hotkey_release(self) -> None:
        self.after(0, self._handle_hotkey_release_ui)

    def _handle_hotkey_press_ui(self) -> None:
        try:
            cfg = self._collect_config_from_ui()
        except ValueError:
            self.lbl_status.configure(text="● Lỗi: thông số nhập không hợp lệ", text_color=ACCENT_RED)
            return

        if self.tabs.get() == "🎨 Quét màu":
            self._toggle_pixel_trigger()
            return

        if cfg.active_mode == ClickMode.BURST.value:
            if cfg.burst.trigger_mode == BurstTriggerMode.HOLD_TO_AUTO.value:
                self.engine.start_hold_burst(cfg)
            else:
                if self.engine.is_running:
                    self.engine.stop()
                else:
                    self.engine.trigger_burst(cfg)
        else:
            if self.engine.is_running:
                self.engine.stop()
            else:
                self.engine.start(cfg)

    def _handle_hotkey_release_ui(self) -> None:
        if (
            self.config_data.active_mode == ClickMode.BURST.value
            and self.config_data.burst.trigger_mode == BurstTriggerMode.HOLD_TO_AUTO.value
            and self.engine.is_running
        ):
            self.engine.stop()

    def _fire_burst_now(self) -> None:
        try:
            cfg = self._collect_config_from_ui()
        except ValueError:
            messagebox.showerror("Lỗi", "Kiểm tra lại số lượng Burst và độ trễ (ms).")
            return
        self.engine.trigger_burst(cfg)

    def _toggle_start_stop(self) -> None:
        if self.engine.is_running:
            self.engine.stop()
            return
        try:
            cfg = self._collect_config_from_ui()
        except ValueError:
            messagebox.showerror("Lỗi", "Thông số nhập không hợp lệ.")
            return
        if self.tabs.get() == "🎨 Quét màu":
            self.engine.start_pixel_trigger(cfg)
        else:
            self.engine.start(cfg)

    def _on_engine_state(self, running: bool, status_text: str) -> None:
        def _update() -> None:
            self.lbl_status.configure(
                text=f"● {status_text}",
                text_color=ACCENT_GREEN if running else ACCENT_CYAN,
            )
            self._update_start_button_label(running)
            if hasattr(self, "btn_pixel_trigger"):
                self.btn_pixel_trigger.configure(
                    text="■ DỪNG QUÉT MÀU" if running else "🎨 BẮT ĐẦU QUÉT MÀU ĐIỂM ẢNH",
                    fg_color=ACCENT_RED if running else ACCENT_CYAN,
                    hover_color=ACCENT_RED_HOVER if running else ACCENT_CYAN_HOVER,
                    text_color="#FFFFFF" if running else BG_MAIN,
                )
            self._sync_target_overlay()

        self.after(0, _update)

    def _on_engine_stats(self, clicks: int, cycles: int) -> None:
        self.after(0, lambda: self.lbl_stats.configure(text=f"Clicks: {clicks}  |  Chu kỳ: {cycles}"))

    def _on_burst_progress(self, current: int, total: int) -> None:
        ratio = max(0.0, min(1.0, current / max(1, total)))

        def _update() -> None:
            self.burst_progress.set(ratio)
            self.lbl_burst_progress.configure(text=f"{current} / {total}")

        self.after(0, _update)

    def _on_countdown_tick(self, seconds_left: int) -> None:
        self.after(0, lambda s=seconds_left: self.countdown_overlay.show_number(s))

    def _update_start_button_label(self, running: Optional[bool] = None) -> None:
        is_run = self.engine.is_running if running is None else running
        hk = format_binding_label(self._hotkey_value)
        if is_run:
            self.btn_start_stop.configure(
                text=f"■ DỪNG ({hk})",
                fg_color=ACCENT_RED,
                hover_color=ACCENT_RED_HOVER,
                text_color="#FFFFFF",
            )
        else:
            self.btn_start_stop.configure(
                text=f"▶ BẮT ĐẦU ({hk})",
                fg_color=ACCENT_CYAN,
                hover_color=ACCENT_CYAN_HOVER,
                text_color=BG_MAIN,
            )

    # ------------------------------------------------------------ Updater, Profiles & Window Lock
    def _check_for_updates(self, silent: bool = True) -> None:
        def _worker() -> None:
            try:
                info = check_latest_release(APP_VERSION)
            except Exception as exc:
                if not silent:
                    self.after(
                        0,
                        lambda e=exc: messagebox.showwarning(
                            "Kiểm tra cập nhật", f"Không thể kiểm tra bản mới: {e}"
                        ),
                    )
                return

            def _apply() -> None:
                if info["has_update"] and (info.get("html_url") or info.get("download_url")):
                    self._pending_update = info
                    self.lbl_update_msg.configure(text=f"🎉 Có bản mới {info['tag_name']}!")
                    self.btn_update_now.configure(state="normal", text="Mở trang tải")
                    if not self.update_banner.winfo_manager():
                        self.update_banner.pack(fill="x", padx=14, pady=4, after=self.top_bar)
                elif not silent:
                    messagebox.showinfo(
                        "Kiểm tra cập nhật", f"Bạn đang dùng phiên bản mới nhất (v{APP_VERSION})."
                    )

            self.after(0, _apply)

        threading.Thread(target=_worker, daemon=True, name="AutoClick-UpdateCheck").start()

    def _start_update_download(self) -> None:
        if not self._pending_update:
            return
        url = self._pending_update.get("html_url") or self._pending_update.get("download_url") or ""
        try:
            open_release_page(url)
            tag = self._pending_update.get("tag_name", "")
            self.lbl_update_msg.configure(text=f"🌐 Đã mở trang tải {tag} trên trình duyệt!")
        except Exception as exc:
            messagebox.showerror("Lỗi cập nhật", f"Không thể mở trình duyệt: {exc}")

    def _refresh_profile_selector(self) -> None:
        names = self.profile_mgr.list_names()
        self.cmb_profile.configure(values=names)
        self.cmb_profile.set(self.profile_mgr.get_active_name())
        self._sync_mini_bar()

    def _on_profile_selected(self, name: str) -> None:
        try:
            self.config_data = self.profile_mgr.switch_to(name)
            self._apply_config_to_ui()
            self.hotkeys.set_hotkey(self.config_data.hotkey)
            self.hotkeys.set_burst_hotkey(self.config_data.burst_hotkey)
            self._sync_mini_bar()
            self.lbl_status.configure(text=f"● Đã chuyển sang profile: {name}")
        except Exception as exc:
            messagebox.showerror("Lỗi Profile", str(exc))

    def _switch_profile_by_index(self, index: int) -> None:
        res = self.profile_mgr.switch_by_index(index)
        if res is None:
            return
        name, cfg = res
        self.config_data = cfg
        self._refresh_profile_selector()
        self._apply_config_to_ui()
        self.hotkeys.set_hotkey(self.config_data.hotkey)
        self.hotkeys.set_burst_hotkey(self.config_data.burst_hotkey)
        self.lbl_status.configure(text=f"● Profile #{index + 1}: {name}")

    def _save_current_profile(self) -> None:
        try:
            cfg = self._collect_config_from_ui()
        except ValueError:
            messagebox.showerror("Lỗi", "Thông số nhập không hợp lệ.")
            return
        name = self.profile_mgr.get_active_name()
        self.profile_mgr.save_profile(name, cfg)
        self.lbl_status.configure(text=f"● Đã lưu profile: {name}")

    def _create_new_profile(self) -> None:
        dlg = ctk.CTkInputDialog(text="Nhập tên profile mới:", title="Tạo Profile mới")
        name = (dlg.get_input() or "").strip()
        if not name:
            return
        try:
            cfg = self._collect_config_from_ui()
            self.profile_mgr.create_profile(name, cfg)
            self._refresh_profile_selector()
            self.lbl_status.configure(text=f"● Đã tạo profile: {name}")
        except Exception as exc:
            messagebox.showerror("Lỗi Profile", str(exc))

    def _rename_current_profile(self) -> None:
        old_name = self.profile_mgr.get_active_name()
        dlg = ctk.CTkInputDialog(text=f"Đổi tên profile '{old_name}' thành:", title="Đổi tên Profile")
        new_name = (dlg.get_input() or "").strip()
        if not new_name:
            return
        try:
            self.profile_mgr.rename_profile(old_name, new_name)
            self._refresh_profile_selector()
            self.lbl_status.configure(text=f"● Đã đổi tên thành: {new_name}")
        except Exception as exc:
            messagebox.showerror("Lỗi Profile", str(exc))

    def _delete_current_profile(self) -> None:
        cur = self.profile_mgr.get_active_name()
        try:
            next_name = self.profile_mgr.delete_profile(cur)
            self.config_data = self.profile_mgr.get_active_config()
            self._refresh_profile_selector()
            self._apply_config_to_ui()
            self.hotkeys.set_hotkey(self.config_data.hotkey)
            self.hotkeys.set_burst_hotkey(self.config_data.burst_hotkey)
            self.lbl_status.configure(text=f"● Đã xóa '{cur}', đang dùng '{next_name}'")
        except Exception as exc:
            messagebox.showwarning("Profile", str(exc))

    def _refresh_window_list(self) -> None:
        getter = getattr(self.engine.backend, "list_open_window_titles", None)
        titles = getter() if getter else []
        values = [""] + titles if titles else [self.cmb_window_title.get()]
        self.cmb_window_title.configure(values=values)
        self.lbl_status.configure(text=f"● Tìm thấy {len(titles)} cửa sổ đang mở")

    # ------------------------------------------------------------ Presets & Tray
    def _save_preset(self) -> None:
        try:
            cfg = self._collect_config_from_ui()
        except ValueError:
            messagebox.showerror("Lỗi", "Thông số nhập không hợp lệ.")
            return
        path = filedialog.asksaveasfilename(
            title="Lưu Preset JSON",
            defaultextension=".json",
            filetypes=[("JSON Preset", "*.json")],
        )
        if path:
            cfg.save_json(path)
            self.lbl_status.configure(text=f"● Đã lưu preset: {path}")

    def _load_preset(self) -> None:
        path = filedialog.askopenfilename(
            title="Tải Preset JSON",
            filetypes=[("JSON Preset", "*.json")],
        )
        if not path:
            return
        try:
            self.config_data = AppConfig.load_json(path)
            self._apply_config_to_ui()
            self.hotkeys.set_hotkey(self.config_data.hotkey)
            self.hotkeys.set_burst_hotkey(self.config_data.burst_hotkey)
            self.lbl_status.configure(text=f"● Đã tải preset: {path}")
        except Exception as exc:
            messagebox.showerror("Lỗi tải Preset", str(exc))

    def _toggle_topmost(self) -> None:
        self.attributes("-topmost", bool(self.sw_topmost.get()))

    def _enter_mini_bar(self) -> None:
        if self.mini_bar is None:
            self.mini_bar = MiniFloatingBar(
                self,
                on_toggle_start=self._toggle_start_stop,
                on_fire_burst=self._fire_burst_now,
                on_expand=self._exit_mini_bar,
                on_select_profile_name=self._on_profile_selected,
                on_toggle_overlay=self._toggle_overlay_from_mini,
                on_select_profile=self._switch_profile_by_index,
                profile_names=self.profile_mgr.list_names(),
                active_profile_name=self.profile_mgr.get_active_name(),
            )
        self._sync_mini_bar()
        self.withdraw()
        self.mini_bar.deiconify()
        self.mini_bar.lift()

    def _exit_mini_bar(self) -> None:
        if self.mini_bar is not None:
            self.mini_bar.withdraw()
        self.deiconify()
        self.lift()

    def _toggle_overlay_from_mini(self) -> None:
        if self.sw_target_overlay.get():
            self.sw_target_overlay.deselect()
        else:
            self.sw_target_overlay.select()
        self._sync_target_overlay()

    def _sync_mini_bar(self) -> None:
        if self.mini_bar is None:
            return
        try:
            count = int(self.ent_burst_count.get() or self.config_data.burst.count)
        except ValueError:
            count = self.config_data.burst.count
        self.mini_bar.update_state(
            running=self.engine.is_running,
            burst_count=count,
            overlay_on=bool(self.sw_target_overlay.get()),
            active_profile_idx=self.profile_mgr.get_active_index(),
            profile_names=self.profile_mgr.list_names(),
            active_profile_name=self.profile_mgr.get_active_name(),
        )

    def _minimize_to_tray(self) -> None:
        if pystray is None or Image is None:
            self.iconify()
            return
        self.withdraw()
        menu = pystray.Menu(
            pystray.MenuItem("Mở AutoClicker Pro", self._restore_from_tray, default=True),
            pystray.MenuItem("Dừng AutoClick", lambda _icon, _item: self.engine.stop()),
            pystray.MenuItem("Thoát", self._quit_from_tray),
        )
        self.tray_icon = pystray.Icon("AutoClickerPro", _load_tray_icon_image(), f"AutoClicker Pro v{APP_VERSION}", menu)
        self._tray_thread = threading.Thread(target=self.tray_icon.run, daemon=True)
        self._tray_thread.start()

    def _restore_from_tray(self, _icon=None, _item=None) -> None:
        if self.tray_icon:
            self.tray_icon.stop()
            self.tray_icon = None
        self.after(0, lambda: (self.deiconify(), self.lift()))

    def _quit_from_tray(self, _icon=None, _item=None) -> None:
        if self.tray_icon:
            self.tray_icon.stop()
            self.tray_icon = None
        self.after(0, self._on_close)

    def _on_close(self) -> None:
        if self.macro_recorder.is_recording:
            self.macro_recorder.stop()
        self.engine.stop()
        self.overlay_mgr.clear()
        self.countdown_overlay.hide()
        if self.mini_bar is not None:
            try:
                self.mini_bar.destroy()
            except Exception:
                pass
        self.hotkeys.stop()
        if self.tray_icon:
            try:
                self.tray_icon.stop()
            except Exception:
                pass
        self.destroy()
