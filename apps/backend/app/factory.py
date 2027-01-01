import os
from collections.abc import Sequence
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI
from fastapi.responses import HTMLResponse

import app.db.models
import app.tools  # noqa: F401 - register tools into tool_registry
from app.api.v1.agent import router as agent_router
from app.api.v1.briefing import router as briefing_router
from app.api.v1.chat import router as chat_router
from app.api.v1.email import router as email_router
from app.api.v1.health import router as health_router
from app.api.v1.health_monitor import router as health_monitor_router
from app.api.v1.job_hunter import router as job_hunter_router
from app.api.v1.memory import router as memory_router
from app.api.v1.models import router as models_router
from app.api.v1.organizer import router as organizer_router
from app.api.v1.phone import router as phone_router
from app.api.v1.providers import router as providers_router
from app.api.v1.stock_studio import router as stock_studio_router
from app.api.v1.telegram import router as telegram_router
from app.api.v1.trader import router as trader_router
from app.api.v1.voice import router as voice_router
from app.api.v2.capability_router import capability_router as v2_capability_router
from app.api.v2.router import router as v2_router
from app.api.v2.ws_router import ws_router as v2_ws_router
from app.core.config import settings
from app.db.database import engine
from app.db.migrations import run_migrations
from app.exceptions.handlers import register_exception_handlers
from app.observability.middleware import observability_middleware
from app.safety.auth import require_auth
from app.services.health_monitor_service import health_monitor_service
from app.services.ollama_service import ollama_service
from app.services.organizer_service import organizer_service
from app.services.telegram_service import telegram_service

DEFAULT_APP_DESCRIPTION = """
    RudraAI Backend API - Jarvis & Companion Desktop Intelligence

    Features:
    - Health Check & System Telemetry
    - Ollama Model Management
    - Standard Chat & Vision
    - Policy-Checked Jarvis Agent with Safe Desktop Automation
    - Live News & Current Affairs Engine
    - Alarms, Wake-Up Briefing, Daily Schedule & Idea Vault
    - Interactive Learning Buddy & Night-Shift Autonomous Worker
    - Proactive Health & Screen Monitoring Daemon
    - Long-Term Memory & Vector Store
    - Real-time Voice Engine (STT & Persona TTS)
"""


@asynccontextmanager
async def default_lifespan(app: FastAPI):
    health_monitor_service.start_daemon()
    organizer_service.start_daemon()
    if settings.ENABLE_TELEGRAM:
        telegram_service.start_daemon()
    if not os.environ.get("PYTEST_CURRENT_TEST"):
        ollama_service.warmup_active_model_async()
    yield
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
    enforce_auth: bool = True,
    router_dependencies: Sequence[Any] | None = None,
) -> FastAPI:
    """
    Unified FastAPI application factory shared by local (`app.main`) and cloud (`hf_space.py`) entrypoints.
    Enforces central authentication on every sensitive router while keeping only liveness probes public.
    """
    run_migrations(engine)

    app = FastAPI(
        title=title or settings.APP_NAME,
        version=version or settings.APP_VERSION,
        description=description if description is not None else DEFAULT_APP_DESCRIPTION,
        lifespan=default_lifespan if enable_lifespan else None,
    )

    register_exception_handlers(app)
    app.middleware("http")(observability_middleware)

    if include_root:
        @app.get("/", tags=["Root"])
        def root():
            return {
                "status": "online",
                "app": settings.APP_NAME,
                "version": settings.APP_VERSION,
                "ui_url": "/ui",
                "docs_url": "/docs",
                "health_check": f"{settings.API_V1_PREFIX}/health",
            }

        @app.get("/ui", tags=["UI"], response_class=HTMLResponse)
        def visual_hud():
            hud_path = Path(__file__).resolve().parent / "ui" / "dashboard.html"
            if hud_path.exists():
                return HTMLResponse(hud_path.read_text(encoding="utf-8"))
            return HTMLResponse("<h1>RUDRA HUD asset missing</h1>", status_code=404)

    # Public liveness/health router (no sensitive data exposed)
    app.include_router(
        health_router,
        prefix=settings.API_V1_PREFIX,
    )

    protected_routers = [
        models_router,
        providers_router,
        chat_router,
        agent_router,
        health_monitor_router,
        memory_router,
        briefing_router,
        email_router,
        organizer_router,
        trader_router,
        stock_studio_router,
        job_hunter_router,
        phone_router,
    ]
    if include_voice:
        protected_routers.insert(5, voice_router)
    if include_telegram:
        protected_routers.insert(-1, telegram_router)

    deps: list[Any] = []
    if enforce_auth:
        deps.append(Depends(require_auth))
    if router_dependencies:
        deps.extend(router_dependencies)

    for router in protected_routers:
        app.include_router(
            router,
            prefix=settings.API_V1_PREFIX,
            dependencies=deps or None,
        )

    # Mount RUDRA v2 control plane (/api/v2/*) under the exact same central auth & policy boundary
    app.include_router(
        v2_router,
        prefix="/api/v2",
        dependencies=deps or None,
    )
    app.include_router(
        v2_capability_router,
        prefix="/api/v2",
        dependencies=deps or None,
    )
    # Authenticated WebSocket gateway (verifies per-device HMAC/token directly on WS handshake)
    app.include_router(
        v2_ws_router,
        prefix="/api/v2",
    )

    return app
