@echo off
title IIM Chat Auto-Update
cd /d "%~dp0"

echo.
echo  ================================================
echo   IIM Chat Auto-Update
echo  ================================================
echo.

where python >nul 2>&1
if %errorlevel% neq 0 (
    echo [ERROR] Python not found. Install from https://www.python.org/downloads/
    pause
    exit /b 1
)

REM Check if Brave is already running with CDP on port 9222
curl -s --connect-timeout 2 http://localhost:9222/json/version >nul 2>&1
if %errorlevel% neq 0 (
    echo [NOTICE] Brave is not running in debug mode.
    echo.
    echo  Please run brave_debug.bat first, then run this script again.
    echo  (brave_debug.bat will restart Brave and open JST for you)
    echo.
    start "" "%~dp0brave_debug.bat"
    pause
    exit /b 0
)

echo [OK] CDP connected. Starting update...
echo.
python iim_update.py

echo.
if %errorlevel% neq 0 (
    echo [FAILED] See error above.
) else (
    echo [OK] Update complete.
)
echo.
pause
