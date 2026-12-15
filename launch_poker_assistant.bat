@echo off
cd /d "%~dp0"
python main.py
if errorlevel 1 (
    echo.
    echo [錯誤] 無法啟動德州撲克輔助 APP，請確認已安裝 Python 3.10+。
    pause
)
