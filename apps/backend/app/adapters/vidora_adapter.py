"""Vidora Learning Companion internal service adapter (Sprint 4 / V4.1-V4.4 & Blueprint Appendix B).

Architecture invariant:
- RUDRA NEVER duplicates Vidora's video-processing pipeline or shares Vidora's database directly.
- Communicates solely over authenticated service-to-service HTTP (`VIDORA_API_URL` + vault handle / service token).
- Enforces strict per-user ownership isolation so one user's video IDs cannot be accessed by another identity.
- Returns compact artifact references & source timestamps instead of dumping giant raw transcripts into RUDRA memory.
"""
from __future__ import annotations

import os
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

SUPPORTED_VIDEO_HOSTS = frozenset({
    "youtube.com",
    "www.youtube.com",
    "youtu.be",
    "vimeo.com",
    "www.vimeo.com",
    "localhost",
    "127.0.0.1",
})

VIDORA_CAPABILITY_SPECS: list[dict[str, Any]] = [
    {
        "id": "vidora.check_health",
        "name": "Vidora Health Check",
        "description": "Checks Vidora internal service health and version without sensitive inputs.",
        "risk_tier": CapabilityRiskTier.T0,
        "effects": [CapabilityEffect.READ],
        "scopes": ["vidora:read"],
        "input_schema": {"type": "object", "properties": {}},
        "triggers": ["vidora health", "vidora status"],
    },
    {
        "id": "vidora.submit_video",
        "name": "Vidora Submit Video",
        "description": "Submits a supported video URL to Vidora to create an asynchronous ingestion & transcript job.",
        "risk_tier": CapabilityRiskTier.T1,
        "effects": [CapabilityEffect.WRITE],
        "scopes": ["vidora:write"],
        "input_schema": {
            "type": "object",
            "properties": {"video_url": {"type": "string", "maxLength": 500}, "user_id": {"type": "string"}},
            "required": ["video_url"],
        },
        "triggers": ["vidora submit", "analyze video", "ingest video"],
    },
    {
        "id": "vidora.get_job_status",
        "name": "Vidora Job Status",
        "description": "Polls Vidora for the status of a long-running video ingestion or audio generation job.",
        "risk_tier": CapabilityRiskTier.T0,
        "effects": [CapabilityEffect.READ],
        "scopes": ["vidora:read"],
        "input_schema": {
            "type": "object",
            "properties": {"job_id": {"type": "string"}, "user_id": {"type": "string"}},
            "required": ["job_id"],
        },
        "triggers": ["vidora job", "video status"],
    },
    {
        "id": "vidora.get_summary",
        "name": "Vidora Video Summary",
        "description": "Retrieves a grounded video summary with source timestamps and artifact reference from Vidora.",
        "risk_tier": CapabilityRiskTier.T0,
        "effects": [CapabilityEffect.READ],
        "scopes": ["vidora:read"],
        "input_schema": {
            "type": "object",
            "properties": {"video_id": {"type": "string"}, "style": {"type": "string"}, "user_id": {"type": "string"}},
            "required": ["video_id"],
        },
        "triggers": ["vidora summary", "summarize video"],
    },
    {
        "id": "vidora.get_chapters",
        "name": "Vidora Video Chapters",
        "description": "Retrieves timestamped chapters for a Vidora-ingested video.",
        "risk_tier": CapabilityRiskTier.T0,
        "effects": [CapabilityEffect.READ],
        "scopes": ["vidora:read"],
        "input_schema": {
            "type": "object",
            "properties": {"video_id": {"type": "string"}, "user_id": {"type": "string"}},
            "required": ["video_id"],
        },
        "triggers": ["vidora chapters", "video chapters"],
    },
    {
        "id": "vidora.ask_video",
        "name": "Vidora Grounded Video Q&A",
        "description": "Answers a question grounded strictly in a Vidora video transcript with timestamp citations.",
        "risk_tier": CapabilityRiskTier.T0,
        "effects": [CapabilityEffect.READ],
        "scopes": ["vidora:read"],
        "input_schema": {
            "type": "object",
            "properties": {
                "video_id": {"type": "string"},
                "question": {"type": "string", "maxLength": 600},
                "user_id": {"type": "string"},
            },
            "required": ["video_id", "question"],
        },
        "triggers": ["ask video", "vidora qa"],
    },
    {
        "id": "vidora.create_notes",
        "name": "Vidora Create Study Notes",
        "description": "Generates structured study notes artifact reference for a Vidora video.",
        "risk_tier": CapabilityRiskTier.T1,
        "effects": [CapabilityEffect.WRITE],
        "scopes": ["vidora:write"],
        "input_schema": {
            "type": "object",
            "properties": {"video_id": {"type": "string"}, "format": {"type": "string"}, "user_id": {"type": "string"}},
            "required": ["video_id"],
        },
        "triggers": ["video notes", "vidora notes"],
    },
    {
        "id": "vidora.generate_audio",
        "name": "Vidora Generate Audio",
        "description": "Starts an async TTS audio generation job in Vidora and returns an audio artifact reference.",
        "risk_tier": CapabilityRiskTier.T1,
        "effects": [CapabilityEffect.WRITE],
        "scopes": ["vidora:write"],
        "input_schema": {
            "type": "object",
            "properties": {"artifact_id": {"type": "string"}, "voice": {"type": "string"}, "user_id": {"type": "string"}},
            "required": ["artifact_id"],
        },
        "triggers": ["vidora audio", "video tts"],
    },
]


def validate_video_url(url: str) -> tuple[bool, str]:
    parsed = urlparse((url or "").strip())
    if parsed.scheme not in ("https", "http"):
        return False, "Video URL must use http:// or https://."
    host = (parsed.hostname or "").lower()
    if host not in SUPPORTED_VIDEO_HOSTS:
        return False, f"Unsupported video host '{host}'. Allowed: {sorted(SUPPORTED_VIDEO_HOSTS)}."
    return True, (url or "").strip()


class VidoraServiceAdapter:
    """Typed HTTP adapter connecting RUDRA ExecutionBroker to Vidora internal APIs."""

    def __init__(self, base_url: str = "", credential_handle: str | None = None) -> None:
        self._explicit_base_url = base_url.strip().rstrip("/")
        self._credential_handle = credential_handle

    def configure(self, *, base_url: str = "", credential_handle: str | None = None) -> None:
        if base_url:
            self._explicit_base_url = base_url.strip().rstrip("/")
        if credential_handle is not None:
            self._credential_handle = credential_handle

    def get_base_url(self) -> str:
        return (self._explicit_base_url or os.environ.get("VIDORA_API_URL", "http://127.0.0.1:8100")).strip().rstrip("/")

    def _service_headers(self, *, user_id: str, credential_handle: str | None = None) -> dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "X-Vidora-User-Id": user_id,
        }
        handle = credential_handle or self._credential_handle
        token = ""
        if handle:
            sec = credential_vault.resolve_secret(handle, expected_provider="vidora")
            token = str(sec.get("service_token") or sec.get("access_token") or "").strip()
        elif os.environ.get("VIDORA_SERVICE_TOKEN"):
            token = os.environ["VIDORA_SERVICE_TOKEN"].strip()
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return headers

    def _request(
        self,
        method: str,
        path: str,
        *,
        user_id: str,
        json_body: dict[str, Any] | None = None,
        credential_handle: str | None = None,
        timeout: float = 20.0,
    ) -> dict[str, Any]:
        url = f"{self.get_base_url()}{path}"
        resp = httpx.request(
            method,
            url,
            headers=self._service_headers(user_id=user_id, credential_handle=credential_handle),
            json=json_body,
            timeout=timeout,
        )
        if resp.status_code == 403:
            raise PermissionError("Vidora ownership/authorization denied for this user_id.")
        resp.raise_for_status()
        data = resp.json()
        return dict(data) if isinstance(data, dict) else {"value": data}

    def dispatch(self, capability_id: str, arguments: dict[str, Any], envelope: WorkerJobEnvelope) -> dict[str, Any]:
        user_id = str(arguments.get("user_id") or envelope.account_id or "default").strip()
        cred_h = envelope.credential_handle
        timeout = min(envelope.timeout_seconds, 20.0)

        if capability_id == "vidora.check_health":
            return self._request("GET", "/api/v1/health", user_id=user_id, credential_handle=cred_h, timeout=min(timeout, 8.0))

        if capability_id == "vidora.submit_video":
            ok, safe_url = validate_video_url(str(arguments.get("video_url") or ""))
            if not ok:
                raise ValueError(safe_url)
            return self._request(
                "POST",
                "/api/v1/videos",
                user_id=user_id,
                json_body={"video_url": safe_url, "user_id": user_id},
                credential_handle=cred_h,
                timeout=timeout,
            )

        if capability_id == "vidora.get_job_status":
            job_id = str(arguments["job_id"]).strip()
            return self._request("GET", f"/api/v1/jobs/{job_id}", user_id=user_id, credential_handle=cred_h, timeout=timeout)

        if capability_id == "vidora.get_summary":
            vid = str(arguments["video_id"]).strip()
            style = str(arguments.get("style") or "concise").strip()
            res = self._request(
                "POST",
                f"/api/v1/videos/{vid}/summary",
                user_id=user_id,
                json_body={"style": style, "user_id": user_id},
                credential_handle=cred_h,
                timeout=timeout,
            )
            # Strip any oversized raw transcript field — keep grounded summary + artifact reference + timestamps!
            res.pop("raw_transcript", None)
            return res

        if capability_id == "vidora.get_chapters":
            vid = str(arguments["video_id"]).strip()
            return self._request("GET", f"/api/v1/videos/{vid}/chapters", user_id=user_id, credential_handle=cred_h, timeout=timeout)

        if capability_id == "vidora.ask_video":
            vid = str(arguments["video_id"]).strip()
            q = str(arguments["question"]).strip()[:600]
            return self._request(
                "POST",
                f"/api/v1/videos/{vid}/ask",
                user_id=user_id,
                json_body={"question": q, "user_id": user_id},
                credential_handle=cred_h,
                timeout=timeout,
            )

        if capability_id == "vidora.create_notes":
            vid = str(arguments["video_id"]).strip()
            fmt = str(arguments.get("format") or "markdown").strip()
            return self._request(
                "POST",
                f"/api/v1/videos/{vid}/notes",
                user_id=user_id,
                json_body={"format": fmt, "user_id": user_id},
                credential_handle=cred_h,
                timeout=timeout,
            )

        if capability_id == "vidora.generate_audio":
            art_id = str(arguments["artifact_id"]).strip()
            voice = str(arguments.get("voice") or "default").strip()
            return self._request(
                "POST",
                "/api/v1/audio",
                user_id=user_id,
                json_body={"artifact_id": art_id, "voice": voice, "user_id": user_id},
                credential_handle=cred_h,
                timeout=timeout,
            )

        raise KeyError(f"Unsupported Vidora capability '{capability_id}'.")

    def invoke(
        self,
        capability_id: str,
        arguments: dict[str, Any] | None = None,
        *,
        user_id: str = "default",
        actor: str = "api",
        credential_handle: str | None = None,
    ) -> ToolResult:
        spec = next((s for s in VIDORA_CAPABILITY_SPECS if s["id"] == capability_id), None)
        scopes = list(spec["scopes"]) if spec else ["vidora:read"]
        envelope = WorkerJobEnvelope(
            capability_id=capability_id,
            arguments=arguments or {},
            actor=actor,
            account_id=user_id,
            granted_scopes=scopes,
            credential_handle=credential_handle or self._credential_handle,
        )
        return execution_broker.invoke(envelope)


vidora_adapter = VidoraServiceAdapter()


def register_vidora_capabilities(*, caller_id: str = "system") -> list[CapabilityManifest]:
    """Registers all 8 typed Vidora adapter capabilities into CapabilityCatalog & ExecutionBroker."""
    registered: list[CapabilityManifest] = []
    for spec in VIDORA_CAPABILITY_SPECS:
        cap_id = str(spec["id"])
        mf = CapabilityManifest(
            id=cap_id,
            kind=CapabilityKind.API_ADAPTER,
            name=str(spec["name"]),
            description=str(spec["description"]),
            version="1.0.0",
            source=CapabilitySource(type="internal_service", url="internal://vidora", license="INTERNAL"),
            input_schema=dict(spec["input_schema"]),
            effects=list(spec["effects"]),
            required_scopes=list(spec["scopes"]),
            risk_tier=spec["risk_tier"],
            execution_mode=CapabilityExecutionMode.HTTP,
            status=CapabilityStatus.ENABLED,
            trust_state=TrustState.APPROVED,
            triggers=list(spec["triggers"]),
            metadata={"adapter": "vidora"},
        )
        capability_catalog.register(mf, overwrite=True, caller_id=caller_id)

        def _make_vidora_handler(cid: str):
            return lambda args, env: vidora_adapter.dispatch(cid, args, env)

        execution_broker.register_handler(cap_id, _make_vidora_handler(cap_id))
        registered.append(mf)
    return registered
