"""Official LinkedIn & Instagram Graph API Publishing Connectors (Phase 7 — Orders #4 & #5)."""
from __future__ import annotations

from typing import Any
from urllib.parse import urlparse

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

SOCIAL_CAPABILITY_SPECS: list[dict[str, Any]] = [
    {
        "id": "linkedin.get_profile",
        "name": "LinkedIn Member Profile",
        "description": "Reads authenticated LinkedIn member identity/URN via OpenID userinfo (T0 read-only).",
        "provider": "linkedin",
        "source_url": "https://api.linkedin.com",
        "risk_tier": CapabilityRiskTier.T0,
        "effects": [CapabilityEffect.READ],
        "scopes": ["linkedin:profile:read"],
        "input_schema": {"type": "object", "properties": {}},
        "triggers": ["linkedin profile", "linkedin identity"],
    },
    {
        "id": "linkedin.publish_post",
        "name": "LinkedIn Publish Post",
        "description": "Publishes an exact-content approved post to LinkedIn via official /v2/ugcPosts API (T2).",
        "provider": "linkedin",
        "source_url": "https://api.linkedin.com",
        "risk_tier": CapabilityRiskTier.T2,
        "effects": [CapabilityEffect.PUBLISH],
        "scopes": ["linkedin:publish"],
        "input_schema": {
            "type": "object",
            "properties": {
                "author_urn": {"type": "string", "maxLength": 120},
                "text": {"type": "string", "maxLength": 3000},
                "visibility": {"type": "string"},
                "idempotency_key": {"type": "string"},
            },
            "required": ["text"],
        },
        "triggers": ["publish linkedin", "post on linkedin"],
    },
    {
        "id": "instagram.get_account",
        "name": "Instagram Professional Account Check",
        "description": "Verifies eligible Instagram Business/Creator account metadata via Meta Graph API (T0).",
        "provider": "instagram",
        "source_url": "https://graph.facebook.com",
        "risk_tier": CapabilityRiskTier.T0,
        "effects": [CapabilityEffect.READ],
        "scopes": ["instagram:account:read"],
        "input_schema": {"type": "object", "properties": {"ig_user_id": {"type": "string"}}, "required": ["ig_user_id"]},
        "triggers": ["instagram account", "check instagram"],
    },
    {
        "id": "instagram.publish_media",
        "name": "Instagram Publish Media Post",
        "description": "Publishes an exact-content approved image + caption to a Business/Creator IG account via Meta Graph API (T2).",
        "provider": "instagram",
        "source_url": "https://graph.facebook.com",
        "risk_tier": CapabilityRiskTier.T2,
        "effects": [CapabilityEffect.PUBLISH],
        "scopes": ["instagram:publish"],
        "input_schema": {
            "type": "object",
            "properties": {
                "ig_user_id": {"type": "string"},
                "image_url": {"type": "string", "maxLength": 500},
                "caption": {"type": "string", "maxLength": 2200},
                "idempotency_key": {"type": "string"},
            },
            "required": ["ig_user_id", "image_url", "caption"],
        },
        "triggers": ["publish instagram", "post on instagram"],
    },
]


class SocialPublishingAdapter:
    """Official LinkedIn & Instagram Graph API connectors with vault isolation and idempotency."""

    def __init__(
        self,
        linkedin_base: str = "https://api.linkedin.com",
        graph_base: str = "https://graph.facebook.com/v21.0",
    ) -> None:
        self._linkedin_base = linkedin_base.rstrip("/")
        self._graph_base = graph_base.rstrip("/")
        self._published_ledger: dict[str, dict[str, Any]] = {}

    def configure_bases(self, *, linkedin_base: str = "", graph_base: str = "") -> None:
        if linkedin_base:
            self._linkedin_base = linkedin_base.rstrip("/")
        if graph_base:
            self._graph_base = graph_base.rstrip("/")

    @staticmethod
    def _resolve_token(provider: str, credential_handle: str | None, account_id: str) -> str:
        if not credential_handle:
            raise PermissionError(f"{provider} connector requires a vault credential_handle.")
        sec = credential_vault.resolve_secret(
            credential_handle,
            expected_provider=provider,
            expected_account=account_id,
        )
        tok = str(sec.get("access_token") or "").strip()
        if not tok:
            raise PermissionError(f"{provider} vault secret missing access_token.")
        return tok

    def dispatch(self, capability_id: str, arguments: dict[str, Any], envelope: WorkerJobEnvelope) -> dict[str, Any]:
        timeout = min(envelope.timeout_seconds, 15.0)

        if capability_id == "linkedin.get_profile":
            tok = self._resolve_token("linkedin", envelope.credential_handle, envelope.account_id)
            r = httpx.get(
                f"{self._linkedin_base}/v2/userinfo",
                headers={"Authorization": f"Bearer {tok}"},
                timeout=timeout,
                follow_redirects=False,
            )
            r.raise_for_status()
            d = r.json()
            sub = str(d.get("sub") or "")
            return {
                "sub": sub,
                "author_urn": f"urn:li:person:{sub}" if sub else "",
                "name": str(d.get("name") or ""),
            }

        if capability_id == "linkedin.publish_post":
            tok = self._resolve_token("linkedin", envelope.credential_handle, envelope.account_id)
            text = str(arguments["text"]).strip()[:3000]
            idem = str(arguments.get("idempotency_key") or "").strip()
            if idem and idem in self._published_ledger:
                prev = dict(self._published_ledger[idem])
                prev["deduplicated"] = True
                return prev

            author_urn = str(arguments.get("author_urn") or "").strip()
            if not author_urn:
                prof = self.dispatch("linkedin.get_profile", {}, envelope)
                author_urn = str(prof.get("author_urn") or "")
            if not author_urn.startswith("urn:li:"):
                raise ValueError("Valid LinkedIn author_urn (urn:li:person:... or urn:li:organization:...) is required.")

            visibility = str(arguments.get("visibility") or "PUBLIC").strip().upper()
            if visibility not in ("PUBLIC", "CONNECTIONS"):
                visibility = "PUBLIC"

            body = {
                "author": author_urn,
                "lifecycleState": "PUBLISHED",
                "specificContent": {
                    "com.linkedin.ugc.ShareContent": {
                        "shareCommentary": {"text": text},
                        "shareMediaCategory": "NONE",
                    }
                },
                "visibility": {"com.linkedin.ugc.MemberNetworkVisibility": visibility},
            }
            r = httpx.post(
                f"{self._linkedin_base}/v2/ugcPosts",
                headers={
                    "Authorization": f"Bearer {tok}",
                    "X-Restli-Protocol-Version": "2.0.0",
                    "Content-Type": "application/json",
                },
                json=body,
                timeout=timeout,
                follow_redirects=False,
            )
            r.raise_for_status()
            post_id = str(r.headers.get("x-restli-id") or (r.json().get("id") if r.content else "") or "")
            out = {
                "published": True,
                "deduplicated": False,
                "channel": "linkedin",
                "author_urn": author_urn,
                "provider_object_id": post_id,
            }
            if idem:
                self._published_ledger[idem] = dict(out)
            return out

        if capability_id == "instagram.get_account":
            tok = self._resolve_token("instagram", envelope.credential_handle, envelope.account_id)
            ig_uid = str(arguments["ig_user_id"]).strip()
            r = httpx.get(
                f"{self._graph_base}/{ig_uid}",
                params={"fields": "id,username,account_type", "access_token": tok},
                timeout=timeout,
                follow_redirects=False,
            )
            r.raise_for_status()
            d = r.json()
            acct_type = str(d.get("account_type") or "").upper()
            return {
                "ig_user_id": str(d.get("id") or ig_uid),
                "username": str(d.get("username") or ""),
                "account_type": acct_type,
                "eligible_for_publishing": acct_type in ("BUSINESS", "MEDIA_CREATOR", "CREATOR"),
            }

        if capability_id == "instagram.publish_media":
            tok = self._resolve_token("instagram", envelope.credential_handle, envelope.account_id)
            ig_uid = str(arguments["ig_user_id"]).strip()
            image_url = str(arguments["image_url"]).strip()
            caption = str(arguments["caption"]).strip()[:2200]
            idem = str(arguments.get("idempotency_key") or "").strip()
            if idem and idem in self._published_ledger:
                prev = dict(self._published_ledger[idem])
                prev["deduplicated"] = True
                return prev

            parsed = urlparse(image_url)
            if parsed.scheme != "https":
                raise ValueError("Instagram Graph API requires a public https:// image_url.")

            # Step 1: Create media container
            c_resp = httpx.post(
                f"{self._graph_base}/{ig_uid}/media",
                data={"image_url": image_url, "caption": caption, "access_token": tok},
                timeout=timeout,
                follow_redirects=False,
            )
            c_resp.raise_for_status()
            creation_id = str(c_resp.json().get("id") or "")
            if not creation_id:
                raise RuntimeError("Instagram Graph API did not return a media creation_id.")

            # Step 2: Publish media container
            p_resp = httpx.post(
                f"{self._graph_base}/{ig_uid}/media_publish",
                data={"creation_id": creation_id, "access_token": tok},
                timeout=timeout,
                follow_redirects=False,
            )
            p_resp.raise_for_status()
            media_id = str(p_resp.json().get("id") or "")
            out = {
                "published": True,
                "deduplicated": False,
                "channel": "instagram",
                "creation_id": creation_id,
                "provider_object_id": media_id,
            }
            if idem:
                self._published_ledger[idem] = dict(out)
            return out

        raise KeyError(f"Unsupported social capability '{capability_id}'.")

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
        spec = next((s for s in SOCIAL_CAPABILITY_SPECS if s["id"] == capability_id), None)
        scopes = list(spec["scopes"]) if spec else ["linkedin:profile:read"]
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


social_adapter = SocialPublishingAdapter()


def register_social_capabilities(*, caller_id: str = "system") -> list[CapabilityManifest]:
    out: list[CapabilityManifest] = []
    for spec in SOCIAL_CAPABILITY_SPECS:
        cid = str(spec["id"])
        mf = CapabilityManifest(
            id=cid,
            kind=CapabilityKind.API_ADAPTER,
            name=str(spec["name"]),
            description=str(spec["description"]),
            version="1.0.0",
            source=CapabilitySource(type="builtin", url=str(spec["source_url"]), license="MIT"),
            input_schema=dict(spec["input_schema"]),
            effects=list(spec["effects"]),
            required_scopes=list(spec["scopes"]),
            risk_tier=spec["risk_tier"],
            execution_mode=CapabilityExecutionMode.HTTP,
            status=CapabilityStatus.ENABLED,
            trust_state=TrustState.APPROVED,
            triggers=list(spec["triggers"]),
            metadata={"provider": str(spec["provider"])},
        )
        capability_catalog.register(mf, overwrite=True, caller_id=caller_id)

        def _make_handler(cap_id: str):
            return lambda args, env: social_adapter.dispatch(cap_id, args, env)

        execution_broker.register_handler(cid, _make_handler(cid))
        out.append(mf)
    return out
