"""Official GitHub REST API Connector Adapter (Phase 7 — Order #1: Read-First + Approval-Gated Issue Creation)."""
from __future__ import annotations

import base64
import os
import re
import threading
from datetime import datetime, timezone
from pathlib import Path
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
REPO_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")

GITHUB_CAPABILITY_SPECS: list[dict[str, Any]] = [
    {
        "id": "github.get_user",
        "name": "GitHub Authenticated Profile",
        "description": "Reads the connected GitHub user profile, repository counts, and active OAuth/PAT scopes.",
        "risk_tier": CapabilityRiskTier.T0,
        "effects": [CapabilityEffect.READ],
        "scopes": ["github:user:read"],
        "input_schema": {"type": "object", "properties": {}},
        "triggers": ["github profile", "github status", "github account", "git access"],
    },
    {
        "id": "github.list_repos",
        "name": "GitHub List Repositories",
        "description": "Lists repositories for the connected GitHub account and optionally identifies empty or single-file repositories.",
        "risk_tier": CapabilityRiskTier.T0,
        "effects": [CapabilityEffect.READ],
        "scopes": ["github:repo:read"],
        "input_schema": {
            "type": "object",
            "properties": {
                "filter_mode": {"type": "string"},
                "limit": {"type": "integer"},
                "check_single_file": {"type": "boolean"},
            },
        },
        "triggers": ["github repos", "list repositories", "empty repos", "single file repos"],
    },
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
    {
        "id": "github.create_repo",
        "name": "GitHub Create Repository",
        "description": "Creates a new GitHub repository under the connected account (T2 external write: explicit confirmation required).",
        "risk_tier": CapabilityRiskTier.T2,
        "effects": [CapabilityEffect.WRITE],
        "scopes": ["github:repo:write"],
        "input_schema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "maxLength": 100},
                "description": {"type": "string", "maxLength": 350},
                "private": {"type": "boolean"},
                "auto_init": {"type": "boolean"},
            },
            "required": ["name"],
        },
        "triggers": ["create github repo", "create new repository"],
    },
    {
        "id": "github.push_local_folder",
        "name": "GitHub Push Local Folder",
        "description": "Pushes safe source files from an approved local folder to a GitHub repository via REST API (T2 external write: skips .env/secrets/node_modules, explicit confirmation required).",
        "risk_tier": CapabilityRiskTier.T2,
        "effects": [CapabilityEffect.WRITE],
        "scopes": ["github:repo:write"],
        "input_schema": {
            "type": "object",
            "properties": {
                "folder_path": {"type": "string", "maxLength": 400},
                "repo": {"type": "string", "maxLength": 140},
                "branch": {"type": "string", "maxLength": 80},
                "commit_message": {"type": "string", "maxLength": 240},
                "create_if_missing": {"type": "boolean"},
                "private": {"type": "boolean"},
            },
            "required": ["folder_path", "repo"],
        },
        "triggers": ["push code to github", "upload folder to github"],
    },
]

_PUSH_SKIP_DIRS = frozenset({
    ".git",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    ".pytest_cache",
    "dist",
    "build",
    ".next",
    ".turbo",
    "coverage",
    "data",
    ".cache",
})
_PUSH_SAFE_ENV_NAMES = frozenset({".env.example", ".env.sample", ".env.template"})
_PUSH_SKIP_SUFFIXES = (".pem", ".key", ".p12", ".pfx", ".kdbx", ".db", ".sqlite", ".sqlite3", ".pyc")


def resolve_local_project_folder(folder_hint: str) -> Path:
    """Resolves a local folder name/path within approved roots (Desktop, OneDrive Desktop, Documents, Downloads, Workspace)."""
    from app.safety.policy import get_approved_roots, validate_filesystem_path

    raw = (folder_hint or "").strip().strip('"').strip("'")
    if not raw:
        raise ValueError("Folder path or name is required.")

    candidates: list[Path] = []
    p_direct = Path(raw).expanduser()
    if p_direct.is_absolute():
        candidates.append(p_direct)
    else:
        norm = raw.replace("\\", "/").strip("/")
        lower_norm = norm.lower()
        roots = get_approved_roots()
        # Handle prefixes like "desktop/makeacall-mcp" or "documents/my-app"
        for prefix in ("desktop/", "documents/", "downloads/"):
            if lower_norm.startswith(prefix):
                sub = norm[len(prefix) :]
                target_name = prefix.rstrip("/")
                for rt in roots:
                    if rt.name.lower() == target_name:
                        candidates.append(rt / sub)
        for rt in roots:
            candidates.append(rt / norm)

    for cand in candidates:
        if cand.exists() and cand.is_dir():
            ok, resolved, reason = validate_filesystem_path(str(cand))
            if not ok or resolved is None:
                raise PermissionError(reason)
            return resolved

    raise FileNotFoundError(f"Could not find local folder '{folder_hint}' inside your approved folders (Desktop, Documents, Downloads, workspace).")


def scan_folder_for_github_push(
    folder: Path,
    *,
    max_files: int = 120,
    max_file_bytes: int = 1024 * 1024,
    max_total_bytes: int = 5 * 1024 * 1024,
) -> tuple[list[tuple[str, Path]], list[str], int]:
    """Scans a local folder and collects safe source files while strictly excluding secrets, .env, DBs, and build/deps."""
    safe_files: list[tuple[str, Path]] = []
    skipped: list[str] = []
    total_bytes = 0

    for root_str, dirnames, filenames in os.walk(folder):
        root_p = Path(root_str)
        # Prune ignored directories in-place so we never walk node_modules/.git/.venv
        kept_dirs: list[str] = []
        for d in sorted(dirnames):
            if d.lower() in _PUSH_SKIP_DIRS:
                skipped.append(f"{d}/")
            else:
                kept_dirs.append(d)
        dirnames[:] = kept_dirs

        for fname in sorted(filenames):
            fpath = root_p / fname
            rel = fpath.relative_to(folder).as_posix()
            low = fname.lower()
            if (low == ".env" or low.startswith(".env.")) and low not in _PUSH_SAFE_ENV_NAMES:
                skipped.append(rel)
                continue
            if low.endswith(_PUSH_SKIP_SUFFIXES):
                skipped.append(rel)
                continue
            if any(tok in low for tok in ("secret", "credential", "password", "id_rsa", "id_ed25519")):
                skipped.append(rel)
                continue
            try:
                size = fpath.stat().st_size
            except OSError:
                continue
            if size > max_file_bytes:
                skipped.append(f"{rel} (>1MB)")
                continue
            if len(safe_files) >= max_files or (total_bytes + size) > max_total_bytes:
                skipped.append(f"{rel} (limit)")
                continue
            safe_files.append((rel, fpath))
            total_bytes += size

    return safe_files, skipped, total_bytes


class GitHubConnectorAdapter:
    """Official GitHub REST connector resolving tokens strictly from EncryptedCredentialVault."""

    def __init__(self, api_base: str = "https://api.github.com") -> None:
        self._api_base = api_base.rstrip("/")
        self._pending_lock = threading.Lock()
        self._pending_actions: dict[str, dict[str, Any]] = {}

    def set_api_base(self, api_base: str) -> None:
        self._api_base = api_base.rstrip("/")

    @staticmethod
    def resolve_active_handle(account_id: str | None = None) -> str | None:
        """Returns the newest active (non-revoked, non-expired) GitHub credential handle from the vault."""
        refs = credential_vault.list_references(provider="github")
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
        return bool(self.resolve_active_handle(account_id=account_id) or os.environ.get("GITHUB_TOKEN", "").strip())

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

    def _headers(self, credential_handle: str | None, *, auto_resolve: bool = True) -> dict[str, str]:
        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": "RudraGitHubConnector/1.0",
        }
        token = ""
        handle = credential_handle or (self.resolve_active_handle() if auto_resolve else None)
        if handle:
            sec = credential_vault.resolve_secret(handle, expected_provider="github")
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

    @staticmethod
    def _raise_for_github_status(resp: httpx.Response) -> None:
        if resp.status_code == 401:
            raise PermissionError(
                "GitHub rejected the linked token (401 Unauthorized). Please generate a fresh GitHub Personal Access Token (PAT) and re-link it in Capability Hub -> GitHub -> Link Token."
            )
        if resp.status_code == 403:
            remaining = resp.headers.get("X-RateLimit-Remaining")
            if remaining == "0":
                raise PermissionError("GitHub API rate limit reached (403). Please retry in a few minutes.")
            gh_msg = ""
            try:
                body = resp.json()
                if isinstance(body, dict):
                    gh_msg = str(body.get("message") or "").strip()
            except Exception:
                pass
            req_url = str(resp.request.url) if resp.request else ""
            req_method = str(resp.request.method).upper() if resp.request else ""
            accepted_perms = str(resp.headers.get("X-Accepted-GitHub-Permissions") or "").strip()
            if req_method == "POST" and req_url.rstrip("/").endswith("/user/repos") and "personal access token" in gh_msg.lower():
                raise PermissionError(
                    "GitHub blocked creating a new personal repository with a Fine-Grained PAT (403: "
                    f"'{gh_msg}'). GitHub's API only allows creating new personal repos with a **Classic PAT (`ghp_...`)** "
                    "that has `repo` (or `public_repo`) scope — OR create the empty repo once at https://github.com/new "
                    "and then run `push desktop/<folder> to <repo>` again (Fine-Grained PATs can push to existing repos with **Contents: Read and write**)."
                )
            extra_parts = []
            if gh_msg:
                extra_parts.append(f"GitHub says: '{gh_msg}'")
            if accepted_perms:
                extra_parts.append(f"Required permission: `{accepted_perms}`")
            detail_str = (" — " + " | ".join(extra_parts)) if extra_parts else ""
            raise PermissionError(
                f"GitHub denied access (403 Forbidden){detail_str}. "
                "For creating new repos use a Classic PAT (`ghp_...`) with `repo` scope; for pushing to an existing repo with a Fine-Grained PAT enable `Contents: Read and write`."
            )
        resp.raise_for_status()

    def _fetch_authenticated_repos(self, headers: dict[str, str], timeout: float, max_pages: int = 3) -> list[dict[str, Any]]:
        if "Authorization" not in headers:
            raise PermissionError(
                "GitHub is not connected yet. Link a GitHub token in Capability Hub -> Connected Platforms -> GitHub."
            )
        all_repos: list[dict[str, Any]] = []
        for page in range(1, max_pages + 1):
            r = httpx.get(
                f"{self._api_base}/user/repos",
                headers=headers,
                params={
                    "per_page": 100,
                    "page": page,
                    "sort": "updated",
                    "direction": "desc",
                    "affiliation": "owner,collaborator,organization_member",
                },
                timeout=timeout,
                follow_redirects=False,
            )
            self._raise_for_github_status(r)
            batch = r.json()
            if not isinstance(batch, list) or not batch:
                break
            all_repos.extend(batch)
            if len(batch) < 100:
                break
        return all_repos

    def _inspect_root_contents(self, full_name: str, headers: dict[str, str], timeout: float) -> tuple[str, list[str]]:
        """Returns (state, filenames) where state is 'empty' | 'single_file' | 'multi' | 'unknown'."""
        try:
            r = httpx.get(
                f"{self._api_base}/repos/{full_name}/contents",
                headers=headers,
                timeout=min(timeout, 6.0),
                follow_redirects=False,
            )
            if r.status_code == 404:
                # GitHub returns 404 with {"message": "This repository is empty."} for empty repos
                return "empty", []
            if r.status_code != 200:
                return "unknown", []
            items = r.json()
            if not isinstance(items, list):
                return "unknown", []
            if len(items) == 0:
                return "empty", []
            names = [str(it.get("name") or "") for it in items[:10]]
            if len(items) == 1 and str(items[0].get("type") or "") == "file":
                return "single_file", names
            return "multi", names
        except Exception:
            return "unknown", []

    def dispatch(self, capability_id: str, arguments: dict[str, Any], envelope: WorkerJobEnvelope) -> dict[str, Any]:
        headers = self._headers(envelope.credential_handle)
        timeout = min(envelope.timeout_seconds, 20.0)

        if capability_id == "github.get_user":
            if "Authorization" not in headers:
                raise PermissionError(
                    "GitHub is not connected yet. Link a GitHub token in Capability Hub -> Connected Platforms -> GitHub."
                )
            r = httpx.get(f"{self._api_base}/user", headers=headers, timeout=timeout, follow_redirects=False)
            self._raise_for_github_status(r)
            d = r.json()
            raw_scopes = str(r.headers.get("X-OAuth-Scopes") or "").strip()
            scopes = [s.strip() for s in raw_scopes.split(",") if s.strip()] if raw_scopes else []
            auth_val = str(headers.get("Authorization") or "")
            raw_tok = auth_val.removeprefix("Bearer ").strip()
            token_kind = (
                "fine_grained_pat"
                if raw_tok.startswith("github_pat_")
                else ("classic_pat" if raw_tok.startswith("ghp_") else "oauth_or_other")
            )
            return {
                "connected": True,
                "login": str(d.get("login") or ""),
                "name": str(d.get("name") or ""),
                "html_url": str(d.get("html_url") or ""),
                "public_repos": int(d.get("public_repos") or 0),
                "private_repos": int(d.get("total_private_repos") or d.get("owned_private_repos") or 0),
                "followers": int(d.get("followers") or 0),
                "following": int(d.get("following") or 0),
                "token_scopes": scopes,
                "token_kind": token_kind,
                "active_handle": envelope.credential_handle or "",
            }

        if capability_id == "github.list_repos":
            filter_mode = str(arguments.get("filter_mode") or "all").strip().lower()
            limit = max(1, min(int(arguments.get("limit") or 50), 100))
            check_single_file = bool(arguments.get("check_single_file")) or filter_mode in ("single_file", "empty_or_single")

            raw_repos = self._fetch_authenticated_repos(headers, timeout=timeout)
            normalized: list[dict[str, Any]] = []
            for d in raw_repos:
                size_kb = int(d.get("size") or 0)
                normalized.append(
                    {
                        "full_name": str(d.get("full_name") or ""),
                        "name": str(d.get("name") or ""),
                        "private": bool(d.get("private", False)),
                        "fork": bool(d.get("fork", False)),
                        "archived": bool(d.get("archived", False)),
                        "size_kb": size_kb,
                        "is_empty": size_kb == 0,
                        "is_single_file": False,
                        "root_files": [],
                        "default_branch": str(d.get("default_branch") or "main"),
                        "language": str(d.get("language") or ""),
                        "stars": int(d.get("stargazers_count") or 0),
                        "open_issues": int(d.get("open_issues_count") or 0),
                        "updated_at": str(d.get("updated_at") or ""),
                        "pushed_at": str(d.get("pushed_at") or ""),
                        "html_url": str(d.get("html_url") or ""),
                        "description": str(d.get("description") or "")[:200],
                    }
                )

            if check_single_file:
                # Check root contents for small non-empty repos (capped at 25 API calls for speed & rate limits)
                candidates = [rp for rp in normalized if not rp["is_empty"] and rp["size_kb"] <= 512]
                for rp in candidates[:25]:
                    state, names = self._inspect_root_contents(rp["full_name"], headers, timeout)
                    rp["root_files"] = names
                    if state == "empty":
                        rp["is_empty"] = True
                    elif state == "single_file":
                        rp["is_single_file"] = True

            empty_repos = [rp for rp in normalized if rp["is_empty"]]
            single_file_repos = [rp for rp in normalized if rp["is_single_file"]]
            public_count = sum(1 for rp in normalized if not rp["private"])
            private_count = sum(1 for rp in normalized if rp["private"])

            if filter_mode == "empty":
                filtered = empty_repos
            elif filter_mode == "single_file":
                filtered = single_file_repos
            elif filter_mode == "empty_or_single":
                filtered = empty_repos + single_file_repos
            elif filter_mode == "public":
                filtered = [rp for rp in normalized if not rp["private"]]
            elif filter_mode == "private":
                filtered = [rp for rp in normalized if rp["private"]]
            elif filter_mode == "forks":
                filtered = [rp for rp in normalized if rp["fork"]]
            else:
                filtered = normalized

            return {
                "total_repos": len(normalized),
                "public_count": public_count,
                "private_count": private_count,
                "empty_count": len(empty_repos),
                "single_file_count": len(single_file_repos),
                "filter_mode": filter_mode,
                "checked_single_file": check_single_file,
                "empty_repos": empty_repos[:limit],
                "single_file_repos": single_file_repos[:limit],
                "repos": filtered[:limit],
            }

        if capability_id == "github.create_repo":
            if "Authorization" not in headers:
                raise PermissionError("GitHub repository creation requires an authenticated credential handle from the vault.")
            raw_name = str(arguments.get("name") or "").strip()
            clean_name = re.sub(r"[^A-Za-z0-9._-]+", "-", raw_name).strip(".-")
            if not clean_name or not REPO_NAME_RE.match(clean_name):
                raise ValueError(f"Invalid GitHub repository name '{raw_name}'.")
            description = str(arguments.get("description") or "").strip()[:350]
            private = bool(arguments.get("private", False))
            auto_init = bool(arguments.get("auto_init", True))
            r = httpx.post(
                f"{self._api_base}/user/repos",
                headers=headers,
                json={
                    "name": clean_name,
                    "description": description,
                    "private": private,
                    "auto_init": auto_init,
                },
                timeout=timeout,
                follow_redirects=False,
            )
            self._raise_for_github_status(r)
            d = r.json()
            return {
                "created": True,
                "provider_object_id": str(d.get("id") or ""),
                "full_name": str(d.get("full_name") or clean_name),
                "name": str(d.get("name") or clean_name),
                "private": bool(d.get("private", private)),
                "default_branch": str(d.get("default_branch") or "main"),
                "html_url": str(d.get("html_url") or ""),
                "clone_url": str(d.get("clone_url") or ""),
            }

        if capability_id == "github.push_local_folder":
            if "Authorization" not in headers:
                raise PermissionError("Pushing to GitHub requires an authenticated credential handle from the vault.")
            folder = resolve_local_project_folder(str(arguments.get("folder_path") or ""))
            safe_files, skipped, _total_bytes = scan_folder_for_github_push(folder)
            if not safe_files:
                raise ValueError(f"No safe source files found in '{folder}' to push.")

            raw_repo = str(arguments.get("repo") or "").strip().strip("/")
            if "/" in raw_repo:
                full_repo = self._validate_repo(raw_repo)
                repo_short = full_repo.split("/", 1)[1]
            else:
                clean_short = re.sub(r"[^A-Za-z0-9._-]+", "-", raw_repo).strip(".-")
                if not clean_short or not REPO_NAME_RE.match(clean_short):
                    raise ValueError(f"Invalid GitHub repository name '{raw_repo}'.")
                u_resp = httpx.get(f"{self._api_base}/user", headers=headers, timeout=timeout, follow_redirects=False)
                self._raise_for_github_status(u_resp)
                login = str(u_resp.json().get("login") or "").strip()
                if not login:
                    raise RuntimeError("Could not determine authenticated GitHub username.")
                full_repo = f"{login}/{clean_short}"
                repo_short = clean_short

            branch = str(arguments.get("branch") or "main").strip() or "main"
            commit_msg = str(arguments.get("commit_message") or f"Add {folder.name} source code via RUDRA").strip()[:240]
            create_if_missing = bool(arguments.get("create_if_missing", True))
            private = bool(arguments.get("private", False))

            repo_created = False
            check_r = httpx.get(f"{self._api_base}/repos/{full_repo}", headers=headers, timeout=timeout, follow_redirects=False)
            if check_r.status_code == 404:
                if not create_if_missing:
                    raise FileNotFoundError(f"GitHub repository '{full_repo}' does not exist yet.")
                cr = httpx.post(
                    f"{self._api_base}/user/repos",
                    headers=headers,
                    json={"name": repo_short, "private": private, "auto_init": True},
                    timeout=timeout,
                    follow_redirects=False,
                )
                self._raise_for_github_status(cr)
                repo_meta = cr.json()
                full_repo = str(repo_meta.get("full_name") or full_repo)
                branch = str(arguments.get("branch") or repo_meta.get("default_branch") or "main").strip() or "main"
                repo_created = True
            else:
                self._raise_for_github_status(check_r)
                repo_meta = check_r.json()
                if not arguments.get("branch") and repo_meta.get("default_branch"):
                    branch = str(repo_meta["default_branch"])

            ref_r = httpx.get(
                f"{self._api_base}/repos/{full_repo}/git/ref/heads/{branch}",
                headers=headers,
                timeout=timeout,
                follow_redirects=False,
            )
            if ref_r.status_code in (404, 409):
                # Empty repository: bootstrap branch with first file via Contents API
                first_rel, first_path = safe_files[0]
                init_b64 = base64.b64encode(first_path.read_bytes()).decode("ascii")
                init_r = httpx.put(
                    f"{self._api_base}/repos/{full_repo}/contents/{first_rel}",
                    headers=headers,
                    json={"message": f"Initial commit ({first_rel})", "content": init_b64, "branch": branch},
                    timeout=timeout,
                    follow_redirects=False,
                )
                self._raise_for_github_status(init_r)
                ref_r = httpx.get(
                    f"{self._api_base}/repos/{full_repo}/git/ref/heads/{branch}",
                    headers=headers,
                    timeout=timeout,
                    follow_redirects=False,
                )
            self._raise_for_github_status(ref_r)
            parent_sha = str(ref_r.json()["object"]["sha"])

            parent_commit_r = httpx.get(
                f"{self._api_base}/repos/{full_repo}/git/commits/{parent_sha}",
                headers=headers,
                timeout=timeout,
                follow_redirects=False,
            )
            self._raise_for_github_status(parent_commit_r)
            base_tree_sha = str(parent_commit_r.json()["tree"]["sha"])

            tree_entries: list[dict[str, str]] = []
            for rel, fpath in safe_files:
                b64_content = base64.b64encode(fpath.read_bytes()).decode("ascii")
                blob_r = httpx.post(
                    f"{self._api_base}/repos/{full_repo}/git/blobs",
                    headers=headers,
                    json={"content": b64_content, "encoding": "base64"},
                    timeout=timeout,
                    follow_redirects=False,
                )
                self._raise_for_github_status(blob_r)
                blob_sha = str(blob_r.json()["sha"])
                tree_entries.append({"path": rel, "mode": "100644", "type": "blob", "sha": blob_sha})

            tree_r = httpx.post(
                f"{self._api_base}/repos/{full_repo}/git/trees",
                headers=headers,
                json={"base_tree": base_tree_sha, "tree": tree_entries},
                timeout=timeout,
                follow_redirects=False,
            )
            self._raise_for_github_status(tree_r)
            new_tree_sha = str(tree_r.json()["sha"])

            commit_r = httpx.post(
                f"{self._api_base}/repos/{full_repo}/git/commits",
                headers=headers,
                json={"message": commit_msg, "tree": new_tree_sha, "parents": [parent_sha]},
                timeout=timeout,
                follow_redirects=False,
            )
            self._raise_for_github_status(commit_r)
            new_commit_sha = str(commit_r.json()["sha"])

            upd_r = httpx.patch(
                f"{self._api_base}/repos/{full_repo}/git/refs/heads/{branch}",
                headers=headers,
                json={"sha": new_commit_sha, "force": False},
                timeout=timeout,
                follow_redirects=False,
            )
            self._raise_for_github_status(upd_r)

            return {
                "pushed": True,
                "provider_object_id": new_commit_sha,
                "full_name": full_repo,
                "branch": branch,
                "commit_sha": new_commit_sha,
                "repo_created": repo_created,
                "files_pushed": len(safe_files),
                "skipped_count": len(skipped),
                "skipped_preview": skipped[:10],
                "html_url": f"https://github.com/{full_repo}",
            }

        repo = self._validate_repo(str(arguments.get("repo") or ""))

        if capability_id == "github.get_repo":
            r = httpx.get(f"{self._api_base}/repos/{repo}", headers=headers, timeout=timeout, follow_redirects=False)
            self._raise_for_github_status(r)
            d = r.json()
            return {
                "full_name": d.get("full_name", repo),
                "description": str(d.get("description") or "")[:300],
                "default_branch": d.get("default_branch", "main"),
                "stars": int(d.get("stargazers_count") or 0),
                "open_issues": int(d.get("open_issues_count") or 0),
                "private": bool(d.get("private", False)),
                "size_kb": int(d.get("size") or 0),
                "is_empty": int(d.get("size") or 0) == 0,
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
            self._raise_for_github_status(r)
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
            self._raise_for_github_status(r)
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
            self._raise_for_github_status(r)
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
                timeout_seconds=55.0 if capability_id == "github.push_local_folder" else 20.0,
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
