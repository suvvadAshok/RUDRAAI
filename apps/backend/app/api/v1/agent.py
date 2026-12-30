import json
import re
from typing import Any

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response

from app.db.models.conversation import Conversation
from app.db.models.message import Message
from app.db.session import SessionLocal
from app.observability.redaction import redact_secrets
from app.schemas.agent import (
    AgentChatRequest,
    AgentChatResponse,
    DirectToolExecuteRequest,
    DirectToolExecuteResponse,
)
from app.services.agent_service import agent_service
from app.tools.registry import tool_registry

router = APIRouter(prefix="/agent", tags=["Agent"])


def _safe_filename_slug(text: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9._-]+", "_", (text or "conversation").strip()).strip("._-")
    return (slug[:48] or "conversation").lower()


def _format_conversation_markdown(conv: Conversation, messages: list[Message]) -> str:
    lines = [
        f"# {conv.title}",
        "",
        f"- **Conversation ID:** `{conv.id}`",
        f"- **Created:** {conv.created_at.isoformat() if conv.created_at else ''}",
        f"- **Updated:** {conv.updated_at.isoformat() if conv.updated_at else ''}",
        f"- **Messages:** {len(messages)}",
        "",
        "---",
        "",
    ]
    for msg in messages:
        speaker = "User" if (msg.role or "").lower() == "user" else "RUDRA"
        ts = msg.created_at.strftime("%Y-%m-%d %H:%M:%S UTC") if msg.created_at else ""
        lines.append(f"### {speaker}" + (f" ({ts})" if ts else ""))
        lines.append("")
        lines.append((msg.content or "").strip())
        lines.append("")
    return redact_secrets("\n".join(lines).strip() + "\n")


@router.post("/chat", response_model=AgentChatResponse)
def agent_chat(request: AgentChatRequest):
    """
    Execute a natural language prompt (and optional shared image(s)) through the Rudra AI Agent.
    The agent autonomously reasons, calls OS/system tools, or runs local vision analysis.
    """
    has_images = bool((request.image_base64 or "").strip()) or bool(request.images)
    if not (request.message or "").strip() and not has_images:
        raise HTTPException(status_code=400, detail="Please enter a message or attach at least one image.")
    try:
        images_payload = (
            [{"image_base64": item.image_base64, "image_name": item.image_name} for item in request.images]
            if request.images
            else None
        )
        result = agent_service.run_agent(
            user_message=request.message,
            conversation_id=request.conversation_id,
            persona=request.persona,
            image_base64=request.image_base64,
            image_name=request.image_name,
            images=images_payload,
            provider_id=request.provider_id,
            model_id=request.model_id,
        )
        return result
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve)) from ve
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)) from e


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


@router.get("/conversations")
def list_conversations(limit: int = Query(default=50, ge=1, le=200)) -> dict[str, Any]:
    """Lists saved chat conversations ordered by most recently active."""
    with SessionLocal() as db:
        convs = (
            db.query(Conversation)
            .order_by(Conversation.updated_at.desc(), Conversation.created_at.desc())
            .limit(limit)
            .all()
        )
        items: list[dict[str, Any]] = []
        for c in convs:
            msgs = (
                db.query(Message)
                .filter(Message.conversation_id == c.id)
                .order_by(Message.created_at.asc())
                .all()
            )
            last_msg = msgs[-1] if msgs else None
            last_activity = (last_msg.created_at if last_msg and last_msg.created_at else c.updated_at or c.created_at)
            preview = ((last_msg.content if last_msg else "") or "").strip().replace("\n", " ")[:120]
            items.append(
                {
                    "id": c.id,
                    "title": c.title,
                    "created_at": c.created_at.isoformat() if c.created_at else None,
                    "updated_at": last_activity.isoformat() if last_activity else None,
                    "message_count": len(msgs),
                    "preview": preview,
                }
            )
        items.sort(key=lambda item: item.get("updated_at") or item.get("created_at") or "", reverse=True)
        return {"count": len(items), "conversations": items}


@router.get("/conversations/{conversation_id}")
def get_conversation_history(conversation_id: str) -> dict[str, Any]:
    """Returns full ordered message history for a saved conversation so the user can resume the exact thread."""
    with SessionLocal() as db:
        conv = db.query(Conversation).filter(Conversation.id == conversation_id).first()
        if not conv:
            raise HTTPException(status_code=404, detail=f"Conversation '{conversation_id}' not found.")
        msgs = (
            db.query(Message)
            .filter(Message.conversation_id == conv.id)
            .order_by(Message.created_at.asc())
            .all()
        )
        return {
            "id": conv.id,
            "title": conv.title,
            "created_at": conv.created_at.isoformat() if conv.created_at else None,
            "updated_at": conv.updated_at.isoformat() if conv.updated_at else None,
            "message_count": len(msgs),
            "messages": [
                {
                    "id": m.id,
                    "role": m.role,
                    "content": m.content,
                    "created_at": m.created_at.isoformat() if m.created_at else None,
                }
                for m in msgs
            ],
        }


@router.get("/conversations/{conversation_id}/export")
def export_conversation(
    conversation_id: str,
    format: str = Query(default="md", pattern="^(md|json)$"),
) -> Response:
    """Downloads a saved conversation as a clean Markdown (.md) or JSON (.json) file (with secrets redacted)."""
    with SessionLocal() as db:
        conv = db.query(Conversation).filter(Conversation.id == conversation_id).first()
        if not conv:
            raise HTTPException(status_code=404, detail=f"Conversation '{conversation_id}' not found.")
        msgs = (
            db.query(Message)
            .filter(Message.conversation_id == conv.id)
            .order_by(Message.created_at.asc())
            .all()
        )
        slug = _safe_filename_slug(conv.title)
        short_id = conv.id[:8]
        if format == "json":
            payload = {
                "id": conv.id,
                "title": conv.title,
                "created_at": conv.created_at.isoformat() if conv.created_at else None,
                "updated_at": conv.updated_at.isoformat() if conv.updated_at else None,
                "message_count": len(msgs),
                "messages": [
                    {
                        "id": m.id,
                        "role": m.role,
                        "content": redact_secrets(m.content or ""),
                        "created_at": m.created_at.isoformat() if m.created_at else None,
                    }
                    for m in msgs
                ],
            }
            body = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
            return Response(
                content=body,
                media_type="application/json; charset=utf-8",
                headers={"Content-Disposition": f'attachment; filename="rudra_{slug}_{short_id}.json"'},
            )

        md_body = _format_conversation_markdown(conv, msgs)
        return Response(
            content=md_body,
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="rudra_{slug}_{short_id}.md"'},
        )


@router.delete("/conversations/{conversation_id}")
def delete_conversation(conversation_id: str) -> dict[str, Any]:
    """Deletes a saved conversation and its messages."""
    with SessionLocal() as db:
        conv = db.query(Conversation).filter(Conversation.id == conversation_id).first()
        if not conv:
            raise HTTPException(status_code=404, detail=f"Conversation '{conversation_id}' not found.")
        db.query(Message).filter(Message.conversation_id == conv.id).delete()
        db.delete(conv)
        db.commit()
        return {"status": "deleted", "conversation_id": conversation_id}
