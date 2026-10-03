from typing import Any
from pydantic import BaseModel, Field


class AgentChatRequest(BaseModel):
    message: str = Field(..., description="User message or instruction to the agent.")
    conversation_id: str | None = Field(None, description="Optional conversation ID for history tracking.")
    persona: str = Field("jarvis", description="Persona mode: 'jarvis' or 'companion'.")


class ToolExecutionItem(BaseModel):
    tool: str
    arguments: dict[str, Any]
    result: Any


class AgentChatResponse(BaseModel):
    conversation_id: str
    response: str
    tools_executed: list[ToolExecutionItem] = []
    model: str


class DirectToolExecuteRequest(BaseModel):
    tool_name: str
    arguments: dict[str, Any] = Field(default_factory=dict)


class DirectToolExecuteResponse(BaseModel):
    tool_name: str
    success: bool
    result: Any = None
    error: str | None = None
