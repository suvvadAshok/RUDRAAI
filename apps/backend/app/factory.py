from contextlib import asynccontextmanager
from typing import Any, Sequence

from fastapi import FastAPI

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
from app.api.v1.telegram import router as telegram_router
from app.api.v1.trader import router as trader_router
from app.api.v1.voice import router as voice_router
from app.core.config import settings
from app.db.base import Base
from app.db.database import engine
import app.db.models  # noqa: F401 - register ORM models before create_all
import app.tools  # noqa: F401 - register tools into tool_registry
from app.exceptions.handlers import register_exception_handlers
from app.middleware.logging import logging_middleware
from app.services.health_monitor_service import health_monitor_service
from app.services.organizer_service import organizer_service
from app.services.telegram_service import telegram_service


DEFAULT_APP_DESCRIPTION = """
    RudraAI Backend API - Jarvis & Companion Desktop Intelligence

    Features:
    - Health Check & System Telemetry
    - Ollama Model Management
    - Standard Chat & Vision
    - Autonomous Jarvis Agent with Laptop OS Automation
    - Live News & Current Affairs Engine
    - Alarms, Wake-Up Briefing, Daily Schedule & Idea Vault
    - Interactive Learning Buddy & Night-Shift Autonomous Worker
    - Proactive Health & Screen Monitoring Daemon
    - Long-Term Memory & Vector Store
    - Real-time Voice Engine (STT & Persona TTS)
"""


@asynccontextmanager
async def default_lifespan(app: FastAPI):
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


def create_app(
    *,
    title: str | None = None,
    version: str | None = None,
    description: str | None = None,
    include_voice: bool = True,
    include_telegram: bool = True,
    include_root: bool = True,
    enable_lifespan: bool = True,
    router_dependencies: Sequence[Any] | None = None,
) -> FastAPI:
    """
    Unified FastAPI application factory shared by local (`app.main`) and cloud (`hf_space.py`) entrypoints.
    Ensures database setup, routers, middleware, and exception handlers stay consistent across modes.
    """
    Base.metadata.create_all(bind=engine)

    app = FastAPI(
        title=title or settings.APP_NAME,
        version=version or settings.APP_VERSION,
        description=description if description is not None else DEFAULT_APP_DESCRIPTION,
        lifespan=default_lifespan if enable_lifespan else None,
    )

    register_exception_handlers(app)
    app.middleware("http")(logging_middleware)

    if include_root:
        @app.get("/", tags=["Root"])
        def root():
            return {
                "status": "online",
                "app": settings.APP_NAME,
                "version": settings.APP_VERSION,
                "docs_url": "/docs",
                "health_check": f"{settings.API_V1_PREFIX}/health",
            }

    routers = [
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
    ]
    if include_voice:
        routers.insert(6, voice_router)
    if include_telegram:
        routers.insert(-1, telegram_router)

    deps = list(router_dependencies) if router_dependencies else None
    for router in routers:
        app.include_router(
            router,
            prefix=settings.API_V1_PREFIX,
            dependencies=deps,
        )

    return app
