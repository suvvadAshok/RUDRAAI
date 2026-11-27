@echo off
title Install Rudra Laptop Agent Auto-Start
cd /d "%~dp0\.."
set "ROOT=%CD%"
set "PYTHONW=%ROOT%\apps\backend\.venv\Scripts\pythonw.exe"
if not exist "%PYTHONW%" set "PYTHONW=pythonw.exe"
set "SCRIPT=%ROOT%\scripts\laptop_agent.py"
set "STARTUP=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\RudraLaptopAgent.lnk"

powershell -NoProfile -Command "$ws = New-Object -ComObject WScript.Shell; $s = $ws.CreateShortcut('%STARTUP%'); $s.TargetPath = '%PYTHONW%'; $s.Arguments = '\"%SCRIPT%\"'; $s.WorkingDirectory = '%ROOT%'; $s.Description = 'Rudra Lightweight Laptop Bridge Agent'; $s.Save()"

echo.
echo [OK] Installed silent Windows Startup shortcut:
echo      %STARTUP%
echo.
echo Rudra Laptop Agent will now start automatically in the background whenever Windows boots!
echo (To uninstall, delete that shortcut from your Startup folder.)
pause
