"""Scoped MCP JSON-RPC Server & Policy-Gated MCP Client Bridge (Phase 8)."""
from __future__ import annotations

import json
import time
from collections.abc import Callable
from typing import Any

from app.execution.executor import emergency_stop
from app.integrations.registry import integration_registry, risk_level_order
from app.observability.redaction import redact_secrets
from app.safety.audit import audit_service
from app.safety.policy import safety_policy_engine
from app.tools.registry import tool_registry

MCP_PROTOCOL_VERSION = "2024-11-05"

# Hard upper ceiling: R3 tools are NEVER exposed over MCP
_MCP_HARD_MAX_RISK = "R2"
_SENSITIVE_FIELD_KEYS = frozenset({
    "api_key",
    "api_token",
    "password",
    "app_password",
    "secret",
    "device_secret",
    "token",
    "authorization",
})


def _redact_payload(value: Any) -> Any:
    if isinstance(value, str):
        return redact_secrets(value)
    if isinstance(value, list):
        return [_redact_payload(v) for v in value]
    if isinstance(value, dict):
        sanitized: dict[str, Any] = {}
        for k, v in value.items():
            key_str = str(k)
            if key_str.lower() in _SENSITIVE_FIELD_KEYS:
                sanitized[key_str] = "<REDACTED>"
            else:
                sanitized[key_str] = _redact_payload(v)
        return sanitized
    return value


def _jsonrpc_ok(req_id: Any, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _jsonrpc_err(req_id: Any, code: int, message: str, data: dict[str, Any] | None = None) -> dict[str, Any]:
    err: dict[str, Any] = {"code": code, "message": message}
    if data:
        err["data"] = data
    return {"jsonrpc": "2.0", "id": req_id, "error": err}


class ScopedMCPServer:
    """
    Exposes RUDRA's safe, scoped tools over JSON-RPC 2.0 MCP methods (`initialize`, `tools/list`, `tools/call`).
    Enforces:
    - Global emergency stop
    - `mcp_server` kill switch (disabled by default)
    - Hard ceiling blocking all R3 tools
    - Caller scope filtering & target integration kill switches
    - Central SafetyPolicyEngine + R2 explicit approval check
    - Sliding-window rate limit + immutable audit trail
    """

    def _eligible_tools(self, granted_scopes: list[str] | None = None) -> list[dict[str, Any]]:
        mcp_spec = integration_registry.get_integration("mcp_server")
        if mcp_spec is None or not mcp_spec.enabled:
            return []

        effective_max = min(risk_level_order(mcp_spec.max_risk_tier), risk_level_order(_MCP_HARD_MAX_RISK))
        server_scopes = set(mcp_spec.allowed_scopes)
        caller_scopes = set(granted_scopes) if granted_scopes else server_scopes
        allowed_scopes = server_scopes & caller_scopes

        items: list[dict[str, Any]] = []
        for tool in sorted(tool_registry.get_all_tools(), key=lambda t: t.name):
            policy = safety_policy_engine.get_tool_spec(tool.name)
            if policy is None:
                continue
            if risk_level_order(policy.risk_tier.value) > effective_max:
                continue
            if policy.permission_scope not in allowed_scopes:
                continue
            integ_ok, _, _ = integration_registry.check_tool_allowed(tool.name)
            if not integ_ok:
                continue

            schema = tool.to_ollama_tool().get("function", {}).get("parameters", {})
            items.append(
                {
                    "name": tool.name,
                    "description": tool.description,
                    "inputSchema": schema,
                    "risk_tier": policy.risk_tier.value,
                    "permission_scope": policy.permission_scope,
                }
            )
        return items

    def list_tools(self, granted_scopes: list[str] | None = None) -> list[dict[str, Any]]:
        """Public helper returning MCP-eligible tools for status inspection."""
        return self._eligible_tools(granted_scopes=granted_scopes)

    def handle_rpc(
        self,
        *,
        method: str,
        params: dict[str, Any] | None = None,
        req_id: Any = 1,
        caller_id: str = "mcp-client",
        granted_scopes: list[str] | None = None,
        approved: bool = False,
    ) -> dict[str, Any]:
        params = params or {}

        if method == "initialize":
            mcp_spec = integration_registry.get_integration("mcp_server")
            return _jsonrpc_ok(
                req_id,
                {
                    "protocolVersion": MCP_PROTOCOL_VERSION,
                    "serverInfo": {"name": "rudra-scoped-mcp", "version": "0.1.0"},
                    "capabilities": {"tools": {"listChanged": False}},
                    "enabled": bool(mcp_spec and mcp_spec.enabled),
                    "max_risk_tier": mcp_spec.max_risk_tier if mcp_spec else "R1",
                },
            )

        if emergency_stop.is_active:
            audit_service.record_event(
                tool_name=f"mcp:{method}",
                risk_tier="R2",
                scope="mcp:rpc",
                decision="blocked",
                caller_id=caller_id,
                summary="Blocked MCP request because global emergency stop is active.",
            )
            return _jsonrpc_err(req_id, -32001, "Global emergency stop is active.")

        mcp_spec = integration_registry.get_integration("mcp_server")
        if mcp_spec is None or not mcp_spec.enabled:
            audit_service.record_event(
                tool_name=f"mcp:{method}",
                risk_tier="R2",
                scope="mcp:rpc",
                decision="blocked",
                caller_id=caller_id,
                summary="Blocked MCP request because mcp_server kill switch is disabled.",
            )
            return _jsonrpc_err(req_id, -32003, "Scoped MCP server is disabled (set MCP_SERVER_ENABLED=true or enable via kill switch).")

        if method == "tools/list":
            tools = self._eligible_tools(granted_scopes=granted_scopes)
            return _jsonrpc_ok(req_id, {"tools": tools})

        if method == "tools/call":
            rate_ok, rate_reason = integration_registry.check_rate_limit("mcp_server")
            if not rate_ok:
                audit_service.record_event(
                    tool_name="mcp:tools/call",
                    risk_tier="R1",
                    scope="mcp:rpc",
                    decision="rate_limited",
                    caller_id=caller_id,
                    summary=rate_reason,
                )
                return _jsonrpc_err(req_id, -32029, rate_reason)

            tool_name = str(params.get("name", "")).strip()
            arguments = params.get("arguments") or {}
            if not tool_name or not isinstance(arguments, dict):
                return _jsonrpc_err(req_id, -32602, "Invalid params: 'name' (str) and 'arguments' (dict) required.")

            eligible_names = {t["name"] for t in self._eligible_tools(granted_scopes=granted_scopes)}
            policy = safety_policy_engine.get_tool_spec(tool_name)
            risk_label = policy.risk_tier.value if policy else "R3"
            scope_label = policy.permission_scope if policy else "unknown"

            if tool_name not in eligible_names:
                audit_service.record_event(
                    tool_name=tool_name,
                    risk_tier=risk_label,
                    scope=scope_label,
                    decision="blocked",
                    caller_id=f"mcp:{caller_id}",
                    summary=f"MCP denied tool '{tool_name}' (outside allowed scopes, risk ceiling, or integration disabled).",
                )
                return _jsonrpc_err(
                    req_id,
                    -32003,
                    f"Tool '{tool_name}' is not permitted on the scoped MCP surface.",
                )

            decision = safety_policy_engine.evaluate_tool_call(tool_name, arguments, approved=approved)
            if not decision.allowed:
                audit_service.record_event(
                    tool_name=tool_name,
                    risk_tier=decision.risk_tier.value,
                    scope=decision.scope,
                    decision="blocked",
                    caller_id=f"mcp:{caller_id}",
                    summary=decision.reason,
                )
                return _jsonrpc_err(req_id, -32003, decision.reason)

            if decision.risk_tier.value == "R2" and not approved:
                audit_service.record_event(
                    tool_name=tool_name,
                    risk_tier="R2",
                    scope=decision.scope,
                    decision="approval_required",
                    caller_id=f"mcp:{caller_id}",
                    summary=f"R2 tool '{tool_name}' via MCP requires explicit approval.",
                )
                return _jsonrpc_err(
                    req_id,
                    -32004,
                    f"Tool '{tool_name}' (R2) requires explicit user approval before MCP execution.",
                    data={"approval_required": True, "risk_tier": "R2"},
                )

            t0 = time.perf_counter()
            exec_res = tool_registry.execute_tool(tool_name, arguments, approved=approved)
            ms = round((time.perf_counter() - t0) * 1000)

            serialized = redact_secrets(json.dumps(exec_res.get("result"), default=str))
            audit_service.record_event(
                tool_name=tool_name,
                risk_tier=decision.risk_tier.value,
                scope=decision.scope,
                decision="executed" if exec_res.get("success") else "failed",
                caller_id=f"mcp:{caller_id}",
                duration_ms=ms,
                summary=f"MCP tools/call '{tool_name}' -> success={exec_res.get('success')}",
            )
            return _jsonrpc_ok(
                req_id,
                {
                    "content": [{"type": "text", "text": serialized}],
                    "isError": not bool(exec_res.get("success")),
                },
            )

        return _jsonrpc_err(req_id, -32601, f"Unsupported MCP method '{method}'.")


ExternalMCPTransport = Callable[[str, str, dict[str, Any]], dict[str, Any]]


class ScopedMCPClient:
    """
    Policy-gated client for invoking allowlisted tools on registered external MCP servers.
    Supports pluggable transports so external calls are sandboxed and testable offline.
    """

    def __init__(self) -> None:
        self._transports: dict[str, ExternalMCPTransport] = {}

    def register_transport(self, server_id: str, handler: ExternalMCPTransport) -> None:
        self._transports[server_id] = handler

    def clear_transports(self) -> None:
        self._transports.clear()

    def invoke_tool(
        self,
        *,
        server_id: str,
        tool_name: str,
        arguments: dict[str, Any] | None = None,
        risk_tier: str = "R1",
        approved: bool = False,
        caller_id: str = "api",
    ) -> dict[str, Any]:
        args = arguments or {}

        if emergency_stop.is_active:
            raise PermissionError("Global emergency stop is active.")

        spec = integration_registry.get_integration(server_id)
        if spec is None or spec.kind != "mcp_client":
            raise KeyError(f"Registered MCP server '{server_id}' not found.")

        if not spec.enabled:
            audit_service.record_event(
                tool_name=f"mcp_client:{server_id}:{tool_name}",
                risk_tier=risk_tier,
                scope=f"mcp:{server_id}:invoke",
                decision="blocked",
                caller_id=caller_id,
                summary=f"Blocked external MCP call; server '{server_id}' is disabled.",
            )
            raise PermissionError(f"MCP server '{server_id}' is disabled by kill switch.")

        if tool_name not in spec.allowed_tools:
            audit_service.record_event(
                tool_name=f"mcp_client:{server_id}:{tool_name}",
                risk_tier="R3",
                scope=f"mcp:{server_id}:invoke",
                decision="blocked",
                caller_id=caller_id,
                summary=f"Tool '{tool_name}' is not in '{server_id}' allowed_tools list.",
            )
            raise PermissionError(f"Tool '{tool_name}' is not allowlisted on MCP server '{server_id}'.")

        req_tier = risk_tier.upper()
        if risk_level_order(req_tier) > risk_level_order(spec.max_risk_tier):
            raise PermissionError(
                f"Requested risk tier '{req_tier}' exceeds '{server_id}' ceiling '{spec.max_risk_tier}'."
            )
        if req_tier == "R2" and not approved:
            audit_service.record_event(
                tool_name=f"mcp_client:{server_id}:{tool_name}",
                risk_tier="R2",
                scope=f"mcp:{server_id}:invoke",
                decision="approval_required",
                caller_id=caller_id,
                summary=f"External MCP R2 tool '{tool_name}' on '{server_id}' requires explicit approval.",
            )
            raise PermissionError(f"External MCP tool '{tool_name}' (R2) requires explicit approval.")

        rate_ok, rate_reason = integration_registry.check_rate_limit(server_id)
        if not rate_ok:
            raise PermissionError(rate_reason)

        transport = self._transports.get(server_id)
        if transport is None:
            raise RuntimeError(
                f"No active runtime transport connected for MCP server '{server_id}' ({spec.transport}:{spec.endpoint})."
            )

        t0 = time.perf_counter()
        raw_result = transport(server_id, tool_name, args)
        ms = round((time.perf_counter() - t0) * 1000)

        sanitized_result = _redact_payload(raw_result)

        audit_service.record_event(
            tool_name=f"mcp_client:{server_id}:{tool_name}",
            risk_tier=req_tier,
            scope=f"mcp:{server_id}:invoke",
            decision="executed",
            caller_id=caller_id,
            duration_ms=ms,
            summary=f"Invoked external MCP tool '{server_id}/{tool_name}' cleanly.",
        )
        return {
            "server_id": server_id,
            "tool_name": tool_name,
            "risk_tier": req_tier,
            "latency_ms": ms,
            "result": sanitized_result,
        }


scoped_mcp_server = ScopedMCPServer()
scoped_mcp_client = ScopedMCPClient()
