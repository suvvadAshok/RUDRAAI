@echo off
setlocal enabledelayedexpansion
title RUDRA 100%% Local Control Center
cd /d "%~dp0"

REM Start local FastAPI backend minimized if port 8000 is not already listening
powershell -NoProfile -Command "if (-not (Test-NetConnection -ComputerName 127.0.0.1 -Port 8000 -InformationLevel Quiet)) { exit 1 }" >nul 2>&1
if errorlevel 1 (
    start /min "RUDRA Local Backend (127.0.0.1:8000)" cmd /c "cd /d "%~dp0apps\backend" && .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000"
    timeout /t 4 /nobreak >nul
)

REM Optional CLI fallback: run `start_local_rudra.bat --cli`
if /I "%~1"=="--cli" (
    ".\apps\backend\.venv\Scripts\python.exe" scripts\rudra_voice_control.py --url http://127.0.0.1:8000 --voice
    pause
    exit /b 0
)

REM Read RUDRA_API_TOKEN from local .env (kept strictly local on 127.0.0.1; immediately cleared from URL bar by the HUD)
set "RUDRA_TOKEN="
if exist ".env" (
    for /f "usebackq tokens=1,* delims==" %%A in (".env") do (
        if /I "%%A"=="RUDRA_API_TOKEN" set "RUDRA_TOKEN=%%~B"
    )
)
set "HUD_URL=http://127.0.0.1:8000/ui"
if not "!RUDRA_TOKEN!"=="" set "HUD_URL=http://127.0.0.1:8000/ui?token=!RUDRA_TOKEN!"

REM Launch RUDRA Visual Desktop HUD as a clean borderless app window (Edge or Chrome), fallback to default browser
set "BROWSER_EXE="
if exist "%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe" set "BROWSER_EXE=%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"
if not defined BROWSER_EXE if exist "%ProgramFiles%\Microsoft\Edge\Application\msedge.exe" set "BROWSER_EXE=%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"
if not defined BROWSER_EXE if exist "%ProgramFiles%\Google\Chrome\Application\chrome.exe" set "BROWSER_EXE=%ProgramFiles%\Google\Chrome\Application\chrome.exe"
if not defined BROWSER_EXE if exist "%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe" set "BROWSER_EXE=%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"

if defined BROWSER_EXE (
    start "" "!BROWSER_EXE!" "--app=!HUD_URL!" --window-size=1220,780
) else (
    start "" "!HUD_URL!"
)
exit /b 0
