@echo off
REM ============================================================
REM  IIM Update + Supabase Upload — unattended/scheduled runner
REM  Launched by run_iim_hidden.vbs via Windows Task Scheduler.
REM  No `pause` anywhere — a stalled prompt would hang forever
REM  since nobody is watching this run.
REM ============================================================
setlocal enabledelayedexpansion
cd /d "%~dp0"
set PYTHONUTF8=1

REM ── Pipeline start (epoch seconds) — passed to the logger so the ──
REM    /integrations web panel shows an accurate run duration ──────
for /f %%i in ('powershell -NoProfile -Command "[int][DateTimeOffset]::UtcNow.ToUnixTimeSeconds()"') do set "RUN_START=%%i"

REM ── uv resolution (fall back to plain `uv` from PATH) — resolved ──
REM    early so the failure logger can run even on an early abort ───
set "UV_EXE=%USERPROFILE%\.local\bin\uv.exe"
if not exist "%UV_EXE%" set "UV_EXE=uv"

set "FAIL_DETAIL=unknown error"
set "LOGDIR=%~dp0logs"
set "LOGFILE=%LOGDIR%\iim_update.log"
set "LOCKFILE=%~dp0iim_update.lock"
if not exist "%LOGDIR%" mkdir "%LOGDIR%"

REM ── Skip this run if a previous one is still going (e.g. long ──
REM    historical backfill inside iim_update.py) — avoid pile-up ──
if exist "%LOCKFILE%" (
    call :log "[SKIP] previous run still in progress (lock file present) — skipping this trigger"
    exit /b 0
)
echo %date% %time% > "%LOCKFILE%"

call :log "========================================"
call :log "[START] IIM update run"

REM ── Locate browser ──────────────────────────────────────────
set "CHROME_PATH="
if exist "%LOCALAPPDATA%\BraveSoftware\Brave-Browser\Application\brave.exe" (
    set "CHROME_PATH=%LOCALAPPDATA%\BraveSoftware\Brave-Browser\Application\brave.exe"
) else if exist "%PROGRAMFILES%\Google\Chrome\Application\chrome.exe" (
    set "CHROME_PATH=%PROGRAMFILES%\Google\Chrome\Application\chrome.exe"
) else if exist "%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe" (
    set "CHROME_PATH=%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"
)
if "%CHROME_PATH%"=="" (
    call :log "[ERROR] Chrome/Brave not found on this machine"
    set "FAIL_DETAIL=Chrome/Brave not found on this machine"
    goto :cleanup_fail
)

REM ── Make sure a headless CDP browser is up, reusing the ─────
REM    existing logged-in profile so no login prompt is needed ─
curl -s --connect-timeout 2 http://localhost:9222/json/version >nul 2>&1
if errorlevel 1 (
    call :log "[CDP] starting headless browser on port 9222..."
    start "" /min "%CHROME_PATH%" --headless=new --remote-debugging-port=9222 --remote-allow-origins=* --user-data-dir="%~dp0..\chrome-profile" https://asia-web.jsterp.com
    timeout /t 5 /nobreak >nul
) else (
    call :log "[CDP] port 9222 already up, reusing"
)

set MAX_RETRY=3
set ATTEMPT=0

:retry
set /a ATTEMPT+=1
call :log "[RUN] attempt %ATTEMPT%/%MAX_RETRY%"

"%UV_EXE%" run --with requests --with websocket-client --with python-dotenv iim_update.py >> "%LOGFILE%" 2>&1
if errorlevel 1 (
    call :log "[ERROR] iim_update.py failed on attempt %ATTEMPT%"
    set "FAIL_DETAIL=iim_update.py failed (attempt %ATTEMPT%)"
    goto :maybe_retry
)

"%UV_EXE%" run --with requests upload_supabase.py --run-start %RUN_START% >> "%LOGFILE%" 2>&1
if errorlevel 1 (
    call :log "[ERROR] upload_supabase.py failed on attempt %ATTEMPT%"
    set "FAIL_DETAIL=upload_supabase.py failed (attempt %ATTEMPT%)"
    goto :maybe_retry
)

call :log "[OK] run complete"
goto :cleanup_ok

:maybe_retry
if %ATTEMPT% lss %MAX_RETRY% (
    call :log "[RETRY] waiting 30s before retry %ATTEMPT%..."
    timeout /t 30 /nobreak >nul
    goto :retry
)
call :log "[FAILED] all %MAX_RETRY% attempts failed, giving up for this cycle"
goto :cleanup_fail

:cleanup_ok
del "%LOCKFILE%" >nul 2>&1
exit /b 0

:cleanup_fail
REM ── Record the failure in iim_run_logs so the web panel shows it ──
"%UV_EXE%" run --with requests upload_supabase.py --log-error "!FAIL_DETAIL!" --run-start %RUN_START% >> "%LOGFILE%" 2>&1
del "%LOCKFILE%" >nul 2>&1
exit /b 1

:log
echo %date% %time%  %~1 >> "%LOGFILE%"
exit /b 0
