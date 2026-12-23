"""Authenticated WebSocket DeviceGateway (Phase 3 / Ticket 13)."""
from __future__ import annotations

import asyncio
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from fastapi import WebSocket

from app.core.logger import logger
from app.safety.audit import audit_service


@dataclass
class ConnectedAgentSession:
    device_id: str
    websocket: WebSocket
    loop: asyncio.AbstractEventLoop
    connected_at: datetime = field(default_factory=datetime.utcnow)
    last_heartbeat_at: float = field(default_factory=time.time)
    telemetry: dict[str, Any] = field(default_factory=dict)


class DeviceGateway:
    """
    Manages authenticated persistent WebSocket sessions for paired Windows agents.
    Supports thread-safe command dispatch from sync FastAPI/orchestrator code into the
    agent's async WebSocket loop, with strict timeouts and cancellation frames.
    """

    HEARTBEAT_TTL_SECONDS = 60.0

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._sessions: dict[str, ConnectedAgentSession] = {}
        self._pending_events: dict[str, threading.Event] = {}
        self._pending_results: dict[str, dict[str, Any]] = {}

    def register_connection(
        self,
        device_id: str,
        websocket: WebSocket,
        loop: asyncio.AbstractEventLoop,
        telemetry: dict[str, Any] | None = None,
    ) -> None:
        with self._lock:
            self._sessions[device_id] = ConnectedAgentSession(
                device_id=device_id,
                websocket=websocket,
                loop=loop,
                last_heartbeat_at=time.time(),
                telemetry=dict(telemetry or {}),
            )
        logger.info(f"DeviceGateway: device '{device_id[:8]}' connected via authenticated WebSocket.")

    def unregister_connection(self, device_id: str, websocket: WebSocket | None = None) -> None:
        with self._lock:
            existing = self._sessions.get(device_id)
            if existing is None:
                return
            if websocket is not None and existing.websocket is not websocket:
                return
            self._sessions.pop(device_id, None)
        logger.info(f"DeviceGateway: device '{device_id[:8]}' disconnected.")

    def record_heartbeat(self, device_id: str, telemetry: dict[str, Any] | None = None) -> None:
        with self._lock:
            sess = self._sessions.get(device_id)
            if not sess:
                return
            sess.last_heartbeat_at = time.time()
            if telemetry:
                # Only retain safe sanitized telemetry keys
                safe_keys = ("hostname", "os", "desktop_session", "battery_percent", "power_plugged", "agent_version")
                for k in safe_keys:
                    if k in telemetry:
                        sess.telemetry[k] = telemetry[k]

    def is_device_online(self, device_id: str) -> bool:
        with self._lock:
            sess = self._sessions.get(device_id)
            if not sess:
                return False
            return (time.time() - sess.last_heartbeat_at) <= self.HEARTBEAT_TTL_SECONDS

    def get_first_online_device_id(self) -> str | None:
        now = time.time()
        with self._lock:
            for dev_id, sess in self._sessions.items():
                if (now - sess.last_heartbeat_at) <= self.HEARTBEAT_TTL_SECONDS:
                    return dev_id
        return None

    def get_device_runtime_status(self, device_id: str) -> dict[str, Any]:
        with self._lock:
            sess = self._sessions.get(device_id)
            if not sess:
                return {"online": False, "connected_via_ws": False, "telemetry": {}}
            age = round(time.time() - sess.last_heartbeat_at, 1)
            return {
                "online": age <= self.HEARTBEAT_TTL_SECONDS,
                "connected_via_ws": True,
                "last_heartbeat_seconds_ago": age,
                "telemetry": dict(sess.telemetry),
            }

    def handle_result_frame(self, cmd_id: str, result: dict[str, Any]) -> None:
        with self._lock:
            self._pending_results[cmd_id] = result
            ev = self._pending_events.get(cmd_id)
            if ev:
                ev.set()

    def dispatch_command(
        self,
        *,
        device_id: str,
        tool_name: str,
        arguments: dict[str, Any],
        timeout_seconds: float = 20.0,
        task_id: str | None = None,
        step_id: str | None = None,
    ) -> dict[str, Any]:
        """Dispatches a policy-approved command over the live authenticated WebSocket and awaits verified evidence."""
        with self._lock:
            sess = self._sessions.get(device_id)
            if not sess or (time.time() - sess.last_heartbeat_at) > self.HEARTBEAT_TTL_SECONDS:
                return {
                    "success": False,
                    "offline": True,
                    "error": f"Target device '{device_id}' is currently offline. No command was executed.",
                }
            cmd_id = uuid.uuid4().hex[:12]
            ev = threading.Event()
            self._pending_events[cmd_id] = ev
            ws = sess.websocket
            loop = sess.loop

        frame = {
            "type": "command",
            "id": cmd_id,
            "task_id": task_id,
            "step_id": step_id,
            "tool": tool_name,
            "arguments": arguments or {},
            "timeout_seconds": timeout_seconds,
        }

        try:
            send_fut = asyncio.run_coroutine_threadsafe(ws.send_json(frame), loop)
            send_fut.result(timeout=5.0)
        except Exception as exc:
            with self._lock:
                self._pending_events.pop(cmd_id, None)
                self._pending_results.pop(cmd_id, None)
            return {
                "success": False,
                "offline": True,
                "error": f"Failed to send command to device '{device_id}': {exc}",
            }

        completed = ev.wait(timeout=max(1.0, timeout_seconds))
        with self._lock:
            self._pending_events.pop(cmd_id, None)
            result = self._pending_results.pop(cmd_id, None)

        if not completed or result is None:
            # Send best-effort cancel frame so agent aborts any lingering work
            self.send_cancel(device_id=device_id, cmd_id=cmd_id, reason="Command timed out on server")
            return {
                "success": False,
                "error": f"Timed out waiting for device '{device_id}' to complete '{tool_name}'.",
            }

        ok = bool(result.get("success", False))
        return {
            "success": ok,
            "result": result.get("result"),
            "error": result.get("error"),
            "device_id": device_id,
            "cmd_id": cmd_id,
        }

    def send_cancel(self, *, device_id: str, cmd_id: str, reason: str = "Cancelled") -> bool:
        with self._lock:
            sess = self._sessions.get(device_id)
            if not sess:
                return False
            ws = sess.websocket
            loop = sess.loop
        try:
            fut = asyncio.run_coroutine_threadsafe(
                ws.send_json({"type": "cancel", "id": cmd_id, "reason": reason}),
                loop,
            )
            fut.result(timeout=3.0)
            audit_service.record_event(
                tool_name="device_gateway",
                risk_tier="R0",
                scope="devices:cancel",
                decision="cancelled",
                caller_id=f"device:{device_id}",
                summary=f"Sent cancel frame for cmd={cmd_id}: {reason}",
            )
            return True
        except Exception:
            return False


device_gateway = DeviceGateway()
