from fastapi import APIRouter, HTTPException

from apps.backend.app.schemas.models_schema import ModelInfo, ModelsResponse
from app.services.ollama_service import ollama_service

router = APIRouter(
    prefix="/models",
    tags=["Models"],
)

# Temporary in-memory active model
ACTIVE_MODEL = None


@router.get("/", response_model=ModelsResponse)
def get_models():
    global ACTIVE_MODEL

    try:
        response = ollama_service.list_models()

        models = []

        for model in response.models:
            models.append(
                ModelInfo(
                    name=model.model,
                    size=model.size,
                )
            )

        if ACTIVE_MODEL is None and models:
            ACTIVE_MODEL = models[0].name

        return ModelsResponse(
            active_model=ACTIVE_MODEL,
            models=models,
        )

    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=str(e),
        )