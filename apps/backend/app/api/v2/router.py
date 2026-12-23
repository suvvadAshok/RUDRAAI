"""RUDRA /api/v2/* authenticated API surface (Phase 1 / Tickets 09-12 — Blueprint Sections 6 & 11)."""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Request

from app.computer_use.controller import computer_use_controller
from app.computer_use.projects import approved_project_registry
from app.db.migrations import list_applied_migrations
from app.db.models.device import Device
from app.db.models.task import ObservationSessionRecord
from app.db.session import SessionLocal
from app.gateway.device_gateway import device_gateway
from app.integrations.mcp_bridge import scoped_mcp_client, scoped_mcp_server
from app.integrations.registry import integration_registry
from app.memory.project_indexer import project_memory_indexer
from app.memory.service import memory_v2_service
from app.models.adapters import InferenceRequest
from app.models.registry import is_cloud_llm_enabled, model_registry
from app.models.router import ModelRoutingError, model_router
from app.models.traces import model_trace_service
from app.observability.diagnostics import diagnostics_service
from app.orchestration.task_orchestrator import TaskNotFoundError, task_orchestrator
from app.proactive.engine import proactive_engine
from app.safety.approvals import ApprovalError
from app.safety.audit import audit_service
from app.safety.devices import device_registry
from app.safety.policy import safety_policy_engine
from app.schemas.v2 import (
    ApprovedProjectView,
    ComputerUseStatusResponse,
    ContentDraftCreateRequest,
    ContentDraftListResponse,
    ContentDraftView,
    CrashReportCreateRequest,
    CrashReportListResponse,
    CrashReportView,
    DeviceListResponse,
    DevicePairRequest,
    DevicePairResponse,
    DiagnosticsBundleResponse,
    EmergencyStopResponse,
    ExplicitStepSpec,
    IntegrationListResponse,
    IntegrationSpecView,
    IntegrationToggleRequest,
    MCPClientInvokeRequest,
    MCPClientInvokeResponse,
    MCPRpcRequest,
    MCPRpcResponse,
    MCPServerRegisterRequest,
    MemoryProjectIndexRequest,
    MemoryProjectIndexResponse,
    MemoryV2CreateRequest,
    MemoryV2ExportResponse,
    MemoryV2ListResponse,
    MemoryV2RecordView,
    MemoryV2SearchRequest,
    MemoryV2SearchResponse,
    MemoryV2UpdateRequest,
    ModelRegistryResponse,
    ModelRouteRequest,
    ModelRouteResponse,
    ModelSpecView,
    ModelTraceListResponse,
    ModelTraceView,
    MultimodalProposeRequest,
    MultimodalProposeResponse,
    ObservationSessionRequest,
    ObservationSessionResponse,
    PairingChallengeRequest,
    PairingChallengeResponse,
    PaperOrderRequest,
    PaperOrderResponse,
    PaperPortfolioResponse,
    ProactiveEvaluateRequest,
    ProactiveEvaluateResponse,
    ProactivePreferencesUpdateRequest,
    ProactivePreferencesView,
    ProactiveRespondRequest,
    ProactiveSuggestionListResponse,
    ProactiveSuggestionView,
    ProjectHealthWorkflowRequest,
    RemoteSessionRequest,
    RemoteSessionResponse,
    SchemaMigrationListResponse,
    SchemaMigrationView,
    SpecialistStatusResponse,
    TaskApproveRequest,
    TaskCancelRequest,
    TaskCreateRequest,
    TaskDetailResponse,
    ToolCatalogResponse,
    ToolMetadataView,
    VoiceInterruptRequest,
    VoiceInterruptResponse,
    VoiceNormalizeRequest,
    VoiceNormalizeResponse,
    VoiceSessionRequest,
    VoiceSessionStatusResponse,
)
from app.specialists.content_studio import content_studio_service, is_content_studio_enabled
from app.specialists.india_paper_trader import india_paper_trader, is_india_paper_trading_enabled
from app.tools.registry import tool_registry
from app.voice.multimodal import multimodal_screen_pipeline
from app.voice.session import voice_session_manager
from app.voice.telugu_english import (
    format_sensitive_voice_confirmation,
    normalize_telugu_english,
)

router = APIRouter(tags=["RUDRA v2 Control Plane"])


def _caller(request: Request) -> str:
    return getattr(request.state, "caller_id", "api")


# ---------------------------------------------------------------------------
# Device Pairing, Listing & Revocation
# ---------------------------------------------------------------------------

@router.post("/devices/pairing-challenge", response_model=PairingChallengeResponse)
def create_pairing_challenge(payload: PairingChallengeRequest, request: Request):
    caller = _caller(request)
    res = device_registry.create_pairing_challenge(
        label_hint=payload.label_hint,
        device_type=payload.device_type,
        ttl_seconds=payload.ttl_seconds,
    )
    audit_service.record_event(
        tool_name="device_pairing_challenge",
        risk_tier="R2",
        scope="devices:pair",
        decision="executed",
        caller_id=caller,
        summary=(
            f"Issued one-time pairing challenge id={res['challenge_id'][:8]} "
            f"({payload.device_type}, ttl={res['ttl_seconds']}s)"
        ),
    )
    return PairingChallengeResponse(**res)


@router.post("/devices/pair", response_model=DevicePairResponse)
def pair_device(payload: DevicePairRequest, request: Request):
    caller = _caller(request)
    try:
        res = device_registry.register_device(
            label=payload.label,
            device_type=payload.device_type,
            challenge_id=payload.challenge_id,
            pairing_code=payload.pairing_code,
        )
    except PermissionError as exc:
        audit_service.record_event(
            tool_name="device_pair",
            risk_tier="R2",
            scope="devices:pair",
            decision="blocked",
            caller_id=caller,
            summary=f"Rejected device pair for '{payload.label}': {exc}",
        )
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    audit_service.record_event(
        tool_name="device_pair",
        risk_tier="R2",
        scope="devices:pair",
        decision="executed",
        caller_id=caller,
        summary=f"Paired device '{payload.label}' ({payload.device_type}, id={res['device']['id'][:8]})",
    )
    return res


@router.get("/devices", response_model=DeviceListResponse)
def list_devices():
    devices = device_registry.list_devices()
    enriched = []
    for d in devices:
        rt = device_gateway.get_device_runtime_status(d["id"])
        item = dict(d)
        item["online"] = bool(rt.get("online", False)) and d.get("status") == "active"
        item["connected_via_ws"] = bool(rt.get("connected_via_ws", False))
        item["telemetry"] = rt.get("telemetry") or {}
        enriched.append(item)
    return {"count": len(enriched), "devices": enriched}


@router.post("/devices/{device_id}/rotate", response_model=DevicePairResponse)
def rotate_device_credentials(device_id: str, request: Request):
    caller = _caller(request)
    try:
        res = device_registry.rotate_device_secret(device_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    audit_service.record_event(
        tool_name="device_rotate",
        risk_tier="R2",
        scope="devices:rotate",
        decision="executed",
        caller_id=caller,
        summary=f"Rotated credentials for device id={device_id[:8]}",
    )
    return res


@router.post("/devices/{device_id}/revoke")
def revoke_device(device_id: str, request: Request):
    caller = _caller(request)
    ok = device_registry.revoke_device(device_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Device not found.")
    audit_service.record_event(
        tool_name="device_revoke",
        risk_tier="R2",
        scope="devices:revoke",
        decision="executed",
        caller_id=caller,
        summary=f"Revoked device id={device_id[:8]}",
    )
    return {"revoked": True, "device_id": device_id}


# ---------------------------------------------------------------------------
# Task Lifecycle, Approvals, Cancellation & Emergency Stop
# ---------------------------------------------------------------------------

@router.post("/tasks", response_model=TaskDetailResponse)
def create_task(payload: TaskCreateRequest, request: Request):
    return task_orchestrator.create_and_advance_task(
        goal=payload.goal,
        mode=payload.mode,
        target_device_id=payload.target_device_id,
        deadline_seconds=payload.deadline_seconds,
        explicit_steps=payload.steps,
        caller_id=_caller(request),
    )


@router.get("/tasks/{task_id}", response_model=TaskDetailResponse)
def get_task(task_id: str):
    try:
        return task_orchestrator.get_task_detail(task_id)
    except TaskNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/tasks/{task_id}/approve", response_model=TaskDetailResponse)
def approve_task_step(task_id: str, payload: TaskApproveRequest, request: Request):
    try:
        return task_orchestrator.approve_and_resume(
            task_id=task_id,
            approval_id=payload.approval_id,
            decision=payload.decision,
            caller_id=_caller(request),
            expected_target_hash=payload.expected_target_hash,
        )
    except TaskNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (ApprovalError, ValueError) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/tasks/{task_id}/cancel", response_model=TaskDetailResponse)
def cancel_task(task_id: str, request: Request, payload: TaskCancelRequest | None = None):
    reason = payload.reason if payload else "Cancelled by user"
    try:
        return task_orchestrator.cancel_task(task_id, caller_id=_caller(request), reason=reason)
    except TaskNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/emergency-stop", response_model=EmergencyStopResponse)
def activate_emergency_stop(request: Request):
    return task_orchestrator.trigger_emergency_stop(caller_id=_caller(request))


@router.post("/emergency-stop/reset", response_model=EmergencyStopResponse)
def reset_emergency_stop(request: Request):
    return task_orchestrator.reset_emergency_stop(caller_id=_caller(request))


# ---------------------------------------------------------------------------
# Typed Tool Catalog
# ---------------------------------------------------------------------------

@router.get("/tools", response_model=ToolCatalogResponse)
def list_v2_tools():
    items: list[ToolMetadataView] = []
    for tool in sorted(tool_registry.get_all_tools(), key=lambda t: t.name):
        spec = safety_policy_engine.get_tool_spec(tool.name)
        schema = tool.to_ollama_tool().get("function", {}).get("parameters", {})
        items.append(
            ToolMetadataView(
                name=tool.name,
                description=tool.description,
                risk_tier=spec.risk_tier.value if spec else "R3",
                permission_scope=spec.permission_scope if spec else "unknown",
                timeout_seconds=spec.timeout_seconds if spec else 20,
                enabled=True,
                parameters=schema,
            )
        )
    return {"count": len(items), "tools": items}


# ---------------------------------------------------------------------------
# Manual Remote Desktop Handoff (Independent of AI, Zero Raw Credentials)
# ---------------------------------------------------------------------------

@router.post("/remote-session", response_model=RemoteSessionResponse)
def create_remote_session_handoff(payload: RemoteSessionRequest, request: Request):
    label = "Primary Windows Laptop"
    if payload.device_id:
        with SessionLocal() as db:
            dev = db.query(Device).filter(Device.id == payload.device_id, Device.status == "active").first()
            if not dev:
                raise HTTPException(status_code=404, detail="Active paired device not found.")
            label = dev.label

    audit_service.record_event(
        tool_name="remote_session_handoff",
        risk_tier="R1",
        scope="remote:handoff",
        decision="executed",
        caller_id=_caller(request),
        summary=f"Created manual {payload.provider} handoff for '{label}' (no credentials exposed).",
    )
    return RemoteSessionResponse(
        provider=payload.provider,
        device_id=payload.device_id,
        device_label=label,
        handoff_uri=f"{payload.provider}://connect",
        independent_of_ai=True,
        instructions=(
            "Open RustDesk on Android over your Tailscale private network and authenticate directly "
            "using your independently secured RustDesk credentials. Works even if Rudra AI is stopped."
        ),
    )


# ---------------------------------------------------------------------------
# Consented Screen Observation Sessions
# ---------------------------------------------------------------------------

@router.post("/observation/session", response_model=ObservationSessionResponse)
def start_observation_session(payload: ObservationSessionRequest, request: Request):
    if not payload.consent_granted:
        raise HTTPException(
            status_code=403,
            detail="Explicit visible user consent (consent_granted=true) is required to start screen observation.",
        )

    with SessionLocal() as db:
        sess = ObservationSessionRecord(
            device_id=payload.device_id,
            mode=payload.mode,
            status="active",
            consent_granted=True,
            indicator_visible=True,
        )
        db.add(sess)
        db.commit()
        db.refresh(sess)
        out = ObservationSessionResponse(
            id=sess.id,
            device_id=sess.device_id,
            mode=sess.mode,
            status=sess.status,
            consent_granted=bool(sess.consent_granted),
            indicator_visible=bool(sess.indicator_visible),
            created_at=sess.created_at.isoformat(),
            stopped_at=None,
        )

    audit_service.record_event(
        tool_name="observation_session",
        risk_tier="R2",
        scope="screen:observe",
        decision="executed",
        caller_id=_caller(request),
        summary=f"Started consented observation session {out.id[:8]} (mode={payload.mode}, indicator_visible=True)",
    )
    return out


@router.post("/observation/session/{session_id}/stop", response_model=ObservationSessionResponse)
def stop_observation_session(session_id: str, request: Request):
    with SessionLocal() as db:
        sess = db.query(ObservationSessionRecord).filter(ObservationSessionRecord.id == session_id).first()
        if not sess:
            raise HTTPException(status_code=404, detail="Observation session not found.")
        sess.status = "stopped"
        sess.indicator_visible = False
        sess.stopped_at = datetime.now(timezone.utc).replace(tzinfo=None)
        db.commit()
        db.refresh(sess)
        stopped_at_val = sess.stopped_at
        out = ObservationSessionResponse(
            id=sess.id,
            device_id=sess.device_id,
            mode=sess.mode,
            status=sess.status,
            consent_granted=bool(sess.consent_granted),
            indicator_visible=bool(sess.indicator_visible),
            created_at=sess.created_at.isoformat(),
            stopped_at=stopped_at_val.isoformat() if stopped_at_val is not None else None,
        )

    audit_service.record_event(
        tool_name="observation_session",
        risk_tier="R0",
        scope="screen:observe",
        decision="cancelled",
        caller_id=_caller(request),
        summary=f"Stopped observation session {out.id[:8]}",
    )
    return out


# ---------------------------------------------------------------------------
# Phase 4 — Controlled Computer-Use & First AI Desktop Workflow (Ticket 16)
# ---------------------------------------------------------------------------

@router.get("/computer-use/status", response_model=ComputerUseStatusResponse)
def get_computer_use_status():
    return computer_use_controller.get_status()


@router.get("/computer-use/projects", response_model=list[ApprovedProjectView])
def list_approved_projects():
    return [p.to_dict() for p in approved_project_registry.list_projects()]


@router.post("/computer-use/workflows/project-health", response_model=TaskDetailResponse)
def run_project_health_workflow(payload: ProjectHealthWorkflowRequest, request: Request):
    """
    Rudra v1 Flagship Workflow (Blueprint Section 19 / Ticket 16):
    Open approved project -> run predefined localhost health check -> capture redacted observation.
    Respects feature flags, Guide/Dry-run/Drive modes, exact approvals, and cancellation.
    """
    steps = [
        ExplicitStepSpec(
            action_type="open_approved_project",
            tool_name="open_approved_project",
            arguments={"project_name": payload.project_name, "launch_editor": payload.launch_editor},
            expected_result=f"Approved project '{payload.project_name}' verified and opened",
            idempotent=True,
            max_retries=1,
        ),
        ExplicitStepSpec(
            action_type="verify_project_health",
            tool_name="verify_project_health",
            arguments={"project_name": payload.project_name, "health_url": payload.health_url},
            expected_result=f"Health endpoint for '{payload.project_name}' responds HTTP 2xx",
            idempotent=True,
            max_retries=1,
        ),
        ExplicitStepSpec(
            action_type="observe_desktop_state",
            tool_name="observe_desktop_state",
            arguments={},
            expected_result="Sanitized postcondition desktop observation captured",
            idempotent=True,
            max_retries=0,
        ),
    ]
    return task_orchestrator.create_and_advance_task(
        goal=f"Open approved project '{payload.project_name}' and verify health endpoint",
        mode=payload.mode,
        target_device_id=payload.target_device_id,
        explicit_steps=steps,
        caller_id=_caller(request),
    )


# ---------------------------------------------------------------------------
# Phase 5 — Personal Memory v2 (Typed Provenance, Conflicts, Export, Delete)
# ---------------------------------------------------------------------------

@router.post("/memory", response_model=MemoryV2RecordView)
def create_memory_v2(payload: MemoryV2CreateRequest, request: Request):
    return memory_v2_service.create_memory(
        memory_type=payload.memory_type,
        key=payload.key,
        value=payload.value,
        origin_type=payload.origin_type,
        source=payload.source,
        confidence=payload.confidence,
        retention_policy=payload.retention_policy,
        verified_by_user=payload.verified_by_user,
        task_id=payload.task_id,
        tags=payload.tags,
        caller_id=_caller(request),
    )


@router.get("/memory", response_model=MemoryV2ListResponse)
def list_memories_v2(
    memory_type: str | None = None,
    origin_type: str | None = None,
    status: str | None = None,
    include_uncertain: bool = True,
):
    items = memory_v2_service.list_memories(
        memory_type=memory_type,
        origin_type=origin_type,
        status=status,
        include_uncertain=include_uncertain,
    )
    return {"count": len(items), "items": items}


@router.get("/memory/conflicts", response_model=MemoryV2ListResponse)
def list_memory_conflicts_v2():
    items = memory_v2_service.list_conflicts()
    return {"count": len(items), "items": items}


@router.get("/memory/export", response_model=MemoryV2ExportResponse)
def export_memories_v2(request: Request):
    return memory_v2_service.export_memories(caller_id=_caller(request))


@router.post("/memory/index-project", response_model=MemoryProjectIndexResponse)
def index_project_into_v2_memory(payload: MemoryProjectIndexRequest, request: Request):
    try:
        res = project_memory_indexer.index_approved_project(
            project_name=payload.project_name,
            max_files=payload.max_files,
            caller_id=_caller(request),
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return MemoryProjectIndexResponse(**res)


@router.post("/memory/search", response_model=MemoryV2SearchResponse)
def search_memories_v2(payload: MemoryV2SearchRequest):
    return memory_v2_service.search_memories(
        query=payload.query,
        memory_types=list(payload.memory_types) if payload.memory_types else None,
        limit=payload.limit,
        include_uncertain=payload.include_uncertain,
        require_verified_procedural=payload.require_verified_procedural,
    )


@router.patch("/memory/{memory_id}", response_model=MemoryV2RecordView)
def update_memory_v2(memory_id: str, payload: MemoryV2UpdateRequest, request: Request):
    updated = memory_v2_service.update_memory(
        memory_id,
        value=payload.value,
        confidence=payload.confidence,
        retention_policy=payload.retention_policy,
        verified_by_user=payload.verified_by_user,
        status=payload.status,
        source=payload.source,
        tags=payload.tags,
        resolve_conflict=payload.resolve_conflict,
        caller_id=_caller(request),
    )
    if updated is None:
        raise HTTPException(status_code=404, detail="Memory record not found.")
    return updated


@router.delete("/memory/{memory_id}")
def delete_memory_v2(memory_id: str, request: Request):
    ok = memory_v2_service.delete_memory(memory_id, caller_id=_caller(request))
    if not ok:
        raise HTTPException(status_code=404, detail="Memory record not found.")
    return {"deleted": True, "memory_id": memory_id}


# ---------------------------------------------------------------------------
# Phase 6 — Voice & Multimodal (Push-to-Talk, Barge-In, Telugu-English, Screen)
# ---------------------------------------------------------------------------

@router.get("/voice/status", response_model=VoiceSessionStatusResponse)
def get_voice_v2_status():
    return voice_session_manager.get_status()


@router.post("/voice/session", response_model=VoiceSessionStatusResponse)
def configure_voice_v2_session(payload: VoiceSessionRequest, request: Request):
    ok, status_dict, reason = voice_session_manager.configure_session(
        mode=payload.mode,
        mic_active=payload.mic_active,
        consent_granted=payload.consent_granted,
        caller_id=_caller(request),
    )
    if not ok:
        raise HTTPException(status_code=403, detail=reason)
    return status_dict


@router.post("/voice/interrupt", response_model=VoiceInterruptResponse)
def interrupt_voice_v2(request: Request, payload: VoiceInterruptRequest | None = None):
    reason = payload.reason if payload else "User barge-in"
    return voice_session_manager.interrupt(reason=reason, caller_id=_caller(request))


@router.post("/voice/normalize", response_model=VoiceNormalizeResponse)
def normalize_voice_v2(payload: VoiceNormalizeRequest):
    norm = normalize_telugu_english(payload.transcript)
    spoken_conf: str | None = None
    if payload.confirm_tool:
        spoken_conf = format_sensitive_voice_confirmation(
            tool_name=payload.confirm_tool,
            target_summary=payload.confirm_target or "",
            effect_summary=payload.confirm_effect or "",
            risk_tier=payload.confirm_risk_tier,
        )
    return {**norm, "spoken_confirmation": spoken_conf}


@router.post("/voice/multimodal/propose", response_model=MultimodalProposeResponse)
def propose_multimodal_screen_action(payload: MultimodalProposeRequest, request: Request):
    ok, data, reason = multimodal_screen_pipeline.propose_from_screen(
        observation_session_id=payload.observation_session_id,
        user_prompt=payload.user_prompt,
        mode=payload.mode,
        target_device_id=payload.target_device_id,
        override_window_title=payload.override_window_title,
        caller_id=_caller(request),
    )
    if not ok:
        raise HTTPException(status_code=403, detail=reason)
    return data


# --- Phase 7: Model Intelligence Platform & Traces (Ticket 20) ---


@router.get("/models/registry", response_model=ModelRegistryResponse)
def list_registered_models():
    specs = model_registry.list_models()
    views: list[ModelSpecView] = []
    for spec in specs:
        adapter = model_router.adapters.get(spec.provider)
        available = bool(adapter.is_available()) if adapter is not None else False
        views.append(ModelSpecView(**spec.to_dict(), provider_available=available))
    return ModelRegistryResponse(
        count=len(views),
        cloud_llm_enabled=is_cloud_llm_enabled(),
        available_ram_gb=model_router._available_ram_gb(),
        models=views,
    )


@router.post("/models/route", response_model=ModelRouteResponse)
def route_model_request(payload: ModelRouteRequest):
    req = InferenceRequest(
        messages=payload.messages,
        task_type=payload.task_type,
        privacy_level=payload.privacy_level,
        max_tokens=payload.max_tokens,
        temperature=payload.temperature,
        require_tool_calling=payload.require_tool_calling,
        estimated_context_tokens=payload.estimated_context_tokens,
        prompt_version=payload.prompt_version,
    )
    try:
        result = model_router.route_and_invoke(req, dry_run=payload.dry_run)
    except ModelRoutingError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return ModelRouteResponse(**result)


@router.get("/models/traces", response_model=ModelTraceListResponse)
def list_model_traces(limit: int = 25):
    rows = model_trace_service.list_recent_traces(limit=limit)
    return ModelTraceListResponse(
        count=len(rows),
        traces=[ModelTraceView(**row) for row in rows],
    )


# --- Phase 8: Scoped MCP & Policy-Gated Integrations ---


@router.get("/integrations", response_model=IntegrationListResponse)
def list_integrations():
    items = [IntegrationSpecView(**spec.to_dict()) for spec in integration_registry.list_integrations()]
    return IntegrationListResponse(count=len(items), integrations=items)


@router.post("/integrations/{integration_id}/toggle", response_model=IntegrationSpecView)
def toggle_integration_kill_switch(integration_id: str, payload: IntegrationToggleRequest, request: Request):
    try:
        updated = integration_registry.set_enabled(
            integration_id,
            payload.enabled,
            caller_id=_caller(request),
            reason=payload.reason,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return IntegrationSpecView(**updated.to_dict())


@router.post("/mcp/servers", response_model=IntegrationSpecView)
def register_scoped_mcp_server(payload: MCPServerRegisterRequest, request: Request):
    try:
        spec = integration_registry.register_mcp_client(
            server_id=payload.server_id,
            display_name=payload.display_name,
            transport=payload.transport,
            endpoint=payload.endpoint,
            allowed_tools=payload.allowed_tools,
            allowed_scopes=payload.allowed_scopes,
            max_risk_tier=payload.max_risk_tier,
            rate_limit_per_minute=payload.rate_limit_per_minute,
            enabled=payload.enabled,
            description=payload.description,
            caller_id=_caller(request),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return IntegrationSpecView(**spec.to_dict())


@router.post("/mcp/servers/{server_id}/invoke", response_model=MCPClientInvokeResponse)
def invoke_external_mcp_tool(server_id: str, payload: MCPClientInvokeRequest, request: Request):
    try:
        data = scoped_mcp_client.invoke_tool(
            server_id=server_id,
            tool_name=payload.tool_name,
            arguments=payload.arguments,
            risk_tier=payload.risk_tier,
            approved=payload.approved,
            caller_id=_caller(request),
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return MCPClientInvokeResponse(**data)


@router.post("/mcp/rpc", response_model=MCPRpcResponse)
def handle_scoped_mcp_rpc(payload: MCPRpcRequest, request: Request):
    resp = scoped_mcp_server.handle_rpc(
        method=payload.method,
        params=payload.params,
        req_id=payload.id,
        caller_id=_caller(request),
        granted_scopes=payload.granted_scopes,
        approved=payload.approved,
    )
    return MCPRpcResponse(**resp)


# --- Phase 9: Grounded, Explainable, Quiet-Hours-Aware Proactive Intelligence ---


@router.get("/proactive/preferences", response_model=ProactivePreferencesView)
def get_proactive_preferences():
    return ProactivePreferencesView(**proactive_engine.get_preferences())


@router.put("/proactive/preferences", response_model=ProactivePreferencesView)
def update_proactive_preferences(payload: ProactivePreferencesUpdateRequest, request: Request):
    try:
        updated = proactive_engine.update_preferences(
            enabled=payload.enabled,
            quiet_hours_enabled=payload.quiet_hours_enabled,
            quiet_start=payload.quiet_start,
            quiet_end=payload.quiet_end,
            cooldown_minutes=payload.cooldown_minutes,
            max_daily_nudges=payload.max_daily_nudges,
            allowed_categories=list(payload.allowed_categories) if payload.allowed_categories is not None else None,
            caller_id=_caller(request),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return ProactivePreferencesView(**updated)


@router.post("/proactive/evaluate", response_model=ProactiveEvaluateResponse)
def evaluate_proactive_suggestions(request: Request, payload: ProactiveEvaluateRequest | None = None):
    req = payload or ProactiveEvaluateRequest()
    try:
        result = proactive_engine.evaluate_suggestions(
            now_hhmm=req.now_hhmm,
            date_str=req.date_str,
            caller_id=_caller(request),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return ProactiveEvaluateResponse(
        evaluated_at=result["evaluated_at"],
        eval_time=result["eval_time"],
        suppressed_reason=result["suppressed_reason"],
        generated_count=result["generated_count"],
        generated=[ProactiveSuggestionView(**item) for item in result["generated"]],
    )


@router.get("/proactive/suggestions", response_model=ProactiveSuggestionListResponse)
def list_proactive_suggestions(status: str | None = None, limit: int = 25):
    rows = proactive_engine.list_suggestions(status=status, limit=limit)
    return ProactiveSuggestionListResponse(
        count=len(rows),
        suggestions=[ProactiveSuggestionView(**item) for item in rows],
    )


@router.post("/proactive/suggestions/{suggestion_id}/respond", response_model=ProactiveSuggestionView)
def respond_to_proactive_suggestion(suggestion_id: str, payload: ProactiveRespondRequest, request: Request):
    try:
        updated = proactive_engine.respond_to_suggestion(
            suggestion_id,
            action=payload.action,
            snooze_minutes=payload.snooze_minutes,
            caller_id=_caller(request),
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return ProactiveSuggestionView(**updated)


# --- Phase 10: Isolated & Hardened Specialist Modules ---


@router.get("/specialists/status", response_model=SpecialistStatusResponse)
def get_specialists_status():
    return SpecialistStatusResponse(
        india_paper_trading_enabled=is_india_paper_trading_enabled(),
        india_live_trading_supported=False,
        content_studio_enabled=is_content_studio_enabled(),
        content_auto_publish_supported=False,
    )


@router.get("/specialists/india-paper/portfolio", response_model=PaperPortfolioResponse)
def get_india_paper_portfolio():
    return PaperPortfolioResponse(**india_paper_trader.get_portfolio_summary())


@router.post("/specialists/india-paper/orders", response_model=PaperOrderResponse)
def place_india_paper_order(payload: PaperOrderRequest, request: Request):
    try:
        result = india_paper_trader.place_paper_order(
            symbol=payload.symbol,
            side=payload.side,
            quantity=payload.quantity,
            price_inr=payload.price_inr,
            mode=payload.mode,
            rationale=payload.rationale,
            caller_id=_caller(request),
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return PaperOrderResponse(**result)


@router.post("/specialists/content-studio/drafts", response_model=ContentDraftView)
def create_content_studio_draft(payload: ContentDraftCreateRequest, request: Request):
    try:
        draft = content_studio_service.create_draft(
            title=payload.title,
            prompt=payload.prompt,
            content_format=payload.content_format,
            language=payload.language,
            consent_confirmed=payload.consent_confirmed,
            original_assets_only=payload.original_assets_only,
            no_voice_or_face_cloning=payload.no_voice_or_face_cloning,
            caller_id=_caller(request),
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return ContentDraftView(**draft)


@router.get("/specialists/content-studio/drafts", response_model=ContentDraftListResponse)
def list_content_studio_drafts(limit: int = 25):
    rows = content_studio_service.list_drafts(limit=limit)
    return ContentDraftListResponse(
        count=len(rows),
        drafts=[ContentDraftView(**item) for item in rows],
    )


# --- Phase 11: Production Hardening (Ops Diagnostics & Sanitized Crash Reporting) ---


@router.get("/ops/diagnostics", response_model=DiagnosticsBundleResponse)
def get_ops_diagnostics():
    return DiagnosticsBundleResponse(**diagnostics_service.build_diagnostics_bundle())


@router.post("/ops/crashes", response_model=CrashReportView)
def report_sanitized_crash(payload: CrashReportCreateRequest):
    rec = diagnostics_service.record_crash(
        component=payload.component,
        error_type=payload.error_type,
        message=payload.message,
        traceback_text=payload.traceback_text,
        severity=payload.severity,
    )
    return CrashReportView(**rec)


@router.get("/ops/crashes", response_model=CrashReportListResponse)
def list_sanitized_crashes(limit: int = 25, unresolved_only: bool = False):
    rows = diagnostics_service.list_crashes(limit=limit, unresolved_only=unresolved_only)
    return CrashReportListResponse(
        count=len(rows),
        crashes=[CrashReportView(**row) for row in rows],
    )


@router.get("/ops/migrations", response_model=SchemaMigrationListResponse)
def get_schema_migrations():
    rows = list_applied_migrations()
    return SchemaMigrationListResponse(
        count=len(rows),
        migrations=[SchemaMigrationView(**row) for row in rows],
    )



