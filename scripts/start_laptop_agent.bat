@echo off
title Rudra Laptop Agent (Hybrid Cloud Bridge)
cd /d "%~dp0\.."
echo Starting Rudra Lightweight Windows Laptop Agent...
if exist "apps\backend\.venv\Scripts\python.exe" (
    "apps\backend\.venv\Scripts\python.exe" scripts\laptop_agent.py
) else (
    python scripts\laptop_agent.py
)
pause
