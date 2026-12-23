"""Sanitized Model Routing Trace SQLAlchemy 2.0 model (Phase 7 / Ticket 20 — Blueprint Section 8)."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Float, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class ModelTraceRecord(Base):
    """Stores model selection, prompt version, latency, and outcome WITHOUT secrets or raw private prompts."""

    __tablename__ = "model_traces"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    correlation_id: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    task_type: Mapped[str] = mapped_column(String, nullable=False, index=True)
    privacy_level: Mapped[str] = mapped_column(String, nullable=False, default="private_local_only")
    selected_model_id: Mapped[str] = mapped_column(String, nullable=False, index=True)
    selected_provider: Mapped[str] = mapped_column(String, nullable=False, index=True)
    prompt_version: Mapped[str] = mapped_column(String, nullable=False, default="v1")
    fallback_used: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    success: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    latency_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    tokens_estimated: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    route_reason: Mapped[str] = mapped_column(Text, nullable=False, default="")
    error_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, index=True)
