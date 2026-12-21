"""Persistent SQLAlchemy models for Phase 1 task lifecycle, bound approvals, audit log, and observation sessions."""
from __future__ import annotations

from datetime import datetime
import uuid
from sqlalchemy import Boolean, Column, DateTime, Integer, String, Text

from app.db.base import Base


class TaskRecord(Base):
    __tablename__ = "tasks"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = Column(String, nullable=False, default="owner", index=True)
    goal = Column(Text, nullable=False)
    status = Column(String, nullable=False, default="created", index=True)
    # guide | dry_run | drive | background
    mode = Column(String, nullable=False, default="guide")
    target_device_id = Column(String, nullable=True, index=True)
    correlation_id = Column(String, nullable=True, index=True)
    deadline_at = Column(DateTime, nullable=True)
    result_summary = Column(Text, nullable=True)
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    completed_at = Column(DateTime, nullable=True)


class TaskStepRecord(Base):
    __tablename__ = "task_steps"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    task_id = Column(String, nullable=False, index=True)
    sequence = Column(Integer, nullable=False)
    action_type = Column(String, nullable=False)
    tool_name = Column(String, nullable=False)
    arguments_json = Column(Text, nullable=False, default="{}")
    risk_tier = Column(String, nullable=False, default="R1")
    permission_scope = Column(String, nullable=False, default="unknown")
    timeout_seconds = Column(Integer, nullable=False, default=20)
    preconditions_json = Column(Text, nullable=False, default="[]")
    expected_result = Column(Text, nullable=False, default="")
    idempotent = Column(Boolean, nullable=False, default=True)
    max_retries = Column(Integer, nullable=False, default=1)
    attempts = Column(Integer, nullable=False, default=0)
    status = Column(String, nullable=False, default="pending", index=True)
    evidence_json = Column(Text, nullable=True)
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class ApprovalRecord(Base):
    __tablename__ = "approvals"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    task_id = Column(String, nullable=False, index=True)
    step_id = Column(String, nullable=False, index=True)
    tool_name = Column(String, nullable=False)
    summary = Column(Text, nullable=False)
    target_summary = Column(Text, nullable=False)
    # SHA-256 over canonical (tool_name, arguments) so approval binds strictly to exact action
    target_hash = Column(String, nullable=False, index=True)
    effect_summary = Column(Text, nullable=False)
    risk_tier = Column(String, nullable=False)
    # pending | approved | denied | expired
    decision = Column(String, nullable=False, default="pending", index=True)
    decided_by = Column(String, nullable=True)
    expires_at = Column(DateTime, nullable=False)
    decided_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class ActionEventRecord(Base):
    """Append-only immutable audit log of every proposed, approved, denied, blocked, executed, verified, failed, or cancelled action."""

    __tablename__ = "action_events"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    task_id = Column(String, nullable=True, index=True)
    step_id = Column(String, nullable=True, index=True)
    tool_name = Column(String, nullable=False)
    risk_tier = Column(String, nullable=False)
    scope = Column(String, nullable=False)
    decision = Column(String, nullable=False, index=True)
    caller_id = Column(String, nullable=False, default="system")
    correlation_id = Column(String, nullable=True, index=True)
    duration_ms = Column(Integer, nullable=True)
    sanitized_summary = Column(Text, nullable=False, default="")
    created_at = Column(DateTime, default=datetime.utcnow, index=True)


class ObservationSessionRecord(Base):
    __tablename__ = "observation_sessions"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    device_id = Column(String, nullable=True, index=True)
    mode = Column(String, nullable=False, default="on_demand")  # on_demand | consented_stream
    status = Column(String, nullable=False, default="active", index=True)  # active | paused | stopped
    consent_granted = Column(Boolean, nullable=False, default=True)
    indicator_visible = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    stopped_at = Column(DateTime, nullable=True)
