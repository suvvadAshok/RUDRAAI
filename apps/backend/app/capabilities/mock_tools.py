"""Built-in mock read-only (T0) and mock external-write (T2) capabilities for Sprint 1 verification (C1.7)."""
from __future__ import annotations

import uuid
from typing import Any

from app.capabilities.schemas import (
    CapabilityEffect,
    CapabilityExecutionMode,
    CapabilityKind,
    CapabilityManifest,
    CapabilityRiskTier,
    CapabilitySource,
    CapabilityStatus,
    TrustState,
)

MOCK_ECHO_READ_MANIFEST = CapabilityManifest(
    id="mock.echo_read",
    kind=CapabilityKind.LOCAL_TOOL,
    name="Mock Echo Read",
    description="Safe T0 read-only test capability that echoes bounded input through the policy & broker pipeline.",
    version="1.0.0",
    source=CapabilitySource(type="builtin", url="internal://mock/echo_read", license="MIT"),
    input_schema={
        "type": "object",
        "properties": {"message": {"type": "string", "maxLength": 500}},
        "required": ["message"],
    },
    output_schema={"type": "object", "properties": {"echo": {"type": "string"}}},
    effects=[CapabilityEffect.READ],
    required_scopes=["mock:read"],
    risk_tier=CapabilityRiskTier.T0,
    execution_mode=CapabilityExecutionMode.ISOLATED_PROCESS,
    status=CapabilityStatus.ENABLED,
    trust_state=TrustState.APPROVED,
    triggers=["mock read", "echo test"],
)

MOCK_EXTERNAL_WRITE_MANIFEST = CapabilityManifest(
    id="mock.external_write",
    kind=CapabilityKind.API_ADAPTER,
    name="Mock External Publisher",
    description="T2 external-write test capability requiring exact-content approval before recording a mock post/send.",
    version="1.0.0",
    source=CapabilitySource(type="builtin", url="internal://mock/external_write", license="MIT"),
    input_schema={
        "type": "object",
        "properties": {
            "channel": {"type": "string"},
            "content": {"type": "string", "maxLength": 3000},
            "idempotency_key": {"type": "string"},
        },
        "required": ["channel", "content"],
    },
    output_schema={
        "type": "object",
        "properties": {
            "published": {"type": "boolean"},
            "provider_object_id": {"type": "string"},
        },
    },
    effects=[CapabilityEffect.PUBLISH],
    required_scopes=["mock:publish"],
    risk_tier=CapabilityRiskTier.T2,
    execution_mode=CapabilityExecutionMode.ISOLATED_PROCESS,
    status=CapabilityStatus.ENABLED,
    trust_state=TrustState.APPROVED,
    triggers=["mock publish", "test post"],
)

BUILTIN_MOCK_MANIFESTS: list[CapabilityManifest] = [
    MOCK_ECHO_READ_MANIFEST,
    MOCK_EXTERNAL_WRITE_MANIFEST,
]

# Deterministic in-memory mock publish ledger (keyed by idempotency_key so retries never duplicate)
_MOCK_PUBLISHED_LEDGER: dict[str, dict[str, Any]] = {}


def handle_mock_echo_read(arguments: dict[str, Any]) -> dict[str, Any]:
    msg = str(arguments.get("message") or "").strip()[:500]
    return {"echo": msg, "length": len(msg)}


def handle_mock_external_write(arguments: dict[str, Any]) -> dict[str, Any]:
    channel = str(arguments.get("channel") or "linkedin_mock").strip()
    content = str(arguments.get("content") or "").strip()[:3000]
    idem = str(arguments.get("idempotency_key") or "").strip()
    if idem and idem in _MOCK_PUBLISHED_LEDGER:
        existing = dict(_MOCK_PUBLISHED_LEDGER[idem])
        existing["deduplicated"] = True
        return existing

    obj_id = f"mock_post_{uuid.uuid4().hex[:10]}"
    record = {
        "published": True,
        "deduplicated": False,
        "channel": channel,
        "provider_object_id": obj_id,
        "content_preview": content[:140],
    }
    if idem:
        _MOCK_PUBLISHED_LEDGER[idem] = dict(record)
    return record
