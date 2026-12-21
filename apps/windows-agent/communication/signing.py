"""Canonical HMAC-SHA256 request & WebSocket handshake signer for Windows Agent."""
from __future__ import annotations

import hashlib
import hmac
import secrets
import time


def build_signed_headers(
    *,
    device_id: str,
    device_secret: str,
    method: str,
    path: str,
    body: bytes = b"",
    timestamp: str | None = None,
    nonce: str | None = None,
) -> dict[str, str]:
    ts = timestamp if timestamp is not None else str(int(time.time()))
    nc = nonce if nonce is not None else secrets.token_hex(12)
    body_hash = hashlib.sha256(body or b"").hexdigest()
    canonical = f"{ts}.{nc}.{method.upper()}.{path}.{body_hash}".encode("utf-8")
    sig = hmac.new(device_secret.encode("utf-8"), canonical, hashlib.sha256).hexdigest()
    return {
        "X-Device-Id": device_id,
        "X-Timestamp": ts,
        "X-Nonce": nc,
        "X-Signature": sig,
    }
