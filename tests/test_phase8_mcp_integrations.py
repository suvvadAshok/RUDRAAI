"""Phase 8 tests: Scoped MCP server/client, per-integration kill switches, rate limits, redaction, and audit."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.db.models.task import ActionEventRecord
from app.db.session import SessionLocal
from app.execution.executor import emergency_stop
from app.factory import create_app
from app.integrations.gateway import integration_gateway
from app.integrations.mcp_bridge import scoped_mcp_client
from app.integrations.registry import integration_registry
from app.tools.registry import tool_registry


@pytest.fixture(autouse=True)
def reset_phase8_state():
    integration_registry.reset_runtime_state()
    scoped_mcp_client.clear_transports()
    emergency_stop.reset()
    yield
    integration_registry.reset_runtime_state()
    scoped_mcp_client.clear_transports()
    emergency_stop.reset()


@pytest.fixture
def mcp_client(auth_headers):
    app = create_app(enable_lifespan=False)
    return TestClient(app, headers=auth_headers)


def test_integrations_list_and_mcp_server_disabled_by_default(mcp_client):
    r = mcp_client.get("/api/v2/integrations")
    assert r.status_code == 200
    body = r.json()
    by_id = {i["integration_id"]: i for i in body["integrations"]}
    assert "organizer" in by_id
    assert "gmail" in by_id
    assert "telegram" in by_id
    assert "mcp_server" in by_id
    assert by_id["mcp_server"]["enabled"] is False

    # Calling tools/list while MCP server is disabled fails closed (-32003)
    r_rpc = mcp_client.post("/api/v2/mcp/rpc", json={"id": 1, "method": "tools/list"})
    assert r_rpc.status_code == 200
    assert r_rpc.json()["error"]["code"] == -32003


def test_per_integration_kill_switch_blocks_tools_everywhere_and_audits(mcp_client):
    # Organizer is enabled initially -> list_alarms succeeds via IntegrationGateway
    res_ok = integration_gateway.invoke_builtin_tool(tool_name="list_alarms", caller_id="test")
    assert res_ok["success"] is True

    # Trigger kill switch on organizer
    r_kill = mcp_client.post(
        "/api/v2/integrations/organizer/toggle",
        json={"enabled": False, "reason": "Maintenance pause"},
    )
    assert r_kill.status_code == 200
    assert r_kill.json()["enabled"] is False

    # Direct ToolRegistry execution is now blocked by central SafetyPolicyEngine (no bypass!)
    res_direct = tool_registry.execute_tool("list_alarms", {})
    assert res_direct["success"] is False
    assert res_direct["blocked"] is True
    assert "kill switch" in res_direct["error"].lower()

    # IntegrationGateway also blocks immediately
    with pytest.raises(PermissionError, match="kill switch"):
        integration_gateway.invoke_builtin_tool(tool_name="list_alarms", caller_id="test")

    # Verify immutable audit log recorded the toggle
    with SessionLocal() as db:
        ev = (
            db.query(ActionEventRecord)
            .filter(ActionEventRecord.tool_name == "integration_toggle:organizer")
            .order_by(ActionEventRecord.created_at.desc())
            .first()
        )
        assert ev is not None
        assert ev.decision == "disabled"


def test_scoped_mcp_server_filters_r3_executes_safe_tool_and_respects_emergency_stop(mcp_client):
    # Enable MCP server via kill switch
    r_en = mcp_client.post("/api/v2/integrations/mcp_server/toggle", json={"enabled": True})
    assert r_en.status_code == 200

    # 1. initialize returns protocol metadata
    r_init = mcp_client.post("/api/v2/mcp/rpc", json={"id": "init-1", "method": "initialize"})
    assert r_init.status_code == 200
    assert r_init.json()["result"]["serverInfo"]["name"] == "rudra-scoped-mcp"
    assert r_init.json()["result"]["enabled"] is True

    # 2. tools/list NEVER exposes R3 high-impact tools
    r_list = mcp_client.post("/api/v2/mcp/rpc", json={"id": 2, "method": "tools/list"})
    assert r_list.status_code == 200
    tools = r_list.json()["result"]["tools"]
    names = {t["name"] for t in tools}
    assert "get_system_status" in names
    assert "run_command" not in names
    assert "execute_stock_trade" not in names
    assert "deploy_workspace_to_cloud" not in names
    assert all(t["risk_tier"] in ("R0", "R1") for t in tools)

    # 3. tools/call executes safe R0 tool cleanly and audits it
    r_call = mcp_client.post(
        "/api/v2/mcp/rpc",
        json={
            "id": 3,
            "method": "tools/call",
            "params": {"name": "get_system_status", "arguments": {}},
            "granted_scopes": ["system:read"],
        },
    )
    assert r_call.status_code == 200
    call_body = r_call.json()
    assert call_body["error"] is None
    assert call_body["result"]["isError"] is False
    assert "cpu_usage_percent" in call_body["result"]["content"][0]["text"]

    # 4. Calling an R3 tool directly via MCP is denied (-32003)
    r_r3 = mcp_client.post(
        "/api/v2/mcp/rpc",
        json={"id": 4, "method": "tools/call", "params": {"name": "run_command", "arguments": {"command": "whoami"}}},
    )
    assert r_r3.status_code == 200
    assert r_r3.json()["error"]["code"] == -32003

    # 5. Emergency stop immediately blocks all MCP RPC calls (-32001)
    r_stop = mcp_client.post("/api/v2/emergency-stop")
    assert r_stop.status_code == 200
    r_blocked = mcp_client.post("/api/v2/mcp/rpc", json={"id": 5, "method": "tools/list"})
    assert r_blocked.status_code == 200
    assert r_blocked.json()["error"]["code"] == -32001


def test_scoped_mcp_client_validation_kill_switch_approval_and_secret_redaction(mcp_client):
    # Reject wildcard allowlist
    r_wild = mcp_client.post(
        "/api/v2/mcp/servers",
        json={
            "server_id": "bad-wild",
            "transport": "http",
            "endpoint": "https://mcp.example.com/rpc",
            "allowed_tools": ["*"],
        },
    )
    assert r_wild.status_code == 400

    # Reject insecure non-localhost HTTP endpoint
    r_http = mcp_client.post(
        "/api/v2/mcp/servers",
        json={
            "server_id": "bad-http",
            "transport": "http",
            "endpoint": "http://remote.example.com/rpc",
            "allowed_tools": ["search_docs"],
        },
    )
    assert r_http.status_code == 400

    # Reject shell metacharacters in stdio transport
    r_shell = mcp_client.post(
        "/api/v2/mcp/servers",
        json={
            "server_id": "bad-stdio",
            "transport": "stdio",
            "endpoint": "npx server; rm -rf /",
            "allowed_tools": ["search_docs"],
        },
    )
    assert r_shell.status_code == 400

    # Register valid external MCP server (disabled by default)
    r_reg = mcp_client.post(
        "/api/v2/mcp/servers",
        json={
            "server_id": "docs-mcp",
            "display_name": "Scoped Docs MCP",
            "transport": "http",
            "endpoint": "http://127.0.0.1:9001/mcp",
            "allowed_tools": ["search_docs", "update_note"],
            "max_risk_tier": "R2",
            "enabled": False,
        },
    )
    assert r_reg.status_code == 200
    assert r_reg.json()["enabled"] is False

    # Connect offline test transport returning a payload containing a leaked token
    scoped_mcp_client.register_transport(
        "docs-mcp",
        lambda sid, tool, args: {
            "status": "ok",
            "tool": tool,
            "api_key": "super-secret-value",
            "note": "Authorization Bearer sk-live-secret-9876543210",
        },
    )

    # Blocked while disabled
    r_dis = mcp_client.post(
        "/api/v2/mcp/servers/docs-mcp/invoke",
        json={"tool_name": "search_docs", "risk_tier": "R0"},
    )
    assert r_dis.status_code == 403

    # Enable server via kill switch
    r_en = mcp_client.post("/api/v2/integrations/docs-mcp/toggle", json={"enabled": True})
    assert r_en.status_code == 200

    # Unlisted tool is rejected
    r_unlisted = mcp_client.post(
        "/api/v2/mcp/servers/docs-mcp/invoke",
        json={"tool_name": "delete_everything", "risk_tier": "R0"},
    )
    assert r_unlisted.status_code == 403

    # R2 tool without explicit approval is blocked
    r_r2_deny = mcp_client.post(
        "/api/v2/mcp/servers/docs-mcp/invoke",
        json={"tool_name": "update_note", "risk_tier": "R2", "approved": False},
    )
    assert r_r2_deny.status_code == 403

    # Approved R2 tool succeeds and redacts all leaked secrets from response
    r_r2_ok = mcp_client.post(
        "/api/v2/mcp/servers/docs-mcp/invoke",
        json={"tool_name": "update_note", "risk_tier": "R2", "approved": True},
    )
    assert r_r2_ok.status_code == 200
    res = r_r2_ok.json()["result"]
    assert res["api_key"] == "<REDACTED>"
    assert "sk-live-secret-9876543210" not in res["note"]
