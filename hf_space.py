import os
from pathlib import Path
import platform
import subprocess
import sys
import threading
import time

# 1. Force Indian Standard Time (IST), fast IPv4 Ollama host, and permanent warm model cache in 16GB RAM
os.environ.setdefault("TZ", "Asia/Kolkata")
os.environ.setdefault("OLLAMA_HOST", "http://127.0.0.1:11434")
os.environ.setdefault("OLLAMA_TEXT_KEEP_ALIVE", "24h")
os.environ.setdefault("OLLAMA_NUM_PARALLEL", "2")
os.environ.setdefault("OLLAMA_MAX_LOADED_MODELS", "1")
if hasattr(time, "tzset"):
    try:
        time.tzset()
    except Exception:
        pass

# 2. Switch working directory and sys.path to apps/backend
ROOT_DIR = Path(__file__).resolve().parent
BACKEND_DIR = ROOT_DIR / "apps" / "backend"
(BACKEND_DIR / "data" / "screenshots").mkdir(parents=True, exist_ok=True)
(BACKEND_DIR / "data" / "night_reports").mkdir(parents=True, exist_ok=True)
(BACKEND_DIR / "data" / "chroma").mkdir(parents=True, exist_ok=True)

os.chdir(str(BACKEND_DIR))
sys.path = [p for p in sys.path if Path(p or ".").resolve() != ROOT_DIR]
sys.path.insert(0, str(BACKEND_DIR))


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
            print("[RUDRA Cloud] Downloading standalone Linux Ollama (.tar.zst) into /tmp/ollama...")
            ollama_dir.mkdir(parents=True, exist_ok=True)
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
            print(f"[RUDRA Cloud] Pulling '{model_name}' into Space RAM...")
            subprocess.run([str(ollama_bin), "pull", model_name], check=False)
            print(f"[RUDRA Cloud] Pre-warming '{model_name}' permanently in RAM (keep_alive=24h)...")
            subprocess.run(
                [
                    "curl", "-fsS", "-X", "POST", "http://127.0.0.1:11434/api/chat",
                    "-H", "Content-Type: application/json",
                    "-d", f'{{"model":"{model_name}","messages":[{{"role":"user","content":"ok"}}],"keep_alive":"24h","options":{{"num_predict":1}}}}',
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )
            print(f"[RUDRA Cloud] Ollama model '{model_name}' is warm, online and ready!")
    except Exception as e:
        print(f"[RUDRA Cloud] Userspace Ollama setup note: {e}")


threading.Thread(target=_ensure_userspace_ollama_on_linux, daemon=True).start()

# 3. Import RUDRA services and start core background daemons (Organizer/Alarms & Health Monitor)
#    Note: Telegram daemon is intentionally removed/disabled on server so RUDRA core runs lean & conflict-free.
from typing import Any
from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel
import gradio as gr
try:
    import spaces

    @spaces.GPU
    def _rudra_zerogpu_accelerate(prompt: str = "ready") -> str:
        return f"ZeroGPU Ready: {prompt}"
except Exception:
    def _rudra_zerogpu_accelerate(prompt: str = "ready") -> str:
        return prompt

from app.api.v1.agent import router as agent_router
from app.api.v1.briefing import router as briefing_router
from app.api.v1.chat import router as chat_router
from app.api.v1.email import router as email_router
from app.api.v1.health import router as health_router
from app.api.v1.health_monitor import router as health_monitor_router
from app.api.v1.memory import router as memory_router
from app.api.v1.models import router as models_router
from app.api.v1.organizer import router as organizer_router
from app.api.v1.phone import router as phone_router
from app.api.v1.trader import router as trader_router
from app.core.config import settings
from app.db.base import Base
from app.db.database import engine
import app.db.models
import app.tools
from app.exceptions.handlers import register_exception_handlers
from app.services.agent_service import agent_service
from app.services.health_monitor_service import health_monitor_service
from app.services.laptop_bridge_service import laptop_bridge_service
from app.services.ollama_service import ollama_service
from app.services.organizer_service import organizer_service

Base.metadata.create_all(bind=engine)
health_monitor_service.start_daemon()
organizer_service.start_daemon()


# 4. FastAPI Cloud API & Cloud-to-Laptop Bridge Endpoints (authenticated with shared bridge secret)
fastapi_app = FastAPI(title="RUDRA AI — 24/7 Cloud Personal Assistant & Desktop API")
register_exception_handlers(fastapi_app)


class LaptopResultPayload(BaseModel):
    id: str
    result: dict[str, Any]


def _require_bridge_auth(x_bridge_secret: str | None = Header(default=None)):
    if not laptop_bridge_service.verify_secret(x_bridge_secret):
        raise HTTPException(status_code=401, detail="Invalid RUDRA bridge secret.")


@fastapi_app.get("/api/laptop/status")
def laptop_bridge_status(x_bridge_secret: str | None = Header(default=None)):
    _require_bridge_auth(x_bridge_secret)
    return laptop_bridge_service.get_status()


@fastapi_app.get("/api/laptop/poll")
def laptop_bridge_poll(
    hostname: str | None = None,
    os_info: str | None = None,
    battery_percent: float | None = None,
    power_plugged: bool | None = None,
    wait: float = 18.0,
    x_bridge_secret: str | None = Header(default=None),
):
    _require_bridge_auth(x_bridge_secret)
    cmd = laptop_bridge_service.poll_next_command(
        hostname=hostname,
        os_info=os_info,
        battery_percent=battery_percent,
        power_plugged=power_plugged,
        wait_seconds=wait,
    )
    return {"command": cmd}


@fastapi_app.post("/api/laptop/result")
def laptop_bridge_result(
    payload: LaptopResultPayload,
    x_bridge_secret: str | None = Header(default=None),
):
    _require_bridge_auth(x_bridge_secret)
    laptop_bridge_service.submit_result(payload.id, payload.result)
    return {"ok": True}


# Mount all core RUDRA /api/v1/* endpoints for the Desktop Floating Widget (protected by shared secret)
_auth_deps = [Depends(_require_bridge_auth)]
for _router in (
    health_router,
    models_router,
    chat_router,
    agent_router,
    health_monitor_router,
    memory_router,
    briefing_router,
    email_router,
    organizer_router,
    trader_router,
    phone_router,
):
    fastapi_app.include_router(_router, prefix=settings.API_V1_PREFIX, dependencies=_auth_deps)


def chat_with_rudra(message: str, history: list, persona_choice: str):
    if not (message or "").strip():
        return ""
    p = "companion" if "companion" in (persona_choice or "").lower() else "jarvis"
    res = agent_service.run_agent(user_message=message.strip(), persona=p)
    reply = res.get("response", "Done.")
    tools = res.get("tools_executed", [])
    if tools:
        badges = " | ".join([f"`{t.get('tool')}`" for t in tools])
        return f"⚙️ *Executed: {badges}*\n\n{reply}"
    return reply


def get_system_bridge_status():
    ollama_ok = ollama_service.is_connected()
    lp = laptop_bridge_service.get_status()
    lp_host = lp["telemetry"].get("hostname") or "Windows Laptop"
    lp_batt = lp["telemetry"].get("battery_percent")
    batt_txt = f", Battery {lp_batt}%" if lp_batt is not None else ""
    lp_line = (
        f"🟢 ONLINE (`{lp_host}`{batt_txt})"
        if lp["online"]
        else "⚪ OFFLINE (Launch Rudra AI desktop widget on your laptop)"
    )
    return (
        f"### ⚡ RUDRA 24/7 Cloud Personal Assistant Status\n"
        f"- **Cloud AI Engine (Ollama `{settings.OLLAMA_TEXT_MODEL}`):** {'🟢 ONLINE' if ollama_ok else '🟡 Starting / Pulling model...'}\n"
        f"- **Desktop Widget API (`/api/v1/*`):** 🟢 ONLINE (Secured)\n"
        f"- **Windows Laptop Bridge:** {lp_line}\n"
        f"- **Timezone:** `Asia/Kolkata (IST)`"
    )


with gr.Blocks(title="RUDRA AI — 24/7 Personal Assistant") as demo:
    gr.Markdown("# ⚡ RUDRA AI — 24/7 Personal Assistant & Laptop Controller")
    gr.Markdown(get_system_bridge_status)
    persona_radio = gr.Radio(
        choices=["Jarvis (Tactical Chief of Staff)", "Companion (Warm Best Friend)"],
        value="Jarvis (Tactical Chief of Staff)",
        label="Active Persona",
    )
    gr.ChatInterface(
        fn=chat_with_rudra,
        additional_inputs=[persona_radio],
    )
    with gr.Accordion("⚡ ZeroGPU Hardware Acceleration Status", open=False):
        gpu_btn = gr.Button("Check ZeroGPU Node")
        gpu_out = gr.Textbox(label="ZeroGPU Status")
        gpu_btn.click(fn=_rudra_zerogpu_accelerate, inputs=[], outputs=[gpu_out])

app = gr.mount_gradio_app(fastapi_app, demo, path="/", ssr_mode=False)

if __name__ == "__main__":
    import uvicorn

    port = int(os.environ.get("PORT", 7860))
    print(f"[RUDRA Cloud] Starting FastAPI + Gradio server on 0.0.0.0:{port} (GRADIO_SERVER_PORT={os.environ.get('GRADIO_SERVER_PORT')})")
    uvicorn.run(app, host="0.0.0.0", port=port)
