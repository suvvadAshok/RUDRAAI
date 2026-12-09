from fastapi import APIRouter
from app.core.config import settings
from app.services.laptop_bridge_service import laptop_bridge_service
from app.services.ollama_service import ollama_service

router = APIRouter(
    prefix="/health",
    tags=["Health"],
)


@router.get("")
@router.get("/")
def health():
    connected = ollama_service.is_connected()
    return {
        "status": "healthy",
        "version": settings.APP_VERSION,
        "ollama": {
            "connected": connected,
            "text_model": settings.OLLAMA_TEXT_MODEL,
            "vision_model": settings.OLLAMA_VISION_MODEL,
        },
        "laptop_bridge": laptop_bridge_service.get_status(),
    }