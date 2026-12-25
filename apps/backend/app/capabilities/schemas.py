"""Typed Pydantic contracts for RUDRA Capability Platform (Sprint 1 / C1.1)."""
from __future__ import annotations

import re
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field, field_validator

CAPABILITY_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{2,118}$")
SEMVER_RE = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+(?:[-+][A-Za-z0-9._-]+)?$")


class CapabilityKind(str, Enum):
    SKILL = "skill"
    MCP_TOOL = "mcp_tool"
    API_ADAPTER = "api_adapter"
    LOCAL_TOOL = "local_tool"
    WORKFLOW = "workflow"


class CapabilityRiskTier(str, Enum):
    T0 = "T0"  # Read-only low impact
    T1 = "T1"  # Prepare / draft (private, reversible)
    T2 = "T2"  # External write / communication (exact-content approval required)
    T3 = "T3"  # Destructive / high impact (fresh confirmation + narrow scope)
    T4 = "T4"  # Prohibited by default (never autonomous)


class CapabilityExecutionMode(str, Enum):
    INSTRUCTION = "instruction"
    ISOLATED_PROCESS = "isolated_process"
    MCP = "mcp"
    HTTP = "http"


class CapabilityStatus(str, Enum):
    DISCOVERED = "discovered"
    QUARANTINED = "quarantined"
    INSTALLED = "installed"
    ENABLED = "enabled"
    DISABLED = "disabled"


class TrustState(str, Enum):
    UNREVIEWED = "unreviewed"
    REVIEWED = "reviewed"
    APPROVED = "approved"
    REVOKED = "revoked"


class CapabilityEffect(str, Enum):
    READ = "read"
    WRITE = "write"
    SEND = "send"
    PUBLISH = "publish"
    DELETE = "delete"
    EXECUTE = "execute"


class CapabilitySource(BaseModel):
    type: str = Field(..., min_length=2, max_length=32)  # builtin | github | local | mcp | internal_service
    url: str = Field(default="", max_length=512)
    commit_sha: str = Field(default="", max_length=64)
    checksum: str = Field(default="", max_length=128)
    license: str = Field(default="UNKNOWN", max_length=80)


class CapabilityManifest(BaseModel):
    id: str = Field(..., min_length=3, max_length=120)
    kind: CapabilityKind
    name: str = Field(..., min_length=2, max_length=140)
    description: str = Field(..., min_length=5, max_length=1000)
    version: str = Field(default="1.0.0", max_length=40)
    source: CapabilitySource
    input_schema: dict[str, Any] = Field(default_factory=lambda: {"type": "object", "properties": {}})
    output_schema: dict[str, Any] = Field(default_factory=lambda: {"type": "object", "properties": {}})
    effects: list[CapabilityEffect] = Field(default_factory=lambda: [CapabilityEffect.READ])
    required_scopes: list[str] = Field(default_factory=list)
    risk_tier: CapabilityRiskTier = CapabilityRiskTier.T1
    execution_mode: CapabilityExecutionMode = CapabilityExecutionMode.INSTRUCTION
    status: CapabilityStatus = CapabilityStatus.QUARANTINED
    trust_state: TrustState = TrustState.UNREVIEWED
    triggers: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("id")
    @classmethod
    def _validate_id(cls, value: str) -> str:
        clean = value.strip().lower()
        if not CAPABILITY_ID_RE.match(clean):
            raise ValueError(f"Invalid capability id '{value}'. Must match {CAPABILITY_ID_RE.pattern}.")
        return clean

    @field_validator("version")
    @classmethod
    def _validate_version(cls, value: str) -> str:
        clean = value.strip()
        if not SEMVER_RE.match(clean):
            raise ValueError(f"Invalid semantic version '{value}'. Expected MAJOR.MINOR.PATCH.")
        return clean

    @field_validator("required_scopes")
    @classmethod
    def _validate_scopes(cls, scopes: list[str]) -> list[str]:
        cleaned: list[str] = []
        for sc in scopes:
            s = sc.strip()
            if not s:
                continue
            if "*" in s:
                raise ValueError(f"Wildcard scope '{s}' is prohibited by least-privilege policy.")
            cleaned.append(s)
        return sorted(set(cleaned))


class CapabilitySummary(BaseModel):
    """Compact progressive-disclosure summary exposed to the planner without loading full docs/schemas."""

    id: str
    kind: CapabilityKind
    name: str
    description: str
    version: str
    risk_tier: CapabilityRiskTier
    execution_mode: CapabilityExecutionMode
    status: CapabilityStatus
    trust_state: TrustState
    triggers: list[str] = Field(default_factory=list)


class ToolResult(BaseModel):
    """Normalized typed result returned by ExecutionBroker for every capability invocation."""

    capability_id: str
    correlation_id: str
    success: bool
    status: str = "success"  # success | denied | approval_required | error | timeout | cancelled | truncated
    output: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None
    truncated: bool = False
    untrusted_data: bool = True
    duration_ms: float = 0.0
    provider_request_id: str | None = None
    provider_object_id: str | None = None
    approval_id: str | None = None


class PolicyEvaluationResult(BaseModel):
    allowed: bool
    reason_code: str
    reason: str
    risk_tier: CapabilityRiskTier
    requires_approval: bool = False
    action_hash: str = ""
    approval_id: str | None = None
