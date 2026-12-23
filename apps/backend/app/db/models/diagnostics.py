"""SQLAlchemy 2.0 model for sanitized production crash reporting (Phase 11 — Production Hardening)."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class CrashReportRecord(Base):
    """Sanitized crash report captured from backend, HUD, Windows agent, or Android companion."""

    __tablename__ = "crash_reports"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    component: Mapped[str] = mapped_column(String, nullable=False, index=True)  # backend | windows_agent | android | hud
    error_type: Mapped[str] = mapped_column(String, nullable=False)
    sanitized_message: Mapped[str] = mapped_column(Text, nullable=False)
    sanitized_traceback: Mapped[str] = mapped_column(Text, nullable=False, default="")
    correlation_id: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    severity: Mapped[str] = mapped_column(String, nullable=False, default="error")  # warning | error | critical
    resolved: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, index=True)
