import uuid
from datetime import datetime
from sqlalchemy import Column, DateTime, String

from app.db.base import Base


class Device(Base):
    """Registered client or companion device identity for per-device auth & revocation."""

    __tablename__ = "devices"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    label = Column(String, nullable=False)
    device_type = Column(String, nullable=False, default="windows_agent")  # windows_agent | android | hud | api_client
    secret_salt = Column(String, nullable=False)
    secret_hash = Column(String, nullable=False)
    # Sealed HMAC signing material (never returned in API responses or logs)
    signing_key_sealed = Column(String, nullable=False)
    status = Column(String, nullable=False, default="active", index=True)  # active | revoked
    last_seen = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    revoked_at = Column(DateTime, nullable=True)

    def to_sanitized_dict(self) -> dict:
        """Returns safe public metadata without credentials or hashes."""
        return {
            "id": self.id,
            "label": self.label,
            "device_type": self.device_type,
            "status": self.status,
            "last_seen": self.last_seen.isoformat() if self.last_seen else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "revoked_at": self.revoked_at.isoformat() if self.revoked_at else None,
        }
