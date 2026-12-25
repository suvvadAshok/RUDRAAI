"""Encrypted Credential Vault using Windows DPAPI or authenticated envelope encryption (Sprint 1 / ADR-003).

Security invariants:
- Raw tokens/secrets are NEVER stored in plaintext in SQLite, logs, prompts, or API responses.
- Encryption master key (when using envelope fallback on Linux/CI) is stored separately from SQLite.
- Agents/planners only ever receive opaque `cred_<hex>` handles resolved strictly inside ExecutionBroker.
"""
from __future__ import annotations

import base64
import ctypes
import hashlib
import hmac
import json
import os
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from app.core.config import BACKEND_DIR
from app.db.models.capability import CredentialReferenceRecord
from app.db.session import SessionLocal
from app.safety.audit import audit_service

DEFAULT_VAULT_KEY_PATH = BACKEND_DIR / "data" / "vault" / "master.key"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _keystream(master_key: bytes, nonce: bytes, length: int) -> bytes:
    out = bytearray()
    counter = 0
    while len(out) < length:
        block = hashlib.sha256(master_key + nonce + counter.to_bytes(4, "big")).digest()
        out.extend(block)
        counter += 1
    return bytes(out[:length])


def _envelope_encrypt(plaintext: bytes, master_key: bytes) -> bytes:
    nonce = secrets.token_bytes(16)
    stream = _keystream(master_key, nonce, len(plaintext))
    ct = bytes(a ^ b for a, b in zip(plaintext, stream, strict=True))
    tag = hmac.new(master_key, b"rudra-vault-v1:" + nonce + ct, hashlib.sha256).digest()
    return nonce + tag + ct


def _envelope_decrypt(blob: bytes, master_key: bytes) -> bytes:
    if len(blob) < 48:
        raise ValueError("Corrupted encrypted vault blob.")
    nonce = blob[:16]
    tag = blob[16:48]
    ct = blob[48:]
    expected = hmac.new(master_key, b"rudra-vault-v1:" + nonce + ct, hashlib.sha256).digest()
    if not hmac.compare_digest(tag, expected):
        raise ValueError("Vault authentication tag verification failed.")
    stream = _keystream(master_key, nonce, len(ct))
    return bytes(a ^ b for a, b in zip(ct, stream, strict=True))


def _dpapi_protect(plaintext: bytes) -> bytes:
    """Protects bytes with Windows DPAPI (current user scope)."""

    class DATA_BLOB(ctypes.Structure):
        _fields_ = [("cbData", ctypes.c_uint32), ("pbData", ctypes.POINTER(ctypes.c_char))]

    crypt32 = ctypes.windll.crypt32  # type: ignore[attr-defined]
    kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]

    buf = ctypes.create_string_buffer(plaintext, len(plaintext))
    in_blob = DATA_BLOB(len(plaintext), buf)
    out_blob = DATA_BLOB()
    if not crypt32.CryptProtectData(ctypes.byref(in_blob), None, None, None, None, 0, ctypes.byref(out_blob)):
        raise OSError("Windows DPAPI CryptProtectData failed.")
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        kernel32.LocalFree(out_blob.pbData)


def _dpapi_unprotect(blob: bytes) -> bytes:
    class DATA_BLOB(ctypes.Structure):
        _fields_ = [("cbData", ctypes.c_uint32), ("pbData", ctypes.POINTER(ctypes.c_char))]

    crypt32 = ctypes.windll.crypt32  # type: ignore[attr-defined]
    kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]

    buf = ctypes.create_string_buffer(blob, len(blob))
    in_blob = DATA_BLOB(len(blob), buf)
    out_blob = DATA_BLOB()
    if not crypt32.CryptUnprotectData(ctypes.byref(in_blob), None, None, None, None, 0, ctypes.byref(out_blob)):
        raise OSError("Windows DPAPI CryptUnprotectData failed.")
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        kernel32.LocalFree(out_blob.pbData)


class EncryptedCredentialVault:
    """Stores encrypted provider credentials and exposes only opaque handles outside the broker."""

    def __init__(self, key_path: Path | None = None) -> None:
        self._key_path = key_path or DEFAULT_VAULT_KEY_PATH

    def _get_or_create_master_key(self) -> bytes:
        env_key = os.environ.get("RUDRA_VAULT_MASTER_KEY", "").strip()
        if env_key:
            return hashlib.sha256(env_key.encode("utf-8")).digest()
        if self._key_path.exists():
            raw = self._key_path.read_bytes().strip()
            if len(raw) >= 32:
                return raw[:32]
        self._key_path.parent.mkdir(parents=True, exist_ok=True)
        new_key = secrets.token_bytes(32)
        self._key_path.write_bytes(new_key)
        if os.name != "nt":
            os.chmod(self._key_path, 0o600)
        return new_key

    def _encrypt(self, payload: dict[str, Any]) -> tuple[str, str]:
        raw_bytes = json.dumps(payload, sort_keys=True).encode("utf-8")
        use_dpapi = os.name == "nt" and os.environ.get("RUDRA_VAULT_FORCE_ENVELOPE", "").lower() != "true"
        if use_dpapi:
            try:
                ct = _dpapi_protect(raw_bytes)
                return "windows_dpapi", base64.b64encode(ct).decode("ascii")
            except Exception:
                pass
        key = self._get_or_create_master_key()
        ct = _envelope_encrypt(raw_bytes, key)
        return "envelope_hmac_v1", base64.b64encode(ct).decode("ascii")

    def _decrypt(self, scheme: str, ciphertext_b64: str) -> dict[str, Any]:
        blob = base64.b64decode(ciphertext_b64.encode("ascii"))
        if scheme == "windows_dpapi":
            raw = _dpapi_unprotect(blob)
        elif scheme == "envelope_hmac_v1":
            raw = _envelope_decrypt(blob, self._get_or_create_master_key())
        else:
            raise ValueError(f"Unsupported vault encryption scheme: {scheme}")
        return dict(json.loads(raw.decode("utf-8")))

    def store_secret(
        self,
        *,
        provider: str,
        account_id: str,
        secret_payload: dict[str, Any],
        scopes: list[str] | None = None,
        ttl_seconds: int | None = None,
        caller_id: str = "api",
    ) -> dict[str, Any]:
        handle = f"cred_{uuid.uuid4().hex[:16]}"
        scheme, ct_b64 = self._encrypt(secret_payload)
        expires_at = (_utcnow() + timedelta(seconds=ttl_seconds)) if ttl_seconds else None
        clean_scopes = sorted({s.strip() for s in (scopes or []) if s and s.strip() and "*" not in s})

        with SessionLocal() as db:
            rec = CredentialReferenceRecord(
                handle=handle,
                provider=provider.strip().lower(),
                account_id=account_id.strip(),
                scopes_json=json.dumps(clean_scopes),
                encryption_scheme=scheme,
                ciphertext_b64=ct_b64,
                expires_at=expires_at,
                revoked=False,
            )
            db.add(rec)
            db.commit()

        audit_service.record_event(
            tool_name=f"vault.store:{provider}",
            risk_tier="R2",
            scope="vault:write",
            decision="stored",
            caller_id=caller_id,
            summary=f"Stored encrypted credential handle={handle} for provider={provider} account={account_id} ({scheme}).",
        )
        return {
            "handle": handle,
            "provider": provider.strip().lower(),
            "account_id": account_id.strip(),
            "scopes": clean_scopes,
            "encryption_scheme": scheme,
            "expires_at": expires_at.isoformat() if expires_at else None,
            "revoked": False,
        }

    def resolve_secret(
        self,
        handle: str,
        *,
        expected_provider: str | None = None,
        expected_account: str | None = None,
    ) -> dict[str, Any]:
        """Broker-only secret resolution enforcing provider/account isolation, expiry, and revocation."""
        with SessionLocal() as db:
            rec = db.get(CredentialReferenceRecord, handle)
            if rec is None:
                raise KeyError(f"Credential handle '{handle}' not found.")
            if rec.revoked:
                raise PermissionError(f"Credential handle '{handle}' has been revoked.")
            if rec.expires_at and rec.expires_at < _utcnow():
                raise PermissionError(f"Credential handle '{handle}' has expired.")
            if expected_provider and rec.provider != expected_provider.strip().lower():
                raise PermissionError("Credential provider isolation violation.")
            if expected_account and rec.account_id != expected_account.strip():
                raise PermissionError("Credential account isolation violation.")
            return self._decrypt(rec.encryption_scheme, rec.ciphertext_b64)

    def revoke_handle(self, handle: str, *, caller_id: str = "api") -> bool:
        with SessionLocal() as db:
            rec = db.get(CredentialReferenceRecord, handle)
            if rec is None:
                return False
            rec.revoked = True
            rec.ciphertext_b64 = ""  # Wipe ciphertext upon revocation
            rec.rotated_at = _utcnow()
            provider = rec.provider
            db.commit()

        audit_service.record_event(
            tool_name=f"vault.revoke:{provider}",
            risk_tier="R2",
            scope="vault:revoke",
            decision="revoked",
            caller_id=caller_id,
            summary=f"Revoked and wiped encrypted credential handle={handle}.",
        )
        return True

    def list_references(self, provider: str | None = None) -> list[dict[str, Any]]:
        """Returns safe credential metadata only — NEVER returns ciphertext or plaintext."""
        with SessionLocal() as db:
            q = db.query(CredentialReferenceRecord)
            if provider:
                q = q.filter(CredentialReferenceRecord.provider == provider.strip().lower())
            rows = q.order_by(CredentialReferenceRecord.created_at.desc()).all()
            return [
                {
                    "handle": r.handle,
                    "provider": r.provider,
                    "account_id": r.account_id,
                    "scopes": json.loads(r.scopes_json or "[]"),
                    "encryption_scheme": r.encryption_scheme,
                    "expires_at": r.expires_at.isoformat() if r.expires_at else None,
                    "revoked": bool(r.revoked),
                    "created_at": r.created_at.isoformat(),
                }
                for r in rows
            ]


credential_vault = EncryptedCredentialVault()
