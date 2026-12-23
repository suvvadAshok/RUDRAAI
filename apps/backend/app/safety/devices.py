"""Per-device identity, pairing, HMAC-SHA256 signed request verification, replay protection, and revocation."""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
import threading
import time
from datetime import datetime, timezone
from typing import Any

from app.core.config import settings
from app.db.models.device import Device
from app.db.session import SessionLocal


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _derive_seal_key() -> bytes:
    """Derives an in-process sealing key for resting device HMAC material."""
    seed = (
        settings.RUDRA_API_TOKEN
        or settings.LAPTOP_BRIDGE_SECRET
        or os.environ.get("RUDRA_SEAL_KEY")
        or f"rudra-local-seal:{settings.DATABASE_URL}"
    )
    return hashlib.sha256(seed.encode("utf-8")).digest()


def _seal_secret(raw_secret: str) -> str:
    """XOR-stream + HMAC authenticated sealing so device secrets are not stored in plaintext in SQLite."""
    key = _derive_seal_key()
    nonce = secrets.token_bytes(16)
    plain = raw_secret.encode("utf-8")
    stream = hashlib.sha256(key + nonce).digest()
    while len(stream) < len(plain):
        stream += hashlib.sha256(stream + nonce).digest()
    cipher = bytes(a ^ b for a, b in zip(plain, stream[: len(plain)], strict=True))
    tag = hmac.new(key, nonce + cipher, hashlib.sha256).digest()[:16]
    return base64.urlsafe_b64encode(nonce + tag + cipher).decode("ascii")


def _unseal_secret(sealed: str) -> str | None:
    try:
        key = _derive_seal_key()
        blob = base64.urlsafe_b64decode(sealed.encode("ascii"))
        nonce, tag, cipher = blob[:16], blob[16:32], blob[32:]
        expected_tag = hmac.new(key, nonce + cipher, hashlib.sha256).digest()[:16]
        if not hmac.compare_digest(tag, expected_tag):
            return None
        stream = hashlib.sha256(key + nonce).digest()
        while len(stream) < len(cipher):
            stream += hashlib.sha256(stream + nonce).digest()
        plain = bytes(a ^ b for a, b in zip(cipher, stream[: len(cipher)], strict=True))
        return plain.decode("utf-8")
    except Exception:
        return None


def _hash_secret(raw_secret: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", raw_secret.encode("utf-8"), salt.encode("utf-8"), 100_000).hex()


def compute_request_signature(
    *,
    device_secret: str,
    timestamp: str,
    nonce: str,
    method: str,
    path: str,
    body: bytes = b"",
) -> str:
    """Computes canonical HMAC-SHA256 signature for device-authenticated requests."""
    body_hash = hashlib.sha256(body or b"").hexdigest()
    canonical = f"{timestamp}.{nonce}.{method.upper()}.{path}.{body_hash}".encode()
    return hmac.new(device_secret.encode("utf-8"), canonical, hashlib.sha256).hexdigest()


class DeviceRegistryService:
    """Manages trusted device identities, one-time secret issuance, replay-protected signing, and revocation."""

    def __init__(self) -> None:
        self._nonce_lock = threading.Lock()
        self._seen_nonces: dict[str, float] = {}

    def _prune_and_record_nonce(self, device_id: str, nonce: str, ttl_seconds: int) -> bool:
        """Returns True if nonce is fresh and recorded; False if replayed."""
        now = time.time()
        key = f"{device_id}:{nonce}"
        with self._nonce_lock:
            expired = [k for k, exp in self._seen_nonces.items() if exp <= now]
            for k in expired:
                self._seen_nonces.pop(k, None)
            if key in self._seen_nonces:
                return False
            self._seen_nonces[key] = now + ttl_seconds
            return True

    def register_device(self, label: str, device_type: str = "windows_agent") -> dict[str, Any]:
        """Creates a new paired device and returns its one-time secret (never retrievable again)."""
        raw_secret = secrets.token_urlsafe(32)
        salt = secrets.token_hex(16)
        secret_hash = _hash_secret(raw_secret, salt)
        sealed = _seal_secret(raw_secret)

        with SessionLocal() as db:
            device = Device(
                label=label.strip() or "Unnamed Device",
                device_type=device_type.strip() or "windows_agent",
                secret_salt=salt,
                secret_hash=secret_hash,
                signing_key_sealed=sealed,
                status="active",
                last_seen=_utcnow(),
            )
            db.add(device)
            db.commit()
            db.refresh(device)
            sanitized = device.to_sanitized_dict()

        return {
            "device": sanitized,
            "device_secret": raw_secret,
        }

    def list_devices(self) -> list[dict[str, Any]]:
        with SessionLocal() as db:
            devices = db.query(Device).order_by(Device.created_at.desc()).all()
            return [d.to_sanitized_dict() for d in devices]

    def revoke_device(self, device_id: str) -> bool:
        with SessionLocal() as db:
            device = db.query(Device).filter(Device.id == device_id).first()
            if not device:
                return False
            device.status = "revoked"
            device.revoked_at = _utcnow()
            db.commit()
            return True

    def verify_device_token(self, device_id: str, provided_secret: str) -> tuple[bool, str]:
        if not device_id or not provided_secret:
            return False, "Missing device credentials."
        with SessionLocal() as db:
            device = db.query(Device).filter(Device.id == device_id).first()
            if not device:
                return False, "Unknown device."
            if device.status != "active":
                return False, "Device credential has been revoked."
            computed = _hash_secret(provided_secret.strip(), device.secret_salt)
            if not hmac.compare_digest(computed, device.secret_hash):
                return False, "Invalid device secret."
            device.last_seen = _utcnow()
            db.commit()
            return True, "ok"

    def verify_signed_request(
        self,
        *,
        device_id: str,
        timestamp_str: str,
        nonce: str,
        method: str,
        path: str,
        body: bytes,
        provided_signature: str,
    ) -> tuple[bool, str]:
        if not (device_id and timestamp_str and nonce and provided_signature):
            return False, "Incomplete signed request headers."

        try:
            ts = float(timestamp_str)
        except ValueError:
            return False, "Invalid request timestamp."

        ttl = max(10, int(settings.RUDRA_BRIDGE_SIGNATURE_TTL_SECONDS))
        if abs(time.time() - ts) > ttl:
            return False, "Request signature expired."

        with SessionLocal() as db:
            device = db.query(Device).filter(Device.id == device_id).first()
            if not device:
                return False, "Unknown device."
            if device.status != "active":
                return False, "Device has been revoked."

            raw_secret = _unseal_secret(device.signing_key_sealed)
            if not raw_secret:
                return False, "Device signing key unavailable."

            expected = compute_request_signature(
                device_secret=raw_secret,
                timestamp=timestamp_str,
                nonce=nonce,
                method=method,
                path=path,
                body=body,
            )
            if not hmac.compare_digest(expected, provided_signature.strip()):
                return False, "Invalid request signature."

            if not self._prune_and_record_nonce(device_id, nonce, ttl * 2):
                return False, "Replayed request nonce detected."

            device.last_seen = _utcnow()
            db.commit()
            return True, "ok"


device_registry = DeviceRegistryService()
