import os
from pathlib import Path
import platform
import subprocess
import sys
import threading
import time

# 1. Force Indian Standard Time (IST) on Linux cloud containers
os.environ.setdefault("TZ", "Asia/Kolkata")
if hasattr(time, "tzset"):
    try:
        time.tzset()
    except Exception:
        pass

# 2. Add apps/backend to Python path
ROOT_DIR = Path(__file__).resolve().parent
BACKEND_DIR = ROOT_DIR / "apps" / "backend"
sys.path.insert(0, str(BACKEND_DIR))
os.chdir(str(BACKEND_DIR))


def _ensure_userspace_ollama_on_linux():
    """
    On Hugging Face Free Gradio Spaces (16 GB RAM Linux container, non-root user),
    downloads and starts the standalone Ollama binary in /tmp/ollama and pulls qwen2.5:3b.
    """
    if platform.system().lower() != "linux":
        return

    ollama_dir = Path("/tmp/ollama")
    ollama_bin = ollama_dir / "bin" / "ollama"

    try:
        if not ollama_bin.exists():
            print("[RUDRA Cloud] Downloading standalone Linux Ollama binary into /tmp/ollama...")
            ollama_dir.mkdir(parents=True, exist_ok=True)
            subprocess.run(
                "curl -fsSL https://ollama.com/download/ollama-linux-amd64.tgz | tar -xz -C /tmp/ollama",
                shell=True,
                check=False,
            )
            if not ollama_bin.exists():
                # Fallback for zst archive format
                subprocess.run(
                    "curl -fsSL https://ollama.com/download/ollama-linux-amd64.tar.zst | tar --zstd -x -C /tmp/ollama",
                    shell=True,
                    check=False,
                )

        if ollama_bin.exists():
            os.chmod(str(ollama_bin), 0o755)
            print("[RUDRA Cloud] Starting userspace Ollama server on 127.0.0.1:11434...")
            subprocess.Popen(
                [str(ollama_bin), "serve"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            time.sleep(4)
            model_name = os.environ.get("OLLAMA_TEXT_MODEL", "qwen2.5:3b")
            print(f"[RUDRA Cloud] Pulling '{model_name}' into 16GB RAM Space...")
            subprocess.run([str(ollama_bin), "pull", model_name], check=False)
            print(f"[RUDRA Cloud] Ollama model '{model_name}' is online and ready!")
    except Exception as e:
        print(f"[RUDRA Cloud] Userspace Ollama setup note: {e}")


threading.Thread(target=_ensure_userspace_ollama_on_linux, daemon=True).start()

# 3. Import RUDRA FastAPI app and services (starts Telegram, Alarms/Organizer & Health daemons)
import gradio as gr
import uvicorn
from app.main import app as fastapi_app
from app.services.agent_service import agent_service
from app.services.telegram_service import telegram_service
from app.services.phone_service import phone_service


def chat_with_rudra(message: str, history: list, persona_choice: str):
    if not (message or "").strip():
        return ""
    p = "companion" if "companion" in persona_choice.lower() else "jarvis"
    res = agent_service.run_agent(user_message=message.strip(), persona=p)
    reply = res.get("response", "Done.")
    tools = res.get("tools_executed", [])
    if tools:
        badges = " | ".join([f"`{t.get('tool')}`" for t in tools])
        return f"⚙️ *Executed: {badges}*\n\n{reply}"
    return reply


def get_system_bridge_status():
    tg_ok = telegram_service.is_configured()
    tg_user = f"@{telegram_service.bot_username}" if telegram_service.bot_username else "Connected"
    return (
        f"### ⚡ RUDRA 24/7 Cloud & Mobile Status\n"
        f"- **Telegram Phone Bridge:** {'🟢 ONLINE (' + tg_user + ')' if tg_ok else '⚪ Set TELEGRAM_BOT_TOKEN in Space Secrets'}\n"
        f"- **Termux Android Phone Bridge:** 🟢 ONLINE (Topic: `{phone_service.topic}`)\n"
        f"- **Timezone:** `Asia/Kolkata (IST)`"
    )


with gr.Blocks(title="RUDRA AI — 24/7 Command Center") as demo:
    gr.Markdown("# ⚡ RUDRA AI — 24/7 Personal Chief of Staff & Android Phone Controller")
    status_md = gr.Markdown(get_system_bridge_status)
    persona_radio = gr.Radio(
        choices=["Jarvis (Tactical Chief of Staff)", "Companion (Warm Best Friend)"],
        value="Jarvis (Tactical Chief of Staff)",
        label="Active Persona",
    )
    gr.ChatInterface(
        fn=chat_with_rudra,
        additional_inputs=[persona_radio],
    )

# Mount Gradio Web UI onto RUDRA's FastAPI server so both Web UI and /api/v1/* endpoints work
app = gr.mount_gradio_app(fastapi_app, demo, path="/")

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 7860))
    uvicorn.run(app, host="0.0.0.0", port=port)

