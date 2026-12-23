"""Typed Pydantic contracts for the RUDRA /api/v2/* surface (Phase 1 / Ticket 09)."""
from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field


TaskMode = Literal["guide", "dry_run", "drive", "background"]
TaskStatus = Literal[
    "created",
    "planning",
    "awaiting_approval",
    "running",
    "verifying",
    "completed",
    "failed",
    "cancelled",
]
StepStatus = Literal[
    "pending",
    "awaiting_approval",
    "running",
    "verifying",
    "completed",
    "failed",
    "cancelled",
    "skipped",
]


# --- Devices ---

class DevicePairRequest(BaseModel):
    label: str = Field(..., min_length=1, max_length=100)
    device_type: Literal["windows_agent", "android", "hud", "api_client"] = "windows_agent"
    challenge_id: str | None = Field(default=None, max_length=100)
    pairing_code: str | None = Field(default=None, max_length=200)


class PairingChallengeRequest(BaseModel):
    label_hint: str = Field(default="", max_length=100)
    device_type: Literal["windows_agent", "android", "hud", "api_client"] = "android"
    ttl_seconds: int = Field(default=180, ge=30, le=900)


class PairingChallengeResponse(BaseModel):
    challenge_id: str
    pairing_code: str = Field(..., description="One-time pairing code; only its salted hash is stored.")
    label_hint: str
    device_type: str
    expires_at: str
    ttl_seconds: int


class DeviceView(BaseModel):
    id: str
    label: str
    device_type: str
    status: str
    online: bool = False
    connected_via_ws: bool = False
    telemetry: dict[str, Any] = Field(default_factory=dict)
    last_seen: str | None = None
    created_at: str | None = None
    rotated_at: str | None = None
    revoked_at: str | None = None


class DevicePairResponse(BaseModel):
    device: DeviceView
    device_secret: str = Field(..., description="One-time secret; never stored in plaintext or retrievable again.")


class DeviceListResponse(BaseModel):
    count: int
    devices: list[DeviceView]


# --- Tasks, Steps, Approvals, Audit ---

class ExplicitStepSpec(BaseModel):
    """Optional caller-supplied step blueprint (still strictly validated & policy-checked)."""
    action_type: str = "tool_call"
    tool_name: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    expected_result: str = "Tool returns success status"
    preconditions: list[str] = Field(default_factory=list)
    idempotent: bool = True
    max_retries: int = Field(default=1, ge=0, le=3)
    timeout_seconds: int = Field(default=20, ge=1, le=120)


class TaskCreateRequest(BaseModel):
    goal: str = Field(..., min_length=1, max_length=2000)
    mode: TaskMode = "guide"
    target_device_id: str | None = None
    deadline_seconds: int | None = Field(default=300, ge=5, le=3600)
    steps: list[ExplicitStepSpec] | None = None


class TaskStepView(BaseModel):
    id: str
    sequence: int
    action_type: str
    tool_name: str
    arguments: dict[str, Any]
    risk_tier: str
    permission_scope: str
    timeout_seconds: int
    preconditions: list[str]
    expected_result: str
    idempotent: bool
    max_retries: int
    attempts: int
    status: str
    evidence: dict[str, Any] | None = None
    error_message: str | None = None


class ApprovalView(BaseModel):
    id: str
    task_id: str
    step_id: str
    tool_name: str
    summary: str
    target_summary: str
    target_hash: str
    effect_summary: str
    risk_tier: str
    decision: str
    decided_by: str | None = None
    expires_at: str
    decided_at: str | None = None


class ActionEventView(BaseModel):
    id: str
    task_id: str | None = None
    step_id: str | None = None
    tool_name: str
    risk_tier: str
    scope: str
    decision: str
    caller_id: str
    correlation_id: str | None = None
    duration_ms: int | None = None
    sanitized_summary: str
    created_at: str


class TaskDetailResponse(BaseModel):
    id: str
    user_id: str
    goal: str
    status: str
    mode: str
    target_device_id: str | None = None
    correlation_id: str | None = None
    deadline_at: str | None = None
    result_summary: str | None = None
    error_message: str | None = None
    created_at: str
    updated_at: str
    completed_at: str | None = None
    steps: list[TaskStepView] = Field(default_factory=list)
    approvals: list[ApprovalView] = Field(default_factory=list)
    audit_events: list[ActionEventView] = Field(default_factory=list)


class TaskApproveRequest(BaseModel):
    approval_id: str
    decision: Literal["approved", "denied"] = "approved"
    expected_target_hash: str | None = None


class TaskCancelRequest(BaseModel):
    reason: str = "Cancelled by user"


class EmergencyStopResponse(BaseModel):
    active: bool
    cancelled_tasks: int
    message: str


# --- Tools ---

class ToolMetadataView(BaseModel):
    name: str
    description: str
    risk_tier: str
    permission_scope: str
    timeout_seconds: int
    enabled: bool
    parameters: dict[str, Any]


class ToolCatalogResponse(BaseModel):
    count: int
    tools: list[ToolMetadataView]


# --- Remote Session & Observation Session ---

class RemoteSessionRequest(BaseModel):
    device_id: str | None = None
    provider: Literal["rustdesk"] = "rustdesk"


class RemoteSessionResponse(BaseModel):
    provider: str
    device_id: str | None = None
    device_label: str
    handoff_uri: str
    independent_of_ai: bool = True
    instructions: str


class ObservationSessionRequest(BaseModel):
    device_id: str | None = None
    mode: Literal["on_demand", "consented_stream"] = "on_demand"
    consent_granted: bool = False


class ObservationSessionResponse(BaseModel):
    id: str
    device_id: str | None = None
    mode: str
    status: str
    consent_granted: bool
    indicator_visible: bool
    created_at: str
    stopped_at: str | None = None


# --- Phase 4 Controlled Computer-Use ---

class ApprovedProjectView(BaseModel):
    name: str
    path: str
    default_health_url: str
    description: str


class ComputerUseStatusResponse(BaseModel):
    enabled: bool
    drive_mode_enabled: bool
    allowed_modes: list[str]
    approved_projects: list[ApprovedProjectView]


class ProjectHealthWorkflowRequest(BaseModel):
    project_name: str = "rudra"
    health_url: str = ""
    mode: TaskMode = "guide"
    target_device_id: str | None = None
    launch_editor: bool = False


# --- Phase 5 Personal Memory v2 (Tickets 17-18) ---

MemoryType = Literal["profile", "semantic", "episodic", "procedural", "goal"]
MemoryOriginType = Literal["user_stated", "model_inferred", "device_observation", "task_outcome"]
MemoryRetentionPolicy = Literal["permanent", "90d", "30d", "session"]
MemoryStatus = Literal["active", "uncertain", "superseded"]


class MemoryV2CreateRequest(BaseModel):
    memory_type: MemoryType
    key: str = Field(..., min_length=1, max_length=120)
    value: str = Field(..., min_length=1, max_length=4000)
    origin_type: MemoryOriginType = "user_stated"
    source: str = Field(default="user:direct", min_length=1, max_length=200)
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    retention_policy: MemoryRetentionPolicy = "permanent"
    verified_by_user: bool | None = None
    task_id: str | None = None
    tags: list[str] = Field(default_factory=list)


class MemoryV2UpdateRequest(BaseModel):
    value: str | None = Field(default=None, min_length=1, max_length=4000)
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    retention_policy: MemoryRetentionPolicy | None = None
    verified_by_user: bool | None = None
    status: MemoryStatus | None = None
    source: str | None = Field(default=None, min_length=1, max_length=200)
    tags: list[str] | None = None
    resolve_conflict: bool = False


class MemoryV2RecordView(BaseModel):
    id: str
    memory_type: str
    key: str
    value: str
    origin_type: str
    source: str
    confidence: float
    retention_policy: str
    expires_at: str | None = None
    verified_by_user: bool
    version: int
    status: str
    conflict_with_id: str | None = None
    task_id: str | None = None
    tags: list[str] = Field(default_factory=list)
    created_at: str
    updated_at: str


class MemoryV2ListResponse(BaseModel):
    count: int
    items: list[MemoryV2RecordView]


class MemoryV2SearchRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=500)
    memory_types: list[MemoryType] | None = None
    limit: int = Field(default=5, ge=1, le=25)
    include_uncertain: bool = False
    require_verified_procedural: bool = True


class MemoryV2SearchHit(BaseModel):
    record: MemoryV2RecordView
    score: float
    match_reason: str


class MemoryV2SearchResponse(BaseModel):
    query: str
    count: int
    hits: list[MemoryV2SearchHit]


class MemoryV2ExportResponse(BaseModel):
    exported_at: str
    count: int
    items: list[MemoryV2RecordView]


class MemoryProjectIndexRequest(BaseModel):
    project_name: str = Field(default="rudra", min_length=1, max_length=60)
    max_files: int = Field(default=12, ge=1, le=30)


class MemoryProjectIndexResponse(BaseModel):
    project: str
    path: str
    indexed_count: int
    files: list[str]


# --- Phase 6 Voice & Multimodal (Ticket 19) ---

VoiceMode = Literal["push_to_talk", "wake_word", "text_only"]


class VoiceSessionRequest(BaseModel):
    mode: VoiceMode = "push_to_talk"
    mic_active: bool = False
    consent_granted: bool = False


class VoiceSessionStatusResponse(BaseModel):
    mode: str
    mic_active: bool
    indicator_visible: bool
    consent_granted: bool
    tts_speaking: bool
    text_only_fallback_available: bool
    interruption_count: int
    last_interrupt_latency_ms: float | None = None
    stt_median_ms: float | None = None
    tts_median_ms: float | None = None


class VoiceInterruptRequest(BaseModel):
    reason: str = "User barge-in"


class VoiceInterruptResponse(BaseModel):
    interrupted: bool
    cleared_queue_items: int
    interruption_latency_ms: float
    interruption_count: int
    reason: str


class VoiceNormalizeRequest(BaseModel):
    transcript: str = Field(..., min_length=1, max_length=1000)
    confirm_tool: str | None = None
    confirm_target: str | None = None
    confirm_effect: str | None = None
    confirm_risk_tier: str = "R2"


class VoiceNormalizeResponse(BaseModel):
    raw_transcript: str
    normalized_text: str
    detected_intent: str
    barge_in_detected: bool
    matched_rules: list[str]
    spoken_confirmation: str | None = None


class MultimodalProposeRequest(BaseModel):
    observation_session_id: str
    user_prompt: str = Field(..., min_length=1, max_length=1000)
    mode: Literal["dry_run", "guide"] = "guide"
    target_device_id: str | None = None
    override_window_title: str | None = None


class MultimodalProposeResponse(BaseModel):
    observation: dict[str, Any]
    normalized_prompt: dict[str, Any]
    task: TaskDetailResponse


# --- Phase 7 Model Intelligence Platform & Benchmark Harness (Ticket 20) ---

ModelTaskType = Literal["simple_command", "qa", "summary", "planning", "vision", "embeddings"]
ModelPrivacyLevel = Literal["private_local_only", "standard", "cloud_allowed"]


class ModelSpecView(BaseModel):
    model_id: str
    provider: str
    capabilities: list[str]
    context_window: int
    quantisation: str
    ram_gb_required: float
    is_local: bool
    supports_tool_calling: bool
    licence: str
    cost_per_1k_tokens: float
    priority: int
    enabled: bool
    provider_available: bool = False


class ModelRegistryResponse(BaseModel):
    count: int
    cloud_llm_enabled: bool
    available_ram_gb: float
    models: list[ModelSpecView]


class ModelRouteRequest(BaseModel):
    messages: list[dict[str, str]] = Field(..., min_length=1)
    task_type: ModelTaskType = "qa"
    privacy_level: ModelPrivacyLevel = "private_local_only"
    max_tokens: int = Field(default=256, ge=1, le=4096)
    temperature: float = Field(default=0.2, ge=0.0, le=2.0)
    require_tool_calling: bool = False
    estimated_context_tokens: int = Field(default=512, ge=1, le=128000)
    prompt_version: str = Field(default="v1", min_length=1, max_length=64)
    dry_run: bool = False


class ModelRouteResponse(BaseModel):
    dry_run: bool
    selected_model_id: str
    selected_provider: str
    fallback_used: bool
    route_reason: str
    candidate_chain: list[str]
    content: str | None = None
    latency_ms: float
    tokens_estimated: int
    trace_id: str


class ModelTraceView(BaseModel):
    id: str
    correlation_id: str | None = None
    task_type: str
    privacy_level: str
    selected_model_id: str
    selected_provider: str
    prompt_version: str
    fallback_used: bool
    success: bool
    latency_ms: float
    tokens_estimated: int
    route_reason: str
    error_summary: str | None = None
    created_at: str


class ModelTraceListResponse(BaseModel):
    count: int
    traces: list[ModelTraceView]


# --- Phase 8 Scoped MCP & Policy-Gated Integrations ---


class IntegrationSpecView(BaseModel):
    integration_id: str
    display_name: str
    kind: str
    enabled: bool
    allowed_scopes: list[str]
    allowed_tools: list[str]
    max_risk_tier: str
    rate_limit_per_minute: int
    transport: str
    endpoint: str | None = None
    sandbox_mode: str
    description: str


class IntegrationListResponse(BaseModel):
    count: int
    integrations: list[IntegrationSpecView]


class IntegrationToggleRequest(BaseModel):
    enabled: bool
    reason: str = Field(default="", max_length=300)


class MCPServerRegisterRequest(BaseModel):
    server_id: str = Field(..., min_length=2, max_length=49)
    display_name: str = Field(default="", max_length=120)
    transport: Literal["stdio", "http"] = "http"
    endpoint: str = Field(..., min_length=1, max_length=500)
    allowed_tools: list[str] = Field(..., min_length=1)
    allowed_scopes: list[str] | None = None
    max_risk_tier: Literal["R0", "R1", "R2"] = "R1"
    rate_limit_per_minute: int = Field(default=20, ge=1, le=120)
    enabled: bool = False
    description: str = Field(default="", max_length=300)


class MCPClientInvokeRequest(BaseModel):
    tool_name: str = Field(..., min_length=1, max_length=120)
    arguments: dict[str, Any] = Field(default_factory=dict)
    risk_tier: Literal["R0", "R1", "R2"] = "R1"
    approved: bool = False


class MCPClientInvokeResponse(BaseModel):
    server_id: str
    tool_name: str
    risk_tier: str
    latency_ms: int
    result: Any


class MCPRpcRequest(BaseModel):
    jsonrpc: str = "2.0"
    id: int | str = 1
    method: str = Field(..., min_length=1, max_length=100)
    params: dict[str, Any] = Field(default_factory=dict)
    granted_scopes: list[str] | None = None
    approved: bool = False


class MCPRpcResponse(BaseModel):
    jsonrpc: str = "2.0"
    id: int | str
    result: dict[str, Any] | None = None
    error: dict[str, Any] | None = None


# --- Phase 9 Proactive Intelligence ---

ProactiveCategory = Literal["schedule", "goal", "memory_conflict"]
ProactiveResponseAction = Literal["acknowledge", "snooze", "dismiss"]


class ProactivePreferencesView(BaseModel):
    enabled: bool
    quiet_hours_enabled: bool
    quiet_start: str
    quiet_end: str
    cooldown_minutes: int
    max_daily_nudges: int
    allowed_categories: list[str]
    updated_at: str


class ProactivePreferencesUpdateRequest(BaseModel):
    enabled: bool | None = None
    quiet_hours_enabled: bool | None = None
    quiet_start: str | None = Field(default=None, min_length=5, max_length=5)
    quiet_end: str | None = Field(default=None, min_length=5, max_length=5)
    cooldown_minutes: int | None = Field(default=None, ge=1, le=1440)
    max_daily_nudges: int | None = Field(default=None, ge=1, le=50)
    allowed_categories: list[ProactiveCategory] | None = None


class ProactiveEvaluateRequest(BaseModel):
    now_hhmm: str | None = Field(default=None, min_length=5, max_length=5)
    date_str: str | None = Field(default=None, min_length=10, max_length=10)


class ProactiveSuggestionView(BaseModel):
    id: str
    dedupe_key: str
    category: str
    title: str
    message: str
    explanation: str
    source_type: str
    source_id: str
    confidence: float
    suggested_action: str | None = None
    status: str
    snooze_until: str | None = None
    created_at: str
    updated_at: str


class ProactiveEvaluateResponse(BaseModel):
    evaluated_at: str
    eval_time: str
    suppressed_reason: str | None = None
    generated_count: int
    generated: list[ProactiveSuggestionView]


class ProactiveSuggestionListResponse(BaseModel):
    count: int
    suggestions: list[ProactiveSuggestionView]


class ProactiveRespondRequest(BaseModel):
    action: ProactiveResponseAction
    snooze_minutes: int = Field(default=60, ge=5, le=1440)


# --- Phase 10 Isolated Specialist Modules ---

ContentFormat = Literal["reel_short", "explainer_video", "carousel"]
ContentLanguage = Literal["en", "te", "te-en"]


class SpecialistStatusResponse(BaseModel):
    india_paper_trading_enabled: bool
    india_live_trading_supported: bool
    content_studio_enabled: bool
    content_auto_publish_supported: bool


class PaperHoldingView(BaseModel):
    symbol: str
    exchange: str
    quantity: int
    avg_cost_inr: float
    mark_price_inr: float
    market_value_inr: float


class PaperPortfolioResponse(BaseModel):
    enabled: bool
    mode: str
    live_execution_supported: bool
    currency: str
    initial_cash_inr: float
    cash_inr: float
    invested_value_inr: float
    total_equity_inr: float
    holdings: list[PaperHoldingView]
    trade_count: int
    disclaimer: str


class PaperOrderRequest(BaseModel):
    symbol: str = Field(..., min_length=4, max_length=25)
    side: Literal["BUY", "SELL"]
    quantity: int = Field(..., ge=1, le=100000)
    price_inr: float | None = Field(default=None, gt=0)
    mode: str = Field(default="paper", min_length=1, max_length=20)
    rationale: str = Field(default="", max_length=500)


class PaperTradeView(BaseModel):
    id: str
    symbol: str
    exchange: str
    side: str
    quantity: int
    price_inr: float
    notional_inr: float
    mode: str
    rationale: str
    risk_verdict: str
    created_at: str


class PaperOrderResponse(BaseModel):
    trade: PaperTradeView
    portfolio: PaperPortfolioResponse


class ContentDraftCreateRequest(BaseModel):
    title: str = Field(..., min_length=2, max_length=160)
    prompt: str = Field(..., min_length=5, max_length=2000)
    content_format: ContentFormat = "reel_short"
    language: ContentLanguage = "en"
    consent_confirmed: bool = False
    original_assets_only: bool = False
    no_voice_or_face_cloning: bool = False


class ContentDraftView(BaseModel):
    id: str
    title: str
    content_format: str
    language: str
    prompt: str
    consent_confirmed: bool
    original_assets_only: bool
    no_voice_or_face_cloning: bool
    guardrail_status: str
    guardrail_notes: str
    storyboard: list[dict[str, Any]]
    provenance_label: str
    auto_publish_supported: bool
    status: str
    created_at: str


class ContentDraftListResponse(BaseModel):
    count: int
    drafts: list[ContentDraftView]


# --- Phase 11 Production Hardening (Diagnostics & Sanitized Crash Reporting) ---

CrashSeverity = Literal["warning", "error", "critical"]


class CrashReportCreateRequest(BaseModel):
    component: str = Field(..., min_length=1, max_length=60)
    error_type: str = Field(..., min_length=1, max_length=120)
    message: str = Field(..., min_length=1, max_length=4000)
    traceback_text: str = Field(default="", max_length=10000)
    severity: CrashSeverity = "error"


class CrashReportView(BaseModel):
    id: str
    component: str
    error_type: str
    sanitized_message: str
    sanitized_traceback: str
    correlation_id: str | None = None
    severity: str
    resolved: bool
    created_at: str


class CrashReportListResponse(BaseModel):
    count: int
    crashes: list[CrashReportView]


class DiagnosticsBundleResponse(BaseModel):
    generated_at: str
    app: dict[str, Any]
    hardware: dict[str, Any]
    security_posture: dict[str, Any]
    health: dict[str, Any]


class SchemaMigrationView(BaseModel):
    version: str
    description: str
    applied_at: str


class SchemaMigrationListResponse(BaseModel):
    count: int
    migrations: list[SchemaMigrationView]








