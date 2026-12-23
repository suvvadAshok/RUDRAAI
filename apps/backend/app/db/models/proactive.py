"""SQLAlchemy 2.0 models for Phase 9 Proactive Intelligence preferences and explainable suggestions."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Float, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class ProactivePreferenceRecord(Base):
    """Persisted opt-in proactive settings, quiet hours, and anti-spam limits."""

    __tablename__ = "proactive_preferences"

    id: Mapped[str] = mapped_column(String, primary_key=True, default="default")
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    quiet_hours_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    quiet_start: Mapped[str] = mapped_column(String, nullable=False, default="22:00")
    quiet_end: Mapped[str] = mapped_column(String, nullable=False, default="07:00")
    cooldown_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=120)
    max_daily_nudges: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    allowed_categories_json: Mapped[str] = mapped_column(
        Text, nullable=False, default='["schedule", "goal", "memory_conflict"]'
    )
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, onupdate=_utcnow)


class ProactiveSuggestionRecord(Base):
    """Grounded, explainable proactive reminder or check-in suggestion (proposal-only, never auto-executes)."""

    __tablename__ = "proactive_suggestions"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    dedupe_key: Mapped[str] = mapped_column(String, nullable=False, index=True)
    category: Mapped[str] = mapped_column(String, nullable=False, index=True)  # schedule | goal | memory_conflict
    title: Mapped[str] = mapped_column(String, nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    source_type: Mapped[str] = mapped_column(String, nullable=False)  # schedule_item | memory_v2_goal | memory_v2_conflict
    source_id: Mapped[str] = mapped_column(String, nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    suggested_action: Mapped[str | None] = mapped_column(String, nullable=True)
    status: Mapped[str] = mapped_column(String, nullable=False, default="pending", index=True)  # pending | acknowledged | snoozed | dismissed
    snooze_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, onupdate=_utcnow)
