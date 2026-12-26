# AutoClick MultiPlatform (Windows & Android)

Dự án ứng dụng Auto Click đa nền tảng hiệu năng cao, độ trễ thấp gồm 2 phiên bản độc lập trong cùng một workspace kèm GitHub Actions tự động đóng gói `.exe` và `.apk`.

## Cấu trúc dự án

```text
.
├── .github/workflows/build-all.yml   # CI/CD build song song Windows .exe & Android .apk
├── autoclick-windows/                # Python + CustomTkinter + pynput + Win32 SendInput
│   ├── core/
│   │   ├── models.py                 # Mô hình cấu hình & JSON Preset
│   │   ├── win32_input.py            # Win32 SendInput độ trễ thấp + precise_sleep
│   │   ├── engine.py                 # Burst, Single, Multi-Target, Pixel Trigger, Anti-Detection
│   │   ├── pixel_scanner.py          # Quét màu 1×1 pixel tốc độ cao (mss)
│   │   ├── macro_recorder.py         # Ghi thao tác chuột/phím trực tiếp (F9 dừng)
│   │   └── hotkey_manager.py         # Global hotkey (F1-F12, Mouse4/Mouse5) & Pick Location
│   ├── ui/app.py                     # Giao diện Dark Mode, Always on Top, System Tray
│   ├── tests/test_core.py            # Unit tests kiểm thử engine & preset
│   ├── main.py
│   ├── requirements.txt
│   └── build.bat                     # Đóng gói 1 file AutoClicker-Win.exe bằng PyInstaller
└── autoclick-android/                # Kotlin + Android SDK (Không cần Root)
    ├── gradlew / gradlew.bat
    ├── gradle/wrapper/gradle-wrapper.jar
    └── app/src/main/java/com/autoclicker/android/
        ├── model/ClickModels.kt
        ├── data/PresetRepository.kt
        ├── service/AutoClickAccessibilityService.kt  # Hàng đợi GestureDescription tuần tự
        ├── service/PixelColorScanner.kt              # Quét màu MediaProjection tối ưu bộ nhớ
        ├── service/FloatingOverlayService.kt         # Thanh nổi & tâm ngắm kéo thả
        └── ui/MainActivity.kt
```

## Tính năng nổi bật

- **Burst Click (1 Click = N Click):** Nút chọn nhanh `10x`, `50x`, `100x` hoặc nhập tùy chỉnh `1–10.000`, độ trễ từ `0ms`.
  - **Windows:** Hỗ trợ *Press & Burst* (bấm `F6` / `Mouse4` / `Mouse5` 1 lần xả ngay N click) và *Hold to Auto* (giữ chạy, thả dừng).
  - **Android:** Nút Burst Trigger ngay trên thanh nổi, dùng hàng đợi `GestureDescription` tuần tự (`CompletableDeferred` + `GestureResultCallback`) tránh Android drop lệnh.
- **Single Target & Multi-Target:** Hỗ trợ Click đơn, Double Click, Long Press, Swipe; mỗi điểm có độ trễ & số lần lặp riêng.
- **Quét màu điểm ảnh (Pixel Color Trigger):**
  - Hỗ trợ 2 chế độ: **Đổi màu** (`COLOR_CHANGED`, mặc định) và **Khớp màu** (`MATCH_COLOR`, chỉ kích hoạt theo cạnh lên khi chuyển từ không khớp sang khớp).
  - Tùy chỉnh độ sai lệch `±RGB`, chọn hành động **Chạm 1 lần** hoặc **Burst**.
  - **Android:** Cấu hình trực tiếp trong popup **Cài đặt nhanh (⚙)** và nút **🎯 Lấy màu #1** tại Tâm #1 (khi đang quét, Tâm #1 tự chuyển thành vòng rỗng trong suốt ở giữa và xuyên chạm để không đọc nhầm marker hoặc chặn cú chạm). Chế độ **Khớp màu** yêu cầu phải lấy màu mẫu bằng **🎯 Lấy màu #1** trước khi bắt đầu quét.
  - **Windows:** Tab **🎨 Màu** dùng `mss` quét 1×1 pixel trên luồng riêng.
- **Phím dừng khẩn cấp (Windows):**
  - Mặc định `F8`, đổi được trong tab **⚙ Cài đặt** và lưu theo profile (không cho trùng phím Start, phím Burst hay `F9`).
  - Nhấn là dừng ngay mọi tác vụ: click, burst, giữ phím (Hold-to-Auto), quét màu, đếm ngược, ghi macro. Chỉ dừng, không bao giờ bật.
  - **Lưu ý quyền Admin (Windows):** Hook bàn phím của app thường **không nhận được phím** (bao gồm phím dừng khẩn cấp) khi cửa sổ chạy quyền Admin đang focus. Đồng thời Windows UIPI chặn input gửi sang cửa sổ Admin (app tự kiểm tra mức quyền tiến trình foreground và hiện cảnh báo không chặn luồng click — hãy chạy AutoClick bằng quyền Admin nếu cần thao tác trên cửa sổ Admin).
- **Ghi Macro trực tiếp (Live Macro Recorder):**
  - **Windows:** Bấm **🔴 Ghi (F9)** để ghi lại click, kéo thả (swipe) và phím bấm theo đúng thời gian chờ; tự động bỏ qua click nằm trong cửa sổ của app. Bấm `F9` để dừng.
  - **Android:** Bấm **🔴** trên thanh nổi để ghi chạm đơn (`SINGLE_CLICK`), chạm giữ từ `500ms` trở lên (`LONG_PRESS`) và vuốt (`SWIPE`). Khi bấm **Xong**, ứng dụng sẽ hỏi xác nhận **Thay thế** hay **Nối thêm** nếu kịch bản cũ đang có điểm.
- **Điều kiện dừng:** Vô hạn, sau `N` chu kỳ, hoặc sau `X` phút/giây.
- **Anti-Detection:** Ngẫu nhiên hóa độ trễ (`± ms`) và tọa độ (`± px`) xoay quanh điểm gốc (không trôi vị trí khi dùng chế độ con trỏ hiện tại).
- **Preset JSON:** Lưu và tải nhanh kịch bản JSON trên cả hai nền tảng (tương thích ngược với file cũ).

## Build cục bộ

### Windows
```bat
cd autoclick-windows
build.bat
```
Output: `autoclick-windows/dist/AutoClicker-Win.exe`

### Android
```bash
cd autoclick-android
chmod +x ./gradlew
./gradlew assembleDebug
```
Output: `autoclick-android/app/build/outputs/apk/debug/app-debug.apk`
