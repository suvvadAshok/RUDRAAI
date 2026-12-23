"""Per-integration kill switches, scoped MCP server registry, and sliding-window rate limits (Phase 8)."""
from __future__ import annotations

import os
import re
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse

from app.core.config import settings
from app.safety.audit import audit_service

_SHELL_META_RE = re.compile(r"[;&|`$><\r\n]")
_VALID_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,48}$")
_RISK_ORDER = {"R0": 0, "R1": 1, "R2": 2, "R3": 3}

# Built-in tools governed by per-integration kill switches
TOOL_TO_INTEGRATION: dict[str, str] = {
    "check_unread_emails": "gmail",
    "get_inbox_summary": "gmail",
    "set_alarm": "organizer",
    "list_alarms": "organizer",
    "delete_alarm": "organizer",
    "add_schedule_item": "organizer",
    "get_today_schedule": "organizer",
    "complete_schedule_item": "organizer",
    "save_and_organize_idea": "organizer",
    "list_ideas": "organizer",
    "learn_topic_with_buddy": "organizer",
    "queue_night_shift_task": "organizer",
    "get_night_shift_reports": "organizer",
}


def risk_level_order(tier: str) -> int:
    return _RISK_ORDER.get(tier.upper(), 3)


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name, "").strip().lower()
    if raw in ("true", "1", "yes"):
        return True
    if raw in ("false", "0", "no"):
        return False
    return default


@dataclass
class IntegrationSpec:
    integration_id: str
    display_name: str
    kind: str  # builtin | mcp_server | mcp_client
    enabled: bool
    allowed_scopes: list[str] = field(default_factory=list)
    allowed_tools: list[str] = field(default_factory=list)
    max_risk_tier: str = "R1"
    rate_limit_per_minute: int = 30
    transport: str = "in_process"  # in_process | stdio | http
    endpoint: str | None = None
    sandbox_mode: str = "in_process_policy_gated"
    description: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "integration_id": self.integration_id,
            "display_name": self.display_name,
            "kind": self.kind,
            "enabled": self.enabled,
            "allowed_scopes": list(self.allowed_scopes),
            "allowed_tools": list(self.allowed_tools),
            "max_risk_tier": self.max_risk_tier,
            "rate_limit_per_minute": self.rate_limit_per_minute,
            "transport": self.transport,
            "endpoint": self.endpoint,
            "sandbox_mode": self.sandbox_mode,
            "description": self.description,
        }


class IntegrationRegistry:
    """
    Central registry for built-in integrations (Gmail, Telegram, Organizer) and scoped MCP servers.
    Enforces per-integration kill switches, allowlisted tools/transports, and per-minute rate limits.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._overrides: dict[str, bool] = {}
        self._mcp_clients: dict[str, IntegrationSpec] = {}
        self._rate_buckets: dict[str, deque[float]] = {}

    def _default_builtins(self) -> dict[str, IntegrationSpec]:
        mcp_enabled = _env_bool("MCP_SERVER_ENABLED", bool(settings.MCP_SERVER_ENABLED))
        mcp_max_risk = (os.environ.get("MCP_MAX_RISK_TIER") or settings.MCP_MAX_RISK_TIER or "R1").upper()
        if mcp_max_risk not in ("R0", "R1", "R2"):
            mcp_max_risk = "R1"
        mcp_rpm = int(os.environ.get("MCP_RATE_LIMIT_PER_MINUTE") or settings.MCP_RATE_LIMIT_PER_MINUTE or 30)

        gmail_enabled = _env_bool("INTEGRATION_GMAIL_ENABLED", bool(settings.INTEGRATION_GMAIL_ENABLED))
        organizer_enabled = _env_bool("INTEGRATION_ORGANIZER_ENABLED", bool(settings.INTEGRATION_ORGANIZER_ENABLED))
        telegram_enabled = _env_bool("ENABLE_TELEGRAM", bool(settings.ENABLE_TELEGRAM))

        builtins = {
            "organizer": IntegrationSpec(
                integration_id="organizer",
                display_name="Organizer (Alarms, Schedule, Ideas, Study)",
                kind="builtin",
                enabled=organizer_enabled,
                allowed_scopes=["organizer:read", "organizer:write"],
                allowed_tools=sorted(k for k, v in TOOL_TO_INTEGRATION.items() if v == "organizer"),
                max_risk_tier="R1",
                rate_limit_per_minute=60,
                transport="in_process",
                sandbox_mode="in_process_policy_gated",
                description="Local personal organizer backed by SQLite.",
            ),
            "gmail": IntegrationSpec(
                integration_id="gmail",
                display_name="Gmail Read-Only IMAP Integration",
                kind="builtin",
                enabled=gmail_enabled,
                allowed_scopes=["email:read"],
                allowed_tools=["check_unread_emails", "get_inbox_summary"],
                max_risk_tier="R2",
                rate_limit_per_minute=20,
                transport="in_process",
                sandbox_mode="read_only_imap",
                description="Read-only IMAP inbox access; never sends email autonomously.",
            ),
            "telegram": IntegrationSpec(
                integration_id="telegram",
                display_name="Telegram Bot Integration",
                kind="builtin",
                enabled=telegram_enabled,
                allowed_scopes=["telegram:read", "telegram:send"],
                allowed_tools=[],
                max_risk_tier="R2",
                rate_limit_per_minute=20,
                transport="in_process",
                sandbox_mode="in_process_policy_gated",
                description="Opt-in Telegram bot notifications and remote chat bridge.",
            ),
            "mcp_server": IntegrationSpec(
                integration_id="mcp_server",
                display_name="RUDRA Scoped MCP Server",
                kind="mcp_server",
                enabled=mcp_enabled,
                allowed_scopes=[
                    "system:read",
                    "wellness:read",
                    "apps:read",
                    "memory:read",
                    "organizer:read",
                    "organizer:write",
                    "news:read",
                    "briefing:read",
                ],
                allowed_tools=[],
                max_risk_tier=mcp_max_risk,
                rate_limit_per_minute=mcp_rpm,
                transport="http",
                endpoint="/api/v2/mcp/rpc",
                sandbox_mode="policy_gated_jsonrpc",
                description="Scoped JSON-RPC 2.0 MCP server; never exposes R3 tools.",
            ),
        }

        for integ_id, spec in builtins.items():
            if integ_id in self._overrides:
                spec.enabled = self._overrides[integ_id]
        return builtins

    def list_integrations(self) -> list[IntegrationSpec]:
        with self._lock:
            combined = self._default_builtins()
            for server_id, spec in self._mcp_clients.items():
                copied = IntegrationSpec(**spec.to_dict())
                if server_id in self._overrides:
                    copied.enabled = self._overrides[server_id]
                combined[server_id] = copied
            return sorted(combined.values(), key=lambda s: (s.kind, s.integration_id))

    def get_integration(self, integration_id: str) -> IntegrationSpec | None:
        for spec in self.list_integrations():
            if spec.integration_id == integration_id:
                return spec
        return None

    def set_enabled(
        self,
        integration_id: str,
        enabled: bool,
        *,
        caller_id: str = "api",
        reason: str = "",
    ) -> IntegrationSpec:
        spec = self.get_integration(integration_id)
        if spec is None:
            raise KeyError(f"Integration '{integration_id}' not found.")

        with self._lock:
            self._overrides[integration_id] = bool(enabled)
            if integration_id in self._mcp_clients:
                self._mcp_clients[integration_id].enabled = bool(enabled)

        updated = self.get_integration(integration_id)
        assert updated is not None
        audit_service.record_event(
            tool_name=f"integration_toggle:{integration_id}",
            risk_tier="R2",
            scope="integrations:admin",
            decision="enabled" if enabled else "disabled",
            caller_id=caller_id,
            summary=f"Kill switch set enabled={enabled} for '{integration_id}'. {reason}".strip(),
        )
        return updated

    def register_mcp_client(
        self,
        *,
        server_id: str,
        display_name: str,
        transport: str,
        endpoint: str,
        allowed_tools: list[str],
        allowed_scopes: list[str] | None = None,
        max_risk_tier: str = "R1",
        rate_limit_per_minute: int = 20,
        enabled: bool = False,
        description: str = "",
        caller_id: str = "api",
    ) -> IntegrationSpec:
        clean_id = server_id.strip().lower()
        if not _VALID_ID_RE.match(clean_id):
            raise ValueError("server_id must be 2-49 lowercase alphanumeric, dash, or underscore chars.")
        if clean_id in ("organizer", "gmail", "telegram", "mcp_server"):
            raise ValueError(f"server_id '{clean_id}' is reserved for a built-in integration.")

        clean_transport = transport.strip().lower()
        if clean_transport not in ("stdio", "http"):
            raise ValueError("transport must be 'stdio' or 'http'.")

        clean_endpoint = endpoint.strip()
        if not clean_endpoint:
            raise ValueError("endpoint is required.")
        if clean_transport == "stdio":
            if _SHELL_META_RE.search(clean_endpoint):
                raise ValueError("stdio command must not contain shell metacharacters.")
        else:
            parsed = urlparse(clean_endpoint)
            is_local = parsed.hostname in ("127.0.0.1", "localhost")
            if parsed.scheme not in ("https", "http") or (parsed.scheme == "http" and not is_local):
                raise ValueError("http MCP endpoint must use https:// or localhost/127.0.0.1.")

        clean_tools = [t.strip() for t in allowed_tools if t and t.strip()]
        if not clean_tools:
            raise ValueError("allowed_tools must declare at least one explicit tool name.")
        if any("*" in t for t in clean_tools):
            raise ValueError("Wildcard '*' tool allowlists are prohibited by policy.")

        tier = max_risk_tier.upper()
        if tier not in ("R0", "R1", "R2"):
            raise ValueError("External MCP server max_risk_tier cannot exceed R2 (R3 is prohibited).")

        spec = IntegrationSpec(
            integration_id=clean_id,
            display_name=display_name.strip() or clean_id,
            kind="mcp_client",
            enabled=bool(enabled),
            allowed_scopes=list(allowed_scopes or [f"mcp:{clean_id}:invoke"]),
            allowed_tools=sorted(set(clean_tools)),
            max_risk_tier=tier,
            rate_limit_per_minute=max(1, min(int(rate_limit_per_minute), 120)),
            transport=clean_transport,
            endpoint=clean_endpoint,
            sandbox_mode=f"{clean_transport}_allowlisted",
            description=description.strip(),
        )
        with self._lock:
            self._mcp_clients[clean_id] = spec
            self._overrides[clean_id] = bool(enabled)

        audit_service.record_event(
            tool_name=f"mcp_register:{clean_id}",
            risk_tier="R2",
            scope="mcp:admin",
            decision="registered",
            caller_id=caller_id,
            summary=(
                f"Registered scoped MCP client '{clean_id}' ({clean_transport}, "
                f"max_risk={tier}, enabled={enabled}, tools={len(spec.allowed_tools)})."
            ),
        )
        return spec

    def check_tool_allowed(self, tool_name: str) -> tuple[bool, str | None, str]:
        integration_id = TOOL_TO_INTEGRATION.get(tool_name)
        if not integration_id:
            return True, None, "ok"
        spec = self.get_integration(integration_id)
        if spec is None or spec.enabled:
            return True, integration_id, "ok"
        return (
            False,
            integration_id,
            f"Integration '{integration_id}' is disabled by kill switch; tool '{tool_name}' is blocked.",
        )

    def check_rate_limit(self, integration_id: str) -> tuple[bool, str]:
        spec = self.get_integration(integration_id)
        if spec is None:
            return False, f"Unknown integration '{integration_id}'."
        now = time.monotonic()
        cutoff = now - 60.0
        with self._lock:
            bucket = self._rate_buckets.setdefault(integration_id, deque())
            while bucket and bucket[0] < cutoff:
                bucket.popleft()
            if len(bucket) >= spec.rate_limit_per_minute:
                return (
                    False,
                    f"Rate limit exceeded for integration '{integration_id}' ({spec.rate_limit_per_minute}/min).",
                )
            bucket.append(now)
        return True, "ok"

    def reset_runtime_state(self) -> None:
        with self._lock:
            self._overrides.clear()
            self._mcp_clients.clear()
            self._rate_buckets.clear()


integration_registry = IntegrationRegistry()
