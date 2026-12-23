"""Central FastAPI authentication & authorization dependency (Phase 0 / Ticket 04)."""
from __future__ import annotations

import hmac
import os

from fastapi import Header, HTTPException, Request

from app.core.config import settings
from app.safety.devices import device_registry


def _extract_bearer(authorization: str | None) -> str | None:
    if not authorization:
        return None
    parts = authorization.strip().split(None, 1)
    if len(parts) == 2 and parts[0].lower() == "bearer":
        return parts[1].strip()
    return None


def _get_configured_api_tokens() -> list[str]:
    """
    Returns explicitly configured static API/bridge tokens.
    Security rule (Blueprint Section 5 / Ticket 06): NEVER derives a secret from TELEGRAM_BOT_TOKEN.
    """
    candidates = [
        settings.RUDRA_API_TOKEN,
        os.environ.get("RUDRA_API_TOKEN"),
        settings.LAPTOP_BRIDGE_SECRET,
        os.environ.get("LAPTOP_BRIDGE_SECRET"),
    ]
    return [c.strip() for c in candidates if c and c.strip()]


async def require_auth(
    request: Request,
    authorization: str | None = Header(default=None),
    x_rudra_token: str | None = Header(default=None),
    x_bridge_secret: str | None = Header(default=None),
    x_device_id: str | None = Header(default=None),
    x_timestamp: str | None = Header(default=None),
    x_nonce: str | None = Header(default=None),
    x_signature: str | None = Header(default=None),
) -> str:
    """
    Central auth dependency applied to all sensitive routers in `app.factory.create_app`.
    Supports:
    1. Per-device HMAC-SHA256 signed requests (X-Device-Id + X-Timestamp + X-Nonce + X-Signature)
    2. Per-device bearer/header tokens (X-Device-Id + Bearer/X-Rudra-Token)
    3. Explicitly configured RUDRA_API_TOKEN or LAPTOP_BRIDGE_SECRET (no Telegram fallback)
    """
    if not settings.RUDRA_REQUIRE_AUTH and os.environ.get("RUDRA_REQUIRE_AUTH", "").lower() != "true":
        request.state.caller_id = "local-unauthenticated"
        request.state.auth_method = "disabled"
        return "local-unauthenticated"

    # 1. Per-device signed request (highest trust — replay & expiry protected)
    if x_device_id and x_signature:
        body = await request.body()
        ok, reason = device_registry.verify_signed_request(
            device_id=x_device_id,
            timestamp_str=x_timestamp or "",
            nonce=x_nonce or "",
            method=request.method,
            path=request.url.path,
            body=body,
            provided_signature=x_signature,
        )
        if not ok:
            raise HTTPException(status_code=403, detail=f"Device authentication failed: {reason}")
        request.state.caller_id = f"device:{x_device_id}"
        request.state.auth_method = "device_hmac"
        return request.state.caller_id

    bearer = _extract_bearer(authorization)
    # Prioritize explicit X-Rudra-Token / X-Bridge-Secret before Authorization: Bearer so
    # Private Hugging Face Spaces (which require Authorization: Bearer <hf_token> at the proxy)
    # can simultaneously authenticate to RUDRA via X-Rudra-Token without colliding.
    presented_token = (
        (x_rudra_token.strip() if x_rudra_token else None)
        or (x_bridge_secret.strip() if x_bridge_secret else None)
        or bearer
    )

    if not presented_token:
        raise HTTPException(
            status_code=401,
            detail="Authentication required. Provide Bearer token, X-Rudra-Token, or signed device headers.",
        )

    # 2. Per-device token auth
    if x_device_id:
        ok, reason = device_registry.verify_device_token(x_device_id, presented_token)
        if not ok:
            raise HTTPException(status_code=403, detail=f"Device token rejected: {reason}")
        request.state.caller_id = f"device:{x_device_id}"
        request.state.auth_method = "device_token"
        return request.state.caller_id

    # 3. Configured API / bridge token
    valid_tokens = _get_configured_api_tokens()
    if not valid_tokens:
        raise HTTPException(
            status_code=401,
            detail="Server authentication is enabled but no RUDRA_API_TOKEN or paired device is configured.",
        )

    for expected in valid_tokens:
        if hmac.compare_digest(expected, presented_token):
            request.state.caller_id = "api:token"
            request.state.auth_method = "static_token"
            return request.state.caller_id

    raise HTTPException(status_code=403, detail="Invalid authentication credentials.")
