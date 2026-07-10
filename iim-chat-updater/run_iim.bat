@echo off
title IIM Chat Updater + Supabase Upload
cd /d "%~dp0"

echo.
echo  ================================================
echo   IIM Chat Updater + Supabase Upload
echo  ================================================
echo.

REM ── 1. ตรวจ Python (uv) ──────────────────────────────────────────────
where uv >nul 2>&1
if %errorlevel% neq 0 (
    echo [ERROR] ไม่พบ uv — ติดตั้งที่ https://docs.astral.sh/uv/
    pause & exit /b 1
)

REM ── 2. เปิด Chrome พร้อม debug port (ถ้ายังไม่ได้เปิด) ───────────────
echo [CDP] ตรวจสอบ Chrome debug port 9222...
curl -s --connect-timeout 2 http://localhost:9222/json/version >nul 2>&1
if %errorlevel% neq 0 (
    echo [CDP] เปิด Chrome พร้อม debug port...
    set CHROME_PATH=
    if exist "%LOCALAPPDATA%\BraveSoftware\Brave-Browser\Application\brave.exe" (
        set CHROME_PATH=%LOCALAPPDATA%\BraveSoftware\Brave-Browser\Application\brave.exe
    ) else if exist "%PROGRAMFILES%\Google\Chrome\Application\chrome.exe" (
        set CHROME_PATH=%PROGRAMFILES%\Google\Chrome\Application\chrome.exe
    ) else if exist "%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe" (
        set CHROME_PATH=%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe
    )
    if "%CHROME_PATH%"=="" (
        echo [ERROR] หา Chrome/Brave ไม่เจอ
        pause & exit /b 1
    )
    start "" "%CHROME_PATH%" --remote-debugging-port=9222 --remote-allow-origins=* --user-data-dir="%~dp0chrome-profile" https://asia-web.jsterp.com
    echo [CDP] รอ Chrome เริ่มต้น...
    timeout /t 5 /nobreak >nul
) else (
    echo [CDP] Chrome debug port พร้อมแล้ว
)

REM ── 3. ดึงข้อมูล IIM ─────────────────────────────────────────────────
echo.
echo [IIM] กำลังดึงข้อมูลแชท (20 นาที)...
echo.
set PYTHONUTF8=1
uv run --with requests --with websocket-client --with python-dotenv iim_update.py
if %errorlevel% neq 0 (
    echo.
    echo [ERROR] iim_update.py ล้มเหลว
    pause & exit /b 1
)

REM ── 4. อัพโหลดขึ้น Supabase ─────────────────────────────────────────
echo.
echo [UPLOAD] กำลังอัพโหลดขึ้น Supabase...
echo.
uv run --with requests upload_supabase.py
if %errorlevel% neq 0 (
    echo.
    echo [ERROR] upload_supabase.py ล้มเหลว
    pause & exit /b 1
)

echo.
echo  ================================================
echo   เสร็จสมบูรณ์! ข้อมูลขึ้น Supabase แล้ว
echo  ================================================
echo.
pause
