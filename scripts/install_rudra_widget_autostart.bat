@echo off
title Install Rudra AI Desktop Widget Auto-Start
cd /d "%~dp0\.."
set "ROOT=%CD%"
set "PYTHONW=%ROOT%\apps\backend\.venv\Scripts\pythonw.exe"
if not exist "%PYTHONW%" set "PYTHONW=pythonw.exe"
set "SCRIPT=%ROOT%\scripts\launch_rudra_widget.pyw"
set "ICON=%ROOT%\apps\desktop\assets\rudra.ico"
set "STARTUP=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\RudraAIWidget.lnk"

powershell -NoProfile -Command "$ws = New-Object -ComObject WScript.Shell; $s = $ws.CreateShortcut('%STARTUP%'); $s.TargetPath = '%PYTHONW%'; $s.Arguments = '\"%SCRIPT%\"'; $s.WorkingDirectory = '%ROOT%'; $s.IconLocation = '%ICON%,0'; $s.Description = 'Auto-start Rudra AI Floating Desktop Widget'; $s.Save()"

echo.
echo [OK] Installed Windows Startup shortcut:
echo      %STARTUP%
echo.
echo Rudra AI's floating widget will now start automatically when Windows boots.
if /I not "%~1"=="/silent" pause
