"""SQLAlchemy 2.0 models for Phase 10 Isolated Specialist Modules (India Paper Trading + Content Studio)."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Float, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class PaperTradeRecord(Base):
    """Simulated Indian-market (NSE/BSE) paper-trading ledger row. Never represents live brokerage orders."""

    __tablename__ = "paper_trades"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    symbol: Mapped[str] = mapped_column(String, nullable=False, index=True)
    exchange: Mapped[str] = mapped_column(String, nullable=False, default="NSE")  # NSE | BSE
    side: Mapped[str] = mapped_column(String, nullable=False)  # BUY | SELL
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    price_inr: Mapped[float] = mapped_column(Float, nullable=False)
    notional_inr: Mapped[float] = mapped_column(Float, nullable=False)
    mode: Mapped[str] = mapped_column(String, nullable=False, default="paper_only")
    rationale: Mapped[str] = mapped_column(Text, nullable=False, default="")
    risk_verdict: Mapped[str] = mapped_column(String, nullable=False, default="PASS")  # PASS | BLOCK
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, index=True)


class ContentProjectRecord(Base):
    """AI Movie Reel & Content Studio draft record with explicit consent, copyright, and provenance metadata."""

    __tablename__ = "content_studio_projects"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    title: Mapped[str] = mapped_column(String, nullable=False)
    content_format: Mapped[str] = mapped_column(String, nullable=False, default="reel_short")
    language: Mapped[str] = mapped_column(String, nullable=False, default="en")  # en | te | te-en
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    consent_confirmed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    original_assets_only: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    no_voice_or_face_cloning: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    guardrail_status: Mapped[str] = mapped_column(String, nullable=False, default="approved_draft")
    guardrail_notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    storyboard_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    provenance_label: Mapped[str] = mapped_column(
        String,
        nullable=False,
        default="AI-assisted original draft — human review & manual publishing required",
    )
    status: Mapped[str] = mapped_column(String, nullable=False, default="draft", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, index=True)
