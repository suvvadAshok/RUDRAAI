from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, description="User prompt")
    stream: bool = False
    provider_id: str | None = Field(default=None, description="Optional AI provider override (e.g. 'ollama', 'openai_compatible').")
    model_id: str | None = Field(default=None, description="Optional model override served by the selected provider.")
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    max_tokens: int | None = Field(default=None, ge=16, le=4096)


class ChatResponse(BaseModel):
    model: str
    response: str
    provider: str | None = None
    trace_id: str | None = None
    latency_ms: float | None = None
