"""Authenticated WebSocket endpoint for Windows Agent & companion devices (Phase 3 / Ticket 13)."""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.core.logger import logger
from app.gateway.device_gateway import device_gateway
from app.safety.audit import audit_service
from app.safety.devices import device_registry

ws_router = APIRouter(tags=["RUDRA v2 Device Gateway"])


def _authenticate_ws_headers(websocket: WebSocket) -> tuple[bool, str, str]:
    """
    Authenticates WebSocket handshake using per-device HMAC-SHA256 signed headers
    or per-device bearer token. Rejects unauthenticated/revoked/expired/replayed clients.
    """
    headers = {k.lower(): v for k, v in websocket.headers.items()}
    device_id = (headers.get("x-device-id") or "").strip()
    if not device_id:
        return False, "", "Missing X-Device-Id header."

    sig = (headers.get("x-signature") or "").strip()
    if sig:
        ok, reason = device_registry.verify_signed_request(
            device_id=device_id,
            timestamp_str=(headers.get("x-timestamp") or "").strip(),
            nonce=(headers.get("x-nonce") or "").strip(),
            method="GET",
            path=websocket.url.path,
            body=b"",
            provided_signature=sig,
        )
        return ok, device_id, reason

    auth = (headers.get("authorization") or "").strip()
    token = ""
    if auth.lower().startswith("bearer "):
        token = auth[7:].strip()
    elif headers.get("x-rudra-token"):
        token = headers["x-rudra-token"].strip()

    if not token:
        return False, device_id, "Missing device signature or bearer token."

    ok, reason = device_registry.verify_device_token(device_id, token)
    return ok, device_id, reason


@ws_router.websocket("/ws/agent")
async def agent_websocket_endpoint(websocket: WebSocket):
    ok, device_id, reason = _authenticate_ws_headers(websocket)
    if not ok:
        code = 4401 if "Missing" in reason else 4403
        audit_service.record_event(
            tool_name="ws_agent_connect",
            risk_tier="R2",
            scope="devices:ws",
            decision="blocked",
            caller_id=f"device:{device_id}" if device_id else "anonymous",
            summary=f"Rejected WebSocket handshake: {reason}",
        )
        await websocket.close(code=code, reason=reason[:120])
        return

    await websocket.accept()
    loop = asyncio.get_running_loop()
    device_gateway.register_connection(device_id, websocket, loop)
    audit_service.record_event(
        tool_name="ws_agent_connect",
        risk_tier="R0",
        scope="devices:ws",
        decision="executed",
        caller_id=f"device:{device_id}",
        summary=f"Authenticated Windows agent connected (device={device_id[:8]})",
    )

    try:
        await websocket.send_json({"type": "welcome", "device_id": device_id, "status": "connected"})
        while True:
            msg = await websocket.receive_json()
            if not isinstance(msg, dict):
                continue
            msg_type = msg.get("type")
            if msg_type == "heartbeat":
                device_gateway.record_heartbeat(device_id, telemetry=msg.get("telemetry") or {})
                await websocket.send_json({"type": "heartbeat_ack", "ok": True})
            elif msg_type == "result":
                cmd_id = str(msg.get("id") or "")
                if cmd_id:
                    device_gateway.handle_result_frame(
                        cmd_id,
                        {
                            "success": bool(msg.get("success", False)),
                            "result": msg.get("result"),
                            "error": msg.get("error"),
                        },
                    )
            elif msg_type == "ping":
                await websocket.send_json({"type": "pong"})
    except WebSocketDisconnect:
        logger.info(f"Agent WebSocket disconnected cleanly: device={device_id[:8]}")
    except Exception as exc:
        logger.warning(f"Agent WebSocket error for device={device_id[:8]}: {exc}")
    finally:
        device_gateway.unregister_connection(device_id, websocket)
