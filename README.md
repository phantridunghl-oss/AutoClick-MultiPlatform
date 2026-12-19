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
│   │   ├── engine.py                 # Burst, Single, Multi-Target, Anti-Detection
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
        ├── service/FloatingOverlayService.kt         # Thanh nổi & tâm ngắm kéo thả
        └── ui/MainActivity.kt
```

## Tính năng nổi bật

- **Burst Click (1 Click = N Click):** Nút chọn nhanh `10x`, `50x`, `100x` hoặc nhập tùy chỉnh `1–10.000`, độ trễ từ `0ms`.
  - **Windows:** Hỗ trợ *Press & Burst* (bấm `F6` / `Mouse4` / `Mouse5` 1 lần xả ngay N click) và *Hold to Auto* (giữ chạy, thả dừng).
  - **Android:** Nút Burst Trigger ngay trên thanh nổi, dùng hàng đợi `GestureDescription` tuần tự (`CompletableDeferred` + `GestureResultCallback`) tránh Android drop lệnh.
- **Single Target & Multi-Target:** Hỗ trợ Click đơn, Double Click, Long Press, Swipe; mỗi điểm có độ trễ & số lần lặp riêng.
- **Điều kiện dừng:** Vô hạn, sau `N` chu kỳ, hoặc sau `X` phút/giây.
- **Anti-Detection:** Ngẫu nhiên hóa độ trễ (`± ms`) và tọa độ (`± px`).
- **Preset JSON:** Lưu và tải nhanh kịch bản JSON trên cả hai nền tảng.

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
