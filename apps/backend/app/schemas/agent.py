from typing import Any

from pydantic import BaseModel, Field


class AgentChatImageItem(BaseModel):
    image_base64: str = Field(..., description="Base64-encoded image or data URL.")
    image_name: str | None = Field(None, description="Optional filename of the uploaded image.")


class AgentChatRequest(BaseModel):
    message: str = Field("", description="User message or instruction to the agent (optional when image(s) are attached).")
    conversation_id: str | None = Field(None, description="Optional conversation ID for history tracking.")
    persona: str = Field("jarvis", description="Persona mode: 'jarvis' or 'companion'.")
    image_base64: str | None = Field(None, description="Optional single base64-encoded image or data URL (legacy/shortcut).")
    image_name: str | None = Field(None, description="Optional filename of the single uploaded image.")
    images: list[AgentChatImageItem] | None = Field(
        None,
        description="Optional list of up to 4 base64-encoded images to analyze, compare, or solve locally.",
    )
    provider_id: str | None = Field(
        None,
        description="Optional AI provider override (e.g. 'ollama', 'openai_compatible', 'deterministic').",
    )
    model_id: str | None = Field(
        None,
        description="Optional model override served by the selected provider (e.g. 'qwen2.5:3b').",
    )


class ToolExecutionItem(BaseModel):
    tool: str
    arguments: dict[str, Any]
    result: Any


class AgentChatResponse(BaseModel):
    conversation_id: str
    response: str
    tools_executed: list[ToolExecutionItem] = []
    model: str
    provider: str = "ollama"
    trace_id: str | None = None
    pending_approval: dict[str, Any] | None = None
    file_diffs: list[dict[str, Any]] = Field(default_factory=list)


class ConversationUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200, description="New conversation title.")
    is_pinned: bool | None = Field(default=None, description="Pin or unpin the conversation at the top of the sidebar.")


class DirectToolExecuteRequest(BaseModel):
    tool_name: str
    arguments: dict[str, Any] = Field(default_factory=dict)


class DirectToolExecuteResponse(BaseModel):
    tool_name: str
    success: bool
    result: Any = None
    error: str | None = None
