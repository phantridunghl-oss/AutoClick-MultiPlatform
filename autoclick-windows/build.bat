@echo off
setlocal
echo === AutoClicker-Win PyInstaller Build ===

python -m pip install --upgrade pip
pip install -r requirements.txt

pyinstaller --noconfirm --clean --onefile --windowed ^
    --name AutoClicker-Win ^
    --collect-all customtkinter ^
    --hidden-import pynput.keyboard._win32 ^
    --hidden-import pynput.mouse._win32 ^
    --hidden-import pystray._win32 ^
    main.py

if %ERRORLEVEL% NEQ 0 (
    echo [ERROR] Build failed!
    exit /b %ERRORLEVEL%
)

echo.
echo [SUCCESS] Output file: dist\AutoClicker-Win.exe
endlocal
