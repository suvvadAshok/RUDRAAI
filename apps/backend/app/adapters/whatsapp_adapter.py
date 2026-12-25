"""Official WhatsApp Business Cloud API Connector (Phase 7 — Order #6).

Policy & compliance controls:
- Official Meta WhatsApp Business Cloud API only (never unrestricted personal account scraping).
- HMAC-SHA256 webhook signature verification + replay protection.
- Explicit per-contact opt-in verification before any outbound send.
- Enforces Meta's 24-hour customer-service conversation window (free-form text only within 24h of inbound; approved template required outside 24h).
- Exact recipient + message approval (`T2`) + idempotency ledger.
"""
from __future__ import annotations

import hashlib
import hmac
import re
import time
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

_E164_RE = re.compile(r"^\+?[1-9][0-9]{7,14}$")
CONVERSATION_WINDOW_SECONDS = 24 * 3600

WHATSAPP_CAPABILITY_SPECS: list[dict[str, Any]] = [
    {
        "id": "whatsapp.draft_message",
        "name": "WhatsApp Business Draft Message",
        "description": "Prepares a WhatsApp Business outbound draft with opt-in and 24h window verification (T1; never sends).",
        "risk_tier": CapabilityRiskTier.T1,
        "effects": [CapabilityEffect.WRITE],
        "scopes": ["whatsapp:draft"],
        "input_schema": {
            "type": "object",
            "properties": {
                "recipient_e164": {"type": "string"},
                "text": {"type": "string", "maxLength": 1500},
                "template_name": {"type": "string"},
            },
            "required": ["recipient_e164"],
        },
        "triggers": ["draft whatsapp", "prepare whatsapp message"],
    },
    {
        "id": "whatsapp.send_message",
        "name": "WhatsApp Business Send Message",
        "description": "Sends a WhatsApp Business message via Meta Cloud API ONLY after opt-in, window/template check, and exact approval (T2).",
        "risk_tier": CapabilityRiskTier.T2,
        "effects": [CapabilityEffect.SEND],
        "scopes": ["whatsapp:send"],
        "input_schema": {
            "type": "object",
            "properties": {
                "phone_number_id": {"type": "string"},
                "recipient_e164": {"type": "string"},
                "text": {"type": "string", "maxLength": 1500},
                "template_name": {"type": "string"},
                "idempotency_key": {"type": "string"},
            },
            "required": ["phone_number_id", "recipient_e164"],
        },
        "triggers": ["send whatsapp", "whatsapp message"],
    },
]


def verify_whatsapp_webhook_signature(raw_body: bytes, signature_header: str, app_secret: str) -> bool:
    """Verifies Meta `X-Hub-Signature-256: sha256=<hex>` header using constant-time HMAC comparison."""
    if not raw_body or not signature_header or not app_secret:
        return False
    clean_sig = signature_header.strip()
    if not clean_sig.startswith("sha256="):
        return False
    provided = clean_sig[7:].lower()
    expected = hmac.new(app_secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest().lower()
    return hmac.compare_digest(expected, provided)


class WhatsAppBusinessAdapter:
    """Official Meta WhatsApp Business Cloud API adapter with opt-in, 24h window, and replay protection."""

    def __init__(self, graph_base: str = "https://graph.facebook.com/v21.0") -> None:
        self._graph_base = graph_base.rstrip("/")
        self._opt_in_contacts: dict[str, dict[str, Any]] = {}
        self._seen_webhook_ids: set[str] = set()
        self._sent_ledger: dict[str, dict[str, Any]] = {}

    def set_graph_base(self, graph_base: str) -> None:
        self._graph_base = graph_base.rstrip("/")

    @staticmethod
    def _normalize_phone(phone: str) -> str:
        clean = re.sub(r"[\s\-()]+", "", (phone or "").strip())
        if not _E164_RE.match(clean):
            raise ValueError(f"Invalid E.164 phone number '{phone}'.")
        return clean if clean.startswith("+") else f"+{clean}"

    def register_opt_in(
        self,
        recipient_e164: str,
        *,
        opted_in: bool = True,
        last_inbound_epoch: float | None = None,
    ) -> dict[str, Any]:
        norm = self._normalize_phone(recipient_e164)
        rec = {
            "recipient_e164": norm,
            "opted_in": bool(opted_in),
            "last_inbound_epoch": last_inbound_epoch,
        }
        self._opt_in_contacts[norm] = rec
        return rec

    def ingest_webhook_event(
        self,
        *,
        raw_body: bytes,
        signature_header: str,
        app_secret: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        """Verifies webhook signature, blocks replayed message IDs, and refreshes 24h conversation window."""
        if not verify_whatsapp_webhook_signature(raw_body, signature_header, app_secret):
            raise PermissionError("Invalid WhatsApp webhook HMAC-SHA256 signature.")

        msg_id = str(payload.get("message_id") or "").strip()
        if not msg_id:
            raise ValueError("Webhook payload missing message_id.")
        if msg_id in self._seen_webhook_ids:
            return {"status": "duplicate_ignored", "message_id": msg_id, "replay_blocked": True}
        self._seen_webhook_ids.add(msg_id)

        sender = str(payload.get("from_e164") or "").strip()
        if sender:
            norm = self._normalize_phone(sender)
            prev = self._opt_in_contacts.get(norm) or {"opted_in": True}
            self.register_opt_in(norm, opted_in=bool(prev.get("opted_in", True)), last_inbound_epoch=time.time())
        return {"status": "accepted", "message_id": msg_id, "replay_blocked": False}

    def _check_messaging_policy(self, recipient: str, *, text: str, template_name: str) -> tuple[bool, str]:
        contact = self._opt_in_contacts.get(recipient)
        if not contact or not contact.get("opted_in"):
            return False, f"Recipient '{recipient}' has not opted in for WhatsApp Business messaging."
        if template_name:
            return True, "approved_template"
        last_in = contact.get("last_inbound_epoch")
        if last_in is None or (time.time() - float(last_in)) > CONVERSATION_WINDOW_SECONDS:
            return (
                False,
                f"Outside Meta 24-hour customer-service window for '{recipient}'; an approved template_name is required.",
            )
        if not text:
            return False, "Message text is required when not using a template."
        return True, "within_24h_window"

    def dispatch(self, capability_id: str, arguments: dict[str, Any], envelope: WorkerJobEnvelope) -> dict[str, Any]:
        recipient = self._normalize_phone(str(arguments["recipient_e164"]))
        text = str(arguments.get("text") or "").strip()[:1500]
        template_name = str(arguments.get("template_name") or "").strip()[:120]

        policy_ok, policy_mode = self._check_messaging_policy(recipient, text=text, template_name=template_name)

        if capability_id == "whatsapp.draft_message":
            return {
                "drafted": True,
                "sent": False,
                "recipient_e164": recipient,
                "text": text,
                "template_name": template_name or None,
                "policy_eligible": policy_ok,
                "policy_detail": policy_mode,
            }

        if capability_id == "whatsapp.send_message":
            if not policy_ok:
                raise PermissionError(policy_mode)
            if not envelope.credential_handle:
                raise PermissionError("WhatsApp Cloud API requires a vault credential_handle.")
            sec = credential_vault.resolve_secret(
                envelope.credential_handle,
                expected_provider="whatsapp",
                expected_account=envelope.account_id,
            )
            tok = str(sec.get("access_token") or "").strip()
            if not tok:
                raise PermissionError("WhatsApp vault secret missing access_token.")

            idem = str(arguments.get("idempotency_key") or "").strip()
            if idem and idem in self._sent_ledger:
                prev = dict(self._sent_ledger[idem])
                prev["deduplicated"] = True
                return prev

            phone_num_id = str(arguments["phone_number_id"]).strip()
            to_digits = recipient.lstrip("+")
            if template_name:
                body: dict[str, Any] = {
                    "messaging_product": "whatsapp",
                    "to": to_digits,
                    "type": "template",
                    "template": {"name": template_name, "language": {"code": "en_US"}},
                }
            else:
                body = {
                    "messaging_product": "whatsapp",
                    "to": to_digits,
                    "type": "text",
                    "text": {"body": text},
                }

            r = httpx.post(
                f"{self._graph_base}/{phone_num_id}/messages",
                headers={"Authorization": f"Bearer {tok}", "Content-Type": "application/json"},
                json=body,
                timeout=min(envelope.timeout_seconds, 15.0),
                follow_redirects=False,
            )
            r.raise_for_status()
            rj = r.json()
            msgs = rj.get("messages") or []
            wa_id = str(msgs[0].get("id") or "") if msgs else ""
            out = {
                "sent": True,
                "deduplicated": False,
                "recipient_e164": recipient,
                "mode": policy_mode,
                "provider_object_id": wa_id,
            }
            if idem:
                self._sent_ledger[idem] = dict(out)
            return out

        raise KeyError(f"Unsupported WhatsApp capability '{capability_id}'.")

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
        spec = next((s for s in WHATSAPP_CAPABILITY_SPECS if s["id"] == capability_id), None)
        scopes = list(spec["scopes"]) if spec else ["whatsapp:draft"]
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


whatsapp_adapter = WhatsAppBusinessAdapter()


def register_whatsapp_capabilities(*, caller_id: str = "system") -> list[CapabilityManifest]:
    out: list[CapabilityManifest] = []
    for spec in WHATSAPP_CAPABILITY_SPECS:
        cid = str(spec["id"])
        mf = CapabilityManifest(
            id=cid,
            kind=CapabilityKind.API_ADAPTER,
            name=str(spec["name"]),
            description=str(spec["description"]),
            version="1.0.0",
            source=CapabilitySource(type="builtin", url="https://graph.facebook.com", license="MIT"),
            input_schema=dict(spec["input_schema"]),
            effects=list(spec["effects"]),
            required_scopes=list(spec["scopes"]),
            risk_tier=spec["risk_tier"],
            execution_mode=CapabilityExecutionMode.HTTP,
            status=CapabilityStatus.ENABLED,
            trust_state=TrustState.APPROVED,
            triggers=list(spec["triggers"]),
            metadata={"provider": "whatsapp"},
        )
        capability_catalog.register(mf, overwrite=True, caller_id=caller_id)

        def _make_handler(cap_id: str):
            return lambda args, env: whatsapp_adapter.dispatch(cap_id, args, env)

        execution_broker.register_handler(cid, _make_handler(cid))
        out.append(mf)
    return out
