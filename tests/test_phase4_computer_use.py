"""Phase 4 tests: Controlled Computer-Use MVP, feature flags, accessibility/staleness guards, and v1 flagship workflow."""
from __future__ import annotations

import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.computer_use.observation import AccessibilityElement, desktop_observer
from app.execution.executor import emergency_stop
from app.factory import create_app
from app.safety.devices import device_registry
from app.tools.registry import tool_registry

ROOT_DIR = Path(__file__).resolve().parent.parent
WINDOWS_AGENT_DIR = ROOT_DIR / "apps" / "windows-agent"
if str(WINDOWS_AGENT_DIR) not in sys.path:
    sys.path.insert(0, str(WINDOWS_AGENT_DIR))

from communication.signing import build_signed_headers  # noqa: E402
from runtime.agent import WindowsAgentRuntime  # noqa: E402


@pytest.fixture
def local_health_server():
    """Ephemeral localhost HTTP server simulating an approved project's health endpoint."""

    class _Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            payload = json.dumps({"status": "healthy", "service": "rudra-demo"}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, format, *args):
            return

    server = HTTPServer(("127.0.0.1", 0), _Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{port}/api/v1/health"
    finally:
        server.shutdown()
        server.server_close()


@pytest.fixture
def cu_client(auth_headers):
    emergency_stop.reset()
    app = create_app(enable_lifespan=False)
    client = TestClient(app, headers=auth_headers)
    yield client
    emergency_stop.reset()


def test_computer_use_is_disabled_by_default_behind_feature_flags(cu_client, monkeypatch):
    monkeypatch.setenv("COMPUTER_USE_ENABLED", "false")
    monkeypatch.setenv("COMPUTER_USE_ALLOW_DRIVE", "false")

    st = cu_client.get("/api/v2/computer-use/status")
    assert st.status_code == 200
    body = st.json()
    assert body["enabled"] is False
    assert body["drive_mode_enabled"] is False
    assert body["allowed_modes"] == ["dry_run"]

    for tool_name, args in [
        ("observe_desktop_state", {}),
        ("open_approved_project", {"project_name": "rudra"}),
        ("verify_project_health", {"project_name": "rudra"}),
        ("computer_use_click_target", {"observation_id": "fake"}),
    ]:
        res = tool_registry.execute_tool(tool_name, args)
        assert res["success"] is False
        assert res.get("blocked") is True
        assert "disabled by default" in res["error"].lower()

    # Enabling COMPUTER_USE_ENABLED still blocks click input until COMPUTER_USE_ALLOW_DRIVE=true
    monkeypatch.setenv("COMPUTER_USE_ENABLED", "true")
    res_click = tool_registry.execute_tool("computer_use_click_target", {"observation_id": "fake"}, approved=True)
    assert res_click["success"] is False
    assert res_click.get("blocked") is True
    assert "drive mode" in res_click["error"].lower()


def test_observation_accessibility_first_visual_fallback_staleness_and_redaction():
    # 1. Sensitive window title is redacted and blocks UI targeting
    sens = desktop_observer.capture_on_demand(override_window_title="1Password - Personal Vault")
    assert sens.redacted is True
    assert sens.active_window == "<REDACTED_SENSITIVE_WINDOW>"
    ok, _, reason = desktop_observer.resolve_target(observation_id=sens.observation_id, fallback_x=100, fallback_y=100)
    assert ok is False
    assert "sensitive" in reason.lower() or "redacted" in reason.lower()

    # 2. Fresh observation prefers accessibility element over coordinates
    obs = desktop_observer.capture_on_demand(
        override_window_title="RUDRA - Visual Studio Code",
        elements=[
            AccessibilityElement(element_id="btn_run", name="Run Health Check", role="button", bounds=(100, 200, 80, 30)),
        ],
    )
    ok_a11y, target, _ = desktop_observer.resolve_target(
        observation_id=obs.observation_id,
        element_name="Run Health Check",
        element_role="button",
        fallback_x=10,
        fallback_y=10,
    )
    assert ok_a11y is True
    assert target["resolution"] == "accessibility"
    assert target["x"] == 140 and target["y"] == 215

    # 3. Validated visual/coordinate fallback works when no accessible element matches
    ok_fb, fb_target, _ = desktop_observer.resolve_target(
        observation_id=obs.observation_id,
        element_name="NonExistent",
        fallback_x=320,
        fallback_y=240,
    )
    assert ok_fb is True
    assert fb_target["resolution"] == "validated_coordinate_fallback"

    # 4. Stale observation is rejected
    obs.captured_at = time.time() - 30.0
    ok_stale, _, stale_reason = desktop_observer.resolve_target(
        observation_id=obs.observation_id,
        element_name="Run Health Check",
    )
    assert ok_stale is False
    assert "stale" in stale_reason.lower()


def test_project_and_health_ssrf_boundaries(monkeypatch):
    monkeypatch.setenv("COMPUTER_USE_ENABLED", "true")

    bad_proj = tool_registry.execute_tool("open_approved_project", {"project_name": "secret-unapproved-repo"})
    assert bad_proj["result"]["status"] == "blocked"

    ssrf = tool_registry.execute_tool(
        "verify_project_health",
        {"project_name": "rudra", "health_url": "http://169.254.169.254/latest/meta-data"},
    )
    assert ssrf["result"]["status"] == "blocked"


def test_flagship_workflow_dry_run_guide_approval_and_cancel(cu_client, local_health_server, monkeypatch):
    monkeypatch.setenv("COMPUTER_USE_ENABLED", "true")

    # 1. Dry-run validates 3-step plan without executing any tool
    r_dry = cu_client.post(
        "/api/v2/computer-use/workflows/project-health",
        json={"project_name": "rudra", "health_url": local_health_server, "mode": "dry_run"},
    )
    assert r_dry.status_code == 200
    dry = r_dry.json()
    assert dry["status"] == "completed"
    assert [s["tool_name"] for s in dry["steps"]] == [
        "open_approved_project",
        "verify_project_health",
        "observe_desktop_state",
    ]
    assert all(s["status"] == "skipped" for s in dry["steps"])

    # 2. Guide mode pauses at Step 1 (R1 open_approved_project) for exact approval, then completes & verifies
    r_guide = cu_client.post(
        "/api/v2/computer-use/workflows/project-health",
        json={"project_name": "rudra", "health_url": local_health_server, "mode": "guide"},
    )
    assert r_guide.status_code == 200
    paused = r_guide.json()
    assert paused["status"] == "awaiting_approval"
    assert paused["steps"][0]["status"] == "awaiting_approval"
    ap = paused["approvals"][0]

    r_done = cu_client.post(
        f"/api/v2/tasks/{paused['id']}/approve",
        json={"approval_id": ap["id"], "decision": "approved", "expected_target_hash": ap["target_hash"]},
    )
    assert r_done.status_code == 200
    done = r_done.json()
    assert done["status"] == "completed"
    assert all(s["status"] == "completed" for s in done["steps"])
    assert done["steps"][1]["evidence"]["result"]["http_status"] == 200
    assert done["steps"][1]["evidence"]["result"]["healthy"] is True
    assert done["steps"][2]["evidence"]["result"]["observation"]["observation_id"]

    # 3. Natural-language goal planning via /api/v2/tasks + cancellation on interruption
    r_nl = cu_client.post(
        "/api/v2/tasks",
        json={"goal": f"Open approved project rudra and verify health endpoint {local_health_server}", "mode": "guide"},
    )
    assert r_nl.status_code == 200
    nl_task = r_nl.json()
    assert nl_task["status"] == "awaiting_approval"
    assert len(nl_task["steps"]) == 3

    r_cancel = cu_client.post(f"/api/v2/tasks/{nl_task['id']}/cancel", json={"reason": "Stopped by user"})
    assert r_cancel.status_code == 200
    assert r_cancel.json()["status"] == "cancelled"
    assert all(s["status"] == "cancelled" for s in r_cancel.json()["steps"])


def test_flagship_v1_demo_android_to_windows_agent_over_ws(cu_client, local_health_server, monkeypatch):
    """
    Proves Blueprint Section 19 end-to-end:
    Android request -> Backend /api/v2/computer-use/workflows/project-health -> Authenticated WebSocket
    -> WindowsAgentRuntime executes open_approved_project, verify_project_health, observe_desktop_state
    -> Postconditions verified -> Completed summary + immutable audit trail.
    """
    monkeypatch.setenv("COMPUTER_USE_ENABLED", "true")

    reg = device_registry.register_device(label="Ashok Windows Laptop", device_type="windows_agent")
    dev_id = reg["device"]["id"]
    secret = reg["device_secret"]

    ws_headers = build_signed_headers(
        device_id=dev_id,
        device_secret=secret,
        method="GET",
        path="/api/v2/ws/agent",
    )
    runtime = WindowsAgentRuntime(ws_url="ws://localhost/api/v2/ws/agent", device_id=dev_id, device_secret=secret)

    with cu_client.websocket_connect("/api/v2/ws/agent", headers=ws_headers) as ws:
        assert ws.receive_json()["type"] == "welcome"
        ws.send_json({"type": "heartbeat", "telemetry": runtime.build_telemetry()})
        assert ws.receive_json()["type"] == "heartbeat_ack"

        holder: dict = {}

        def _run_demo():
            resp = cu_client.post(
                "/api/v2/computer-use/workflows/project-health",
                json={
                    "project_name": "rudra",
                    "health_url": local_health_server,
                    "mode": "drive",
                    "target_device_id": dev_id,
                },
            )
            holder["code"] = resp.status_code
            holder["body"] = resp.json()

        t = threading.Thread(target=_run_demo, daemon=True)
        t.start()

        # Windows agent receives and executes all 3 steps sequentially over the live WS
        executed_tools = []
        for _ in range(3):
            frame = ws.receive_json()
            assert frame["type"] == "command"
            executed_tools.append(frame["tool"])
            outcome = runtime.execute_command(frame["id"], frame["tool"], frame["arguments"])
            ws.send_json({
                "type": "result",
                "id": frame["id"],
                "success": outcome["success"],
                "result": outcome["result"],
                "error": outcome["error"],
            })

        t.join(timeout=15.0)
        assert not t.is_alive()
        assert holder["code"] == 200
        body = holder["body"]
        assert body["status"] == "completed"
        assert executed_tools == ["open_approved_project", "verify_project_health", "observe_desktop_state"]
        assert all(s["status"] == "completed" for s in body["steps"])
        assert body["steps"][1]["evidence"]["device_id"] == dev_id
        assert body["steps"][1]["evidence"]["result"]["http_status"] == 200
