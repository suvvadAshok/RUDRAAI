"""Persistent SQLAlchemy models for Phase 1 task lifecycle, bound approvals, audit log, and observation sessions."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class TaskRecord(Base):
    __tablename__ = "tasks"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(String, nullable=False, default="owner", index=True)
    goal: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False, default="created", index=True)
    # guide | dry_run | drive | background
    mode: Mapped[str] = mapped_column(String, nullable=False, default="guide")
    target_device_id: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    correlation_id: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    deadline_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    result_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, onupdate=_utcnow)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class TaskStepRecord(Base):
    __tablename__ = "task_steps"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    task_id: Mapped[str] = mapped_column(String, nullable=False, index=True)
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    action_type: Mapped[str] = mapped_column(String, nullable=False)
    tool_name: Mapped[str] = mapped_column(String, nullable=False)
    arguments_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    risk_tier: Mapped[str] = mapped_column(String, nullable=False, default="R1")
    permission_scope: Mapped[str] = mapped_column(String, nullable=False, default="unknown")
    timeout_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=20)
    preconditions_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    expected_result: Mapped[str] = mapped_column(Text, nullable=False, default="")
    idempotent: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    max_retries: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String, nullable=False, default="pending", index=True)
    evidence_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, onupdate=_utcnow)


class ApprovalRecord(Base):
    __tablename__ = "approvals"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    task_id: Mapped[str] = mapped_column(String, nullable=False, index=True)
    step_id: Mapped[str] = mapped_column(String, nullable=False, index=True)
    tool_name: Mapped[str] = mapped_column(String, nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    target_summary: Mapped[str] = mapped_column(Text, nullable=False)
    # SHA-256 over canonical (tool_name, arguments) so approval binds strictly to exact action
    target_hash: Mapped[str] = mapped_column(String, nullable=False, index=True)
    effect_summary: Mapped[str] = mapped_column(Text, nullable=False)
    risk_tier: Mapped[str] = mapped_column(String, nullable=False)
    # pending | approved | denied | expired
    decision: Mapped[str] = mapped_column(String, nullable=False, default="pending", index=True)
    decided_by: Mapped[str | None] = mapped_column(String, nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)


class ActionEventRecord(Base):
    """Append-only immutable audit log of every proposed, approved, denied, blocked, executed, verified, failed, or cancelled action."""

    __tablename__ = "action_events"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    task_id: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    step_id: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    tool_name: Mapped[str] = mapped_column(String, nullable=False)
    risk_tier: Mapped[str] = mapped_column(String, nullable=False)
    scope: Mapped[str] = mapped_column(String, nullable=False)
    decision: Mapped[str] = mapped_column(String, nullable=False, index=True)
    caller_id: Mapped[str] = mapped_column(String, nullable=False, default="system")
    correlation_id: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sanitized_summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, index=True)


class ObservationSessionRecord(Base):
    __tablename__ = "observation_sessions"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    device_id: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    mode: Mapped[str] = mapped_column(String, nullable=False, default="on_demand")  # on_demand | consented_stream
    status: Mapped[str] = mapped_column(String, nullable=False, default="active", index=True)  # active | paused | stopped
    consent_granted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    indicator_visible: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    stopped_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
