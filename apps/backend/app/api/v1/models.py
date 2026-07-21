from fastapi import APIRouter

from app.schemas.models_schema import (
    ModelInfo,
    ModelsResponse,
    SelectModelRequest,
    SelectModelResponse,
)
from app.services.ollama_service import ollama_service

router = APIRouter(
    prefix="/models",
    tags=["Models"],
)


@router.get("/", summary="List available models", response_model=ModelsResponse)
def get_models():
    response = ollama_service.list_models()

    models = [ModelInfo(**model) for model in response]

    return ModelsResponse(
        active_model=ollama_service.get_active_model(),
        models=models,
    )


@router.post(
    "/select",
    response_model=SelectModelResponse,
)
def select_model(request: SelectModelRequest):
    active_model = ollama_service.set_active_model(request.model)

    return SelectModelResponse(
        message="Active model updated successfully.",
        active_model=active_model,
    )