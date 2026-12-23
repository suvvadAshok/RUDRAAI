"""Phase 3 tests: Authenticated WebSocket gateway, WindowsAgentRuntime adapters, round-trip execution, and Android scaffold."""
from __future__ import annotations

import os
import sys
import threading
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.execution.executor import emergency_stop
from app.factory import create_app
from app.safety.devices import compute_request_signature, device_registry

ROOT_DIR = Path(__file__).resolve().parent.parent
WINDOWS_AGENT_DIR = ROOT_DIR / "apps" / "windows-agent"
if str(WINDOWS_AGENT_DIR) not in sys.path:
    sys.path.insert(0, str(WINDOWS_AGENT_DIR))

from browser.adapter import validate_url  # noqa: E402
from communication.signing import build_signed_headers  # noqa: E402
from filesystem.adapter import read_file_content as wa_read_file  # noqa: E402
from runtime.agent import WindowsAgentRuntime  # noqa: E402
from system.adapter import check_local_http_health, run_allowlisted_command  # noqa: E402


@pytest.fixture
def app_instance():
    emergency_stop.reset()
    return create_app(enable_lifespan=False)


def test_windows_agent_signer_matches_backend_canonical_hmac():
    headers = build_signed_headers(
        device_id="dev-123",
        device_secret="secret-abc",
        method="GET",
        path="/api/v2/ws/agent",
        timestamp="1700000000",
        nonce="fixednonce123",
    )
    expected = compute_request_signature(
        device_secret="secret-abc",
        timestamp="1700000000",
        nonce="fixednonce123",
        method="GET",
        path="/api/v2/ws/agent",
    )
    assert headers["X-Signature"] == expected


def test_ws_rejects_unauthenticated_and_revoked_devices(app_instance):
    client = TestClient(app_instance)

    # 1. Missing headers rejected with 4401
    with pytest.raises(WebSocketDisconnect) as exc_info, client.websocket_connect("/api/v2/ws/agent"):
        pass
    assert exc_info.value.code == 4401

    # 2. Invalid signature rejected with 4403
    reg = device_registry.register_device(label="WS Test Laptop", device_type="windows_agent")
    dev_id = reg["device"]["id"]
    secret = reg["device_secret"]

    bad_headers = build_signed_headers(
        device_id=dev_id,
        device_secret="wrong-secret",
        method="GET",
        path="/api/v2/ws/agent",
    )
    with pytest.raises(WebSocketDisconnect) as exc_bad, client.websocket_connect(
        "/api/v2/ws/agent", headers=bad_headers
    ):
        pass
    assert exc_bad.value.code == 4403

    # 3. Revoked device rejected with 4403 even with valid signature
    device_registry.revoke_device(dev_id)
    rev_headers = build_signed_headers(
        device_id=dev_id,
        device_secret=secret,
        method="GET",
        path="/api/v2/ws/agent",
    )
    with pytest.raises(WebSocketDisconnect) as exc_rev, client.websocket_connect(
        "/api/v2/ws/agent", headers=rev_headers
    ):
        pass
    assert exc_rev.value.code == 4403


def test_ws_heartbeat_and_end_to_end_task_command_round_trip(app_instance, auth_headers):
    client = TestClient(app_instance, headers=auth_headers)
    reg = device_registry.register_device(label="Interactive Windows Laptop", device_type="windows_agent")
    dev_id = reg["device"]["id"]
    secret = reg["device_secret"]

    ws_headers = build_signed_headers(
        device_id=dev_id,
        device_secret=secret,
        method="GET",
        path="/api/v2/ws/agent",
    )
    runtime = WindowsAgentRuntime(ws_url="ws://localhost/api/v2/ws/agent", device_id=dev_id, device_secret=secret)

    with client.websocket_connect("/api/v2/ws/agent", headers=ws_headers) as ws:
        welcome = ws.receive_json()
        assert welcome["type"] == "welcome"
        assert welcome["device_id"] == dev_id

        # Send heartbeat and confirm GET /api/v2/devices shows ONLINE (WS)
        ws.send_json({"type": "heartbeat", "telemetry": runtime.build_telemetry()})
        ack = ws.receive_json()
        assert ack["type"] == "heartbeat_ack"

        devices = client.get("/api/v2/devices").json()["devices"]
        match = next(d for d in devices if d["id"] == dev_id)
        assert match["online"] is True
        assert match["connected_via_ws"] is True
        assert "os" in match["telemetry"]

        # Submit a /api/v2/tasks command targeting this exact laptop from a background thread
        task_holder: dict = {}

        def _submit():
            resp = client.post(
                "/api/v2/tasks",
                json={
                    "goal": "Check laptop system status over WebSocket",
                    "mode": "drive",
                    "target_device_id": dev_id,
                    "steps": [{"tool_name": "get_system_status", "arguments": {}}],
                },
            )
            task_holder["status_code"] = resp.status_code
            task_holder["body"] = resp.json()

        t = threading.Thread(target=_submit, daemon=True)
        t.start()

        # Receive command frame on Windows agent socket, execute via WindowsAgentRuntime, send result back
        cmd_frame = ws.receive_json()
        assert cmd_frame["type"] == "command"
        assert cmd_frame["tool"] == "get_system_status"

        outcome = runtime.execute_command(cmd_frame["id"], cmd_frame["tool"], cmd_frame["arguments"])
        ws.send_json({
            "type": "result",
            "id": cmd_frame["id"],
            "success": outcome["success"],
            "result": outcome["result"],
            "error": outcome["error"],
        })

        t.join(timeout=10.0)
        assert not t.is_alive()
        assert task_holder["status_code"] == 200
        body = task_holder["body"]
        assert body["status"] == "completed"
        assert body["steps"][0]["status"] == "completed"
        assert body["steps"][0]["evidence"]["device_id"] == dev_id
        assert body["steps"][0]["evidence"]["result"]["status"] == "success"


def test_offline_target_device_fails_honestly_without_false_success(app_instance, auth_headers):
    client = TestClient(app_instance, headers=auth_headers)
    reg = device_registry.register_device(label="Sleeping Laptop", device_type="windows_agent")
    offline_id = reg["device"]["id"]

    r = client.post(
        "/api/v2/tasks",
        json={
            "goal": "Check sleeping laptop",
            "mode": "drive",
            "target_device_id": offline_id,
            "steps": [{"tool_name": "get_system_status", "arguments": {}, "max_retries": 0}],
        },
    )
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "failed"
    assert "offline" in (body["error_message"] or "").lower()


def test_windows_agent_adapters_enforce_allowlists_and_boundaries():
    # Shell adapter blocks injection & arbitrary commands, allows hostname
    assert run_allowlisted_command("hostname; whoami")["status"] == "blocked"
    assert run_allowlisted_command("Write-Output hacked")["status"] == "blocked"
    assert run_allowlisted_command("hostname")["status"] == "success"

    # Health probe blocks non-localhost SSRF URLs
    assert check_local_http_health("http://169.254.169.254/latest/meta-data")["status"] == "blocked"
    assert check_local_http_health("https://example.com")["status"] == "blocked"

    # Filesystem adapter blocks .env & outside roots, allows README.md
    outside_path = r"C:\Windows\System32\drivers\etc\hosts" if os.name == "nt" else "/etc/hosts"
    assert wa_read_file(str(ROOT_DIR / ".env"))["status"] == "blocked"
    assert wa_read_file(outside_path)["status"] == "blocked"
    assert wa_read_file(str(ROOT_DIR / "README.md"), max_lines=3)["status"] == "success"

    # Browser adapter blocks dangerous schemes & metadata IP
    assert validate_url("javascript:alert(1)")[0] is False
    assert validate_url("file:///C:/Windows/win.ini")[0] is False
    assert validate_url("http://169.254.169.254/")[0] is False
    assert validate_url("https://github.com")[0] is True


def test_android_companion_scaffold_exists_with_no_hardcoded_secrets():
    android_root = ROOT_DIR / "apps" / "android"
    required = [
        android_root / "settings.gradle.kts",
        android_root / "build.gradle.kts",
        android_root / "app" / "build.gradle.kts",
        android_root / "app" / "src" / "main" / "AndroidManifest.xml",
        android_root / "app" / "src" / "main" / "java" / "com" / "rudra" / "companion" / "MainActivity.kt",
        android_root / "app" / "src" / "main" / "java" / "com" / "rudra" / "companion" / "security" / "RequestSigner.kt",
        android_root / "app" / "src" / "main" / "java" / "com" / "rudra" / "companion" / "network" / "RudraApiClient.kt",
        android_root / "app" / "src" / "main" / "java" / "com" / "rudra" / "companion" / "remote" / "RustDeskHandoff.kt",
        android_root / "app" / "src" / "main" / "java" / "com" / "rudra" / "companion" / "devices" / "DeviceDashboardScreen.kt",
        android_root / "app" / "src" / "main" / "java" / "com" / "rudra" / "companion" / "aicontrol" / "TaskTimelineScreen.kt",
    ]
    for path in required:
        assert path.exists(), f"Missing Android companion file: {path}"
        text = path.read_text(encoding="utf-8")
        assert "hf_" not in text
        assert "AAEndVZ" not in text


def test_windows_agent_allowlists_search_web_and_core_laptop_controls():
    from runtime.agent import ALLOWLISTED_TOOL_DISPATCH

    for expected_tool in (
        "search_web",
        "open_url",
        "open_folder",
        "list_directory",
        "download_file",
        "upload_file",
        "set_system_volume",
        "media_control",
        "set_screen_brightness",
        "lock_laptop",
        "press_hotkey",
        "close_application",
        "get_system_status",
        "list_running_applications",
    ):
        assert expected_tool in ALLOWLISTED_TOOL_DISPATCH, f"Missing {expected_tool} from WindowsAgentRuntime"
