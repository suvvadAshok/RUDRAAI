"""Vercel tools for RUDRA Agent chat backed by the encrypted Credential Vault & exact-content Approval Gateway."""
from __future__ import annotations

from typing import Any

from app.adapters.vercel_adapter import register_vercel_capabilities, vercel_adapter
from app.capabilities.policy import capability_policy_gateway
from app.tools.registry import tool_registry


def _ensure_vercel_registered() -> None:
    register_vercel_capabilities()


def _not_connected_payload() -> dict[str, Any]:
    return {
        "status": "not_connected",
        "connected": False,
        "message": (
            "Vercel is not connected yet. Create a Vercel Access Token at https://vercel.com/account/tokens, "
            "then open Capability Hub -> Connected Platforms -> Vercel -> Link Token."
        ),
    }


@tool_registry.register(
    name="vercel_account_status",
    description="Checks whether Vercel is connected in the encrypted vault and returns the authenticated Vercel username/email.",
)
def vercel_account_status() -> dict[str, Any]:
    _ensure_vercel_registered()
    if not vercel_adapter.has_connection():
        return _not_connected_payload()
    res = vercel_adapter.invoke("vercel.get_user", {}, actor="agent")
    if not res.success:
        return {"status": "error", "connected": False, "message": res.error or "Failed to verify Vercel connection."}
    data = dict(res.output or {})
    data["status"] = "success"
    return data


@tool_registry.register(
    name="vercel_list_projects",
    description="Lists projects in the connected Vercel account along with framework, linked GitHub repo, and latest deployment URL.",
)
def vercel_list_projects(limit: int = 20, team_id: str = "") -> dict[str, Any]:
    _ensure_vercel_registered()
    if not vercel_adapter.has_connection():
        return _not_connected_payload()
    args: dict[str, Any] = {"limit": limit}
    if team_id:
        args["team_id"] = team_id
    res = vercel_adapter.invoke("vercel.list_projects", args, actor="agent")
    if not res.success:
        return {"status": "error", "message": res.error or "Could not list Vercel projects."}
    data = dict(res.output or {})
    data["status"] = "success"
    return data


@tool_registry.register(
    name="vercel_list_deployments",
    description="Lists recent Vercel deployments, states (READY/BUILDING/ERROR), and live URLs across your account or for a specific project.",
)
def vercel_list_deployments(project: str = "", limit: int = 10, team_id: str = "") -> dict[str, Any]:
    _ensure_vercel_registered()
    if not vercel_adapter.has_connection():
        return _not_connected_payload()
    args: dict[str, Any] = {"limit": limit}
    if project:
        args["project"] = project
    if team_id:
        args["team_id"] = team_id
    res = vercel_adapter.invoke("vercel.list_deployments", args, actor="agent")
    if not res.success:
        return {"status": "error", "message": res.error or "Could not list Vercel deployments."}
    data = dict(res.output or {})
    data["status"] = "success"
    return data


@tool_registry.register(
    name="vercel_get_deployment_logs",
    description=(
        "Fetches the actual error code, error message, and build log lines for a Vercel deployment "
        "(defaults to the latest failed deployment of the specified project)."
    ),
)
def vercel_get_deployment_logs(
    project: str = "",
    deployment_id: str = "",
    limit: int = 80,
    team_id: str = "",
) -> dict[str, Any]:
    _ensure_vercel_registered()
    if not vercel_adapter.has_connection():
        return _not_connected_payload()
    args: dict[str, Any] = {"limit": limit}
    if project:
        args["project"] = project
    if deployment_id:
        args["deployment_id"] = deployment_id
    if team_id:
        args["team_id"] = team_id
    res = vercel_adapter.invoke("vercel.get_deployment_logs", args, actor="agent")
    if not res.success:
        return {"status": "error", "message": res.error or "Could not fetch Vercel deployment logs."}
    data = dict(res.output or {})
    data["status"] = "success"
    return data


@tool_registry.register(
    name="vercel_list_env_vars",
    description="Lists environment variable key names and target environments for a Vercel project (never exposes secret values).",
)
def vercel_list_env_vars(project: str, team_id: str = "") -> dict[str, Any]:
    _ensure_vercel_registered()
    if not vercel_adapter.has_connection():
        return _not_connected_payload()
    args: dict[str, Any] = {"project": project}
    if team_id:
        args["team_id"] = team_id
    res = vercel_adapter.invoke("vercel.list_env_vars", args, actor="agent")
    if not res.success:
        return {"status": "error", "message": res.error or f"Could not list env vars for '{project}'."}
    data = dict(res.output or {})
    data["status"] = "success"
    return data


@tool_registry.register(
    name="vercel_create_project",
    description=(
        "Proposes creating a Vercel project (optionally linked to a GitHub repo '<owner>/<repo>'). "
        "Requires explicit user confirmation via vercel_confirm_action before executing."
    ),
)
def vercel_create_project(
    name: str,
    github_repo: str = "",
    framework: str = "",
    root_directory: str = "",
    team_id: str = "",
) -> dict[str, Any]:
    _ensure_vercel_registered()
    if not vercel_adapter.has_connection():
        return _not_connected_payload()
    args: dict[str, Any] = {"name": name}
    if github_repo:
        args["github_repo"] = github_repo
    if framework:
        args["framework"] = framework
    if root_directory:
        args["root_directory"] = root_directory
    if team_id:
        args["team_id"] = team_id
    res = vercel_adapter.invoke("vercel.create_project", args, actor="agent")
    if res.status == "approval_required" and res.approval_id:
        summary = f"Create Vercel project '{name}'" + (f" linked to GitHub '{github_repo}'" if github_repo else "")
        vercel_adapter.record_pending_action(
            res.approval_id,
            capability_id="vercel.create_project",
            arguments=args,
            summary=summary,
        )
        return {
            "status": "approval_required",
            "approval_id": res.approval_id,
            "summary": summary,
            "arguments": args,
        }
    if not res.success:
        return {"status": "error", "message": res.error or "Could not create Vercel project."}
    data = dict(res.output or {})
    data["status"] = "success"
    return data


@tool_registry.register(
    name="vercel_trigger_deploy",
    description=(
        "Proposes triggering a Vercel deployment for a project or linked GitHub repo (production or preview). "
        "Requires explicit user confirmation via vercel_confirm_action before deploying."
    ),
)
def vercel_trigger_deploy(
    project: str,
    github_repo: str = "",
    ref: str = "",
    target: str = "production",
    team_id: str = "",
) -> dict[str, Any]:
    _ensure_vercel_registered()
    if not vercel_adapter.has_connection():
        return _not_connected_payload()
    args: dict[str, Any] = {"project": project, "target": target or "production"}
    if github_repo:
        args["github_repo"] = github_repo
    if ref:
        args["ref"] = ref
    if team_id:
        args["team_id"] = team_id
    res = vercel_adapter.invoke("vercel.trigger_deploy", args, actor="agent")
    if res.status == "approval_required" and res.approval_id:
        summary = f"Deploy '{project}' ({args['target']})" + (f" from `{github_repo}`" if github_repo else "") + (f" branch `{ref}`" if ref else "")
        vercel_adapter.record_pending_action(
            res.approval_id,
            capability_id="vercel.trigger_deploy",
            arguments=args,
            summary=summary,
        )
        return {
            "status": "approval_required",
            "approval_id": res.approval_id,
            "summary": summary,
            "arguments": args,
        }
    if not res.success:
        return {"status": "error", "message": res.error or "Could not trigger Vercel deployment."}
    data = dict(res.output or {})
    data["status"] = "success"
    return data


@tool_registry.register(
    name="vercel_set_env_var",
    description=(
        "Proposes creating or updating an encrypted environment variable on a Vercel project. "
        "Requires explicit user confirmation via vercel_confirm_action before applying."
    ),
)
def vercel_set_env_var(
    project: str,
    key: str,
    value: str,
    targets: list[str] | None = None,
    team_id: str = "",
) -> dict[str, Any]:
    _ensure_vercel_registered()
    if not vercel_adapter.has_connection():
        return _not_connected_payload()
    args: dict[str, Any] = {
        "project": project,
        "key": key,
        "value": value,
        "targets": targets or ["production", "preview", "development"],
    }
    if team_id:
        args["team_id"] = team_id
    res = vercel_adapter.invoke("vercel.set_env_var", args, actor="agent")
    if res.status == "approval_required" and res.approval_id:
        # Never leak secret value in approval summary!
        summary = f"Set encrypted Vercel env var `{key}` on project `{project}` ({', '.join(args['targets'])})"
        vercel_adapter.record_pending_action(
            res.approval_id,
            capability_id="vercel.set_env_var",
            arguments=args,
            summary=summary,
        )
        return {
            "status": "approval_required",
            "approval_id": res.approval_id,
            "summary": summary,
            "arguments": {"project": project, "key": key, "targets": args["targets"]},
        }
    if not res.success:
        return {"status": "error", "message": res.error or f"Could not set env var '{key}' for '{project}'."}
    data = dict(res.output or {})
    data["status"] = "success"
    return data


@tool_registry.register(
    name="vercel_confirm_action",
    description="Approves (or rejects) a pending Vercel project creation or deployment action after explicit user confirmation.",
)
def vercel_confirm_action(approval_id: str = "", approve: bool = True) -> dict[str, Any]:
    _ensure_vercel_registered()
    pending = vercel_adapter.get_pending_action(approval_id or None)
    if pending is None:
        return {
            "status": "error",
            "message": "No pending Vercel action found waiting for confirmation.",
        }
    aid = str(pending["approval_id"])
    try:
        capability_policy_gateway.decide_approval(aid, approve=approve, actor="user_chat_confirmed")
    except Exception as exc:
        vercel_adapter.pop_pending_action(aid)
        return {"status": "error", "message": str(exc)}

    vercel_adapter.pop_pending_action(aid)
    if not approve:
        return {"status": "rejected", "approval_id": aid, "summary": pending.get("summary", "")}

    res = vercel_adapter.invoke(
        str(pending["capability_id"]),
        dict(pending["arguments"]),
        account_id=str(pending.get("account_id") or "default"),
        approval_id=aid,
        actor="user_chat_confirmed",
    )
    if not res.success:
        return {"status": "error", "approval_id": aid, "message": res.error or "Vercel action failed after approval."}
    data = dict(res.output or {})
    data["status"] = "success"
    data["capability_id"] = pending["capability_id"]
    data["approval_id"] = aid
    return data
