"""Official Gmail REST API Connector (Phase 7 — Order #2: Separate Read, Draft, and Exact-Approval Send)."""
from __future__ import annotations

import base64
import re
from email.message import EmailMessage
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

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

GMAIL_CAPABILITY_SPECS: list[dict[str, Any]] = [
    {
        "id": "gmail.search_messages",
        "name": "Gmail Search Messages",
        "description": "Searches allowed Gmail messages and returns sender, subject, and short snippet (read-only T0).",
        "risk_tier": CapabilityRiskTier.T0,
        "effects": [CapabilityEffect.READ],
        "scopes": ["gmail:read"],
        "input_schema": {
            "type": "object",
            "properties": {"query": {"type": "string", "maxLength": 200}, "limit": {"type": "integer"}},
        },
        "triggers": ["search gmail", "find email", "read inbox"],
    },
    {
        "id": "gmail.create_draft",
        "name": "Gmail Create Private Draft",
        "description": "Creates an unsent private Gmail draft for human review (T1 prepare; never sends).",
        "risk_tier": CapabilityRiskTier.T1,
        "effects": [CapabilityEffect.WRITE],
        "scopes": ["gmail:draft"],
        "input_schema": {
            "type": "object",
            "properties": {
                "to": {"type": "string", "maxLength": 200},
                "subject": {"type": "string", "maxLength": 240},
                "body": {"type": "string", "maxLength": 8000},
            },
            "required": ["to", "subject", "body"],
        },
        "triggers": ["draft email", "compose gmail draft"],
    },
    {
        "id": "gmail.send_message",
        "name": "Gmail Send Approved Email",
        "description": "Sends an email via official Gmail API ONLY after exact recipient, subject, and body approval (T2).",
        "risk_tier": CapabilityRiskTier.T2,
        "effects": [CapabilityEffect.SEND],
        "scopes": ["gmail:send"],
        "input_schema": {
            "type": "object",
            "properties": {
                "to": {"type": "string", "maxLength": 200},
                "subject": {"type": "string", "maxLength": 240},
                "body": {"type": "string", "maxLength": 8000},
                "idempotency_key": {"type": "string", "maxLength": 96},
            },
            "required": ["to", "subject", "body"],
        },
        "triggers": ["send email", "send gmail"],
    },
]


def _encode_rfc2822(to: str, subject: str, body: str) -> str:
    msg = EmailMessage()
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)
    return base64.urlsafe_b64encode(msg.as_bytes()).decode("ascii")


class GmailConnectorAdapter:
    """Official Gmail REST connector with vault token isolation and send idempotency."""

    def __init__(self, api_base: str = "https://gmail.googleapis.com") -> None:
        self._api_base = api_base.rstrip("/")
        self._sent_ledger: dict[str, dict[str, Any]] = {}

    def set_api_base(self, api_base: str) -> None:
        self._api_base = api_base.rstrip("/")

    @staticmethod
    def _auth_headers(credential_handle: str | None, account_id: str) -> dict[str, str]:
        if not credential_handle:
            raise PermissionError("Gmail connector requires a vault credential_handle.")
        sec = credential_vault.resolve_secret(
            credential_handle,
            expected_provider="gmail",
            expected_account=account_id,
        )
        token = str(sec.get("access_token") or "").strip()
        if not token:
            raise PermissionError("Gmail vault secret missing access_token.")
        return {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

    @staticmethod
    def _validate_recipient(to: str) -> str:
        clean = (to or "").strip()
        if not _EMAIL_RE.match(clean):
            raise ValueError(f"Invalid recipient email address '{to}'.")
        return clean

    def dispatch(self, capability_id: str, arguments: dict[str, Any], envelope: WorkerJobEnvelope) -> dict[str, Any]:
        headers = self._auth_headers(envelope.credential_handle, envelope.account_id)
        timeout = min(envelope.timeout_seconds, 15.0)

        if capability_id == "gmail.search_messages":
            query = str(arguments.get("query") or "is:unread").strip()[:200]
            limit = max(1, min(int(arguments.get("limit") or 10), 25))
            r = httpx.get(
                f"{self._api_base}/gmail/v1/users/me/messages",
                headers=headers,
                params={"q": query, "maxResults": limit},
                timeout=timeout,
                follow_redirects=False,
            )
            r.raise_for_status()
            raw_msgs = r.json().get("messages") or []
            summaries: list[dict[str, Any]] = []
            for item in raw_msgs[:limit]:
                mid = str(item.get("id") or "")
                if not mid:
                    continue
                detail = httpx.get(
                    f"{self._api_base}/gmail/v1/users/me/messages/{mid}",
                    headers=headers,
                    params={"format": "metadata", "metadataHeaders": ["From", "Subject", "Date"]},
                    timeout=timeout,
                    follow_redirects=False,
                )
                if detail.status_code != 200:
                    continue
                dj = detail.json()
                hdrs = {h.get("name", "").lower(): h.get("value", "") for h in (dj.get("payload", {}).get("headers") or [])}
                summaries.append(
                    {
                        "id": mid,
                        "from": str(hdrs.get("from", ""))[:140],
                        "subject": str(hdrs.get("subject", ""))[:200],
                        "date": str(hdrs.get("date", ""))[:80],
                        "snippet": str(dj.get("snippet") or "")[:240],
                    }
                )
            return {"query": query, "count": len(summaries), "messages": summaries}

        if capability_id == "gmail.create_draft":
            to = self._validate_recipient(str(arguments["to"]))
            subject = str(arguments["subject"]).strip()[:240]
            body = str(arguments["body"]).strip()[:8000]
            raw_b64 = _encode_rfc2822(to, subject, body)
            r = httpx.post(
                f"{self._api_base}/gmail/v1/users/me/drafts",
                headers=headers,
                json={"message": {"raw": raw_b64}},
                timeout=timeout,
                follow_redirects=False,
            )
            r.raise_for_status()
            dj = r.json()
            return {
                "draft_created": True,
                "provider_object_id": str(dj.get("id") or ""),
                "to": to,
                "subject": subject,
                "sent": False,
            }

        if capability_id == "gmail.send_message":
            to = self._validate_recipient(str(arguments["to"]))
            subject = str(arguments["subject"]).strip()[:240]
            body = str(arguments["body"]).strip()[:8000]
            idem = str(arguments.get("idempotency_key") or "").strip()
            if idem and idem in self._sent_ledger:
                prev = dict(self._sent_ledger[idem])
                prev["deduplicated"] = True
                return prev

            raw_b64 = _encode_rfc2822(to, subject, body)
            r = httpx.post(
                f"{self._api_base}/gmail/v1/users/me/messages/send",
                headers=headers,
                json={"raw": raw_b64},
                timeout=timeout,
                follow_redirects=False,
            )
            r.raise_for_status()
            sj = r.json()
            out = {
                "sent": True,
                "deduplicated": False,
                "provider_object_id": str(sj.get("id") or ""),
                "to": to,
                "subject": subject,
            }
            if idem:
                self._sent_ledger[idem] = dict(out)
            return out

        raise KeyError(f"Unsupported Gmail capability '{capability_id}'.")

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
        spec = next((s for s in GMAIL_CAPABILITY_SPECS if s["id"] == capability_id), None)
        scopes = list(spec["scopes"]) if spec else ["gmail:read"]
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


gmail_adapter = GmailConnectorAdapter()


def register_gmail_capabilities(*, caller_id: str = "system") -> list[CapabilityManifest]:
    out: list[CapabilityManifest] = []
    for spec in GMAIL_CAPABILITY_SPECS:
        cid = str(spec["id"])
        mf = CapabilityManifest(
            id=cid,
            kind=CapabilityKind.API_ADAPTER,
            name=str(spec["name"]),
            description=str(spec["description"]),
            version="1.0.0",
            source=CapabilitySource(type="builtin", url="https://gmail.googleapis.com", license="MIT"),
            input_schema=dict(spec["input_schema"]),
            effects=list(spec["effects"]),
            required_scopes=list(spec["scopes"]),
            risk_tier=spec["risk_tier"],
            execution_mode=CapabilityExecutionMode.HTTP,
            status=CapabilityStatus.ENABLED,
            trust_state=TrustState.APPROVED,
            triggers=list(spec["triggers"]),
            metadata={"provider": "gmail"},
        )
        capability_catalog.register(mf, overwrite=True, caller_id=caller_id)

        def _make_handler(cap_id: str):
            return lambda args, env: gmail_adapter.dispatch(cap_id, args, env)

        execution_broker.register_handler(cid, _make_handler(cid))
        out.append(mf)
    return out
