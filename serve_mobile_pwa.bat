@echo off
cd /d "%~dp0\mobile_pwa"
echo ============================================================
echo   德州撲克手機 PWA 本地伺服器 (同一 Wi-Fi 手機瀏覽器可開啟)
echo ============================================================
for /f "tokens=2 delims=:" %%a in ('ipconfig ^| findstr /C:"IPv4"') do (
    echo   手機網址: http:%%a:8080/index.html
)
echo   本機網址: http://localhost:8080/index.html
echo   關閉此視窗即可停止伺服器
echo ============================================================
python -m http.server 8080 --bind 0.0.0.0
pause
