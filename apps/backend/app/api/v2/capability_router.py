"""RUDRA v2 Capability Platform API Router (Sprints 1-5): Catalog, Vault, Skills, MCP Discovery & Workflows."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.adapters import (
    job_search_adapter,
    oauth_pkce_service,
    register_all_phase7_connectors,
    whatsapp_adapter,
)
from app.capabilities.catalog import capability_catalog
from app.capabilities.discovery import discover_capabilities
from app.capabilities.policy import capability_policy_gateway
from app.capabilities.schemas import CapabilityKind, CapabilityManifest, CapabilityStatus
from app.capabilities.vault import credential_vault
from app.integrations.mcp_client import mcp_client_lifecycle
from app.skills.store import skill_store
from app.workers.execution_broker import WorkerJobEnvelope, execution_broker
from app.workflows.content_workflow import content_workflow_engine

capability_router = APIRouter(tags=["RUDRA Capability Platform"])


def _caller(request: Request) -> str:
    return str(getattr(request.state, "caller_id", "api"))


class CapabilityToggleRequest(BaseModel):
    action: str = Field(..., pattern="^(enable|disable|revoke)$")
    version: str | None = None


class CapabilityInvokeRequest(BaseModel):
    capability_id: str = Field(..., min_length=3, max_length=120)
    arguments: dict[str, Any] = Field(default_factory=dict)
    account_id: str = "default"
    granted_scopes: list[str] | None = None
    approval_id: str | None = None
    credential_handle: str | None = None


class ApprovalDecideRequest(BaseModel):
    approve: bool


class VaultStoreRequest(BaseModel):
    provider: str = Field(..., min_length=2, max_length=64)
    account_id: str = Field(default="default", min_length=1, max_length=120)
    secret_payload: dict[str, Any]
    scopes: list[str] = Field(default_factory=list)
    ttl_seconds: int | None = Field(default=None, ge=60, le=86400 * 365)


class SkillQuarantineRequest(BaseModel):
    source: str = Field(..., min_length=3, max_length=512)
    subpath: str = ""
    skill_id_override: str = ""
    version_override: str = ""


class SkillApproveRequest(BaseModel):
    import_id: str = Field(..., min_length=3, max_length=64)
    allow_unknown_license: bool = False
    allow_high_risk: bool = False


class SkillRollbackRequest(BaseModel):
    target_version: str = Field(..., min_length=3, max_length=40)


class MCPDiscoverRequest(BaseModel):
    server_id: str = Field(..., min_length=2, max_length=64)
    endpoint: str = Field(..., min_length=8, max_length=512)
    credential_handle: str | None = None
    auto_approve_safe_readonly: bool = False


class ContentWorkflowCreateRequest(BaseModel):
    goal: str = Field(..., min_length=4, max_length=1000)
    channel: str = Field(default="linkedin", pattern="^(linkedin|instagram)$")
    topic: str = ""
    sources: list[str] = Field(default_factory=list)
    account_id: str = "default"
    idempotency_key: str = ""
    skill_id: str = "skill.humanizer"


class ContentWorkflowPublishRequest(BaseModel):
    approval_id: str | None = None


@capability_router.get("/capabilities")
def list_capabilities(kind: str | None = None, query: str = "", enabled_only: bool = False) -> dict[str, Any]:
    capability_catalog.ensure_builtin_mocks()
    register_all_phase7_connectors()
    kind_enum = CapabilityKind(kind) if kind else None
    if query.strip():
        items = [s.model_dump(mode="json") for s in discover_capabilities(query=query, kind=kind_enum, enabled_only=enabled_only)]
        return {"mode": "progressive_discovery", "count": len(items), "capabilities": items}
    status_filter = CapabilityStatus.ENABLED if enabled_only else None
    all_caps = [m.model_dump(mode="json") for m in capability_catalog.list_capabilities(kind=kind_enum, status=status_filter)]
    return {"mode": "catalog", "count": len(all_caps), "capabilities": all_caps}


@capability_router.post("/capabilities/register")
def register_capability(manifest: CapabilityManifest, request: Request) -> dict[str, Any]:
    try:
        saved = capability_catalog.register(manifest, overwrite=False, caller_id=_caller(request))
        return {"status": "registered", "capability": saved.model_dump(mode="json")}
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@capability_router.post("/capabilities/{capability_id}/toggle")
def toggle_capability(capability_id: str, body: CapabilityToggleRequest, request: Request) -> dict[str, Any]:
    try:
        if body.action == "enable":
            updated = capability_catalog.enable(capability_id, version=body.version, caller_id=_caller(request))
        elif body.action == "disable":
            updated = capability_catalog.disable(capability_id, version=body.version, caller_id=_caller(request))
        else:
            updated = capability_catalog.revoke(capability_id, version=body.version, caller_id=_caller(request))
        return {"status": "updated", "capability": updated.model_dump(mode="json")}
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


@capability_router.post("/capabilities/invoke")
def invoke_capability(body: CapabilityInvokeRequest, request: Request) -> dict[str, Any]:
    capability_catalog.ensure_builtin_mocks()
    register_all_phase7_connectors()
    res = execution_broker.invoke(
        WorkerJobEnvelope(
            capability_id=body.capability_id,
            arguments=body.arguments,
            actor=_caller(request),
            account_id=body.account_id,
            granted_scopes=body.granted_scopes,
            approval_id=body.approval_id,
            credential_handle=body.credential_handle,
        )
    )
    return res.model_dump(mode="json")


@capability_router.get("/capabilities/approvals")
def list_capability_approvals(status: str | None = None) -> dict[str, Any]:
    items = capability_policy_gateway.list_approvals(status=status)
    return {"count": len(items), "approvals": items}


@capability_router.post("/capabilities/approvals/{approval_id}/decide")
def decide_capability_approval(approval_id: str, body: ApprovalDecideRequest, request: Request) -> dict[str, Any]:
    try:
        return capability_policy_gateway.decide_approval(approval_id, approve=body.approve, actor=_caller(request))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@capability_router.get("/vault/references")
def list_vault_references(provider: str | None = None) -> dict[str, Any]:
    refs = credential_vault.list_references(provider=provider)
    return {"count": len(refs), "references": refs}


@capability_router.post("/vault/store")
def store_vault_secret(body: VaultStoreRequest, request: Request) -> dict[str, Any]:
    return credential_vault.store_secret(
        provider=body.provider,
        account_id=body.account_id,
        secret_payload=body.secret_payload,
        scopes=body.scopes,
        ttl_seconds=body.ttl_seconds,
        caller_id=_caller(request),
    )


@capability_router.post("/vault/{handle}/revoke")
def revoke_vault_secret(handle: str, request: Request) -> dict[str, Any]:
    ok = credential_vault.revoke_handle(handle, caller_id=_caller(request))
    if not ok:
        raise HTTPException(status_code=404, detail=f"Credential handle '{handle}' not found.")
    return {"status": "revoked", "handle": handle}


@capability_router.post("/skills/quarantine")
def quarantine_skill(body: SkillQuarantineRequest, request: Request) -> dict[str, Any]:
    try:
        return skill_store.quarantine_from_source(
            body.source,
            subpath=body.subpath,
            skill_id_override=body.skill_id_override,
            version_override=body.version_override,
            caller_id=_caller(request),
        )
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Skill inspection failed: {exc}") from exc


@capability_router.post("/skills/approve")
def approve_skill(body: SkillApproveRequest, request: Request) -> dict[str, Any]:
    try:
        return skill_store.approve_and_install(
            body.import_id,
            allow_unknown_license=body.allow_unknown_license,
            allow_high_risk=body.allow_high_risk,
            caller_id=_caller(request),
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


@capability_router.post("/skills/{skill_id}/rollback")
def rollback_skill(skill_id: str, body: SkillRollbackRequest, request: Request) -> dict[str, Any]:
    try:
        return skill_store.rollback(skill_id, body.target_version, caller_id=_caller(request))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


@capability_router.post("/mcp/discover")
def discover_mcp_server(body: MCPDiscoverRequest, request: Request) -> dict[str, Any]:
    try:
        return mcp_client_lifecycle.connect_and_discover(
            server_id=body.server_id,
            endpoint=body.endpoint,
            credential_handle=body.credential_handle,
            auto_approve_safe_readonly=body.auto_approve_safe_readonly,
            caller_id=_caller(request),
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"MCP discovery failed: {exc}") from exc


@capability_router.post("/workflows/content")
def create_content_workflow(body: ContentWorkflowCreateRequest, request: Request) -> dict[str, Any]:
    try:
        return content_workflow_engine.start_content_workflow(
            goal=body.goal,
            channel=body.channel,
            topic=body.topic,
            sources=body.sources,
            account_id=body.account_id,
            idempotency_key=body.idempotency_key,
            skill_id=body.skill_id,
            actor=_caller(request),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@capability_router.get("/workflows")
def list_workflows(limit: int = 25) -> dict[str, Any]:
    items = content_workflow_engine.list_workflows(limit=limit)
    return {"count": len(items), "workflows": items}


@capability_router.get("/workflows/{workflow_id}")
def get_workflow(workflow_id: str) -> dict[str, Any]:
    wf = content_workflow_engine.get_workflow(workflow_id)
    if wf is None:
        raise HTTPException(status_code=404, detail=f"Workflow '{workflow_id}' not found.")
    return wf


@capability_router.post("/workflows/{workflow_id}/publish")
def publish_workflow(workflow_id: str, body: ContentWorkflowPublishRequest, request: Request) -> dict[str, Any]:
    try:
        return content_workflow_engine.approve_and_publish(
            workflow_id,
            approval_id=body.approval_id,
            actor=_caller(request),
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@capability_router.post("/workflows/{workflow_id}/cancel")
def cancel_workflow(workflow_id: str, request: Request) -> dict[str, Any]:
    try:
        return content_workflow_engine.cancel_workflow(workflow_id, actor=_caller(request))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Phase 7 Real Connectors: OAuth PKCE, Weekly Social Calendar, Jobs & WhatsApp
# ---------------------------------------------------------------------------


class OAuthStartRequest(BaseModel):
    account_id: str = "default"
    scopes: list[str] | None = None
    redirect_uri: str = ""


class OAuthDisconnectRequest(BaseModel):
    handle: str = Field(..., min_length=4, max_length=64)


class WeeklyCalendarRequest(BaseModel):
    theme: str = Field(..., min_length=3, max_length=200)
    channel: str = Field(default="linkedin", pattern="^(linkedin|instagram)$")
    days: int = Field(default=7, ge=1, le=7)
    account_id: str = "default"


class CareerProfileUpsertRequest(BaseModel):
    profile_id: str = "default"
    full_name: str = Field(..., min_length=2, max_length=120)
    headline: str = ""
    years_experience: str = ""
    skills: list[str] = Field(default_factory=list)
    target_roles: list[str] = Field(default_factory=list)
    preferred_locations: list[str] = Field(default_factory=list)
    work_mode: str = "remote"
    verified_highlights: list[str] = Field(default_factory=list)


class WhatsAppOptInRequest(BaseModel):
    recipient_e164: str = Field(..., min_length=8, max_length=20)
    opted_in: bool = True
    within_24h_window: bool = True


@capability_router.get("/oauth/providers")
def list_oauth_providers() -> dict[str, Any]:
    providers = oauth_pkce_service.list_providers()
    return {"count": len(providers), "providers": providers}


@capability_router.post("/oauth/{provider}/start")
def start_oauth_flow(provider: str, body: OAuthStartRequest, request: Request) -> dict[str, Any]:
    try:
        return oauth_pkce_service.start_authorization(
            provider=provider,
            account_id=body.account_id,
            scopes=body.scopes,
            redirect_uri=body.redirect_uri,
            caller_id=_caller(request),
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (PermissionError, ValueError) as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


@capability_router.get("/oauth/callback/{provider}")
def oauth_callback(provider: str, request: Request, code: str = "", state: str = "") -> dict[str, Any]:
    try:
        return oauth_pkce_service.handle_callback(provider=provider, code=code, state=state, caller_id=_caller(request))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@capability_router.post("/oauth/{provider}/disconnect")
def disconnect_oauth_provider(provider: str, body: OAuthDisconnectRequest, request: Request) -> dict[str, Any]:
    return oauth_pkce_service.disconnect(provider=provider, handle=body.handle, caller_id=_caller(request))


@capability_router.post("/workflows/weekly")
def create_weekly_calendar(body: WeeklyCalendarRequest, request: Request) -> dict[str, Any]:
    try:
        return content_workflow_engine.plan_weekly_calendar(
            theme=body.theme,
            channel=body.channel,
            days=body.days,
            account_id=body.account_id,
            actor=_caller(request),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@capability_router.put("/jobs/profile")
def upsert_career_profile(body: CareerProfileUpsertRequest) -> dict[str, Any]:
    return job_search_adapter.upsert_career_profile(
        profile_id=body.profile_id,
        full_name=body.full_name,
        headline=body.headline,
        years_experience=body.years_experience,
        skills=body.skills,
        target_roles=body.target_roles,
        preferred_locations=body.preferred_locations,
        work_mode=body.work_mode,
        verified_highlights=body.verified_highlights,
    )


@capability_router.get("/jobs/profile")
def get_career_profile(profile_id: str = "default") -> dict[str, Any]:
    prof = job_search_adapter.get_career_profile(profile_id)
    if prof is None:
        raise HTTPException(status_code=404, detail=f"Career profile '{profile_id}' not configured yet.")
    return prof


@capability_router.get("/jobs/applications")
def list_job_applications(profile_id: str = "default", limit: int = 30) -> dict[str, Any]:
    apps = job_search_adapter.list_applications(profile_id=profile_id, limit=limit)
    return {"count": len(apps), "applications": apps}


@capability_router.post("/whatsapp/opt-in")
def register_whatsapp_opt_in(body: WhatsAppOptInRequest) -> dict[str, Any]:
    import time

    try:
        return whatsapp_adapter.register_opt_in(
            body.recipient_e164,
            opted_in=body.opted_in,
            last_inbound_epoch=time.time() if body.within_24h_window else None,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
