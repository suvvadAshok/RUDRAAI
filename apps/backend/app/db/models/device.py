from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import DateTime, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Device(Base):
    """Registered client or companion device identity for per-device auth & revocation."""

    __tablename__ = "devices"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    label: Mapped[str] = mapped_column(String, nullable=False)
    device_type: Mapped[str] = mapped_column(
        String, nullable=False, default="windows_agent"
    )  # windows_agent | android | hud | api_client
    secret_salt: Mapped[str] = mapped_column(String, nullable=False)
    secret_hash: Mapped[str] = mapped_column(String, nullable=False)
    # Sealed HMAC signing material (never returned in API responses or logs)
    signing_key_sealed: Mapped[str] = mapped_column(String, nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False, default="active", index=True)  # active | revoked
    last_seen: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime | None] = mapped_column(DateTime, default=_utcnow)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    def to_sanitized_dict(self) -> dict[str, str | None]:
        """Returns safe public metadata without credentials or hashes."""
        return {
            "id": self.id,
            "label": self.label,
            "device_type": self.device_type,
            "status": self.status,
            "last_seen": self.last_seen.isoformat() if self.last_seen is not None else None,
            "created_at": self.created_at.isoformat() if self.created_at is not None else None,
            "revoked_at": self.revoked_at.isoformat() if self.revoked_at is not None else None,
        }
