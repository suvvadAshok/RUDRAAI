<#
.SYNOPSIS
    RUDRA AI — Reproducible Windows Installer & Bootstrap Script (Phase 11)
.DESCRIPTION
    Idempotently creates the backend Python virtual environment, installs dependencies,
    bootstraps .env from .env.example (without overwriting existing secrets), and runs
    environment + endpoint/tool inventory checks.
#>
$ErrorActionPreference = "Stop"

$RootDir = Split-Path -Parent $PSScriptRoot
$BackendDir = Join-Path $RootDir "apps\backend"
$VenvDir = Join-Path $BackendDir ".venv"
$VenvPython = Join-Path $VenvDir "Scripts\python.exe"

Write-Host "=== RUDRA AI Windows Installer ===" -ForegroundColor Cyan

if (-not (Test-Path $VenvPython)) {
    Write-Host "[1/4] Creating Python virtual environment at $VenvDir..."
    python -m venv $VenvDir
} else {
    Write-Host "[1/4] Existing virtual environment found at $VenvDir."
}

Write-Host "[2/4] Installing backend dependencies..."
& $VenvPython -m pip install --upgrade pip
& $VenvPython -m pip install -r (Join-Path $BackendDir "requirements.txt")

$EnvFile = Join-Path $RootDir ".env"
$EnvExample = Join-Path $RootDir ".env.example"
if (-not (Test-Path $EnvFile) -and (Test-Path $EnvExample)) {
    Write-Host "[3/4] Copying .env.example -> .env (please set RUDRA_API_TOKEN before starting)..."
    Copy-Item $EnvExample $EnvFile
} else {
    Write-Host "[3/4] Preserving existing .env configuration."
}

Write-Host "[4/4] Running environment doctor and inventory verification..."
& $VenvPython (Join-Path $RootDir "scripts\check_env.py") --skip-ollama
& $VenvPython (Join-Path $RootDir "scripts\generate_inventory.py") --check

Write-Host ""
Write-Host "RUDRA installation verified!" -ForegroundColor Green
Write-Host "Start Backend       : cd apps\backend; .\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000"
Write-Host "Start Windows Agent : .\apps\backend\.venv\Scripts\python.exe apps\windows-agent\main.py"
