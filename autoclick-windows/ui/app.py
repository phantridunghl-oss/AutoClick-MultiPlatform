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
from ui.mini_bar import MiniFloatingBar
from ui.overlay import TargetOverlayManager
from core.hotkey_manager import SUPPORTED_HOTKEYS, HotkeyManager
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
        self.geometry("380x450")
        self.resizable(False, False)
        self.attributes("-topmost", True)
        self.grab_set()

        self.on_save = on_save
        self.on_pick_request = on_pick_request
        p = point or TargetPoint()

        frame = ctk.CTkFrame(self)
        frame.pack(fill="both", expand=True, padx=14, pady=14)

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

        # Swipe end coordinates
        ctk.CTkLabel(frame, text="Điểm cuối Swipe (X2,Y2):").grid(row=8, column=0, sticky="w", pady=4)
        self.ent_sx = ctk.CTkEntry(frame, width=70)
        self.ent_sx.insert(0, str(p.swipe_end_x))
        self.ent_sx.grid(row=8, column=1, sticky="w", pady=4)
        self.ent_sy = ctk.CTkEntry(frame, width=70)
        self.ent_sy.insert(0, str(p.swipe_end_y))
        self.ent_sy.grid(row=8, column=2, sticky="w", pady=4)

        ctk.CTkButton(
            frame, text="🎯 Pick điểm cuối Swipe", height=26, command=self._pick_end
        ).grid(row=9, column=1, columnspan=2, sticky="ew", pady=(0, 6))

        ctk.CTkLabel(frame, text="Thời gian Swipe (ms):").grid(row=10, column=0, sticky="w", pady=4)
        self.ent_swipe_dur = ctk.CTkEntry(frame, width=120)
        self.ent_swipe_dur.insert(0, str(p.swipe_duration_ms))
        self.ent_swipe_dur.grid(row=10, column=1, columnspan=2, sticky="ew", pady=4)

        btn_row = ctk.CTkFrame(frame, fg_color="transparent")
        btn_row.grid(row=11, column=0, columnspan=3, sticky="ew", pady=(14, 0))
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
        self.title("AutoClicker Pro — Windows")
        self.geometry("500x610")
        self.minsize(480, 580)

        self.config_data = AppConfig()
        self.overlay_mgr = TargetOverlayManager(self)
        self.mini_bar: Optional[MiniFloatingBar] = None
        self.tray_icon = None
        self._tray_thread: Optional[threading.Thread] = None

        self.engine = ClickEngine(
            on_state_change=self._on_engine_state,
            on_stats_update=self._on_engine_stats,
        )
        self.hotkeys = HotkeyManager(
            hotkey=self.config_data.hotkey,
            on_trigger_press=self._on_hotkey_press,
            on_trigger_release=self._on_hotkey_release,
        )

        self._build_ui()
        self._apply_config_to_ui()
        self.hotkeys.start()
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    # ------------------------------------------------------------------ UI Build
    def _build_ui(self) -> None:
        # Top Header Bar
        top_bar = ctk.CTkFrame(self, corner_radius=10)
        top_bar.pack(fill="x", padx=12, pady=(10, 6))

        ctk.CTkLabel(
            top_bar, text="⚡ AutoClicker Pro", font=ctk.CTkFont(size=16, weight="bold")
        ).pack(side="left", padx=10, pady=8)

        self.sw_topmost = ctk.CTkSwitch(
            top_bar, text="Always on Top", command=self._toggle_topmost, width=110
        )
        self.sw_topmost.pack(side="right", padx=8)

        ctk.CTkButton(
            top_bar,
            text="Thu xuống Tray",
            width=105,
            height=28,
            fg_color="#334155",
            hover_color="#475569",
            command=self._minimize_to_tray,
        ).pack(side="right", padx=4)

        ctk.CTkButton(
            top_bar,
            text="↙ Mini Bar",
            width=82,
            height=28,
            fg_color="#0284c7",
            hover_color="#0369a1",
            command=self._enter_mini_bar,
        ).pack(side="right", padx=4)

        # Hotkey + Status Strip
        ctrl_bar = ctk.CTkFrame(self, corner_radius=10)
        ctrl_bar.pack(fill="x", padx=12, pady=4)

        ctk.CTkLabel(ctrl_bar, text="Phím tắt:").pack(side="left", padx=(10, 4), pady=8)
        self.cmb_hotkey = ctk.CTkOptionMenu(
            ctrl_bar, values=SUPPORTED_HOTKEYS, width=100, command=self._on_hotkey_changed
        )
        self.cmb_hotkey.pack(side="left", padx=4)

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
        f = self.tab_settings

        # Stop Condition
        stop_box = ctk.CTkFrame(f)
        stop_box.pack(fill="x", padx=8, pady=6)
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

        dur_row = ctk.CTkFrame(stop_box, fg_color="transparent")
        dur_row.pack(fill="x", padx=12, pady=(3, 8))
        ctk.CTkRadioButton(
            dur_row, text="Dừng sau (phút / giây):", variable=self.var_stop_mode, value=StopConditionType.DURATION.value
        ).pack(side="left")
        self.ent_stop_min = ctk.CTkEntry(dur_row, width=55, placeholder_text="Phút")
        self.ent_stop_min.pack(side="left", padx=4)
        self.ent_stop_sec = ctk.CTkEntry(dur_row, width=55, placeholder_text="Giây")
        self.ent_stop_sec.pack(side="left", padx=4)

        # Anti-Detection
        anti_box = ctk.CTkFrame(f)
        anti_box.pack(fill="x", padx=8, pady=6)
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
        preset_box.pack(fill="x", padx=8, pady=6)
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
        cfg.hotkey = self.cmb_hotkey.get()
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
        mins = int(self.ent_stop_min.get() or 0)
        secs = int(self.ent_stop_sec.get() or 0)
        cfg.stop_condition.duration_seconds = max(1, mins * 60 + secs)

        # Anti-Detection
        cfg.anti_detection.enabled = bool(self.sw_anti.get())
        cfg.anti_detection.time_jitter_ms = int(self.ent_jitter_ms.get() or 0)
        cfg.anti_detection.pos_jitter_px = int(self.ent_jitter_px.get() or 0)

        return cfg.normalize()

    def _apply_config_to_ui(self) -> None:
        cfg = self.config_data
        self.cmb_hotkey.set(cfg.hotkey if cfg.hotkey in SUPPORTED_HOTKEYS else "F6")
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
        mins, secs = divmod(cfg.stop_condition.duration_seconds, 60)
        self._set_entry(self.ent_stop_min, str(mins))
        self._set_entry(self.ent_stop_sec, str(secs))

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
            extra = f" -> ({t.swipe_end_x},{t.swipe_end_y})" if t.action == ActionType.SWIPE.value else ""
            self.lst_targets.insert(
                "end",
                f"#{idx}{tag} ({t.x},{t.y}){extra} | {t.action} | {t.button} | {t.delay_ms}ms | x{t.repeats}",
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
    def _on_hotkey_changed(self, value: str) -> None:
        self.config_data.hotkey = value
        self.hotkeys.set_hotkey(value)
        self._update_start_button_label()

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
        hk = self.cmb_hotkey.get()
        if is_run:
            self.btn_start_stop.configure(
                text=f"■ Dừng ({hk})", fg_color="#dc2626", hover_color="#b91c1c"
            )
        else:
            self.btn_start_stop.configure(
                text=f"▶ Bắt đầu ({hk})", fg_color="#16a34a", hover_color="#15803d"
            )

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
