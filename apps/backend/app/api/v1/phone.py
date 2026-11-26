from typing import Any
from fastapi import APIRouter, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel

from app.services.agent_service import agent_service
from app.services.phone_service import phone_service
from app.services.voice_service import voice_service

router = APIRouter(prefix="/phone", tags=["Android Phone Control (Termux 100% Free Bridge)"])


class PhoneActionRequest(BaseModel):
    action: str
    value: str = ""
    text: str = ""
    number: str = ""
    app: str = ""
    extra: dict[str, Any] | None = None


@router.get("/status")
def get_phone_status():
    return phone_service.get_status()


@router.post("/action")
def trigger_phone_action(payload: PhoneActionRequest):
    return phone_service.trigger_action(
        action=payload.action,
        value=payload.value,
        text=payload.text,
        number=payload.number,
        app=payload.app,
        extra=payload.extra,
    )


@router.get("/poll")
def poll_phone_command(battery: str | None = None, charging: bool | None = None):
    cmd = phone_service.poll_next_command(battery=battery, charging=charging)
    return {"command": cmd}


@router.post("/result")
def report_phone_result(payload: dict[str, Any]):
    phone_service.record_result(payload)
    return {"ok": True}


@router.get("/agent.py", response_class=PlainTextResponse)
def download_termux_agent(request: Request):
    host = request.headers.get("host") or "10.247.235.126:8000"
    scheme = request.url.scheme or "http"
    return phone_service.get_agent_script(server_url=f"{scheme}://{host}")


@router.get("/ask", response_class=PlainTextResponse)
@router.post("/ask", response_class=PlainTextResponse)
def ask_rudra_by_voice(q: str = "", persona: str = "jarvis"):
    """Hands-free Voice Assistant endpoint that returns clean spoken plain text."""
    if not q.strip():
        return "Hello Boss, I am listening."
    res = agent_service.run_agent(user_message=q.strip(), persona=persona)
    reply = res.get("response", "Done.")
    return voice_service.clean_text_for_speech(reply)
