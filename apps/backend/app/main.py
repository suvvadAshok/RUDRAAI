from contextlib import asynccontextmanager
from fastapi import FastAPI

from app.api.v1.health import router as health_router
from app.api.v1.models import router as models_router
from app.api.v1.chat import router as chat_router
from app.api.v1.agent import router as agent_router
from app.api.v1.health_monitor import router as health_monitor_router
from app.api.v1.memory import router as memory_router
from app.api.v1.voice import router as voice_router
from app.api.v1.briefing import router as briefing_router
from app.api.v1.email import router as email_router
from app.api.v1.organizer import router as organizer_router
from app.api.v1.trader import router as trader_router
from app.api.v1.telegram import router as telegram_router
from app.api.v1.phone import router as phone_router
from app.core.config import settings
from app.exceptions.handlers import register_exception_handlers
from app.middleware.logging import logging_middleware
from app.db.database import engine
from app.db.base import Base
from app.services.health_monitor_service import health_monitor_service
from app.services.organizer_service import organizer_service
from app.services.telegram_service import telegram_service
import app.db.models
import app.tools

# Ensure database tables exist
Base.metadata.create_all(bind=engine)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: Start health monitor & organizer/alarm/night-shift daemons
    # Telegram bot is disabled by default (opt-in via ENABLE_TELEGRAM=true)
    health_monitor_service.start_daemon()
    organizer_service.start_daemon()
    if settings.ENABLE_TELEGRAM:
        telegram_service.start_daemon()
    yield
    # Shutdown: Stop daemons
    if settings.ENABLE_TELEGRAM:
        telegram_service.stop_daemon()
    organizer_service.stop_daemon()
    health_monitor_service.stop_daemon()


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    lifespan=lifespan,
    description="""
    RudraAI Backend API - Jarvis & Companion Desktop Intelligence

    Features:
    - Health Check & System Telemetry
    - Ollama Model Management
    - Standard Chat & Vision
    - Autonomous Jarvis Agent with full Laptop OS Automation
    - Live News & Current Affairs Engine
    - Alarms, Wake-Up Briefing, Daily Schedule & Idea Vault
    - Interactive Learning Buddy & Night-Shift Autonomous Worker
    - Proactive Health & Screen Monitoring Daemon
    - Long-Term Memory & Vector Store
    - Real-time Voice Engine (STT & Persona TTS)
    """,
)

register_exception_handlers(app)
app.middleware("http")(logging_middleware)


@app.get("/", tags=["Root"])
def root():
    return {
        "status": "online",
        "app": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "docs_url": "/docs",
        "health_check": f"{settings.API_V1_PREFIX}/health",
    }

app.include_router(
    health_router,
    prefix=settings.API_V1_PREFIX,
)

app.include_router(
    models_router,
    prefix=settings.API_V1_PREFIX,
)

app.include_router(
    chat_router,
    prefix=settings.API_V1_PREFIX,
)

app.include_router(
    agent_router,
    prefix=settings.API_V1_PREFIX,
)

app.include_router(
    health_monitor_router,
    prefix=settings.API_V1_PREFIX,
)

app.include_router(
    memory_router,
    prefix=settings.API_V1_PREFIX,
)

app.include_router(
    voice_router,
    prefix=settings.API_V1_PREFIX,
)

app.include_router(
    briefing_router,
    prefix=settings.API_V1_PREFIX,
)

app.include_router(
    email_router,
    prefix=settings.API_V1_PREFIX,
)

app.include_router(
    organizer_router,
    prefix=settings.API_V1_PREFIX,
)

app.include_router(
    trader_router,
    prefix=settings.API_V1_PREFIX,
)

app.include_router(
    telegram_router,
    prefix=settings.API_V1_PREFIX,
)

app.include_router(
    phone_router,
    prefix=settings.API_V1_PREFIX,
)
