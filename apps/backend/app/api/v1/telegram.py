from pydantic import BaseModel
from fastapi import APIRouter

from app.services.telegram_service import telegram_service

router = APIRouter(prefix="/telegram", tags=["Telegram Phone Bridge (Remote Access from Anywhere)"])


class TelegramConfigRequest(BaseModel):
    bot_token: str
    allowed_chat_id: str | None = None


class TelegramNotifyRequest(BaseModel):
    title: str = "Rudra Notification"
    message: str


@router.get("/status")
def get_telegram_status():
    return {
        "configured": telegram_service.is_configured(),
        "bot_username": telegram_service.bot_username,
        "allowed_chat_id": telegram_service.allowed_chat_id,
        "last_active_chat_id": telegram_service.last_active_chat_id,
        "polling_active": telegram_service.polling_active,
        "last_poll_error": telegram_service.last_poll_error,
        "info": telegram_service.get_bot_info() if telegram_service.is_configured() else None,
    }


@router.post("/config")
def configure_telegram(payload: TelegramConfigRequest):
    return telegram_service.configure(
        bot_token=payload.bot_token,
        allowed_chat_id=payload.allowed_chat_id,
    )


@router.post("/notify")
def send_phone_notification(payload: TelegramNotifyRequest):
    sent = telegram_service.send_push_notification(title=payload.title, message=payload.message)
    return {"sent": sent}

