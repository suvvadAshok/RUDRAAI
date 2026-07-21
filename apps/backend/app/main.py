from fastapi import FastAPI

from app.api.v1.health import router as health_router
from app.api.v1.models import router as models_router
from app.api.v1.chat import router as chat_router
from app.core.config import settings
from app.exceptions.handlers import register_exception_handlers
from app.middleware.logging import logging_middleware

app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description="""
    RudraAI Backend API

    Features:
    - Health Check
    - Ollama Model Management
    - AI Chat
    """,
)

register_exception_handlers(app)
app.middleware("http")(logging_middleware)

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