"""Official Google Calendar REST API Connector (Phase 7 — Order #3: Read Availability + Approval-Gated Event Creation)."""
from __future__ import annotations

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
from app.workers.execution_broker import WorkerJobEnvelope, execution_broker

CALENDAR_CAPABILITY_SPECS: list[dict[str, Any]] = [
    {
        "id": "calendar.list_events",
        "name": "Google Calendar List Events",
        "description": "Reads upcoming events and availability from the user's primary calendar (read-only T0).",
        "risk_tier": CapabilityRiskTier.T0,
        "effects": [CapabilityEffect.READ],
        "scopes": ["calendar:read"],
        "input_schema": {
            "type": "object",
            "properties": {"time_min": {"type": "string"}, "limit": {"type": "integer"}},
        },
        "triggers": ["calendar events", "my schedule", "upcoming meetings"],
    },
    {
        "id": "calendar.create_event",
        "name": "Google Calendar Create Event",
        "description": "Creates a calendar event with optional attendees ONLY after exact-content human approval (T2).",
        "risk_tier": CapabilityRiskTier.T2,
        "effects": [CapabilityEffect.WRITE],
        "scopes": ["calendar:write"],
        "input_schema": {
            "type": "object",
            "properties": {
                "summary": {"type": "string", "maxLength": 240},
                "start_iso": {"type": "string"},
                "end_iso": {"type": "string"},
                "attendees": {"type": "array"},
                "idempotency_key": {"type": "string"},
            },
            "required": ["summary", "start_iso", "end_iso"],
        },
        "triggers": ["create calendar event", "schedule meeting"],
    },
]


class GoogleCalendarConnectorAdapter:
    """Official Google Calendar REST connector with vault token isolation and idempotent creation."""

    def __init__(self, api_base: str = "https://www.googleapis.com") -> None:
        self._api_base = api_base.rstrip("/")
        self._created_ledger: dict[str, dict[str, Any]] = {}

    def set_api_base(self, api_base: str) -> None:
        self._api_base = api_base.rstrip("/")

    @staticmethod
    def _auth_headers(credential_handle: str | None, account_id: str) -> dict[str, str]:
        if not credential_handle:
            raise PermissionError("Google Calendar connector requires a vault credential_handle.")
        sec = credential_vault.resolve_secret(
            credential_handle,
            expected_provider="calendar",
            expected_account=account_id,
        )
        token = str(sec.get("access_token") or "").strip()
        if not token:
            raise PermissionError("Calendar vault secret missing access_token.")
        return {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

    def dispatch(self, capability_id: str, arguments: dict[str, Any], envelope: WorkerJobEnvelope) -> dict[str, Any]:
        headers = self._auth_headers(envelope.credential_handle, envelope.account_id)
        timeout = min(envelope.timeout_seconds, 15.0)

        if capability_id == "calendar.list_events":
            time_min = str(arguments.get("time_min") or datetime.now(timezone.utc).isoformat()).strip()
            limit = max(1, min(int(arguments.get("limit") or 10), 30))
            r = httpx.get(
                f"{self._api_base}/calendar/v3/calendars/primary/events",
                headers=headers,
                params={"timeMin": time_min, "maxResults": limit, "singleEvents": "true", "orderBy": "startTime"},
                timeout=timeout,
                follow_redirects=False,
            )
            r.raise_for_status()
            events = [
                {
                    "id": str(ev.get("id") or ""),
                    "summary": str(ev.get("summary") or "(Untitled)")[:200],
                    "start": (ev.get("start") or {}).get("dateTime") or (ev.get("start") or {}).get("date"),
                    "end": (ev.get("end") or {}).get("dateTime") or (ev.get("end") or {}).get("date"),
                }
                for ev in (r.json().get("items") or [])
            ]
            return {"count": len(events), "events": events[:limit]}

        if capability_id == "calendar.create_event":
            summary = str(arguments["summary"]).strip()[:240]
            start_iso = str(arguments["start_iso"]).strip()
            end_iso = str(arguments["end_iso"]).strip()
            attendees = [{"email": str(a).strip()} for a in (arguments.get("attendees") or []) if str(a).strip()]
            idem = str(arguments.get("idempotency_key") or "").strip()
            if idem and idem in self._created_ledger:
                prev = dict(self._created_ledger[idem])
                prev["deduplicated"] = True
                return prev

            payload: dict[str, Any] = {
                "summary": summary,
                "start": {"dateTime": start_iso},
                "end": {"dateTime": end_iso},
            }
            if attendees:
                payload["attendees"] = attendees

            r = httpx.post(
                f"{self._api_base}/calendar/v3/calendars/primary/events",
                headers=headers,
                json=payload,
                timeout=timeout,
                follow_redirects=False,
            )
            r.raise_for_status()
            ev = r.json()
            out = {
                "created": True,
                "deduplicated": False,
                "provider_object_id": str(ev.get("id") or ""),
                "html_link": str(ev.get("htmlLink") or ""),
                "summary": summary,
            }
            if idem:
                self._created_ledger[idem] = dict(out)
            return out

        raise KeyError(f"Unsupported Calendar capability '{capability_id}'.")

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
        spec = next((s for s in CALENDAR_CAPABILITY_SPECS if s["id"] == capability_id), None)
        scopes = list(spec["scopes"]) if spec else ["calendar:read"]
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


calendar_adapter = GoogleCalendarConnectorAdapter()


def register_calendar_capabilities(*, caller_id: str = "system") -> list[CapabilityManifest]:
    out: list[CapabilityManifest] = []
    for spec in CALENDAR_CAPABILITY_SPECS:
        cid = str(spec["id"])
        mf = CapabilityManifest(
            id=cid,
            kind=CapabilityKind.API_ADAPTER,
            name=str(spec["name"]),
            description=str(spec["description"]),
            version="1.0.0",
            source=CapabilitySource(type="builtin", url="https://www.googleapis.com", license="MIT"),
            input_schema=dict(spec["input_schema"]),
            effects=list(spec["effects"]),
            required_scopes=list(spec["scopes"]),
            risk_tier=spec["risk_tier"],
            execution_mode=CapabilityExecutionMode.HTTP,
            status=CapabilityStatus.ENABLED,
            trust_state=TrustState.APPROVED,
            triggers=list(spec["triggers"]),
            metadata={"provider": "calendar"},
        )
        capability_catalog.register(mf, overwrite=True, caller_id=caller_id)

        def _make_handler(cap_id: str):
            return lambda args, env: calendar_adapter.dispatch(cap_id, args, env)

        execution_broker.register_handler(cid, _make_handler(cid))
        out.append(mf)
    return out
