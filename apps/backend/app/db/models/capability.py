"""SQLAlchemy ORM models for RUDRA Capability Platform (Sprints 1 & 5)."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class CapabilityRecord(Base):
    """Persisted capability manifest in the RUDRA Capability Catalog."""

    __tablename__ = "capabilities"
    __table_args__ = (UniqueConstraint("capability_id", "version", name="uq_capability_id_version"),)

    pk: Mapped[str] = mapped_column(String(160), primary_key=True)
    capability_id: Mapped[str] = mapped_column(String(120), index=True, nullable=False)
    version: Mapped[str] = mapped_column(String(40), nullable=False)
    kind: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(140), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    source_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    input_schema_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    output_schema_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    effects_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    required_scopes_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    risk_tier: Mapped[str] = mapped_column(String(8), default="T1", nullable=False)
    execution_mode: Mapped[str] = mapped_column(String(32), default="instruction", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="quarantined", index=True, nullable=False)
    trust_state: Mapped[str] = mapped_column(String(32), default="unreviewed", nullable=False)
    triggers_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    metadata_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, onupdate=_utcnow, nullable=False)


class CredentialReferenceRecord(Base):
    """Encrypted credential reference (NEVER stores raw plaintext tokens)."""

    __tablename__ = "credential_references"

    handle: Mapped[str] = mapped_column(String(64), primary_key=True)
    provider: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    account_id: Mapped[str] = mapped_column(String(120), index=True, nullable=False)
    scopes_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    encryption_scheme: Mapped[str] = mapped_column(String(32), nullable=False)
    ciphertext_b64: Mapped[str] = mapped_column(Text, nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    revoked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, nullable=False)
    rotated_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class CapabilityApprovalRecord(Base):
    """Exact-content SHA-256 bound human approval record for T2/T3 capabilities."""

    __tablename__ = "capability_approvals"

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    capability_id: Mapped[str] = mapped_column(String(120), index=True, nullable=False)
    actor: Mapped[str] = mapped_column(String(80), default="user", nullable=False)
    account_id: Mapped[str] = mapped_column(String(120), default="default", nullable=False)
    action_hash: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    target_summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    risk_tier: Mapped[str] = mapped_column(String(8), default="T2", nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="pending", index=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, nullable=False)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class WorkflowRunRecord(Base):
    """Durable multi-step workflow execution state with idempotency & reconciliation."""

    __tablename__ = "workflow_runs"

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    goal: Mapped[str] = mapped_column(Text, nullable=False)
    workflow_type: Mapped[str] = mapped_column(String(64), default="content_pipeline", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="created", index=True, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(96), unique=True, index=True, nullable=False)
    plan_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    steps_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    artifacts_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    approval_id: Mapped[str | None] = mapped_column(String(48), nullable=True)
    content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    provider_request_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    provider_object_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, onupdate=_utcnow, nullable=False)


class CareerProfileRecord(Base):
    """User-editable verified career profile & resume facts (Phase 7 Job Search Agent — zero fabricated facts)."""

    __tablename__ = "career_profiles"

    profile_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    headline: Mapped[str] = mapped_column(String(240), default="", nullable=False)
    years_experience: Mapped[str] = mapped_column(String(32), default="", nullable=False)
    skills_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    target_roles_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    preferred_locations_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    work_mode: Mapped[str] = mapped_column(String(32), default="remote", nullable=False)
    verified_highlights_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, onupdate=_utcnow, nullable=False)


class JobApplicationRecord(Base):
    """Tracked job opportunities, explainable match scores, tailored drafts, and approval-gated submissions."""

    __tablename__ = "job_applications"

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    profile_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    company: Mapped[str] = mapped_column(String(160), nullable=False)
    role: Mapped[str] = mapped_column(String(200), nullable=False)
    location: Mapped[str] = mapped_column(String(140), default="", nullable=False)
    source: Mapped[str] = mapped_column(String(80), default="permitted_feed", nullable=False)
    source_url: Mapped[str] = mapped_column(Text, default="", nullable=False)
    date_found: Mapped[str] = mapped_column(String(40), default="", nullable=False)
    match_score: Mapped[int] = mapped_column(default=0, nullable=False)
    match_explanation_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    draft_cover_note: Mapped[str] = mapped_column(Text, default="", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="saved", index=True, nullable=False)
    approval_id: Mapped[str | None] = mapped_column(String(48), nullable=True)
    follow_up_date: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, onupdate=_utcnow, nullable=False)
