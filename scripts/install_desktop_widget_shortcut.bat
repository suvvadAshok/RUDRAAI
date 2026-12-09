@echo off
title Install Rudra AI Desktop Widget Shortcut
cd /d "%~dp0\.."
set "ROOT=%CD%"
set "PYTHONW=%ROOT%\apps\backend\.venv\Scripts\pythonw.exe"
if not exist "%PYTHONW%" set "PYTHONW=pythonw.exe"
set "SCRIPT=%ROOT%\scripts\launch_rudra_widget.pyw"
set "ICON=%ROOT%\apps\desktop\assets\rudra.ico"

if not exist "%ICON%" (
    if exist "%ROOT%\apps\backend\.venv\Scripts\python.exe" (
        "%ROOT%\apps\backend\.venv\Scripts\python.exe" "%ROOT%\scripts\generate_icon.py"
    ) else (
        python "%ROOT%\scripts\generate_icon.py"
    )
)

powershell -NoProfile -Command "$desktop = [Environment]::GetFolderPath('Desktop'); $lnk = Join-Path $desktop 'Rudra AI.lnk'; $ws = New-Object -ComObject WScript.Shell; $s = $ws.CreateShortcut($lnk); $s.TargetPath = '%PYTHONW%'; $s.Arguments = '\"%SCRIPT%\"'; $s.WorkingDirectory = '%ROOT%'; $s.IconLocation = '%ICON%,0'; $s.Description = 'Launch Rudra AI Floating Desktop Widget & Backend'; $s.Save(); Write-Output $lnk"

echo.
echo [OK] Created "Rudra AI" desktop shortcut!
echo Double-click "Rudra AI" on your Desktop anytime to launch the floating widget.
if /I not "%~1"=="/silent" pause
