"""OAuth 2.0 Authorization Code + PKCE (S256) + State Callback Service (Phase 7 / RFC 9700 & RFC 8252).

Security invariants:
- Exact registered redirect URI allowlist (no wildcards or open redirects).
- Single-use expiring cryptographic `state` + PKCE `code_verifier` / `code_challenge`.
- Minimum scopes declared with plain-language explanations for every provider.
- Exchanges tokens server-side and stores them encrypted in `credential_vault` (never logs or returns raw tokens).
"""
from __future__ import annotations

import base64
import hashlib
import os
import secrets
import threading
import time
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlencode

import httpx

from app.capabilities.vault import credential_vault
from app.safety.audit import audit_service

DEFAULT_CALLBACK_BASE = "http://127.0.0.1:8000/api/v2/oauth/callback"
STATE_TTL_SECONDS = 600.0


@dataclass(frozen=True)
class OAuthProviderConfig:
    provider_id: str
    display_name: str
    authorize_url: str
    token_url: str
    revoke_url: str
    client_id_env: str
    client_secret_env: str
    default_scopes: list[str]
    scope_explanations: dict[str, str] = field(default_factory=dict)
    allowed_hosts: tuple[str, ...] = ()


OAUTH_PROVIDERS: dict[str, OAuthProviderConfig] = {
    "github": OAuthProviderConfig(
        provider_id="github",
        display_name="GitHub",
        authorize_url="https://github.com/login/oauth/authorize",
        token_url="https://github.com/login/oauth/access_token",
        revoke_url="",
        client_id_env="GITHUB_OAUTH_CLIENT_ID",
        client_secret_env="GITHUB_OAUTH_CLIENT_SECRET",
        default_scopes=["read:user", "public_repo"],
        scope_explanations={
            "read:user": "Identify your GitHub username for ownership checks.",
            "public_repo": "Read repository metadata/issues and create approved issues.",
        },
        allowed_hosts=("api.github.com", "github.com"),
    ),
    "gmail": OAuthProviderConfig(
        provider_id="gmail",
        display_name="Gmail (Google)",
        authorize_url="https://accounts.google.com/o/oauth2/v2/auth",
        token_url="https://oauth2.googleapis.com/token",
        revoke_url="https://oauth2.googleapis.com/revoke",
        client_id_env="GOOGLE_OAUTH_CLIENT_ID",
        client_secret_env="GOOGLE_OAUTH_CLIENT_SECRET",
        default_scopes=["https://www.googleapis.com/auth/gmail.readonly", "https://www.googleapis.com/auth/gmail.compose"],
        scope_explanations={
            "https://www.googleapis.com/auth/gmail.readonly": "Search and summarize allowed inbox messages.",
            "https://www.googleapis.com/auth/gmail.compose": "Create private drafts and send only after exact-content approval.",
        },
        allowed_hosts=("gmail.googleapis.com", "oauth2.googleapis.com"),
    ),
    "calendar": OAuthProviderConfig(
        provider_id="calendar",
        display_name="Google Calendar",
        authorize_url="https://accounts.google.com/o/oauth2/v2/auth",
        token_url="https://oauth2.googleapis.com/token",
        revoke_url="https://oauth2.googleapis.com/revoke",
        client_id_env="GOOGLE_OAUTH_CLIENT_ID",
        client_secret_env="GOOGLE_OAUTH_CLIENT_SECRET",
        default_scopes=["https://www.googleapis.com/auth/calendar.readonly", "https://www.googleapis.com/auth/calendar.events"],
        scope_explanations={
            "https://www.googleapis.com/auth/calendar.readonly": "Read upcoming calendar events and availability.",
            "https://www.googleapis.com/auth/calendar.events": "Create calendar events after explicit confirmation.",
        },
        allowed_hosts=("www.googleapis.com", "oauth2.googleapis.com"),
    ),
    "linkedin": OAuthProviderConfig(
        provider_id="linkedin",
        display_name="LinkedIn",
        authorize_url="https://www.linkedin.com/oauth/v2/authorization",
        token_url="https://www.linkedin.com/oauth/v2/accessToken",
        revoke_url="https://www.linkedin.com/oauth/v2/revoke",
        client_id_env="LINKEDIN_OAUTH_CLIENT_ID",
        client_secret_env="LINKEDIN_OAUTH_CLIENT_SECRET",
        default_scopes=["openid", "profile", "w_member_social"],
        scope_explanations={
            "openid": "Verify authenticated LinkedIn member identity.",
            "profile": "Fetch member URN required for publishing.",
            "w_member_social": "Publish LinkedIn posts ONLY after exact-content approval.",
        },
        allowed_hosts=("api.linkedin.com", "www.linkedin.com"),
    ),
    "instagram": OAuthProviderConfig(
        provider_id="instagram",
        display_name="Instagram (Meta Graph)",
        authorize_url="https://www.facebook.com/v21.0/dialog/oauth",
        token_url="https://graph.facebook.com/v21.0/oauth/access_token",
        revoke_url="",
        client_id_env="META_OAUTH_CLIENT_ID",
        client_secret_env="META_OAUTH_CLIENT_SECRET",
        default_scopes=["instagram_basic", "instagram_content_publish"],
        scope_explanations={
            "instagram_basic": "Verify eligible Business/Creator Instagram account ID.",
            "instagram_content_publish": "Publish approved Instagram media posts.",
        },
        allowed_hosts=("graph.facebook.com", "www.facebook.com"),
    ),
    "vercel": OAuthProviderConfig(
        provider_id="vercel",
        display_name="Vercel",
        authorize_url="https://vercel.com/integrations/new",
        token_url="https://api.vercel.com/v2/oauth/access_token",
        revoke_url="",
        client_id_env="VERCEL_OAUTH_CLIENT_ID",
        client_secret_env="VERCEL_OAUTH_CLIENT_SECRET",
        default_scopes=["projects:read", "deployments:write"],
        scope_explanations={
            "projects:read": "List your Vercel projects, deployments, and environment variable keys.",
            "deployments:write": "Create/link projects and trigger deployments ONLY after your explicit confirmation.",
        },
        allowed_hosts=("api.vercel.com", "vercel.com"),
    ),
}


def _b64url_no_pad(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def generate_pkce_pair() -> tuple[str, str]:
    verifier = _b64url_no_pad(secrets.token_bytes(32))
    challenge = _b64url_no_pad(hashlib.sha256(verifier.encode("ascii")).digest())
    return verifier, challenge


class OAuthPKCEService:
    """Manages OAuth 2.0 + PKCE start, callback validation, vault storage, and disconnect/revoke."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._pending_states: dict[str, dict[str, Any]] = {}

    def list_providers(self) -> list[dict[str, Any]]:
        refs = credential_vault.list_references()
        active_by_provider: dict[str, list[dict[str, Any]]] = {}
        for r in refs:
            if not r.get("revoked"):
                active_by_provider.setdefault(str(r["provider"]), []).append(r)

        out: list[dict[str, Any]] = []
        for pid, cfg in sorted(OAUTH_PROVIDERS.items()):
            oauth_ready = bool(os.environ.get(cfg.client_id_env, "").strip())
            linked = active_by_provider.get(pid, [])
            out.append(
                {
                    "provider": pid,
                    "display_name": cfg.display_name,
                    "oauth_configured": oauth_ready,
                    "connected": len(linked) > 0,
                    "accounts": [{"handle": a["handle"], "account_id": a["account_id"], "scopes": a["scopes"]} for a in linked],
                    "default_scopes": list(cfg.default_scopes),
                    "scope_explanations": dict(cfg.scope_explanations),
                }
            )
        return out

    def get_allowed_redirect_uri(self, provider: str) -> str:
        base = os.environ.get("RUDRA_OAUTH_CALLBACK_BASE", DEFAULT_CALLBACK_BASE).strip().rstrip("/")
        return f"{base}/{provider}"

    def start_authorization(
        self,
        *,
        provider: str,
        account_id: str = "default",
        scopes: list[str] | None = None,
        redirect_uri: str = "",
        caller_id: str = "api",
    ) -> dict[str, Any]:
        pid = (provider or "").strip().lower()
        cfg = OAUTH_PROVIDERS.get(pid)
        if cfg is None:
            raise KeyError(f"Unsupported OAuth provider '{provider}'.")

        expected_redirect = self.get_allowed_redirect_uri(pid)
        chosen_redirect = (redirect_uri or expected_redirect).strip()
        if chosen_redirect != expected_redirect:
            raise PermissionError(
                f"Redirect URI '{chosen_redirect}' does not match exact registered callback '{expected_redirect}'."
            )

        requested_scopes = sorted({s.strip() for s in (scopes or cfg.default_scopes) if s and s.strip()})
        for sc in requested_scopes:
            if "*" in sc:
                raise ValueError(f"Wildcard scope '{sc}' is prohibited.")

        verifier, challenge = generate_pkce_pair()
        state = _b64url_no_pad(secrets.token_bytes(24))
        client_id = os.environ.get(cfg.client_id_env, "").strip() or f"<SET_{cfg.client_id_env}>"

        with self._lock:
            self._pending_states[state] = {
                "provider": pid,
                "account_id": account_id.strip() or "default",
                "scopes": requested_scopes,
                "redirect_uri": expected_redirect,
                "code_verifier": verifier,
                "expires_at": time.time() + STATE_TTL_SECONDS,
            }

        params = {
            "response_type": "code",
            "client_id": client_id,
            "redirect_uri": expected_redirect,
            "scope": " ".join(requested_scopes),
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        }
        auth_url = f"{cfg.authorize_url}?{urlencode(params)}"

        audit_service.record_event(
            tool_name=f"oauth.start:{pid}",
            risk_tier="R2",
            scope="oauth:connect",
            decision="started",
            caller_id=caller_id,
            summary=f"Started OAuth PKCE flow for provider={pid} account={account_id} scopes={requested_scopes}.",
        )
        return {
            "provider": pid,
            "display_name": cfg.display_name,
            "authorize_url": auth_url,
            "state": state,
            "code_challenge_method": "S256",
            "redirect_uri": expected_redirect,
            "requested_scopes": requested_scopes,
            "scope_explanations": {s: cfg.scope_explanations.get(s, "Provider-required scope") for s in requested_scopes},
            "oauth_configured": not client_id.startswith("<SET_"),
        }

    def handle_callback(
        self,
        *,
        provider: str,
        code: str,
        state: str,
        caller_id: str = "api",
    ) -> dict[str, Any]:
        """Validates single-use state + PKCE verifier, exchanges code server-side, and stores encrypted token in vault."""
        pid = (provider or "").strip().lower()
        cfg = OAUTH_PROVIDERS.get(pid)
        if cfg is None:
            raise KeyError(f"Unsupported OAuth provider '{provider}'.")
        if not (code or "").strip():
            raise ValueError("Authorization code is required.")

        with self._lock:
            pending = self._pending_states.pop((state or "").strip(), None)
        if pending is None:
            raise PermissionError("Invalid, unknown, or already-used OAuth state (CSRF defense).")
        if pending["provider"] != pid:
            raise PermissionError("OAuth state provider mismatch.")
        if time.time() > float(pending["expires_at"]):
            raise PermissionError("OAuth state has expired; restart authorization.")

        client_id = os.environ.get(cfg.client_id_env, "").strip()
        client_secret = os.environ.get(cfg.client_secret_env, "").strip()
        if not client_id:
            raise RuntimeError(f"Missing {cfg.client_id_env} environment variable for server-side token exchange.")

        token_payload: dict[str, str] = {
            "grant_type": "authorization_code",
            "code": code.strip(),
            "redirect_uri": str(pending["redirect_uri"]),
            "client_id": client_id,
            "code_verifier": str(pending["code_verifier"]),
        }
        if client_secret:
            token_payload["client_secret"] = client_secret

        resp = httpx.post(
            cfg.token_url,
            headers={"Accept": "application/json"},
            data=token_payload,
            timeout=15.0,
            follow_redirects=False,
        )
        resp.raise_for_status()
        tok_data = resp.json()
        access_token = str(tok_data.get("access_token") or "").strip()
        if not access_token:
            raise RuntimeError("Provider token exchange did not return an access_token.")

        expires_in = int(tok_data.get("expires_in") or 3600)
        vault_ref = credential_vault.store_secret(
            provider=pid,
            account_id=str(pending["account_id"]),
            secret_payload={
                "access_token": access_token,
                "refresh_token": str(tok_data.get("refresh_token") or ""),
                "token_type": str(tok_data.get("token_type") or "Bearer"),
            },
            scopes=list(pending["scopes"]),
            ttl_seconds=max(300, expires_in),
            caller_id=caller_id,
        )
        return {
            "status": "connected",
            "provider": pid,
            "handle": vault_ref["handle"],
            "account_id": vault_ref["account_id"],
            "scopes": vault_ref["scopes"],
            "encryption_scheme": vault_ref["encryption_scheme"],
        }

    def disconnect(self, *, provider: str, handle: str, caller_id: str = "api") -> dict[str, Any]:
        """Revokes local encrypted vault handle and attempts provider-side revocation when supported."""
        pid = (provider or "").strip().lower()
        cfg = OAUTH_PROVIDERS.get(pid)
        provider_revoked = False
        if cfg and cfg.revoke_url:
            try:
                sec = credential_vault.resolve_secret(handle, expected_provider=pid)
                tok = str(sec.get("access_token") or "").strip()
                if tok:
                    r = httpx.post(cfg.revoke_url, data={"token": tok}, timeout=8.0, follow_redirects=False)
                    provider_revoked = 200 <= r.status_code < 300
            except Exception:
                provider_revoked = False

        local_revoked = credential_vault.revoke_handle(handle, caller_id=caller_id)
        return {
            "status": "disconnected" if local_revoked else "not_found",
            "provider": pid,
            "handle": handle,
            "local_revoked": local_revoked,
            "provider_revoked": provider_revoked,
        }


oauth_pkce_service = OAuthPKCEService()
