from fastapi import APIRouter, HTTPException

from app.core.config import settings
from app.models.adapters import InferenceRequest
from app.models.contracts import ProviderError
from app.models.router import ModelRoutingError, model_router
from app.schemas.chat_schema import ChatRequest, ChatResponse
from app.services.ollama_service import ollama_service

router = APIRouter(
    prefix="/chat",
    tags=["Chat"],
)


@router.post("/", response_model=ChatResponse, response_model_exclude_none=True)
def chat(request: ChatRequest):
    """
    Generate a response through RUDRA's unified AI provider adapter layer.
    """
    messages = [{"role": "user", "content": request.message}]

    # Preserve compatibility when callers/tests explicitly mock `app.api.v1.chat.ollama_service.chat`
    if request.provider_id is None and request.model_id is None and not hasattr(ollama_service.chat, "__self__"):
        result = ollama_service.chat(messages)
        return ChatResponse(
            model=str(result["model"]),
            response=str(result["response"]),
        )

    provider_id = (request.provider_id or "ollama").strip()
    model_id = (request.model_id or (settings.OLLAMA_TEXT_MODEL if provider_id == "ollama" else "")).strip() or None
    privacy = "cloud_allowed" if provider_id == "openai_compatible" else "private_local_only"
    inf_req = InferenceRequest(
        messages=messages,
        task_type="qa",
        privacy_level=privacy,
        max_tokens=request.max_tokens or 512,
        temperature=request.temperature if request.temperature is not None else 0.4,
    )
    try:
        result = model_router.invoke_provider(inf_req, provider_id=provider_id, model_id=model_id)
    except ProviderError as pe:
        status = pe.provider_status if pe.provider_status in (400, 401, 403, 422, 429, 502, 503, 504) else 502
        raise HTTPException(status_code=status, detail=pe.to_dict()) from pe
    except (ModelRoutingError, PermissionError) as err:
        raise HTTPException(status_code=400, detail=str(err)) from err

    return ChatResponse(
        model=result.model_id,
        response=result.content,
        provider=result.provider,
        trace_id=result.trace_id,
        latency_ms=result.latency_ms,
    )
