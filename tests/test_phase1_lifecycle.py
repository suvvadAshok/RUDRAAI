"""Phase 1 end-to-end lifecycle tests: planner/decision/executor split, state machine, approvals, retries, cancel & emergency stop."""
from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.db.models.task import ApprovalRecord
from app.db.session import SessionLocal
from app.execution.executor import emergency_stop
from app.factory import create_app
from app.safety.devices import compute_request_signature

ROOT_DIR = Path(__file__).resolve().parent.parent


@pytest.fixture
def v2_client(auth_headers):
    emergency_stop.reset()
    app = create_app(enable_lifespan=False)
    client = TestClient(app, headers=auth_headers)
    yield client
    emergency_stop.reset()


def test_dry_run_mode_plans_without_executing_any_tool(v2_client):
    with patch("app.tools.registry.tool_registry.execute_tool") as mock_exec:
        r = v2_client.post(
            "/api/v2/tasks",
            json={
                "goal": "Check system status and list running apps",
                "mode": "dry_run",
            },
        )
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "completed"
    assert len(body["steps"]) == 2
    assert all(s["status"] == "skipped" for s in body["steps"])
    assert mock_exec.call_count == 0
    decisions = [e["decision"] for e in body["audit_events"]]
    assert decisions.count("proposed") == 2


def test_guide_mode_pauses_for_bound_approval_then_executes_and_verifies(v2_client):
    readme_path = str(ROOT_DIR / "README.md")
    r_create = v2_client.post(
        "/api/v2/tasks",
        json={
            "goal": "Check status and read project README",
            "mode": "guide",
            "steps": [
                {"tool_name": "get_system_status", "arguments": {}, "expected_result": "System telemetry returned"},
                {"tool_name": "read_file_content", "arguments": {"file_path": readme_path, "max_lines": 3}, "expected_result": "README read"},
            ],
        },
    )
    assert r_create.status_code == 200
    task = r_create.json()
    assert task["status"] == "awaiting_approval"
    # Step 1 (R0) already ran and verified; Step 2 (R2) paused for explicit approval
    assert task["steps"][0]["status"] == "completed"
    assert task["steps"][1]["status"] == "awaiting_approval"
    assert len(task["approvals"]) == 1

    approval = task["approvals"][0]
    assert approval["decision"] == "pending"
    assert approval["tool_name"] == "read_file_content"
    assert approval["target_hash"]

    # Wrong target_hash must be rejected with 409
    r_bad_hash = v2_client.post(
        f"/api/v2/tasks/{task['id']}/approve",
        json={
            "approval_id": approval["id"],
            "decision": "approved",
            "expected_target_hash": "0000000000000000",
        },
    )
    assert r_bad_hash.status_code == 409

    # Exact approval resumes execution, verifies postcondition, and records immutable audit trail
    r_ok = v2_client.post(
        f"/api/v2/tasks/{task['id']}/approve",
        json={
            "approval_id": approval["id"],
            "decision": "approved",
            "expected_target_hash": approval["target_hash"],
        },
    )
    assert r_ok.status_code == 200
    done = r_ok.json()
    assert done["status"] == "completed"
    assert done["steps"][1]["status"] == "completed"
    assert done["steps"][1]["evidence"]["result"]["status"] == "success"

    event_decisions = [e["decision"] for e in done["audit_events"]]
    assert "proposed" in event_decisions
    assert "approved" in event_decisions
    assert "executed" in event_decisions
    assert "verified" in event_decisions

    # Replay read via GET /api/v2/tasks/{id}
    r_get = v2_client.get(f"/api/v2/tasks/{task['id']}")
    assert r_get.status_code == 200
    assert r_get.json()["status"] == "completed"


def test_expired_approval_is_rejected_and_never_executes(v2_client):
    r_create = v2_client.post(
        "/api/v2/tasks",
        json={
            "goal": "Read README with expired approval",
            "mode": "guide",
            "steps": [
                {"tool_name": "read_file_content", "arguments": {"file_path": str(ROOT_DIR / "README.md"), "max_lines": 2}},
            ],
        },
    )
    task = r_create.json()
    approval_id = task["approvals"][0]["id"]

    # Force expiry in DB
    with SessionLocal() as db:
        rec = db.query(ApprovalRecord).filter(ApprovalRecord.id == approval_id).first()
        rec.expires_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=10)
        db.commit()

    r_exp = v2_client.post(
        f"/api/v2/tasks/{task['id']}/approve",
        json={"approval_id": approval_id, "decision": "approved"},
    )
    assert r_exp.status_code == 409
    assert "expired" in r_exp.json()["detail"].lower()


def test_denied_approval_and_task_cancellation_block_queued_steps(v2_client):
    r_create = v2_client.post(
        "/api/v2/tasks",
        json={
            "goal": "Two-step gated workflow",
            "mode": "guide",
            "steps": [
                {"tool_name": "read_file_content", "arguments": {"file_path": str(ROOT_DIR / "README.md"), "max_lines": 2}},
                {"tool_name": "get_system_status", "arguments": {}},
            ],
        },
    )
    task = r_create.json()
    approval_id = task["approvals"][0]["id"]

    r_deny = v2_client.post(
        f"/api/v2/tasks/{task['id']}/approve",
        json={"approval_id": approval_id, "decision": "denied"},
    )
    assert r_deny.status_code == 200
    denied_task = r_deny.json()
    assert denied_task["status"] == "cancelled"
    assert all(s["status"] == "cancelled" for s in denied_task["steps"])

    # Also test explicit cancel endpoint on a paused task
    r_create2 = v2_client.post(
        "/api/v2/tasks",
        json={
            "goal": "Cancel me mid-plan",
            "mode": "guide",
            "steps": [
                {"tool_name": "read_file_content", "arguments": {"file_path": str(ROOT_DIR / "README.md"), "max_lines": 2}},
            ],
        },
    )
    t2 = r_create2.json()
    r_cancel = v2_client.post(f"/api/v2/tasks/{t2['id']}/cancel", json={"reason": "User aborted"})
    assert r_cancel.status_code == 200
    assert r_cancel.json()["status"] == "cancelled"
    assert any(e["decision"] == "cancelled" for e in r_cancel.json()["audit_events"])


def test_idempotent_step_retries_transient_failure_and_succeeds(v2_client):
    calls = {"n": 0}

    def _flaky_exec(name, arguments, *, approved=False):
        calls["n"] += 1
        if calls["n"] == 1:
            return {"success": False, "error": "Transient hiccup"}
        return {"success": True, "result": {"status": "success", "ok": True}}

    with patch("app.execution.executor.tool_registry.execute_tool", side_effect=_flaky_exec):
        r = v2_client.post(
            "/api/v2/tasks",
            json={
                "goal": "Test retry resilience",
                "mode": "drive",
                "steps": [
                    {"tool_name": "get_system_status", "arguments": {}, "idempotent": True, "max_retries": 1},
                ],
            },
        )
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "completed"
    assert body["steps"][0]["attempts"] == 2
    assert calls["n"] == 2


def test_emergency_stop_cancels_active_tasks_and_blocks_new_ones(v2_client):
    r_create = v2_client.post(
        "/api/v2/tasks",
        json={
            "goal": "Waiting task during emergency",
            "mode": "guide",
            "steps": [
                {"tool_name": "read_file_content", "arguments": {"file_path": str(ROOT_DIR / "README.md"), "max_lines": 2}},
            ],
        },
    )
    tid = r_create.json()["id"]

    r_stop = v2_client.post("/api/v2/emergency-stop")
    assert r_stop.status_code == 200
    assert r_stop.json()["active"] is True
    assert r_stop.json()["cancelled_tasks"] >= 1

    # Waiting task is now cancelled
    assert v2_client.get(f"/api/v2/tasks/{tid}").json()["status"] == "cancelled"

    # New task is rejected while emergency stop is active
    r_new = v2_client.post("/api/v2/tasks", json={"goal": "Check system status", "mode": "drive"})
    assert r_new.status_code == 200
    assert r_new.json()["status"] == "cancelled"

    # Reset resumes normal operation
    r_reset = v2_client.post("/api/v2/emergency-stop/reset")
    assert r_reset.status_code == 200
    assert r_reset.json()["active"] is False

    r_after = v2_client.post("/api/v2/tasks", json={"goal": "Check system status", "mode": "drive"})
    assert r_after.status_code == 200
    assert r_after.json()["status"] == "completed"


def test_v2_device_pair_hmac_call_tools_remote_session_and_observation(v2_client):
    # 1. Pair a new Android device via /api/v2/devices/pair
    r_pair = v2_client.post("/api/v2/devices/pair", json={"label": "Ashok Pixel", "device_type": "android"})
    assert r_pair.status_code == 200
    dev = r_pair.json()["device"]
    secret = r_pair.json()["device_secret"]

    # 2. List devices (sanitized)
    r_list = v2_client.get("/api/v2/devices")
    assert r_list.status_code == 200
    assert any(d["id"] == dev["id"] for d in r_list.json()["devices"])

    # 3. Call /api/v2/tools using ONLY the paired device's HMAC-SHA256 signature
    raw_client = TestClient(create_app(enable_lifespan=False))
    ts = str(int(time.time()))
    nonce = "v2-device-nonce-1"
    sig = compute_request_signature(
        device_secret=secret,
        timestamp=ts,
        nonce=nonce,
        method="GET",
        path="/api/v2/tools",
    )
    r_tools = raw_client.get(
        "/api/v2/tools",
        headers={"X-Device-Id": dev["id"], "X-Timestamp": ts, "X-Nonce": nonce, "X-Signature": sig},
    )
    assert r_tools.status_code == 200
    assert r_tools.json()["count"] >= 50

    # 4. Manual remote session handoff (independent of AI, no raw credentials)
    r_rem = v2_client.post("/api/v2/remote-session", json={"device_id": dev["id"], "provider": "rustdesk"})
    assert r_rem.status_code == 200
    rem = r_rem.json()
    assert rem["independent_of_ai"] is True
    assert rem["handoff_uri"] == "rustdesk://connect"
    assert secret not in str(rem)

    # 5. Observation session requires explicit consent
    r_no_consent = v2_client.post("/api/v2/observation/session", json={"device_id": dev["id"], "consent_granted": False})
    assert r_no_consent.status_code == 403

    r_obs = v2_client.post("/api/v2/observation/session", json={"device_id": dev["id"], "mode": "on_demand", "consent_granted": True})
    assert r_obs.status_code == 200
    obs = r_obs.json()
    assert obs["status"] == "active"
    assert obs["indicator_visible"] is True

    r_obs_stop = v2_client.post(f"/api/v2/observation/session/{obs['id']}/stop")
    assert r_obs_stop.status_code == 200
    assert r_obs_stop.json()["status"] == "stopped"
    assert r_obs_stop.json()["indicator_visible"] is False

    # 6. Revoke device
    r_rev = v2_client.post(f"/api/v2/devices/{dev['id']}/revoke")
    assert r_rev.status_code == 200
    assert r_rev.json()["revoked"] is True
