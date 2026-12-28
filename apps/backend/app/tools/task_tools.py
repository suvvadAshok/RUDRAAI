"""Cross-session persistent Project & Task Tracker + MCP Integration Status tools."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from app.core.config import settings
from app.db.models.task import TaskRecord
from app.db.session import SessionLocal
from app.tools.registry import tool_registry

_VALID_PRIORITIES = ("low", "medium", "high", "urgent")
_VALID_STATUSES = ("todo", "in_progress", "done", "cancelled")


def _parse_task_meta(raw: str | None) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            return parsed
    except Exception:
        pass
    return {"note": raw}


@tool_registry.register(
    name="create_project_task",
    description=(
        "Creates a persistent cross-session task or project to-do item with optional project tag, priority "
        "(low/medium/high/urgent), and due date (YYYY-MM-DD)."
    ),
)
def create_project_task(
    title: str,
    project: str = "",
    priority: str = "medium",
    due_date: str = "",
    note: str = "",
) -> dict[str, Any]:
    clean_title = (title or "").strip()[:240]
    if not clean_title:
        return {"status": "error", "message": "Task title is required."}

    prio = (priority or "medium").strip().lower()
    if prio not in _VALID_PRIORITIES:
        prio = "medium"

    deadline_dt: datetime | None = None
    if (due_date or "").strip():
        try:
            deadline_dt = datetime.fromisoformat(due_date.strip().replace("Z", "+00:00")).replace(tzinfo=None)
        except Exception:
            deadline_dt = None

    meta = {
        "project": (project or "general").strip()[:80] or "general",
        "priority": prio,
        "due_date": (due_date or "").strip()[:40],
        "note": (note or "").strip()[:500],
    }

    with SessionLocal() as db:
        rec = TaskRecord(
            user_id="owner",
            goal=clean_title,
            status="todo",
            mode="project_task",
            deadline_at=deadline_dt,
            result_summary=json.dumps(meta),
        )
        db.add(rec)
        db.commit()
        db.refresh(rec)
        return {
            "status": "success",
            "task": {
                "id": rec.id[:8],
                "full_id": rec.id,
                "title": rec.goal,
                "status": rec.status,
                **meta,
            },
        }


@tool_registry.register(
    name="list_project_tasks",
    description="Lists persistent cross-session tasks filtered by project name or status ('open', 'todo', 'in_progress', 'done', 'all').",
)
def list_project_tasks(project: str = "", status: str = "open", limit: int = 20) -> dict[str, Any]:
    cap = max(1, min(int(limit), 50))
    proj_filter = (project or "").strip().lower()
    status_filter = (status or "open").strip().lower()

    with SessionLocal() as db:
        q = db.query(TaskRecord).filter(TaskRecord.mode == "project_task").order_by(TaskRecord.created_at.desc())
        rows = q.limit(150).all()

    items: list[dict[str, Any]] = []
    for row in rows:
        meta = _parse_task_meta(row.result_summary)
        row_proj = str(meta.get("project") or "general")
        if proj_filter and proj_filter not in row_proj.lower():
            continue
        if status_filter == "open" and row.status not in ("todo", "in_progress"):
            continue
        elif status_filter not in ("open", "all") and row.status != status_filter:
            continue
        items.append({
            "id": row.id[:8],
            "full_id": row.id,
            "title": row.goal,
            "status": row.status,
            "project": row_proj,
            "priority": meta.get("priority", "medium"),
            "due_date": meta.get("due_date", ""),
            "note": meta.get("note", ""),
        })
        if len(items) >= cap:
            break

    return {
        "status": "success",
        "count": len(items),
        "filter_project": project or "all",
        "filter_status": status_filter,
        "tasks": items,
    }


@tool_registry.register(
    name="update_project_task",
    description="Updates a persistent task's status ('todo', 'in_progress', 'done', 'cancelled') or note by short ID or title substring.",
)
def update_project_task(task_id_or_title: str, status: str = "done", note: str = "") -> dict[str, Any]:
    query = (task_id_or_title or "").strip().lower()
    if not query:
        return {"status": "error", "message": "Task ID or title is required."}
    new_status = (status or "done").strip().lower()
    if new_status not in _VALID_STATUSES:
        return {"status": "error", "message": f"Invalid status '{status}'. Use: {', '.join(_VALID_STATUSES)}."}

    with SessionLocal() as db:
        rows = (
            db.query(TaskRecord)
            .filter(TaskRecord.mode == "project_task")
            .order_by(TaskRecord.created_at.desc())
            .limit(100)
            .all()
        )
        target = None
        for row in rows:
            if row.id.lower().startswith(query) or query in (row.goal or "").lower():
                target = row
                break
        if target is None:
            return {"status": "error", "message": f"No project task found matching '{task_id_or_title}'."}

        meta = _parse_task_meta(target.result_summary)
        if note:
            meta["note"] = note.strip()[:500]
        target.status = new_status
        target.result_summary = json.dumps(meta)
        if new_status == "done":
            target.completed_at = datetime.now(timezone.utc).replace(tzinfo=None)
        db.commit()
        db.refresh(target)
        return {
            "status": "success",
            "task": {
                "id": target.id[:8],
                "title": target.goal,
                "status": target.status,
                "project": meta.get("project", "general"),
                "priority": meta.get("priority", "medium"),
                "note": meta.get("note", ""),
            },
        }


@tool_registry.register(
    name="mcp_list_servers_and_tools",
    description="Reports the status of RUDRA's MCP server/client bridge, connected MCP servers, and registered MCP-exposed tools.",
)
def mcp_list_servers_and_tools() -> dict[str, Any]:
    from app.integrations.mcp_bridge import scoped_mcp_server
    from app.integrations.mcp_client import mcp_client_lifecycle

    enabled = bool(settings.MCP_SERVER_ENABLED)
    try:
        exposed = scoped_mcp_server.list_tools() if hasattr(scoped_mcp_server, "list_tools") else []
    except Exception:
        exposed = []
    servers = [
        {"server_id": sid, "endpoint": info.get("endpoint"), "healthy": info.get("healthy", False)}
        for sid, info in getattr(mcp_client_lifecycle, "_servers", {}).items()
    ]
    return {
        "status": "success",
        "mcp_enabled": enabled,
        "max_risk_tier": settings.MCP_MAX_RISK_TIER,
        "connected_servers": servers,
        "exposed_tool_count": len(exposed),
        "exposed_tools": [t.get("name", str(t)) if isinstance(t, dict) else str(t) for t in exposed[:30]],
        "hint": (
            "MCP bridge is active. Use `mcp_connect_server` to connect an HTTPS or localhost MCP server."
            if enabled
            else "Local MCP client can discover HTTPS/localhost MCP servers via `mcp_connect_server`; set MCP_SERVER_ENABLED=true in .env to also expose RUDRA as an MCP server."
        ),
    }


@tool_registry.register(
    name="mcp_connect_server",
    description="Connects to an allowlisted HTTPS or localhost MCP server (initialize + tools/list) with SSRF and prompt-injection defenses.",
)
def mcp_connect_server(server_id: str, endpoint: str, auto_approve_safe_readonly: bool = True) -> dict[str, Any]:
    from app.integrations.mcp_client import mcp_client_lifecycle

    try:
        res = mcp_client_lifecycle.connect_and_discover(
            server_id=server_id,
            endpoint=endpoint,
            auto_approve_safe_readonly=auto_approve_safe_readonly,
            caller_id="agent",
        )
        return {"status": "success", **res}
    except Exception as exc:
        return {"status": "error", "message": str(exc)}
