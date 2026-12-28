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
