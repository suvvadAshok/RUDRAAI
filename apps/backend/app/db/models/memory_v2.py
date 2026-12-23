"""Typed Memory v2 SQLAlchemy 2.0 model with provenance, retention, versioning, and conflict tracking (Ticket 17)."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Float, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class MemoryRecord(Base):
    """Durable governed personal memory record (Blueprint Section 7 / Phone-to-Windows Section 10)."""

    __tablename__ = "memory_v2_records"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    # profile | semantic | episodic | procedural | goal
    memory_type: Mapped[str] = mapped_column(String, nullable=False, index=True)
    key: Mapped[str] = mapped_column(String, nullable=False, index=True)
    value: Mapped[str] = mapped_column(Text, nullable=False)
    # user_stated | model_inferred | device_observation | task_outcome
    origin_type: Mapped[str] = mapped_column(String, nullable=False, default="user_stated", index=True)
    source: Mapped[str] = mapped_column(String, nullable=False, default="user:direct")
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    # permanent | 90d | 30d | session
    retention_policy: Mapped[str] = mapped_column(String, nullable=False, default="permanent")
    expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    verified_by_user: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    # active | uncertain | superseded
    status: Mapped[str] = mapped_column(String, nullable=False, default="active", index=True)
    conflict_with_id: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    task_id: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    tags_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, onupdate=_utcnow)
