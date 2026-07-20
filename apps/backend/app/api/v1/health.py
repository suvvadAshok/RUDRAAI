from fastapi import APIRouter

from app.core.config import settings

router = APIRouter(
    prefix="/health",
    tags=["Health"],
)


@router.get("/")
def health():
    return {
        "status": "healthy",
        "version": settings.APP_VERSION,
        "ollama": {
            "connected": False,
        },
    }