from pydantic import BaseModel

class ModelInfo(BaseModel):
    name: str
    size: int

class ModelsResponse(BaseModel):
    active_model: str | None
    models: list[ModelInfo]

class SelectModelRequest(BaseModel):
    model: str

class SelectModelResponse(BaseModel):
    message: str
    active_model: str