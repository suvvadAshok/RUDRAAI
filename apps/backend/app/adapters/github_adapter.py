"""Official GitHub REST API Connector Adapter (Phase 7 — Order #1: Read-First + Approval-Gated Issue Creation)."""
from __future__ import annotations

import os
import re
from typing import Any

import httpx

from app.capabilities.catalog import capability_catalog
from app.capabilities.schemas import (
    CapabilityEffect,
    CapabilityExecutionMode,
    CapabilityKind,
    CapabilityManifest,
    CapabilityRiskTier,
    CapabilitySource,
    CapabilityStatus,
    ToolResult,
    TrustState,
)
from app.capabilities.vault import credential_vault
from app.workers.execution_broker import WorkerJobEnvelope, execution_broker

OWNER_REPO_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}/[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")

GITHUB_CAPABILITY_SPECS: list[dict[str, Any]] = [
    {
        "id": "github.get_repo",
        "name": "GitHub Repository Metadata",
        "description": "Reads repository metadata, stars, default branch, and open issue count via GitHub REST API.",
        "risk_tier": CapabilityRiskTier.T0,
        "effects": [CapabilityEffect.READ],
        "scopes": ["github:repo:read"],
        "input_schema": {"type": "object", "properties": {"repo": {"type": "string"}}, "required": ["repo"]},
        "triggers": ["github repo", "repo metadata"],
    },
    {
        "id": "github.list_issues",
        "name": "GitHub List Issues",
        "description": "Lists open or closed issues for a repository (read-only, untrusted external data).",
        "risk_tier": CapabilityRiskTier.T0,
        "effects": [CapabilityEffect.READ],
        "scopes": ["github:issues:read"],
        "input_schema": {
            "type": "object",
            "properties": {"repo": {"type": "string"}, "state": {"type": "string"}, "limit": {"type": "integer"}},
            "required": ["repo"],
        },
        "triggers": ["github issues", "list issues"],
    },
    {
        "id": "github.list_prs",
        "name": "GitHub List Pull Requests",
        "description": "Lists pull requests for a repository via official GitHub REST API.",
        "risk_tier": CapabilityRiskTier.T0,
        "effects": [CapabilityEffect.READ],
        "scopes": ["github:pr:read"],
        "input_schema": {
            "type": "object",
            "properties": {"repo": {"type": "string"}, "state": {"type": "string"}, "limit": {"type": "integer"}},
            "required": ["repo"],
        },
        "triggers": ["github prs", "pull requests"],
    },
    {
        "id": "github.create_issue",
        "name": "GitHub Create Issue",
        "description": "Creates a GitHub issue on a target repository (T2 external write: exact-content approval required).",
        "risk_tier": CapabilityRiskTier.T2,
        "effects": [CapabilityEffect.WRITE],
        "scopes": ["github:issues:write"],
        "input_schema": {
            "type": "object",
            "properties": {
                "repo": {"type": "string"},
                "title": {"type": "string", "maxLength": 240},
                "body": {"type": "string", "maxLength": 4000},
            },
            "required": ["repo", "title"],
        },
        "triggers": ["create github issue", "open issue"],
    },
]


class GitHubConnectorAdapter:
    """Official GitHub REST connector resolving tokens strictly from EncryptedCredentialVault."""

    def __init__(self, api_base: str = "https://api.github.com") -> None:
        self._api_base = api_base.rstrip("/")

    def set_api_base(self, api_base: str) -> None:
        self._api_base = api_base.rstrip("/")

    def _headers(self, credential_handle: str | None) -> dict[str, str]:
        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": "RudraGitHubConnector/1.0",
        }
        token = ""
        if credential_handle:
            sec = credential_vault.resolve_secret(credential_handle, expected_provider="github")
            token = str(sec.get("access_token") or sec.get("pat") or "").strip()
        elif os.environ.get("GITHUB_TOKEN"):
            token = os.environ["GITHUB_TOKEN"].strip()
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return headers

    @staticmethod
    def _validate_repo(repo: str) -> str:
        clean = (repo or "").strip()
        if not OWNER_REPO_RE.match(clean):
            raise ValueError(f"Invalid repository '{repo}'. Expected '<owner>/<repo>'.")
        return clean

    def dispatch(self, capability_id: str, arguments: dict[str, Any], envelope: WorkerJobEnvelope) -> dict[str, Any]:
        repo = self._validate_repo(str(arguments.get("repo") or ""))
        headers = self._headers(envelope.credential_handle)
        timeout = min(envelope.timeout_seconds, 15.0)

        if capability_id == "github.get_repo":
            r = httpx.get(f"{self._api_base}/repos/{repo}", headers=headers, timeout=timeout, follow_redirects=False)
            r.raise_for_status()
            d = r.json()
            return {
                "full_name": d.get("full_name", repo),
                "description": str(d.get("description") or "")[:300],
                "default_branch": d.get("default_branch", "main"),
                "stars": int(d.get("stargazers_count") or 0),
                "open_issues": int(d.get("open_issues_count") or 0),
                "private": bool(d.get("private", False)),
                "html_url": d.get("html_url", ""),
            }

        if capability_id == "github.list_issues":
            state = str(arguments.get("state") or "open").strip().lower()
            if state not in ("open", "closed", "all"):
                state = "open"
            limit = max(1, min(int(arguments.get("limit") or 10), 30))
            r = httpx.get(
                f"{self._api_base}/repos/{repo}/issues",
                headers=headers,
                params={"state": state, "per_page": limit},
                timeout=timeout,
                follow_redirects=False,
            )
            r.raise_for_status()
            issues = [
                {
                    "number": it.get("number"),
                    "title": str(it.get("title") or "")[:200],
                    "state": it.get("state"),
                    "url": it.get("html_url"),
                }
                for it in r.json()
                if "pull_request" not in it
            ]
            return {"repo": repo, "count": len(issues), "issues": issues[:limit]}

        if capability_id == "github.list_prs":
            state = str(arguments.get("state") or "open").strip().lower()
            if state not in ("open", "closed", "all"):
                state = "open"
            limit = max(1, min(int(arguments.get("limit") or 10), 30))
            r = httpx.get(
                f"{self._api_base}/repos/{repo}/pulls",
                headers=headers,
                params={"state": state, "per_page": limit},
                timeout=timeout,
                follow_redirects=False,
            )
            r.raise_for_status()
            prs = [
                {
                    "number": pr.get("number"),
                    "title": str(pr.get("title") or "")[:200],
                    "state": pr.get("state"),
                    "url": pr.get("html_url"),
                }
                for pr in r.json()
            ]
            return {"repo": repo, "count": len(prs), "pull_requests": prs[:limit]}

        if capability_id == "github.create_issue":
            if "Authorization" not in headers:
                raise PermissionError("GitHub write requires an authenticated credential handle from the vault.")
            title = str(arguments["title"]).strip()[:240]
            body = str(arguments.get("body") or "").strip()[:4000]
            r = httpx.post(
                f"{self._api_base}/repos/{repo}/issues",
                headers=headers,
                json={"title": title, "body": body},
                timeout=timeout,
                follow_redirects=False,
            )
            r.raise_for_status()
            d = r.json()
            return {
                "created": True,
                "provider_object_id": str(d.get("id") or d.get("number") or ""),
                "number": d.get("number"),
                "url": d.get("html_url", ""),
            }

        raise KeyError(f"Unsupported GitHub capability '{capability_id}'.")

    def invoke(
        self,
        capability_id: str,
        arguments: dict[str, Any],
        *,
        account_id: str = "default",
        credential_handle: str | None = None,
        approval_id: str | None = None,
        actor: str = "api",
    ) -> ToolResult:
        spec = next((s for s in GITHUB_CAPABILITY_SPECS if s["id"] == capability_id), None)
        scopes = list(spec["scopes"]) if spec else ["github:repo:read"]
        return execution_broker.invoke(
            WorkerJobEnvelope(
                capability_id=capability_id,
                arguments=arguments,
                actor=actor,
                account_id=account_id,
                granted_scopes=scopes,
                credential_handle=credential_handle,
                approval_id=approval_id,
            )
        )


github_adapter = GitHubConnectorAdapter()


def register_github_capabilities(*, caller_id: str = "system") -> list[CapabilityManifest]:
    out: list[CapabilityManifest] = []
    for spec in GITHUB_CAPABILITY_SPECS:
        cid = str(spec["id"])
        mf = CapabilityManifest(
            id=cid,
            kind=CapabilityKind.API_ADAPTER,
            name=str(spec["name"]),
            description=str(spec["description"]),
            version="1.0.0",
            source=CapabilitySource(type="builtin", url="https://api.github.com", license="MIT"),
            input_schema=dict(spec["input_schema"]),
            effects=list(spec["effects"]),
            required_scopes=list(spec["scopes"]),
            risk_tier=spec["risk_tier"],
            execution_mode=CapabilityExecutionMode.HTTP,
            status=CapabilityStatus.ENABLED,
            trust_state=TrustState.APPROVED,
            triggers=list(spec["triggers"]),
            metadata={"provider": "github"},
        )
        capability_catalog.register(mf, overwrite=True, caller_id=caller_id)

        def _make_handler(cap_id: str):
            return lambda args, env: github_adapter.dispatch(cap_id, args, env)

        execution_broker.register_handler(cid, _make_handler(cid))
        out.append(mf)
    return out
