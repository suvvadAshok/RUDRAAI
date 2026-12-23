@echo off
title RUDRA Windows Agent
cd /d "%~dp0"
.\apps\backend\.venv\Scripts\python.exe scripts\connect_laptop.py
pause
