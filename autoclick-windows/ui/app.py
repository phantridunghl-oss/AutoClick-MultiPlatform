from __future__ import annotations

import threading
import tkinter as tk
from tkinter import filedialog, messagebox
from typing import Optional

import customtkinter as ctk

try:
    import pystray
    from PIL import Image, ImageDraw
except Exception:  # pragma: no cover
    pystray = None
    Image = None
    ImageDraw = None

from core.engine import ClickEngine
from core.profiles import ProfileManager
from core.updater import APP_VERSION, check_latest_release, download_and_launch_update
from ui.mini_bar import MiniFloatingBar
from ui.overlay import TargetOverlayManager
from core.hotkey_manager import HotkeyManager, format_binding_label
from core.models import (
    ActionType,
    AppConfig,
    BurstTriggerMode,
    ClickMode,
    MouseButton,
    StopConditionType,
    TargetPoint,
)

ctk.set_appearance_mode("Dark")
ctk.set_default_color_theme("blue")


def _create_tray_icon_image():
    img = Image.new("RGBA", (64, 64), (15, 23, 42, 255))
    draw = ImageDraw.Draw(img)
    draw.ellipse((8, 8, 56, 56), outline=(56, 189, 248, 255), width=4)
    draw.ellipse((24, 24, 40, 40), fill=(56, 189, 248, 255))
    return img


class TargetEditorDialog(ctk.CTkToplevel):
    """Dialog to create or edit a Multi-Target point."""

    def __init__(
        self,
        parent: "AutoClickerApp",
        point: Optional[TargetPoint],
        on_save,
        on_pick_request,
    ) -> None:
        super().__init__(parent)
        self.title("Chỉnh sửa điểm mục tiêu" if point else "Thêm điểm mục tiêu")
        self.geometry("400x540")
        self.resizable(False, False)
        self.attributes("-topmost", True)
        self.grab_set()

        self.on_save = on_save
        self.on_pick_request = on_pick_request
        p = point or TargetPoint()

        frame = ctk.CTkScrollableFrame(self)
        frame.pack(fill="both", expand=True, padx=12, pady=12)

        # Label
        ctk.CTkLabel(frame, text="Tên ghi chú (tùy chọn):").grid(row=0, column=0, sticky="w", pady=4)
        self.ent_label = ctk.CTkEntry(frame, width=180)
        self.ent_label.insert(0, p.label)
        self.ent_label.grid(row=0, column=1, columnspan=2, sticky="ew", pady=4)

        # Coordinates
        ctk.CTkLabel(frame, text="Tọa độ (X, Y):").grid(row=1, column=0, sticky="w", pady=4)
        self.ent_x = ctk.CTkEntry(frame, width=70)
        self.ent_x.insert(0, str(p.x))
        self.ent_x.grid(row=1, column=1, sticky="w", pady=4)
        self.ent_y = ctk.CTkEntry(frame, width=70)
        self.ent_y.insert(0, str(p.y))
        self.ent_y.grid(row=1, column=2, sticky="w", pady=4)

        ctk.CTkButton(
            frame, text="🎯 Pick tọa độ", height=26, command=self._pick_start
        ).grid(row=2, column=1, columnspan=2, sticky="ew", pady=(0, 6))

        # Action
        ctk.CTkLabel(frame, text="Thao tác:").grid(row=3, column=0, sticky="w", pady=4)
        self.cmb_action = ctk.CTkOptionMenu(
            frame,
            values=[a.value for a in ActionType],
        )
        self.cmb_action.set(p.action)
        self.cmb_action.grid(row=3, column=1, columnspan=2, sticky="ew", pady=4)

        # Button
        ctk.CTkLabel(frame, text="Nút chuột:").grid(row=4, column=0, sticky="w", pady=4)
        self.cmb_button = ctk.CTkOptionMenu(frame, values=[b.value for b in MouseButton])
        self.cmb_button.set(p.button)
        self.cmb_button.grid(row=4, column=1, columnspan=2, sticky="ew", pady=4)

        # Delay & Repeats
        ctk.CTkLabel(frame, text="Độ trễ sau điểm (ms):").grid(row=5, column=0, sticky="w", pady=4)
        self.ent_delay = ctk.CTkEntry(frame, width=120)
        self.ent_delay.insert(0, str(p.delay_ms))
        self.ent_delay.grid(row=5, column=1, columnspan=2, sticky="ew", pady=4)

        ctk.CTkLabel(frame, text="Số lần lặp:").grid(row=6, column=0, sticky="w", pady=4)
        self.ent_repeats = ctk.CTkEntry(frame, width=120)
        self.ent_repeats.insert(0, str(p.repeats))
        self.ent_repeats.grid(row=6, column=1, columnspan=2, sticky="ew", pady=4)

        # Long press duration
        ctk.CTkLabel(frame, text="Giữ Long Press (ms):").grid(row=7, column=0, sticky="w", pady=4)
        self.ent_hold = ctk.CTkEntry(frame, width=120)
        self.ent_hold.insert(0, str(p.hold_ms))
        self.ent_hold.grid(row=7, column=1, columnspan=2, sticky="ew", pady=4)

        # Swipe / Drag end coordinates
        ctk.CTkLabel(frame, text="Điểm cuối Drag/Swipe (X2,Y2):").grid(row=8, column=0, sticky="w", pady=4)
        self.ent_sx = ctk.CTkEntry(frame, width=70)
        self.ent_sx.insert(0, str(p.swipe_end_x))
        self.ent_sx.grid(row=8, column=1, sticky="w", pady=4)
        self.ent_sy = ctk.CTkEntry(frame, width=70)
        self.ent_sy.insert(0, str(p.swipe_end_y))
        self.ent_sy.grid(row=8, column=2, sticky="w", pady=4)

        ctk.CTkButton(
            frame, text="🎯 Pick điểm cuối Drag/Swipe", height=26, command=self._pick_end
        ).grid(row=9, column=1, columnspan=2, sticky="ew", pady=(0, 6))

        ctk.CTkLabel(frame, text="Thời gian Drag/Swipe (ms):").grid(row=10, column=0, sticky="w", pady=4)
        self.ent_swipe_dur = ctk.CTkEntry(frame, width=120)
        self.ent_swipe_dur.insert(0, str(p.swipe_duration_ms))
        self.ent_swipe_dur.grid(row=10, column=1, columnspan=2, sticky="ew", pady=4)

        # Hybrid Macro: Key Press & Scroll
        ctk.CTkLabel(frame, text="Phím (Key Press):").grid(row=11, column=0, sticky="w", pady=4)
        self.ent_key_name = ctk.CTkEntry(frame, width=120, placeholder_text="Space, Enter, A, F1...")
        self.ent_key_name.insert(0, p.key_name)
        self.ent_key_name.grid(row=11, column=1, columnspan=2, sticky="ew", pady=4)

        ctk.CTkLabel(frame, text="Số nấc cuộn (Scroll):").grid(row=12, column=0, sticky="w", pady=4)
        self.ent_scroll_amount = ctk.CTkEntry(frame, width=120)
        self.ent_scroll_amount.insert(0, str(p.scroll_amount))
        self.ent_scroll_amount.grid(row=12, column=1, columnspan=2, sticky="ew", pady=4)

        btn_row = ctk.CTkFrame(frame, fg_color="transparent")
        btn_row.grid(row=13, column=0, columnspan=3, sticky="ew", pady=(14, 0))
        ctk.CTkButton(btn_row, text="Lưu", command=self._save).pack(side="left", expand=True, padx=4)
        ctk.CTkButton(
            btn_row, text="Hủy", fg_color="#475569", hover_color="#334155", command=self.destroy
        ).pack(side="left", expand=True, padx=4)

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
    """Compact Dark Mode Windows AutoClicker with Win32 SendInput & System Tray."""

    def __init__(self) -> None:
        super().__init__()
        self.title(f"AutoClicker Pro v{APP_VERSION} — Windows")
        self.geometry("540x670")
        self.minsize(510, 620)

        self.profile_mgr = ProfileManager()
        self.config_data = self.profile_mgr.get_active_config()
        self.overlay_mgr = TargetOverlayManager(self)
        self.mini_bar: Optional[MiniFloatingBar] = None
        self.tray_icon = None
        self._tray_thread: Optional[threading.Thread] = None
        self._pending_update: Optional[dict] = None
        self._updating = False

        self.engine = ClickEngine(
            on_state_change=self._on_engine_state,
            on_stats_update=self._on_engine_stats,
        )
        self.hotkeys = HotkeyManager(
            hotkey=self.config_data.hotkey,
            on_trigger_press=self._on_hotkey_press,
            on_trigger_release=self._on_hotkey_release,
            burst_hotkey=self.config_data.burst_hotkey,
            on_burst_press=lambda: self.after(0, self._fire_burst_now),
            on_profile_hotkey=lambda idx: self.after(0, lambda i=idx: self._switch_profile_by_index(i)),
        )

        self._build_ui()
        self._refresh_profile_selector()
        self._apply_config_to_ui()
        self.hotkeys.start()

        # Local Tk shortcuts for Ctrl+1/2/3 when app has focus
        for idx in range(3):
            self.bind(f"<Control-Key-{idx + 1}>", lambda _e, i=idx: self._switch_profile_by_index(i))

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(1200, lambda: self._check_for_updates(silent=True))

    # ------------------------------------------------------------------ UI Build
    def _build_ui(self) -> None:
        # Top Header Bar
        top_bar = ctk.CTkFrame(self, corner_radius=10)
        top_bar.pack(fill="x", padx=12, pady=(10, 4))
        self.top_bar = top_bar

        ctk.CTkLabel(
            top_bar,
            text=f"⚡ AutoClicker Pro v{APP_VERSION}",
            font=ctk.CTkFont(size=15, weight="bold"),
        ).pack(side="left", padx=10, pady=8)

        self.sw_topmost = ctk.CTkSwitch(
            top_bar, text="Top", command=self._toggle_topmost, width=68
        )
        self.sw_topmost.pack(side="right", padx=6)

        ctk.CTkButton(
            top_bar,
            text="Tray",
            width=54,
            height=28,
            fg_color="#334155",
            hover_color="#475569",
            command=self._minimize_to_tray,
        ).pack(side="right", padx=3)

        ctk.CTkButton(
            top_bar,
            text="↙ Mini",
            width=64,
            height=28,
            fg_color="#0284c7",
            hover_color="#0369a1",
            command=self._enter_mini_bar,
        ).pack(side="right", padx=3)

        self.btn_check_update = ctk.CTkButton(
            top_bar,
            text="🔄 Cập nhật",
            width=92,
            height=28,
            fg_color="#334155",
            hover_color="#475569",
            command=lambda: self._check_for_updates(silent=False),
        )
        self.btn_check_update.pack(side="right", padx=3)

        # Hidden In-App Update Notification Banner
        self.update_banner = ctk.CTkFrame(self, corner_radius=10, fg_color="#0c4a6e")
        self.lbl_update_msg = ctk.CTkLabel(
            self.update_banner,
            text="",
            text_color="#e0f2fe",
            font=ctk.CTkFont(size=12, weight="bold"),
        )
        self.lbl_update_msg.pack(side="left", padx=10, pady=6)
        self.btn_update_now = ctk.CTkButton(
            self.update_banner,
            text="Cập nhật ngay",
            width=112,
            height=26,
            fg_color="#f59e0b",
            hover_color="#d97706",
            text_color="#0f172a",
            font=ctk.CTkFont(size=12, weight="bold"),
            command=self._start_update_download,
        )
        self.btn_update_now.pack(side="right", padx=8, pady=5)

        # Multi-Profile Switcher Bar
        profile_bar = ctk.CTkFrame(self, corner_radius=10)
        profile_bar.pack(fill="x", padx=12, pady=3)
        self.profile_bar = profile_bar

        ctk.CTkLabel(profile_bar, text="Profile (Ctrl+1/2/3):").pack(side="left", padx=(10, 6), pady=6)
        self.cmb_profile = ctk.CTkOptionMenu(
            profile_bar,
            values=self.profile_mgr.list_names(),
            width=150,
            command=self._on_profile_selected,
        )
        self.cmb_profile.pack(side="left", padx=4, pady=6)

        ctk.CTkButton(
            profile_bar, text="🗑", width=32, height=26, fg_color="#dc2626", hover_color="#b91c1c",
            command=self._delete_current_profile,
        ).pack(side="right", padx=(2, 8), pady=6)
        ctk.CTkButton(
            profile_bar, text="✏", width=32, height=26, fg_color="#334155", hover_color="#475569",
            command=self._rename_current_profile,
        ).pack(side="right", padx=2, pady=6)
        ctk.CTkButton(
            profile_bar, text="＋", width=32, height=26, fg_color="#0284c7", hover_color="#0369a1",
            command=self._create_new_profile,
        ).pack(side="right", padx=2, pady=6)
        ctk.CTkButton(
            profile_bar, text="💾", width=32, height=26, fg_color="#16a34a", hover_color="#15803d",
            command=self._save_current_profile,
        ).pack(side="right", padx=2, pady=6)

        # Hotkey + Status Strip
        ctrl_bar = ctk.CTkFrame(self, corner_radius=10)
        ctrl_bar.pack(fill="x", padx=12, pady=4)

        ctk.CTkLabel(ctrl_bar, text="Phím tắt:").pack(side="left", padx=(10, 4), pady=8)
        self._hotkey_value = "F6"
        self._burst_hotkey_value = ""
        self._binding_target: Optional[str] = None
        self._bind_default_color = None
        self.btn_hotkey = ctk.CTkButton(
            ctrl_bar, text="[  F6  ]", width=110, fg_color="#334155", hover_color="#475569",
            command=lambda: self._begin_bind("main"),
        )
        self.btn_hotkey.pack(side="left", padx=4)
        self._bind_default_color = "#334155"
        ctk.CTkLabel(ctrl_bar, text="Burst:").pack(side="left", padx=(4, 2))
        self.btn_burst_hotkey = ctk.CTkButton(
            ctrl_bar, text="[ Chưa gán ]", width=90, height=26, fg_color="#334155", hover_color="#475569",
            command=lambda: self._begin_bind("burst"),
        )
        self.btn_burst_hotkey.pack(side="left", padx=2)

        self.btn_start_stop = ctk.CTkButton(
            ctrl_bar,
            text="▶ Bắt đầu (F6)",
            width=140,
            fg_color="#16a34a",
            hover_color="#15803d",
            command=self._toggle_start_stop,
        )
        self.btn_start_stop.pack(side="right", padx=8, pady=6)

        # Tabs
        self.tabs = ctk.CTkTabview(self, corner_radius=10, command=self._sync_target_overlay)
        self.tabs.pack(fill="both", expand=True, padx=12, pady=6)

        self.tab_burst = self.tabs.add("Burst Click")
        self.tab_single = self.tabs.add("Single Target")
        self.tab_multi = self.tabs.add("Multi-Target")
        self.tab_settings = self.tabs.add("Cài đặt & Preset")

        self._build_burst_tab()
        self._build_single_tab()
        self._build_multi_tab()
        self._build_settings_tab()

        # Footer Status Bar
        footer = ctk.CTkFrame(self, corner_radius=8, height=36)
        footer.pack(fill="x", padx=12, pady=(2, 10))
        self.lbl_status = ctk.CTkLabel(footer, text="Sẵn sàng", text_color="#38bdf8")
        self.lbl_status.pack(side="left", padx=10, pady=6)
        self.lbl_stats = ctk.CTkLabel(footer, text="Clicks: 0 | Chu kỳ: 0")
        self.lbl_stats.pack(side="right", padx=10, pady=6)

    def _build_burst_tab(self) -> None:
        f = self.tab_burst
        ctk.CTkLabel(
            f, text="1 Click = N Click (Nhân bản thao tác siêu tốc)", font=ctk.CTkFont(weight="bold")
        ).pack(anchor="w", padx=10, pady=(8, 6))

        # Quick select buttons
        q_row = ctk.CTkFrame(f, fg_color="transparent")
        q_row.pack(fill="x", padx=10, pady=4)
        ctk.CTkLabel(q_row, text="Chọn nhanh:").pack(side="left", padx=(0, 8))
        for n in (10, 50, 100):
            ctk.CTkButton(
                q_row,
                text=f"{n}x",
                width=64,
                height=30,
                command=lambda val=n: self._set_burst_count(val),
            ).pack(side="left", padx=4)

        # Custom count & delay
        grid = ctk.CTkFrame(f, fg_color="transparent")
        grid.pack(fill="x", padx=10, pady=8)

        ctk.CTkLabel(grid, text="Số lượng Burst (1–10.000):").grid(row=0, column=0, sticky="w", pady=5)
        self.ent_burst_count = ctk.CTkEntry(grid, width=120)
        self.ent_burst_count.grid(row=0, column=1, sticky="w", padx=8, pady=5)

        ctk.CTkLabel(grid, text="Độ trễ giữa các click (ms):").grid(row=1, column=0, sticky="w", pady=5)
        self.ent_burst_delay = ctk.CTkEntry(grid, width=120)
        self.ent_burst_delay.grid(row=1, column=1, sticky="w", padx=8, pady=5)

        ctk.CTkLabel(grid, text="Kiểu kích hoạt (Trigger):").grid(row=2, column=0, sticky="w", pady=5)
        self.cmb_burst_trigger = ctk.CTkOptionMenu(
            grid,
            values=[
                "Press & Burst (Bấm 1 lần -> xả N click)",
                "Hold to Auto (Giữ chạy, thả dừng)",
            ],
            width=240,
        )
        self.cmb_burst_trigger.grid(row=2, column=1, sticky="w", padx=8, pady=5)

        ctk.CTkLabel(grid, text="Nút chuột:").grid(row=3, column=0, sticky="w", pady=5)
        self.cmb_burst_btn = ctk.CTkOptionMenu(grid, values=[b.value for b in MouseButton], width=140)
        self.cmb_burst_btn.grid(row=3, column=1, sticky="w", padx=8, pady=5)

        ctk.CTkLabel(grid, text="Loại Click:").grid(row=4, column=0, sticky="w", pady=5)
        self.cmb_burst_action = ctk.CTkOptionMenu(
            grid, values=[ActionType.SINGLE_CLICK.value, ActionType.DOUBLE_CLICK.value], width=140
        )
        self.cmb_burst_action.grid(row=4, column=1, sticky="w", padx=8, pady=5)

        # Fixed position option
        pos_row = ctk.CTkFrame(f, fg_color="transparent")
        pos_row.pack(fill="x", padx=10, pady=6)
        self.chk_burst_fixed = ctk.CTkCheckBox(pos_row, text="Cố định tọa độ:")
        self.chk_burst_fixed.pack(side="left")
        self.ent_burst_x = ctk.CTkEntry(pos_row, width=65, placeholder_text="X")
        self.ent_burst_x.pack(side="left", padx=4)
        self.ent_burst_y = ctk.CTkEntry(pos_row, width=65, placeholder_text="Y")
        self.ent_burst_y.pack(side="left", padx=4)
        ctk.CTkButton(
            pos_row, text="🎯 Pick", width=70, command=self._pick_burst_location
        ).pack(side="left", padx=4)

        ctk.CTkButton(
            f,
            text="⚡ Bắn Burst ngay bây giờ",
            height=38,
            fg_color="#0284c7",
            hover_color="#0369a1",
            command=self._fire_burst_now,
        ).pack(fill="x", padx=10, pady=(14, 6))

    def _build_single_tab(self) -> None:
        f = self.tab_single
        grid = ctk.CTkFrame(f, fg_color="transparent")
        grid.pack(fill="x", padx=10, pady=10)

        ctk.CTkLabel(grid, text="Khoảng nghỉ (ms):").grid(row=0, column=0, sticky="w", pady=6)
        self.ent_single_interval = ctk.CTkEntry(grid, width=120)
        self.ent_single_interval.grid(row=0, column=1, sticky="w", padx=8, pady=6)

        ctk.CTkLabel(grid, text="Nút chuột:").grid(row=1, column=0, sticky="w", pady=6)
        self.cmb_single_btn = ctk.CTkOptionMenu(grid, values=[b.value for b in MouseButton], width=140)
        self.cmb_single_btn.grid(row=1, column=1, sticky="w", padx=8, pady=6)

        ctk.CTkLabel(grid, text="Thao tác:").grid(row=2, column=0, sticky="w", pady=6)
        self.cmb_single_action = ctk.CTkOptionMenu(
            grid,
            values=[
                ActionType.SINGLE_CLICK.value,
                ActionType.DOUBLE_CLICK.value,
                ActionType.LONG_PRESS.value,
            ],
            width=140,
        )
        self.cmb_single_action.grid(row=2, column=1, sticky="w", padx=8, pady=6)

        ctk.CTkLabel(grid, text="Giữ Long Press (ms):").grid(row=3, column=0, sticky="w", pady=6)
        self.ent_single_hold = ctk.CTkEntry(grid, width=120)
        self.ent_single_hold.grid(row=3, column=1, sticky="w", padx=8, pady=6)

        # Position mode
        self.var_single_pos = tk.StringVar(value="current")
        pos_frame = ctk.CTkFrame(f)
        pos_frame.pack(fill="x", padx=10, pady=10)

        ctk.CTkRadioButton(
            pos_frame, text="Tại vị trí con trỏ hiện tại", variable=self.var_single_pos, value="current"
        ).pack(anchor="w", padx=10, pady=6)

        fixed_row = ctk.CTkFrame(pos_frame, fg_color="transparent")
        fixed_row.pack(fill="x", padx=10, pady=(0, 8))
        ctk.CTkRadioButton(
            fixed_row, text="Tọa độ cố định:", variable=self.var_single_pos, value="fixed"
        ).pack(side="left")
        self.ent_single_x = ctk.CTkEntry(fixed_row, width=65, placeholder_text="X")
        self.ent_single_x.pack(side="left", padx=4)
        self.ent_single_y = ctk.CTkEntry(fixed_row, width=65, placeholder_text="Y")
        self.ent_single_y.pack(side="left", padx=4)
        ctk.CTkButton(
            fixed_row, text="🎯 Pick Location", width=110, command=self._pick_single_location
        ).pack(side="left", padx=4)

    def _build_multi_tab(self) -> None:
        f = self.tab_multi
        btn_bar = ctk.CTkFrame(f, fg_color="transparent")
        btn_bar.pack(fill="x", padx=6, pady=6)

        ctk.CTkButton(btn_bar, text="+ Thêm điểm", width=95, command=self._add_target).pack(side="left", padx=3)
        ctk.CTkButton(
            btn_bar, text="🎯 Pick & Thêm", width=110, command=self._pick_and_add_target
        ).pack(side="left", padx=3)
        ctk.CTkButton(btn_bar, text="Sửa", width=60, command=self._edit_selected_target).pack(side="left", padx=3)
        ctk.CTkButton(
            btn_bar, text="Xóa", width=60, fg_color="#dc2626", hover_color="#b91c1c", command=self._delete_target
        ).pack(side="left", padx=3)
        ctk.CTkButton(btn_bar, text="↑", width=32, command=lambda: self._move_target(-1)).pack(side="right", padx=2)
        ctk.CTkButton(btn_bar, text="↓", width=32, command=lambda: self._move_target(1)).pack(side="right", padx=2)

        list_wrap = ctk.CTkFrame(f)
        list_wrap.pack(fill="both", expand=True, padx=6, pady=(2, 6))

        self.lst_targets = tk.Listbox(
            list_wrap,
            bg="#1e293b",
            fg="#f8fafc",
            selectbackground="#0284c7",
            highlightthickness=0,
            borderwidth=0,
            font=("Consolas", 10),
        )
        self.lst_targets.pack(fill="both", expand=True, padx=4, pady=4)
        self.lst_targets.bind("<Double-Button-1>", lambda _e: self._edit_selected_target())

        overlay_row = ctk.CTkFrame(f, fg_color="transparent")
        overlay_row.pack(fill="x", padx=6, pady=(0, 6))
        self.sw_target_overlay = ctk.CTkSwitch(
            overlay_row,
            text="Hiển thị tâm ngắm mờ (Click-Through Overlay)",
            command=self._sync_target_overlay,
        )
        self.sw_target_overlay.pack(side="left", padx=4)

    def _build_settings_tab(self) -> None:
        f = ctk.CTkScrollableFrame(self.tab_settings)
        f.pack(fill="both", expand=True, padx=2, pady=2)

        # Stop Condition
        stop_box = ctk.CTkFrame(f)
        stop_box.pack(fill="x", padx=6, pady=5)
        ctk.CTkLabel(stop_box, text="Điều kiện dừng (Single / Multi)", font=ctk.CTkFont(weight="bold")).pack(
            anchor="w", padx=10, pady=(6, 4)
        )
        self.var_stop_mode = tk.StringVar(value=StopConditionType.INFINITE.value)
        ctk.CTkRadioButton(
            stop_box, text="Chạy vô hạn cho đến khi tắt", variable=self.var_stop_mode, value=StopConditionType.INFINITE.value
        ).pack(anchor="w", padx=12, pady=3)

        cyc_row = ctk.CTkFrame(stop_box, fg_color="transparent")
        cyc_row.pack(fill="x", padx=12, pady=3)
        ctk.CTkRadioButton(
            cyc_row, text="Dừng sau số chu kỳ:", variable=self.var_stop_mode, value=StopConditionType.CYCLES.value
        ).pack(side="left")
        self.ent_stop_cycles = ctk.CTkEntry(cyc_row, width=80)
        self.ent_stop_cycles.pack(side="left", padx=8)

        clicks_row = ctk.CTkFrame(stop_box, fg_color="transparent")
        clicks_row.pack(fill="x", padx=12, pady=3)
        ctk.CTkRadioButton(
            clicks_row,
            text="Dừng sau tổng lượt click (Max Clicks):",
            variable=self.var_stop_mode,
            value=StopConditionType.MAX_CLICKS.value,
        ).pack(side="left")
        self.ent_stop_clicks = ctk.CTkEntry(clicks_row, width=80)
        self.ent_stop_clicks.pack(side="left", padx=8)

        dur_row = ctk.CTkFrame(stop_box, fg_color="transparent")
        dur_row.pack(fill="x", padx=12, pady=(3, 8))
        ctk.CTkRadioButton(
            dur_row, text="Dừng sau (phút / giây):", variable=self.var_stop_mode, value=StopConditionType.DURATION.value
        ).pack(side="left")
        self.ent_stop_min = ctk.CTkEntry(dur_row, width=55, placeholder_text="Phút")
        self.ent_stop_min.pack(side="left", padx=4)
        self.ent_stop_sec = ctk.CTkEntry(dur_row, width=55, placeholder_text="Giây")
        self.ent_stop_sec.pack(side="left", padx=4)

        # Window Lock (Smart Safety Lock)
        lock_box = ctk.CTkFrame(f)
        lock_box.pack(fill="x", padx=6, pady=5)
        self.sw_window_lock = ctk.CTkSwitch(
            lock_box, text="Khóa cửa sổ đích (Tự tạm dừng khi Alt+Tab)"
        )
        self.sw_window_lock.pack(anchor="w", padx=10, pady=(8, 4))

        lock_row = ctk.CTkFrame(lock_box, fg_color="transparent")
        lock_row.pack(fill="x", padx=10, pady=(2, 8))
        ctk.CTkLabel(lock_row, text="Cửa sổ:").pack(side="left", padx=(0, 6))
        self.cmb_window_title = ctk.CTkComboBox(lock_row, values=[""], width=280)
        self.cmb_window_title.pack(side="left", fill="x", expand=True, padx=4)
        ctk.CTkButton(
            lock_row, text="🔄", width=34, height=28, command=self._refresh_window_list
        ).pack(side="left", padx=(4, 0))

        # Anti-Detection
        anti_box = ctk.CTkFrame(f)
        anti_box.pack(fill="x", padx=6, pady=5)
        self.sw_anti = ctk.CTkSwitch(anti_box, text="Anti-Detection (Ngẫu nhiên hóa)")
        self.sw_anti.pack(anchor="w", padx=10, pady=(8, 4))

        anti_row = ctk.CTkFrame(anti_box, fg_color="transparent")
        anti_row.pack(fill="x", padx=10, pady=(2, 8))
        ctk.CTkLabel(anti_row, text="Độ lệch thời gian (±ms):").pack(side="left")
        self.ent_jitter_ms = ctk.CTkEntry(anti_row, width=65)
        self.ent_jitter_ms.pack(side="left", padx=(4, 12))
        ctk.CTkLabel(anti_row, text="Tọa độ (±px):").pack(side="left")
        self.ent_jitter_px = ctk.CTkEntry(anti_row, width=55)
        self.ent_jitter_px.pack(side="left", padx=4)

        # Preset Save / Load
        preset_box = ctk.CTkFrame(f)
        preset_box.pack(fill="x", padx=6, pady=5)
        ctk.CTkLabel(preset_box, text="Kịch bản Preset (JSON)", font=ctk.CTkFont(weight="bold")).pack(
            anchor="w", padx=10, pady=(6, 4)
        )
        p_row = ctk.CTkFrame(preset_box, fg_color="transparent")
        p_row.pack(fill="x", padx=10, pady=(2, 10))
        ctk.CTkButton(p_row, text="💾 Lưu Preset JSON", command=self._save_preset).pack(
            side="left", expand=True, padx=4
        )
        ctk.CTkButton(p_row, text="📂 Tải Preset JSON", command=self._load_preset).pack(
            side="left", expand=True, padx=4
        )

    # ------------------------------------------------------------ Config Sync
    def _set_burst_count(self, val: int) -> None:
        self.ent_burst_count.delete(0, "end")
        self.ent_burst_count.insert(0, str(val))

    def _current_tab_mode(self) -> str:
        tab = self.tabs.get()
        if tab == "Burst Click":
            return ClickMode.BURST.value
        if tab == "Single Target":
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

        # Burst
        self._set_entry(self.ent_burst_count, str(cfg.burst.count))
        self._set_entry(self.ent_burst_delay, str(cfg.burst.delay_ms))
        self.cmb_burst_trigger.set(
            "Hold to Auto (Giữ chạy, thả dừng)"
            if cfg.burst.trigger_mode == BurstTriggerMode.HOLD_TO_AUTO.value
            else "Press & Burst (Bấm 1 lần -> xả N click)"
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

    @staticmethod
    def _set_entry(entry: ctk.CTkEntry, text: str) -> None:
        entry.delete(0, "end")
        entry.insert(0, text)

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
                f"#{idx}{tag} {detail} | {t.action} | {t.button} | {t.delay_ms}ms | x{t.repeats}",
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
        self.lbl_status.configure(text="Click vào bất kỳ vị trí nào trên màn hình để thêm điểm...")
        def _cb(x: int, y: int) -> None:
            def _finish() -> None:
                self.config_data.targets.append(TargetPoint(x=x, y=y))
                self._refresh_target_list()
                self.lbl_status.configure(text=f"Đã thêm điểm ({x}, {y})")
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
        self.lbl_status.configure(text="Click chuột trái vào vị trí cần lấy tọa độ...")
        def _cb(x: int, y: int) -> None:
            def _finish() -> None:
                self.var_single_pos.set("fixed")
                self._set_entry(self.ent_single_x, str(x))
                self._set_entry(self.ent_single_y, str(y))
                self.lbl_status.configure(text=f"Đã chọn tọa độ ({x}, {y})")
            self.after(0, _finish)
        self._request_pick_location(_cb)

    def _pick_burst_location(self) -> None:
        self.lbl_status.configure(text="Click chuột trái vào vị trí cần Burst...")
        def _cb(x: int, y: int) -> None:
            def _finish() -> None:
                self.chk_burst_fixed.select()
                self._set_entry(self.ent_burst_x, str(x))
                self._set_entry(self.ent_burst_y, str(y))
                self.lbl_status.configure(text=f"Đã chọn tọa độ Burst ({x}, {y})")
            self.after(0, _finish)
        self._request_pick_location(_cb)

    # ------------------------------------------------------------ Engine & Hotkeys
    def _refresh_bind_buttons(self) -> None:
        self.btn_hotkey.configure(
            text=f"[  {format_binding_label(self._hotkey_value)}  ]", fg_color=self._bind_default_color
        )
        self.btn_burst_hotkey.configure(
            text=f"[ {format_binding_label(self._burst_hotkey_value)} ]", fg_color=self._bind_default_color
        )
        self._update_start_button_label()

    def _begin_bind(self, target: str) -> None:
        if self.engine.is_running:
            self.engine.stop()
        self._binding_target = target
        btn = self.btn_hotkey if target == "main" else self.btn_burst_hotkey
        btn.configure(text="Đang chờ bấm phím / nút chuột...", fg_color="#F59E0B")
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
            self.lbl_status.configure(text="Lỗi: thông số nhập không hợp lệ")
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
        self.engine.start(cfg)

    def _on_engine_state(self, running: bool, status_text: str) -> None:
        def _update() -> None:
            self.lbl_status.configure(
                text=status_text,
                text_color="#4ade80" if running else "#38bdf8",
            )
            self._update_start_button_label(running)
            self._sync_target_overlay()
        self.after(0, _update)

    def _on_engine_stats(self, clicks: int, cycles: int) -> None:
        self.after(0, lambda: self.lbl_stats.configure(text=f"Clicks: {clicks} | Chu kỳ: {cycles}"))

    def _update_start_button_label(self, running: Optional[bool] = None) -> None:
        is_run = self.engine.is_running if running is None else running
        hk = format_binding_label(self._hotkey_value)
        if is_run:
            self.btn_start_stop.configure(
                text=f"■ Dừng ({hk})", fg_color="#dc2626", hover_color="#b91c1c"
            )
        else:
            self.btn_start_stop.configure(
                text=f"▶ Bắt đầu ({hk})", fg_color="#16a34a", hover_color="#15803d"
            )

    # ------------------------------------------------------------ Updater, Profiles & Window Lock
    def _check_for_updates(self, silent: bool = True) -> None:
        def _worker() -> None:
            try:
                info = check_latest_release(APP_VERSION)
            except Exception as exc:
                if not silent:
                    self.after(0, lambda e=exc: messagebox.showwarning("Kiểm tra cập nhật", f"Không thể kiểm tra bản mới: {e}"))
                return

            def _apply() -> None:
                if info["has_update"] and info["download_url"]:
                    self._pending_update = info
                    self.lbl_update_msg.configure(text=f"🎉 Có bản mới {info['tag_name']}!")
                    self.btn_update_now.configure(state="normal", text="Cập nhật ngay")
                    if not self.update_banner.winfo_manager():
                        self.update_banner.pack(fill="x", padx=12, pady=3, after=self.top_bar)
                elif not silent:
                    messagebox.showinfo("Kiểm tra cập nhật", f"Bạn đang dùng phiên bản mới nhất (v{APP_VERSION}).")

            self.after(0, _apply)

        threading.Thread(target=_worker, daemon=True, name="AutoClick-UpdateCheck").start()

    def _start_update_download(self) -> None:
        if self._updating or not self._pending_update:
            return
        url = self._pending_update.get("download_url", "")
        if not url:
            return
        self._updating = True
        self.btn_update_now.configure(state="disabled", text="Đang tải...")

        def _worker() -> None:
            try:
                restarting, msg = download_and_launch_update(
                    url,
                    on_progress=lambda p: self.after(
                        0, lambda pct=p: self.lbl_update_msg.configure(text=f"⬇ Đang tải bản mới... {pct}%")
                    ),
                )
            except Exception as exc:
                def _err() -> None:
                    self._updating = False
                    self.btn_update_now.configure(state="normal", text="Thử lại")
                    messagebox.showerror("Lỗi cập nhật", f"Tải bản mới thất bại: {exc}")
                self.after(0, _err)
                return

            def _done() -> None:
                self._updating = False
                if restarting:
                    self._on_close()
                else:
                    self.btn_update_now.configure(state="normal", text="Đã tải xong")
                    self.lbl_update_msg.configure(text=msg)

            self.after(0, _done)

        threading.Thread(target=_worker, daemon=True, name="AutoClick-UpdateDL").start()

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
            self.lbl_status.configure(text=f"Đã chuyển sang profile: {name}")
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
        self.lbl_status.configure(text=f"Profile #{index + 1}: {name}")

    def _save_current_profile(self) -> None:
        try:
            cfg = self._collect_config_from_ui()
        except ValueError:
            messagebox.showerror("Lỗi", "Thông số nhập không hợp lệ.")
            return
        name = self.profile_mgr.get_active_name()
        self.profile_mgr.save_profile(name, cfg)
        self.lbl_status.configure(text=f"Đã lưu profile: {name}")

    def _create_new_profile(self) -> None:
        dlg = ctk.CTkInputDialog(text="Nhập tên profile mới:", title="Tạo Profile mới")
        name = (dlg.get_input() or "").strip()
        if not name:
            return
        try:
            cfg = self._collect_config_from_ui()
            self.profile_mgr.create_profile(name, cfg)
            self._refresh_profile_selector()
            self.lbl_status.configure(text=f"Đã tạo profile: {name}")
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
            self.lbl_status.configure(text=f"Đã đổi tên thành: {new_name}")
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
            self.lbl_status.configure(text=f"Đã xóa '{cur}', đang dùng '{next_name}'")
        except Exception as exc:
            messagebox.showwarning("Profile", str(exc))

    def _refresh_window_list(self) -> None:
        getter = getattr(self.engine.backend, "list_open_window_titles", None)
        titles = getter() if getter else []
        values = [""] + titles if titles else [self.cmb_window_title.get()]
        self.cmb_window_title.configure(values=values)
        self.lbl_status.configure(text=f"Tìm thấy {len(titles)} cửa sổ đang mở")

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
            self.lbl_status.configure(text=f"Đã lưu preset: {path}")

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
            self.lbl_status.configure(text=f"Đã tải preset: {path}")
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
                on_toggle_overlay=self._toggle_overlay_from_mini,
                on_expand=self._exit_mini_bar,
                on_select_profile=self._switch_profile_by_index,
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
        self.tray_icon = pystray.Icon("AutoClickerPro", _create_tray_icon_image(), "AutoClicker Pro", menu)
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
        self.engine.stop()
        self.overlay_mgr.clear()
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
