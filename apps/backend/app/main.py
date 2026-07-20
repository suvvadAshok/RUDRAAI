from fastapi import FastAPI

from app.api.v1.health import router as health_router
from app.api.v1.models import router as models_router
from app.core.config import settings

app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description="Backend API for RudraAI",
)

app.include_router(
    health_router,
    prefix=settings.API_V1_PREFIX,
)

app.include_router(
    models_router,
    prefix=settings.API_V1_PREFIX,
)