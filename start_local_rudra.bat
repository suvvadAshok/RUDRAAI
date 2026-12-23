@echo off
title RUDRA 100%% Local Control Center
cd /d "%~dp0"

echo ==============================================================
echo   Starting RUDRA 100%% Local Backend + Voice/System Controller
echo   Backend URL: http://127.0.0.1:8000
echo   Safety:      Press Esc anytime to interrupt desktop input
echo ==============================================================

REM Start local FastAPI backend in a dedicated window if port 8000 is not already listening
powershell -NoProfile -Command "if (-not (Test-NetConnection -ComputerName 127.0.0.1 -Port 8000 -InformationLevel Quiet)) { exit 1 }" >nul 2>&1
if errorlevel 1 (
    echo Starting local RUDRA FastAPI server on http://127.0.0.1:8000 ...
    start "RUDRA Local Backend (127.0.0.1:8000)" cmd /k "cd /d "%~dp0apps\backend" && .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000"
    echo Waiting 4 seconds for backend startup...
    timeout /t 4 /nobreak >nul
) else (
    echo Local RUDRA backend is already running on port 8000.
)

REM Launch local interactive Voice + Text controller
.\apps\backend\.venv\Scripts\python.exe scripts\rudra_voice_control.py --url http://127.0.0.1:8000 --voice
pause
