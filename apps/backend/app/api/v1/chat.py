from fastapi import APIRouter

from app.schemas.chat_schema import ChatRequest, ChatResponse
from app.services.ollama_service import ollama_service

router = APIRouter(
    prefix="/chat",
    tags=["Chat"],
)


@router.post("/", response_model=ChatResponse)
def chat(request: ChatRequest):
    """
    Generate a response using the active Ollama model.
    """
    result = ollama_service.chat([{"role": "user", "content": request.message}])

    return ChatResponse(
        model=result["model"],
        response=result["response"],
    )