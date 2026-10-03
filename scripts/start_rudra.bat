@echo off
title Rudra AI Launcher
cd /d "%~dp0\.."
echo Starting Rudra AI...
if exist "apps\backend\.venv\Scripts\python.exe" (
    "apps\backend\.venv\Scripts\python.exe" scripts\start_rudra.py
) else (
    python scripts\start_rudra.py
)
pause
