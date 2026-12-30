"""Read-only GitHub tools for RUDRA Agent chat backed by the encrypted Credential Vault & ExecutionBroker."""
from __future__ import annotations

from typing import Any

from app.adapters.github_adapter import github_adapter, register_github_capabilities
from app.tools.registry import tool_registry


def _ensure_github_registered() -> None:
    register_github_capabilities()


@tool_registry.register(
    name="github_account_status",
    description="Checks whether GitHub is connected in the local vault and returns the authenticated GitHub username, repository counts, and active token scopes.",
)
def github_account_status() -> dict[str, Any]:
    _ensure_github_registered()
    if not github_adapter.has_connection():
        return {
            "status": "not_connected",
            "connected": False,
            "message": "GitHub is not connected yet. Open Capability Hub -> Connected Platforms -> GitHub -> Link Token or OAuth Connect.",
        }
    res = github_adapter.invoke("github.get_user", {}, actor="agent")
    if not res.success:
        return {
            "status": "error",
            "connected": False,
            "message": res.error or "Failed to verify GitHub connection.",
        }
    data = dict(res.output or {})
    data["status"] = "success"
    return data


@tool_registry.register(
    name="github_list_repositories",
    description=(
        "Lists repositories for the connected GitHub account. "
        "Supports filter_mode: 'all', 'empty', 'single_file', 'empty_or_single', 'public', 'private', or 'forks'. "
        "Set check_single_file=True to also detect repositories that contain only 1 file at their root."
    ),
)
def github_list_repositories(
    filter_mode: str = "all",
    limit: int = 30,
    check_single_file: bool = False,
) -> dict[str, Any]:
    _ensure_github_registered()
    if not github_adapter.has_connection():
        return {
            "status": "not_connected",
            "connected": False,
            "message": "GitHub is not connected yet. Open Capability Hub -> Connected Platforms -> GitHub -> Link Token or OAuth Connect.",
        }
    res = github_adapter.invoke(
        "github.list_repos",
        {
            "filter_mode": filter_mode,
            "limit": limit,
            "check_single_file": check_single_file,
        },
        actor="agent",
    )
    if not res.success:
        return {
            "status": "error",
            "message": res.error or "Could not fetch GitHub repositories.",
        }
    data = dict(res.output or {})
    data["status"] = "success"
    return data


@tool_registry.register(
    name="github_get_repository",
    description="Gets metadata (stars, default branch, open issues, visibility, size, empty status) for a specific GitHub repository '<owner>/<repo>'.",
)
def github_get_repository(repo: str) -> dict[str, Any]:
    _ensure_github_registered()
    res = github_adapter.invoke("github.get_repo", {"repo": repo}, actor="agent")
    if not res.success:
        return {"status": "error", "message": res.error or f"Could not inspect repository '{repo}'."}
    data = dict(res.output or {})
    data["status"] = "success"
    return data


@tool_registry.register(
    name="github_list_issues",
    description="Lists open or closed GitHub issues for a specific repository '<owner>/<repo>'.",
)
def github_list_issues(repo: str, state: str = "open", limit: int = 10) -> dict[str, Any]:
    _ensure_github_registered()
    res = github_adapter.invoke("github.list_issues", {"repo": repo, "state": state, "limit": limit}, actor="agent")
    if not res.success:
        return {"status": "error", "message": res.error or f"Could not fetch issues for '{repo}'."}
    data = dict(res.output or {})
    data["status"] = "success"
    return data


@tool_registry.register(
    name="github_list_pull_requests",
    description="Lists open or closed GitHub pull requests for a specific repository '<owner>/<repo>'.",
)
def github_list_pull_requests(repo: str, state: str = "open", limit: int = 10) -> dict[str, Any]:
    _ensure_github_registered()
    res = github_adapter.invoke("github.list_prs", {"repo": repo, "state": state, "limit": limit}, actor="agent")
    if not res.success:
        return {"status": "error", "message": res.error or f"Could not fetch pull requests for '{repo}'."}
    data = dict(res.output or {})
    data["status"] = "success"
    return data


@tool_registry.register(
    name="github_discover_repo_skills",
    description=(
        "Uses connected GitHub access to statically inspect another GitHub repository ('owner/repo' or https://github.com/owner/repo) "
        "and list all SKILL.md skills inside it without cloning or running any code."
    ),
)
def github_discover_repo_skills(source: str) -> dict[str, Any]:
    from app.skills.inspector import discover_skills_in_github_repo

    try:
        info = discover_skills_in_github_repo(source)
        info["status"] = "success"
        return info
    except Exception as exc:
        return {"status": "error", "message": str(exc)}


@tool_registry.register(
    name="github_search_skill_repos",
    description="Searches GitHub for repositories containing agent skills matching a topic (read-only).",
)
def github_search_skill_repos(query: str, limit: int = 6) -> dict[str, Any]:
    from app.skills.inspector import search_github_skill_repos

    try:
        info = search_github_skill_repos(query, limit=limit)
        info["status"] = "success"
        return info
    except Exception as exc:
        return {"status": "error", "message": str(exc)}


@tool_registry.register(
    name="quarantine_github_skill",
    description=(
        "Statically fetches a skill from a GitHub repository into isolated quarantine, runs license & security checks "
        "(zero auto-execution), and returns an import_id awaiting explicit user confirmation before installation."
    ),
)
def quarantine_github_skill(source: str, subpath: str = "") -> dict[str, Any]:
    from app.skills.store import skill_store

    try:
        res = skill_store.quarantine_from_source(source, subpath=subpath, caller_id="agent")
        res["status"] = "quarantined"
        return res
    except Exception as exc:
        return {"status": "error", "message": str(exc)}


@tool_registry.register(
    name="confirm_and_install_skill",
    description=(
        "Installs and pins a previously quarantined skill ONLY after the user explicitly confirms it. "
        "Verifies SHA-256 checksum, license gate, and security scan before enabling."
    ),
)
def confirm_and_install_skill(
    import_id: str,
    allow_unknown_license: bool = False,
    allow_high_risk: bool = False,
) -> dict[str, Any]:
    from app.skills.store import skill_store

    try:
        return skill_store.approve_and_install(
            import_id,
            allow_unknown_license=allow_unknown_license,
            allow_high_risk=allow_high_risk,
            caller_id="user_chat_confirmed",
        )
    except Exception as exc:
        return {"status": "error", "message": str(exc)}


@tool_registry.register(
    name="list_skills_status",
    description="Lists all approved installed skills in RUDRA and any quarantined skill imports waiting for user confirmation.",
)
def list_skills_status() -> dict[str, Any]:
    from app.capabilities.catalog import capability_catalog
    from app.capabilities.schemas import CapabilityKind, CapabilityStatus, TrustState
    from app.skills.store import skill_store

    installed = [
        {
            "skill_id": mf.id,
            "name": mf.name,
            "version": mf.version,
            "description": mf.description,
            "source_url": mf.source.url,
            "license": mf.source.license,
            "triggers": list(mf.triggers or []),
        }
        for mf in capability_catalog.list_capabilities(kind=CapabilityKind.SKILL, status=CapabilityStatus.ENABLED)
        if mf.trust_state == TrustState.APPROVED
    ]
    pending = skill_store.list_pending_quarantines()
    return {
        "status": "success",
        "installed_count": len(installed),
        "installed": installed,
        "pending_count": len(pending),
        "pending": pending,
    }


@tool_registry.register(
    name="reject_quarantined_skill",
    description="Discards a pending quarantined skill import without installing it.",
)
def reject_quarantined_skill(import_id: str) -> dict[str, Any]:
    from app.skills.store import skill_store

    try:
        return skill_store.reject_quarantine(import_id, caller_id="user_chat")
    except Exception as exc:
        return {"status": "error", "message": str(exc)}


@tool_registry.register(
    name="github_create_repository",
    description=(
        "Proposes creating a new GitHub repository under the connected account. "
        "Requires explicit user confirmation via github_confirm_action before creating."
    ),
)
def github_create_repository(
    name: str,
    description: str = "",
    private: bool = False,
    auto_init: bool = True,
) -> dict[str, Any]:
    _ensure_github_registered()
    if not github_adapter.has_connection():
        return {
            "status": "not_connected",
            "connected": False,
            "message": "GitHub is not connected yet. Open Capability Hub -> Connected Platforms -> GitHub -> Link Token.",
        }
    args: dict[str, Any] = {
        "name": name.strip(),
        "description": description.strip(),
        "private": bool(private),
        "auto_init": bool(auto_init),
    }
    res = github_adapter.invoke("github.create_repo", args, actor="agent")
    if res.status == "approval_required" and res.approval_id:
        vis = "Private" if private else "Public"
        summary = f"Create {vis} GitHub repository '{args['name']}'" + (f" ({args['description']})" if args["description"] else "")
        github_adapter.record_pending_action(
            res.approval_id,
            capability_id="github.create_repo",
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
        return {"status": "error", "message": res.error or "Could not create GitHub repository."}
    data = dict(res.output or {})
    data["status"] = "success"
    return data


@tool_registry.register(
    name="github_confirm_action",
    description="Approves (or rejects) a pending confirmation-gated GitHub write action such as creating a repository.",
)
def github_confirm_action(approval_id: str = "", approve: bool = True) -> dict[str, Any]:
    from app.capabilities.policy import capability_policy_gateway

    _ensure_github_registered()
    pending = github_adapter.get_pending_action(approval_id or None)
    if pending is None:
        return {"status": "error", "message": "No pending GitHub action found waiting for confirmation."}
    aid = str(pending["approval_id"])
    try:
        capability_policy_gateway.decide_approval(aid, approve=approve, actor="user_chat_confirmed")
    except Exception as exc:
        github_adapter.pop_pending_action(aid)
        return {"status": "error", "message": str(exc)}

    github_adapter.pop_pending_action(aid)
    if not approve:
        return {"status": "rejected", "approval_id": aid, "summary": pending.get("summary", "")}

    res = github_adapter.invoke(
        str(pending["capability_id"]),
        dict(pending["arguments"]),
        account_id=str(pending.get("account_id") or "default"),
        approval_id=aid,
        actor="user_chat_confirmed",
    )
    if not res.success:
        return {"status": "error", "approval_id": aid, "message": res.error or "GitHub action failed after approval."}
    data = dict(res.output or {})
    data["status"] = "success"
    data["capability_id"] = pending["capability_id"]
    data["approval_id"] = aid
    return data


@tool_registry.register(
    name="github_push_local_folder",
    description=(
        "Scans an approved local folder (e.g. Desktop/my-project), strictly skips .env/secrets/node_modules/dist/db files, "
        "and proposes pushing the clean source files to a GitHub repository (creates repo if missing). "
        "Requires explicit user confirmation via github_confirm_action before uploading."
    ),
)
def github_push_local_folder(
    folder_path: str,
    repo: str,
    branch: str = "main",
    commit_message: str = "",
    create_if_missing: bool = True,
    private: bool = False,
) -> dict[str, Any]:
    from app.adapters.github_adapter import resolve_local_project_folder, scan_folder_for_github_push

    _ensure_github_registered()
    if not github_adapter.has_connection():
        return {
            "status": "not_connected",
            "connected": False,
            "message": "GitHub is not connected yet. Open Capability Hub -> Connected Platforms -> GitHub -> Link Token.",
        }
    try:
        resolved = resolve_local_project_folder(folder_path)
        safe_files, skipped, total_bytes = scan_folder_for_github_push(resolved)
    except Exception as exc:
        return {"status": "error", "message": str(exc)}

    if not safe_files:
        return {"status": "error", "message": f"No safe source files found in '{resolved}' to push."}

    args: dict[str, Any] = {
        "folder_path": str(resolved),
        "repo": repo.strip(),
        "branch": (branch or "main").strip(),
        "commit_message": (commit_message or f"Add {resolved.name} source code via RUDRA").strip(),
        "create_if_missing": bool(create_if_missing),
        "private": bool(private),
    }
    res = github_adapter.invoke("github.push_local_folder", args, actor="agent")
    if res.status == "approval_required" and res.approval_id:
        kb = max(1, round(total_bytes / 1024))
        summary = (
            f"Push {len(safe_files)} safe source files ({kb} KB) from '{resolved.name}' "
            f"to GitHub repo '{args['repo']}' (branch `{args['branch']}`)"
        )
        github_adapter.record_pending_action(
            res.approval_id,
            capability_id="github.push_local_folder",
            arguments=args,
            summary=summary,
        )
        return {
            "status": "approval_required",
            "approval_id": res.approval_id,
            "summary": summary,
            "folder_path": str(resolved),
            "files_count": len(safe_files),
            "files_preview": [rel for rel, _ in safe_files[:12]],
            "skipped_preview": skipped[:10],
            "total_kb": kb,
            "arguments": args,
        }
    if not res.success:
        return {"status": "error", "message": res.error or "Could not push folder to GitHub."}
    data = dict(res.output or {})
    data["status"] = "success"
    return data
