from fastapi import APIRouter
from sqlalchemy import text

from app.core.config import settings
from app.db.database import engine
from app.services.laptop_bridge_service import laptop_bridge_service
from app.services.memory_service import memory_service
from app.services.ollama_service import ollama_service

router = APIRouter(
    prefix="/health",
    tags=["Health"],
)


def _check_database_ok() -> bool:
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


@router.get("")
@router.get("/")
def health():
    connected = ollama_service.is_connected()
    db_ok = _check_database_ok()
    chroma_ready = memory_service.chroma_collection is not None
    bridge_status = laptop_bridge_service.get_status()
    return {
        "status": "healthy" if db_ok else "degraded",
        "version": settings.APP_VERSION,
        "auth_enforced": settings.RUDRA_REQUIRE_AUTH,
        "database": {"connected": db_ok},
        "vector_store": {"chromadb_ready": chroma_ready},
        "ollama": {
            "connected": connected,
            "text_model": settings.OLLAMA_TEXT_MODEL,
            "vision_model": settings.OLLAMA_VISION_MODEL,
        },
        "laptop_bridge": {
            "online": bridge_status["online"],
            "relay_mode": bridge_status["relay_mode"],
            "last_seen_seconds_ago": bridge_status["last_seen_seconds_ago"],
        },
    }
