from fastapi import APIRouter, HTTPException
from app.schemas.agent import (
    AgentChatRequest,
    AgentChatResponse,
    DirectToolExecuteRequest,
    DirectToolExecuteResponse,
)
from app.services.agent_service import agent_service
from app.tools.registry import tool_registry

router = APIRouter(prefix="/agent", tags=["Agent"])


@router.post("/chat", response_model=AgentChatResponse)
def agent_chat(request: AgentChatRequest):
    """
    Execute a natural language prompt through the Rudra AI Agent.
    The agent autonomously reasons, calls OS/system tools, and responds in character.
    """
    try:
        result = agent_service.run_agent(
            user_message=request.message,
            conversation_id=request.conversation_id,
            persona=request.persona,
        )
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/tools")
def list_available_tools():
    """
    Returns the list of all registered tools and operations available to the agent.
    """
    tools = tool_registry.get_all_tools()
    return {
        "count": len(tools),
        "tools": [
            {
                "name": t.name,
                "description": t.description,
            }
            for t in tools
        ],
    }


@router.post("/execute", response_model=DirectToolExecuteResponse)
def execute_tool_directly(request: DirectToolExecuteRequest):
    """
    Directly invoke any registered tool by name with provided arguments.
    """
    result = tool_registry.execute_tool(request.tool_name, request.arguments)
    return {
        "tool_name": request.tool_name,
        "success": result.get("success", False),
        "result": result.get("result"),
        "error": result.get("error"),
    }
