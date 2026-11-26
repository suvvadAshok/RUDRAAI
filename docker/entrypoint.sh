#!/usr/bin/env bash
set -e

echo "============================================================"
echo " ⚡ RUDRA AI // 24/7 HUGGING FACE SPACES CONTAINER STARTING"
echo " Timezone: ${TZ:-Asia/Kolkata} | Port: ${PORT:-7860}"
echo "============================================================"

# 1. Start local Ollama server in the background (16GB RAM available on HF Spaces!)
export OLLAMA_HOST="http://127.0.0.1:11434"
ollama serve > /tmp/ollama.log 2>&1 &

# 2. Pull the configured model in background so FastAPI & Telegram bot come online immediately
(
    sleep 4
    MODEL_NAME="${OLLAMA_TEXT_MODEL:-qwen2.5:3b}"
    echo "[Ollama] Pulling model ${MODEL_NAME} in background..."
    ollama pull "${MODEL_NAME}" || true
    echo "[Ollama] Model ${MODEL_NAME} ready!"
) &

# 3. Ensure writable data directories exist
mkdir -p /app/apps/backend/data/screenshots /app/apps/backend/data/night_reports /app/apps/backend/data/chroma

# 4. Launch RUDRA FastAPI Backend & Telegram + Organizer + Phone Daemons on port 7860
cd /app/apps/backend
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-7860}"

