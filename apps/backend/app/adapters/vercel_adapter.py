"""Official Vercel REST API Connector Adapter (Read-First + Confirmation-Gated Project Setup & Deployments)."""
from __future__ import annotations

import os
import re
import threading
from datetime import datetime, timezone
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
from app.observability.redaction import redact_secrets
from app.workers.execution_broker import WorkerJobEnvelope, execution_broker

OWNER_REPO_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}/[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")
PROJECT_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,99}$")

VERCEL_CAPABILITY_SPECS: list[dict[str, Any]] = [
    {
        "id": "vercel.get_user",
        "name": "Vercel Authenticated Account",
        "description": "Verifies the connected Vercel account profile using the encrypted vault token.",
        "risk_tier": CapabilityRiskTier.T0,
        "effects": [CapabilityEffect.READ],
        "scopes": ["vercel:user:read"],
        "input_schema": {"type": "object", "properties": {}},
        "triggers": ["vercel account", "vercel status", "vercel connected"],
    },
    {
        "id": "vercel.list_projects",
        "name": "Vercel List Projects",
        "description": "Lists projects in the connected Vercel account/team along with framework and linked Git repository.",
        "risk_tier": CapabilityRiskTier.T0,
        "effects": [CapabilityEffect.READ],
        "scopes": ["vercel:projects:read"],
        "input_schema": {
            "type": "object",
            "properties": {"limit": {"type": "integer"}, "team_id": {"type": "string"}},
        },
        "triggers": ["vercel projects", "list vercel projects"],
    },
    {
        "id": "vercel.list_deployments",
        "name": "Vercel List Deployments",
        "description": "Lists recent deployments and live URLs across your Vercel account or for a specific project.",
        "risk_tier": CapabilityRiskTier.T0,
        "effects": [CapabilityEffect.READ],
        "scopes": ["vercel:deployments:read"],
        "input_schema": {
            "type": "object",
            "properties": {
                "project": {"type": "string"},
                "limit": {"type": "integer"},
                "team_id": {"type": "string"},
            },
        },
        "triggers": ["vercel deployments", "deployment status"],
    },
    {
        "id": "vercel.get_deployment_logs",
        "name": "Vercel Get Deployment Error & Build Logs",
        "description": "Fetches detailed status, error code/message, and recent build log lines for a Vercel deployment (defaults to the latest failed deployment of a project).",
        "risk_tier": CapabilityRiskTier.T0,
        "effects": [CapabilityEffect.READ],
        "scopes": ["vercel:deployments:read"],
        "input_schema": {
            "type": "object",
            "properties": {
                "project": {"type": "string"},
                "deployment_id": {"type": "string"},
                "limit": {"type": "integer"},
                "team_id": {"type": "string"},
            },
        },
        "triggers": ["vercel deployment error", "vercel build logs", "why did vercel fail"],
    },
    {
        "id": "vercel.list_env_vars",
        "name": "Vercel List Environment Variable Keys",
        "description": "Lists environment variable names and target environments for a Vercel project (never exposes secret values).",
        "risk_tier": CapabilityRiskTier.T0,
        "effects": [CapabilityEffect.READ],
        "scopes": ["vercel:env:read"],
        "input_schema": {
            "type": "object",
            "properties": {"project": {"type": "string"}, "team_id": {"type": "string"}},
            "required": ["project"],
        },
        "triggers": ["vercel env", "vercel env vars"],
    },
    {
        "id": "vercel.create_project",
        "name": "Vercel Create & Link Project",
        "description": "Creates a Vercel project optionally linked to a GitHub repository (T2 write: explicit confirmation required).",
        "risk_tier": CapabilityRiskTier.T2,
        "effects": [CapabilityEffect.WRITE],
        "scopes": ["vercel:projects:write"],
        "input_schema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "maxLength": 100},
                "github_repo": {"type": "string", "maxLength": 140},
                "framework": {"type": "string", "maxLength": 60},
                "root_directory": {"type": "string", "maxLength": 180},
                "team_id": {"type": "string"},
            },
            "required": ["name"],
        },
        "triggers": ["create vercel project", "setup vercel", "link repo to vercel"],
    },
    {
        "id": "vercel.trigger_deploy",
        "name": "Vercel Trigger Deployment",
        "description": "Triggers a Vercel deployment for a project or linked GitHub repo (T2 write: explicit confirmation required).",
        "risk_tier": CapabilityRiskTier.T2,
        "effects": [CapabilityEffect.WRITE],
        "scopes": ["vercel:deployments:write"],
        "input_schema": {
            "type": "object",
            "properties": {
                "project": {"type": "string", "maxLength": 100},
                "github_repo": {"type": "string", "maxLength": 140},
                "ref": {"type": "string", "maxLength": 100},
                "target": {"type": "string", "maxLength": 30},
                "team_id": {"type": "string"},
            },
            "required": ["project"],
        },
        "triggers": ["deploy to vercel", "vercel deploy", "redeploy vercel"],
    },
    {
        "id": "vercel.set_env_var",
        "name": "Vercel Set Environment Variable",
        "description": "Creates or updates an encrypted environment variable on a Vercel project (T2 write: explicit confirmation required).",
        "risk_tier": CapabilityRiskTier.T2,
        "effects": [CapabilityEffect.WRITE],
        "scopes": ["vercel:env:write"],
        "input_schema": {
            "type": "object",
            "properties": {
                "project": {"type": "string", "maxLength": 100},
                "key": {"type": "string", "maxLength": 120},
                "value": {"type": "string", "maxLength": 4000},
                "targets": {"type": "array"},
                "team_id": {"type": "string"},
            },
            "required": ["project", "key", "value"],
        },
        "triggers": ["set vercel env", "add vercel env"],
    },
]


def _normalize_project_name(raw: str) -> str:
    clean = re.sub(r"[^a-z0-9._-]+", "-", (raw or "").strip().lower()).strip(".-")
    if not clean or not PROJECT_NAME_RE.match(clean):
        raise ValueError(f"Invalid Vercel project name '{raw}'. Use lowercase letters, digits, '-', '_', or '.'.")
    return clean


class VercelConnectorAdapter:
    """Official Vercel REST connector resolving tokens strictly from EncryptedCredentialVault."""

    def __init__(self, api_base: str = "https://api.vercel.com") -> None:
        self._api_base = api_base.rstrip("/")
        self._pending_lock = threading.Lock()
        self._pending_actions: dict[str, dict[str, Any]] = {}

    def set_api_base(self, api_base: str) -> None:
        self._api_base = api_base.rstrip("/")

    @staticmethod
    def resolve_active_handle(account_id: str | None = None) -> str | None:
        """Returns the newest active (non-revoked, non-expired) Vercel credential handle from the vault."""
        refs = credential_vault.list_references(provider="vercel")
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        active: list[dict[str, Any]] = []
        for ref in refs:
            if ref.get("revoked"):
                continue
            exp_raw = ref.get("expires_at")
            if exp_raw:
                try:
                    exp_dt = datetime.fromisoformat(str(exp_raw).replace("Z", "+00:00")).replace(tzinfo=None)
                    if exp_dt < now:
                        continue
                except Exception:
                    pass
            active.append(ref)
        if not active:
            return None
        if account_id:
            for ref in active:
                if ref.get("account_id") == account_id:
                    return str(ref["handle"])
        return str(active[0]["handle"])

    def has_connection(self, account_id: str | None = None) -> bool:
        return bool(self.resolve_active_handle(account_id=account_id) or os.environ.get("VERCEL_TOKEN", "").strip())

    def _auth_context(self, credential_handle: str | None, *, auto_resolve: bool = True) -> tuple[dict[str, str], str]:
        headers = {
            "Accept": "application/json",
            "User-Agent": "RudraVercelConnector/1.0",
        }
        token = ""
        team_id = os.environ.get("VERCEL_TEAM_ID", "").strip()
        handle = credential_handle or (self.resolve_active_handle() if auto_resolve else None)
        if handle:
            sec = credential_vault.resolve_secret(handle, expected_provider="vercel")
            token = str(sec.get("access_token") or sec.get("token") or "").strip()
            if not team_id:
                team_id = str(sec.get("team_id") or "").strip()
        elif os.environ.get("VERCEL_TOKEN"):
            token = os.environ["VERCEL_TOKEN"].strip()
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return headers, team_id

    @staticmethod
    def _raise_for_vercel_status(resp: httpx.Response) -> None:
        if resp.status_code == 401:
            raise PermissionError(
                "Vercel rejected the linked token (401 Unauthorized). Generate a fresh token at https://vercel.com/account/tokens and re-link it in Capability Hub -> Connected Platforms -> Vercel -> Link Token."
            )
        if resp.status_code == 403:
            raise PermissionError(
                "Vercel denied access (403 Forbidden). Check that your Vercel token has access to this account or team."
            )
        if resp.status_code >= 400:
            detail = ""
            try:
                err_obj = resp.json()
                if isinstance(err_obj, dict):
                    err_inner = err_obj.get("error")
                    if isinstance(err_inner, dict):
                        detail = str(err_inner.get("message") or "")
                    elif isinstance(err_inner, str):
                        detail = err_inner
            except Exception:
                pass
            if detail:
                raise RuntimeError(f"Vercel API error ({resp.status_code}): {detail}")
            resp.raise_for_status()

    def record_pending_action(
        self,
        approval_id: str,
        *,
        capability_id: str,
        arguments: dict[str, Any],
        account_id: str = "default",
        summary: str = "",
    ) -> None:
        with self._pending_lock:
            self._pending_actions[approval_id] = {
                "approval_id": approval_id,
                "capability_id": capability_id,
                "arguments": dict(arguments),
                "account_id": account_id,
                "summary": summary or capability_id,
            }

    def get_pending_action(self, approval_id: str | None = None) -> dict[str, Any] | None:
        with self._pending_lock:
            if approval_id:
                return self._pending_actions.get(approval_id)
            if not self._pending_actions:
                return None
            last_key = list(self._pending_actions.keys())[-1]
            return self._pending_actions.get(last_key)

    def pop_pending_action(self, approval_id: str) -> dict[str, Any] | None:
        with self._pending_lock:
            return self._pending_actions.pop(approval_id, None)

    def _resolve_project_detail(self, project: str, headers: dict[str, str], team_id: str, timeout: float) -> dict[str, Any] | None:
        params = {"teamId": team_id} if team_id else {}
        r = httpx.get(
            f"{self._api_base}/v9/projects/{project}",
            headers=headers,
            params=params,
            timeout=timeout,
            follow_redirects=False,
        )
        if r.status_code != 200:
            return None
        return r.json()

    def dispatch(self, capability_id: str, arguments: dict[str, Any], envelope: WorkerJobEnvelope) -> dict[str, Any]:
        headers, default_team_id = self._auth_context(envelope.credential_handle)
        if "Authorization" not in headers:
            raise PermissionError(
                "Vercel is not connected yet. Open Capability Hub -> Connected Platforms -> Vercel -> Link Token (create one at https://vercel.com/account/tokens)."
            )
        team_id = str(arguments.get("team_id") or default_team_id).strip()
        timeout = min(envelope.timeout_seconds, 20.0)
        base_params: dict[str, Any] = {"teamId": team_id} if team_id else {}

        if capability_id == "vercel.get_user":
            r = httpx.get(f"{self._api_base}/v2/user", headers=headers, timeout=timeout, follow_redirects=False)
            self._raise_for_vercel_status(r)
            data = r.json()
            u_raw = data.get("user") if isinstance(data, dict) and isinstance(data.get("user"), dict) else data
            u: dict[str, Any] = u_raw if isinstance(u_raw, dict) else {}
            return {
                "connected": True,
                "id": str(u.get("id") or u.get("uid") or ""),
                "username": str(u.get("username") or ""),
                "name": str(u.get("name") or ""),
                "email": str(u.get("email") or ""),
                "default_team_id": team_id,
            }

        if capability_id == "vercel.list_projects":
            limit = max(1, min(int(arguments.get("limit") or 20), 100))
            params = {**base_params, "limit": limit}
            r = httpx.get(f"{self._api_base}/v9/projects", headers=headers, params=params, timeout=timeout, follow_redirects=False)
            self._raise_for_vercel_status(r)
            raw_projects = r.json().get("projects") or []
            projects: list[dict[str, Any]] = []
            for p in raw_projects[:limit]:
                link = p.get("link") or {}
                repo_slug = ""
                if link.get("org") and link.get("repo"):
                    repo_slug = f"{link['org']}/{link['repo']}"
                elif link.get("repo"):
                    repo_slug = str(link["repo"])
                latest_deps = p.get("latestDeployments") or []
                latest_url = ""
                latest_state = ""
                if latest_deps and isinstance(latest_deps[0], dict):
                    u_val = str(latest_deps[0].get("url") or "")
                    latest_url = f"https://{u_val}" if u_val and not u_val.startswith("http") else u_val
                    latest_state = str(latest_deps[0].get("readyState") or latest_deps[0].get("state") or "")
                projects.append(
                    {
                        "id": str(p.get("id") or ""),
                        "name": str(p.get("name") or ""),
                        "framework": str(p.get("framework") or ""),
                        "git_repo": repo_slug,
                        "latest_url": latest_url,
                        "latest_state": latest_state,
                    }
                )
            return {"count": len(projects), "projects": projects}

        if capability_id == "vercel.list_deployments":
            limit = max(1, min(int(arguments.get("limit") or 10), 50))
            params: dict[str, Any] = {**base_params, "limit": limit}
            proj_name = str(arguments.get("project") or "").strip()
            if proj_name:
                proj_meta = self._resolve_project_detail(proj_name, headers, team_id, timeout)
                if proj_meta and proj_meta.get("id"):
                    params["projectId"] = str(proj_meta["id"])
                else:
                    params["app"] = proj_name
            r = httpx.get(f"{self._api_base}/v6/deployments", headers=headers, params=params, timeout=timeout, follow_redirects=False)
            self._raise_for_vercel_status(r)
            raw_deps = r.json().get("deployments") or []
            deployments = []
            for d in raw_deps[:limit]:
                u_val = str(d.get("url") or "")
                full_url = f"https://{u_val}" if u_val and not u_val.startswith("http") else u_val
                meta = d.get("meta") or {}
                deployments.append(
                    {
                        "uid": str(d.get("uid") or d.get("id") or ""),
                        "name": str(d.get("name") or ""),
                        "url": full_url,
                        "state": str(d.get("readyState") or d.get("state") or ""),
                        "target": str(d.get("target") or "preview"),
                        "commit_message": str(meta.get("githubCommitMessage") or "")[:120],
                        "branch": str(meta.get("githubCommitRef") or ""),
                    }
                )
            return {"project": proj_name, "count": len(deployments), "deployments": deployments}

        if capability_id == "vercel.get_deployment_logs":
            proj_name = str(arguments.get("project") or "").strip()
            dep_id = str(arguments.get("deployment_id") or "").strip()
            limit = max(10, min(int(arguments.get("limit") or 80), 200))

            chosen_summary: dict[str, Any] = {}
            if not dep_id:
                params_list: dict[str, Any] = {**base_params, "limit": 10}
                if proj_name:
                    proj_meta = self._resolve_project_detail(proj_name, headers, team_id, timeout)
                    if proj_meta and proj_meta.get("id"):
                        params_list["projectId"] = str(proj_meta["id"])
                    else:
                        params_list["app"] = proj_name
                r_list = httpx.get(
                    f"{self._api_base}/v6/deployments",
                    headers=headers,
                    params=params_list,
                    timeout=timeout,
                    follow_redirects=False,
                )
                self._raise_for_vercel_status(r_list)
                raw_deps = r_list.json().get("deployments") or []
                if not raw_deps:
                    scope = f" for project '{proj_name}'" if proj_name else ""
                    raise ValueError(f"No Vercel deployments found{scope}.")
                failed = [
                    d for d in raw_deps
                    if str(d.get("readyState") or d.get("state") or "").upper() in ("ERROR", "FAILED", "CANCELED")
                ]
                chosen_summary = failed[0] if failed else raw_deps[0]
                dep_id = str(chosen_summary.get("uid") or chosen_summary.get("id") or "").strip()
                if not dep_id:
                    raise ValueError("Latest Vercel deployment did not include a deployment ID.")

            # 1. Fetch deployment detail for errorCode / errorMessage / metadata
            detail_obj: dict[str, Any] = dict(chosen_summary)
            r_det = httpx.get(
                f"{self._api_base}/v13/deployments/{dep_id}",
                headers=headers,
                params=base_params,
                timeout=timeout,
                follow_redirects=False,
            )
            if r_det.status_code == 200:
                try:
                    det_json = r_det.json()
                    if isinstance(det_json, dict):
                        detail_obj.update(det_json)
                except Exception:
                    pass
            elif r_det.status_code in (401, 403):
                self._raise_for_vercel_status(r_det)

            # 2. Fetch deployment build events/logs (v3 primary, v2 fallback)
            raw_events: list[dict[str, Any]] = []
            events_params = {**base_params, "builds": "1", "direction": "backward", "limit": limit}
            for ev_path in (f"/v3/deployments/{dep_id}/events", f"/v2/deployments/{dep_id}/events"):
                r_ev = httpx.get(
                    f"{self._api_base}{ev_path}",
                    headers=headers,
                    params=events_params,
                    timeout=timeout,
                    follow_redirects=False,
                )
                if r_ev.status_code in (401, 403):
                    self._raise_for_vercel_status(r_ev)
                if r_ev.status_code != 200:
                    continue
                try:
                    parsed = r_ev.json()
                    if isinstance(parsed, list):
                        raw_events = [item for item in parsed if isinstance(item, dict)]
                    elif isinstance(parsed, dict) and isinstance(parsed.get("events"), list):
                        raw_events = [item for item in parsed["events"] if isinstance(item, dict)]
                except Exception:
                    # Handle NDJSON streaming responses gracefully
                    import json as _json

                    for raw_line in r_ev.text.splitlines():
                        line = raw_line.strip()
                        if not line:
                            continue
                        try:
                            obj = _json.loads(line)
                            if isinstance(obj, dict):
                                raw_events.append(obj)
                        except Exception:
                            pass
                if raw_events:
                    break

            # Sort chronologically if timestamps exist (direction=backward returns newest-first)
            if raw_events and any(isinstance(ev.get("created") or ev.get("date"), (int, float)) for ev in raw_events):
                raw_events.sort(key=lambda ev: float(ev.get("created") or ev.get("date") or 0))

            log_lines: list[str] = []
            error_lines: list[str] = []
            err_pattern = re.compile(
                r"\b(error|failed|err!|exception|traceback|syntaxerror|typeerror|referenceerror|module\s+not\s+found|cannot\s+find|not\s+found|exited\s+with|command\s+\".*\"\s+exited|invalid|enoent)\b",
                re.IGNORECASE,
            )
            for ev in raw_events:
                raw_payload = ev.get("payload")
                payload: dict[str, Any] = raw_payload if isinstance(raw_payload, dict) else {}
                text_val = str(ev.get("text") or payload.get("text") or ev.get("message") or "").strip()
                if not text_val:
                    continue
                ev_type = str(ev.get("type") or "").lower()
                for subline in text_val.splitlines():
                    cleaned = redact_secrets(subline.strip())
                    if not cleaned:
                        continue
                    clipped = cleaned[:300]
                    log_lines.append(clipped)
                    if ev_type in ("stderr", "error", "fatal") or err_pattern.search(clipped):
                        error_lines.append(clipped)

            u_val = str(detail_obj.get("url") or "")
            full_url = f"https://{u_val}" if u_val and not u_val.startswith("http") else u_val
            raw_meta = detail_obj.get("meta")
            meta: dict[str, Any] = raw_meta if isinstance(raw_meta, dict) else {}
            raw_error_obj = detail_obj.get("error")
            error_obj: dict[str, Any] = raw_error_obj if isinstance(raw_error_obj, dict) else {}
            err_code = str(detail_obj.get("errorCode") or error_obj.get("code") or "")
            err_message = redact_secrets(str(detail_obj.get("errorMessage") or error_obj.get("message") or ""))

            return {
                "deployment_id": dep_id,
                "project": str(detail_obj.get("name") or proj_name or ""),
                "state": str(detail_obj.get("readyState") or detail_obj.get("state") or ""),
                "target": str(detail_obj.get("target") or "production"),
                "url": full_url,
                "inspector_url": str(detail_obj.get("inspectorUrl") or ""),
                "commit_message": str(meta.get("githubCommitMessage") or "")[:120],
                "branch": str(meta.get("githubCommitRef") or ""),
                "error_code": err_code,
                "error_message": err_message,
                "error_lines": error_lines[-20:],
                "log_tail": log_lines[-25:],
                "total_log_lines": len(log_lines),
            }

        if capability_id == "vercel.list_env_vars":
            project = str(arguments.get("project") or "").strip()
            if not project:
                raise ValueError("Project name or ID is required.")
            r = httpx.get(
                f"{self._api_base}/v9/projects/{project}/env",
                headers=headers,
                params=base_params,
                timeout=timeout,
                follow_redirects=False,
            )
            self._raise_for_vercel_status(r)
            envs = r.json().get("envs") or []
            # SECURITY: Only return key metadata — NEVER expose secret values!
            safe_envs = [
                {
                    "key": str(e.get("key") or ""),
                    "type": str(e.get("type") or "encrypted"),
                    "target": list(e.get("target") or []),
                }
                for e in envs
            ]
            return {"project": project, "count": len(safe_envs), "env_vars": safe_envs}

        if capability_id == "vercel.create_project":
            name = _normalize_project_name(str(arguments.get("name") or ""))
            body: dict[str, Any] = {"name": name}
            github_repo = str(arguments.get("github_repo") or "").strip()
            if github_repo:
                if not OWNER_REPO_RE.match(github_repo):
                    raise ValueError(f"Invalid GitHub repository '{github_repo}'. Expected '<owner>/<repo>'.")
                body["gitRepository"] = {"type": "github", "repo": github_repo}
            framework = str(arguments.get("framework") or "").strip()
            if framework:
                body["framework"] = framework
            root_dir = str(arguments.get("root_directory") or "").strip()
            if root_dir:
                body["rootDirectory"] = root_dir

            r = httpx.post(
                f"{self._api_base}/v10/projects",
                headers=headers,
                params=base_params,
                json=body,
                timeout=timeout,
                follow_redirects=False,
            )
            self._raise_for_vercel_status(r)
            d = r.json()
            return {
                "created": True,
                "provider_object_id": str(d.get("id") or ""),
                "id": str(d.get("id") or ""),
                "name": str(d.get("name") or name),
                "framework": str(d.get("framework") or framework),
                "github_repo": github_repo,
            }

        if capability_id == "vercel.trigger_deploy":
            project = str(arguments.get("project") or "").strip()
            if not project:
                raise ValueError("Project name is required.")
            target = str(arguments.get("target") or "production").strip().lower()
            if target not in ("production", "preview"):
                target = "production"
            ref = str(arguments.get("ref") or "").strip()
            github_repo = str(arguments.get("github_repo") or "").strip()

            proj_meta = self._resolve_project_detail(project, headers, team_id, timeout)
            git_source: dict[str, Any] | None = None
            if proj_meta and isinstance(proj_meta.get("link"), dict):
                link = proj_meta["link"]
                repo_id = link.get("repoId")
                link_ref = ref or str(link.get("productionBranch") or "main")
                if repo_id:
                    git_source = {"type": "github", "repoId": repo_id, "ref": link_ref}
                elif link.get("org") and link.get("repo"):
                    git_source = {"type": "github", "org": link["org"], "repo": link["repo"], "ref": link_ref}

            if git_source is None and github_repo:
                if not OWNER_REPO_RE.match(github_repo):
                    raise ValueError(f"Invalid GitHub repository '{github_repo}'. Expected '<owner>/<repo>'.")
                org, repo_name = github_repo.split("/", 1)
                git_source = {"type": "github", "org": org, "repo": repo_name, "ref": ref or "main"}

            if git_source is None:
                raise ValueError(
                    f"Project '{project}' does not have a linked GitHub repository yet. Link it first with: `setup vercel for <owner>/<repo>`."
                )

            payload: dict[str, Any] = {
                "name": proj_meta.get("name", project) if proj_meta else project,
                "target": target,
                "gitSource": git_source,
            }
            if proj_meta and proj_meta.get("id"):
                payload["project"] = str(proj_meta["id"])

            r = httpx.post(
                f"{self._api_base}/v13/deployments",
                headers=headers,
                params=base_params,
                json=payload,
                timeout=timeout,
                follow_redirects=False,
            )
            self._raise_for_vercel_status(r)
            d = r.json()
            u_val = str(d.get("url") or "")
            full_url = f"https://{u_val}" if u_val and not u_val.startswith("http") else u_val
            return {
                "triggered": True,
                "provider_object_id": str(d.get("id") or d.get("uid") or ""),
                "deployment_id": str(d.get("id") or d.get("uid") or ""),
                "project": payload["name"],
                "target": target,
                "state": str(d.get("readyState") or d.get("status") or "QUEUED"),
                "url": full_url,
                "inspector_url": str(d.get("inspectorUrl") or ""),
            }

        if capability_id == "vercel.set_env_var":
            project = str(arguments.get("project") or "").strip()
            key = str(arguments.get("key") or "").strip()
            value = str(arguments.get("value") or "")
            if not project or not key or not value:
                raise ValueError("Project, key, and value are required.")
            targets = arguments.get("targets") or ["production", "preview", "development"]
            clean_targets = [t for t in targets if t in ("production", "preview", "development")] or ["production", "preview"]
            r = httpx.post(
                f"{self._api_base}/v10/projects/{project}/env",
                headers=headers,
                params={**base_params, "upsert": "true"},
                json={"key": key, "value": value, "type": "encrypted", "target": clean_targets},
                timeout=timeout,
                follow_redirects=False,
            )
            self._raise_for_vercel_status(r)
            return {
                "updated": True,
                "project": project,
                "key": key,
                "targets": clean_targets,
                "type": "encrypted",
            }

        raise KeyError(f"Unsupported Vercel capability '{capability_id}'.")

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
        spec = next((s for s in VERCEL_CAPABILITY_SPECS if s["id"] == capability_id), None)
        scopes = list(spec["scopes"]) if spec else ["vercel:projects:read"]
        resolved_handle = credential_handle or self.resolve_active_handle(account_id=account_id)
        return execution_broker.invoke(
            WorkerJobEnvelope(
                capability_id=capability_id,
                arguments=arguments,
                actor=actor,
                account_id=account_id,
                granted_scopes=scopes,
                credential_handle=resolved_handle,
                approval_id=approval_id,
            )
        )


vercel_adapter = VercelConnectorAdapter()


def register_vercel_capabilities(*, caller_id: str = "system") -> list[CapabilityManifest]:
    out: list[CapabilityManifest] = []
    for spec in VERCEL_CAPABILITY_SPECS:
        cid = str(spec["id"])
        mf = CapabilityManifest(
            id=cid,
            kind=CapabilityKind.API_ADAPTER,
            name=str(spec["name"]),
            description=str(spec["description"]),
            version="1.0.0",
            source=CapabilitySource(type="builtin", url="https://api.vercel.com", license="MIT"),
            input_schema=dict(spec["input_schema"]),
            effects=list(spec["effects"]),
            required_scopes=list(spec["scopes"]),
            risk_tier=spec["risk_tier"],
            execution_mode=CapabilityExecutionMode.HTTP,
            status=CapabilityStatus.ENABLED,
            trust_state=TrustState.APPROVED,
            triggers=list(spec["triggers"]),
            metadata={"provider": "vercel"},
        )
        capability_catalog.register(mf, overwrite=True, caller_id=caller_id)

        def _make_handler(cap_id: str):
            return lambda args, env: vercel_adapter.dispatch(cap_id, args, env)

        execution_broker.register_handler(cid, _make_handler(cid))
        out.append(mf)
    return out
