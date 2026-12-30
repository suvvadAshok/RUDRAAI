"""Durable SQLAlchemy model for Unified AI Provider Execution Jobs (SQLite + PostgreSQL compatible)."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class ExecutionJobRecord(Base):
    """Tracked AI capability execution job with immutable terminal states and idempotency key."""

    __tablename__ = "execution_jobs"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: f"job_{uuid.uuid4().hex[:16]}")
    user_id: Mapped[str] = mapped_column(String, nullable=False, default="owner", index=True)
    capability_id: Mapped[str] = mapped_column(String, nullable=False, index=True)
    provider_id: Mapped[str] = mapped_column(String, nullable=False, index=True)
    model_id: Mapped[str] = mapped_column(String, nullable=False)
    provider_job_id: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    # created | queued | running | succeeded | failed | cancelled | timed_out
    status: Mapped[str] = mapped_column(String, nullable=False, default="created", index=True)
    input_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    result_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_code: Mapped[str | None] = mapped_column(String, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String, nullable=True, unique=True, index=True)
    trace_id: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
