#!/usr/bin/env bash
# RUDRA AI — Reproducible Linux/macOS Installer & Bootstrap Script (Phase 11)
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BACKEND_DIR="$ROOT_DIR/apps/backend"
VENV_DIR="$BACKEND_DIR/.venv"
VENV_PY="$VENV_DIR/bin/python"

echo "=== RUDRA AI Installer ==="

if [[ ! -x "$VENV_PY" ]]; then
  echo "[1/4] Creating Python virtual environment at $VENV_DIR..."
  python3 -m venv "$VENV_DIR"
else
  echo "[1/4] Existing virtual environment found at $VENV_DIR."
fi

echo "[2/4] Installing backend dependencies..."
"$VENV_PY" -m pip install --upgrade pip
"$VENV_PY" -m pip install -r "$BACKEND_DIR/requirements.txt"

if [[ ! -f "$ROOT_DIR/.env" && -f "$ROOT_DIR/.env.example" ]]; then
  echo "[3/4] Copying .env.example -> .env (set RUDRA_API_TOKEN before starting)..."
  cp "$ROOT_DIR/.env.example" "$ROOT_DIR/.env"
else
  echo "[3/4] Preserving existing .env configuration."
fi

echo "[4/4] Running environment doctor and inventory verification..."
"$VENV_PY" "$ROOT_DIR/scripts/check_env.py" --skip-ollama
"$VENV_PY" "$ROOT_DIR/scripts/generate_inventory.py" --check

echo ""
echo "RUDRA installation verified!"
echo "Start Backend: cd apps/backend && ./.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000"
