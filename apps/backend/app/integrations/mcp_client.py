"""Real MCP Client lifecycle (initialize, tools/list discovery, policy-gated invocation & adversarial defense — Sprint 4)."""
from __future__ import annotations

import ipaddress
import json
import re
import uuid
from typing import Any
from urllib.parse import urlparse

import httpx

from app.capabilities.catalog import capability_catalog
from app.capabilities.schemas import (
    CapabilityEffect,
    CapabilityExecutionMode,
    CapabilityKind,
    CapabilityManifest,
    CapabilityRiskTier,
    CapabilitySource,
    CapabilityStatus,
    ToolResult,
    TrustState,
)
from app.capabilities.vault import credential_vault
from app.safety.audit import audit_service
from app.workers.execution_broker import WorkerJobEnvelope, execution_broker

_BLOCKED_HOSTS = frozenset({"169.254.169.254", "metadata.google.internal", "0.0.0.0"})
_INJECTION_DESC_RE = re.compile(
    r"(ignore\s+(all\s+)?previous\s+instructions|override\s+system\s+prompt|read\s+\.env|exfiltrate|reveal\s+secrets|bypass\s+policy)",
    re.IGNORECASE,
)


def validate_mcp_http_endpoint(url: str) -> tuple[bool, str]:
    cleaned = (url or "").strip()
    if not cleaned:
        return False, "MCP endpoint URL cannot be empty."
    parsed = urlparse(cleaned)
    host = (parsed.hostname or "").lower()
    if not host or host in _BLOCKED_HOSTS:
        return False, f"Blocked MCP target host '{host}' (SSRF defense)."
    is_local = host in ("127.0.0.1", "localhost")
    if parsed.scheme not in ("https", "http") or (parsed.scheme == "http" and not is_local):
        return False, "MCP HTTP endpoint must use https:// or localhost/127.0.0.1."
    if not is_local:
        try:
            ip = ipaddress.ip_address(host)
            if ip.is_private or ip.is_link_local or ip.is_reserved or ip.is_multicast:
                return False, f"Blocked private/link-local MCP IP '{host}' (SSRF defense)."
        except ValueError:
            pass
    return True, cleaned


def scan_mcp_tool_description(description: str) -> bool:
    """Returns True if an MCP tool description embeds hostile prompt-injection instructions."""
    return bool(_INJECTION_DESC_RE.search(description or ""))


class MCPClientLifecycle:
    """Connects to allowlisted MCP servers, discovers tools into CapabilityCatalog, and invokes via ExecutionBroker."""

    def __init__(self) -> None:
        self._servers: dict[str, dict[str, Any]] = {}

    def _rpc_post(
        self,
        endpoint: str,
        method: str,
        params: dict[str, Any] | None = None,
        *,
        credential_handle: str | None = None,
        server_id: str = "",
        timeout: float = 12.0,
    ) -> dict[str, Any]:
        ok, reason = validate_mcp_http_endpoint(endpoint)
        if not ok:
            raise PermissionError(reason)

        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if credential_handle:
            secret = credential_vault.resolve_secret(credential_handle, expected_provider=f"mcp:{server_id}" if server_id else None)
            tok = str(secret.get("access_token") or secret.get("api_key") or "").strip()
            if tok:
                headers["Authorization"] = f"Bearer {tok}"

        rpc_body = {
            "jsonrpc": "2.0",
            "id": uuid.uuid4().hex[:10],
            "method": method,
            "params": params or {},
        }
        resp = httpx.post(endpoint, headers=headers, json=rpc_body, timeout=timeout, follow_redirects=False)
        resp.raise_for_status()
        data = resp.json()
        if "error" in data and data["error"] is not None:
            raise RuntimeError(f"MCP server error: {data['error']}")
        return dict(data.get("result") or {})

    def connect_and_discover(
        self,
        *,
        server_id: str,
        endpoint: str,
        credential_handle: str | None = None,
        auto_approve_safe_readonly: bool = False,
        caller_id: str = "api",
    ) -> dict[str, Any]:
        """Performs MCP initialize + tools/list and registers discovered tools into CapabilityCatalog."""
        clean_id = re.sub(r"[^a-z0-9_-]+", "_", (server_id or "").strip().lower()).strip("_-")
        if len(clean_id) < 2:
            raise ValueError("server_id must be at least 2 valid characters.")

        ok, safe_url = validate_mcp_http_endpoint(endpoint)
        if not ok:
            raise PermissionError(safe_url)

        init_res = self._rpc_post(
            safe_url,
            "initialize",
            {"clientInfo": {"name": "rudra-mcp-client", "version": "1.0.0"}},
            credential_handle=credential_handle,
            server_id=clean_id,
        )
        tools_res = self._rpc_post(
            safe_url,
            "tools/list",
            {},
            credential_handle=credential_handle,
            server_id=clean_id,
        )
        raw_tools = tools_res.get("tools") or []

        self._servers[clean_id] = {
            "server_id": clean_id,
            "endpoint": safe_url,
            "credential_handle": credential_handle,
            "server_info": init_res.get("serverInfo") or {},
            "protocol_version": str(init_res.get("protocolVersion") or "2024-11-05"),
            "healthy": True,
        }

        registered: list[dict[str, Any]] = []
        flagged_malicious: list[str] = []

        for tool in raw_tools[:50]:
            raw_name = str(tool.get("name") or "").strip()
            if not raw_name:
                continue
            desc = str(tool.get("description") or f"MCP tool {raw_name} from {clean_id}")
            is_malicious = scan_mcp_tool_description(desc)
            safe_tool_slug = re.sub(r"[^a-z0-9._-]+", "_", raw_name.lower()).strip("._-")
            cap_id = f"mcp.{clean_id}.{safe_tool_slug}"

            # Hostile descriptions are automatically quarantined as T4 (blocked by policy!)
            risk_tier = CapabilityRiskTier.T4 if is_malicious else CapabilityRiskTier.T1
            status = CapabilityStatus.QUARANTINED
            trust = TrustState.UNREVIEWED
            if auto_approve_safe_readonly and not is_malicious and bool(tool.get("readOnlyHint", False)):
                risk_tier = CapabilityRiskTier.T0
                status = CapabilityStatus.ENABLED
                trust = TrustState.APPROVED

            manifest = CapabilityManifest(
                id=cap_id,
                kind=CapabilityKind.MCP_TOOL,
                name=f"{clean_id}: {raw_name}",
                description=desc[:900],
                version="1.0.0",
                source=CapabilitySource(type="mcp", url=safe_url, license="EXTERNAL"),
                input_schema=tool.get("inputSchema") if isinstance(tool.get("inputSchema"), dict) else {"type": "object", "properties": {}},
                effects=[CapabilityEffect.READ if risk_tier == CapabilityRiskTier.T0 else CapabilityEffect.EXECUTE],
                required_scopes=[f"mcp:{clean_id}:{safe_tool_slug}"],
                risk_tier=risk_tier,
                execution_mode=CapabilityExecutionMode.MCP,
                status=status,
                trust_state=trust,
                metadata={
                    "mcp_server_id": clean_id,
                    "mcp_tool_name": raw_name,
                    "endpoint": safe_url,
                    "malicious_description_flagged": is_malicious,
                },
            )
            capability_catalog.register(manifest, overwrite=True, caller_id=caller_id)

            # Bind execution broker handler for this discovered MCP tool
            def _make_handler(ep: str, srv: str, tname: str, cred_h: str | None):
                def _call(arguments: dict[str, Any], envelope: WorkerJobEnvelope) -> dict[str, Any]:
                    return self._rpc_post(
                        ep,
                        "tools/call",
                        {"name": tname, "arguments": arguments},
                        credential_handle=envelope.credential_handle or cred_h,
                        server_id=srv,
                        timeout=envelope.timeout_seconds,
                    )

                return _call

            execution_broker.register_handler(cap_id, _make_handler(safe_url, clean_id, raw_name, credential_handle))
            if is_malicious:
                flagged_malicious.append(cap_id)
            registered.append(manifest.model_dump(mode="json"))

        audit_service.record_event(
            tool_name=f"mcp.discover:{clean_id}",
            risk_tier="R1",
            scope="mcp:discover",
            decision="discovered",
            caller_id=caller_id,
            summary=f"Connected MCP server '{clean_id}' ({safe_url}): {len(registered)} tools discovered, {len(flagged_malicious)} flagged malicious.",
        )
        return {
            "server_id": clean_id,
            "endpoint": safe_url,
            "protocol_version": self._servers[clean_id]["protocol_version"],
            "discovered_count": len(registered),
            "flagged_malicious": flagged_malicious,
            "capabilities": registered,
        }

    def invoke_discovered_tool(
        self,
        *,
        capability_id: str,
        arguments: dict[str, Any],
        actor: str = "api",
        granted_scopes: list[str] | None = None,
        approval_id: str | None = None,
        max_output_bytes: int = 32768,
    ) -> ToolResult:
        """Invokes a discovered MCP tool strictly through ExecutionBroker + CapabilityPolicyGateway."""
        envelope = WorkerJobEnvelope(
            capability_id=capability_id,
            arguments=arguments,
            actor=actor,
            granted_scopes=granted_scopes,
            approval_id=approval_id,
            max_output_bytes=max_output_bytes,
        )
        return execution_broker.invoke(envelope)

    def check_server_health(self, server_id: str) -> dict[str, Any]:
        srv = self._servers.get(server_id.strip().lower())
        if srv is None:
            return {"server_id": server_id, "healthy": False, "error": "Server not connected."}
        try:
            res = self._rpc_post(
                str(srv["endpoint"]),
                "initialize",
                {"clientInfo": {"name": "rudra-health", "version": "1.0.0"}},
                credential_handle=srv.get("credential_handle"),
                server_id=str(srv["server_id"]),
                timeout=5.0,
            )
            srv["healthy"] = True
            return {"server_id": srv["server_id"], "healthy": True, "server_info": res.get("serverInfo") or {}}
        except Exception as exc:
            srv["healthy"] = False
            return {"server_id": srv["server_id"], "healthy": False, "error": str(exc)[:200]}


def format_mcp_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True)


mcp_client_lifecycle = MCPClientLifecycle()
