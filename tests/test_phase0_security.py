"""Security, device auth, policy enforcement, and observability tests (Phase 0 / Tickets 04-07)."""
from __future__ import annotations

import logging
import os
import time
from pathlib import Path

from fastapi.testclient import TestClient

from app.factory import create_app
from app.observability.redaction import SecretRedactionFilter, redact_secrets
from app.safety.devices import compute_request_signature, device_registry
from app.services.laptop_bridge_service import laptop_bridge_service
from app.tools.registry import tool_registry

ROOT_DIR = Path(__file__).resolve().parent.parent


def _client() -> TestClient:
    return TestClient(create_app(enable_lifespan=False))


# ---------------------------------------------------------------------------
# Ticket 04 — Central API Authentication & Authorization
# ---------------------------------------------------------------------------

def test_public_health_is_accessible_without_auth():
    client = _client()
    assert client.get("/").status_code == 200
    r = client.get("/api/v1/health")
    assert r.status_code == 200
    body = r.json()
    assert body["database"]["connected"] is True
    assert "X-Correlation-ID" in r.headers


def test_sensitive_endpoints_reject_missing_and_invalid_auth():
    client = _client()
    for method, path in [
        ("GET", "/api/v1/agent/tools"),
        ("POST", "/api/v1/agent/execute"),
        ("GET", "/api/v1/memory/"),
        ("GET", "/api/v1/email/status"),
        ("GET", "/api/v1/phone/status"),
        ("GET", "/api/v1/telegram/status"),
        ("GET", "/api/v1/models/"),
    ]:
        unauth = client.request(method, path)
        assert unauth.status_code == 401, f"{method} {path} should require auth, got {unauth.status_code}"

        bad = client.request(method, path, headers={"Authorization": "Bearer wrong-token-xyz"})
        assert bad.status_code == 403, f"{method} {path} should reject wrong token, got {bad.status_code}"


def test_valid_bearer_and_rudra_header_tokens_succeed(auth_headers):
    client = _client()
    r1 = client.get("/api/v1/agent/tools", headers=auth_headers)
    assert r1.status_code == 200

    r2 = client.get("/api/v1/agent/tools", headers={"X-Rudra-Token": os.environ["RUDRA_API_TOKEN"]})
    assert r2.status_code == 200


# ---------------------------------------------------------------------------
# Ticket 06 — Per-Device Identity, Signed Expiry, Replay Protection & Revocation
# ---------------------------------------------------------------------------

def test_device_hmac_signing_replay_expiry_tamper_and_revocation():
    client = _client()
    reg = device_registry.register_device(label="Pytest Laptop", device_type="windows_agent")
    device_id = reg["device"]["id"]
    device_secret = reg["device_secret"]

    # Ensure list_devices never exposes secret/hash
    listed = device_registry.list_devices()
    matching = [d for d in listed if d["id"] == device_id]
    assert len(matching) == 1
    assert "secret_hash" not in matching[0]
    assert "signing_key_sealed" not in matching[0]
    assert "device_secret" not in matching[0]

    path = "/api/v1/agent/tools"
    ts = str(int(time.time()))
    nonce = "nonce-unique-001"
    sig = compute_request_signature(
        device_secret=device_secret,
        timestamp=ts,
        nonce=nonce,
        method="GET",
        path=path,
    )
    signed_headers = {
        "X-Device-Id": device_id,
        "X-Timestamp": ts,
        "X-Nonce": nonce,
        "X-Signature": sig,
    }

    # 1. Valid signed request passes
    r_ok = client.get(path, headers=signed_headers)
    assert r_ok.status_code == 200

    # 2. Replayed nonce is rejected
    r_replay = client.get(path, headers=signed_headers)
    assert r_replay.status_code == 403
    assert "Replayed" in r_replay.json()["detail"]

    # 3. Expired timestamp is rejected
    old_ts = str(int(time.time()) - 600)
    old_sig = compute_request_signature(
        device_secret=device_secret,
        timestamp=old_ts,
        nonce="nonce-expired-002",
        method="GET",
        path=path,
    )
    r_exp = client.get(
        path,
        headers={
            "X-Device-Id": device_id,
            "X-Timestamp": old_ts,
            "X-Nonce": "nonce-expired-002",
            "X-Signature": old_sig,
        },
    )
    assert r_exp.status_code == 403
    assert "expired" in r_exp.json()["detail"].lower()

    # 4. Tampered path with valid signature for another path is rejected
    fresh_ts = str(int(time.time()))
    sig_other = compute_request_signature(
        device_secret=device_secret,
        timestamp=fresh_ts,
        nonce="nonce-tamper-003",
        method="GET",
        path="/api/v1/memory/",
    )
    r_tamper = client.get(
        path,
        headers={
            "X-Device-Id": device_id,
            "X-Timestamp": fresh_ts,
            "X-Nonce": "nonce-tamper-003",
            "X-Signature": sig_other,
        },
    )
    assert r_tamper.status_code == 403

    # 5. Revoked device is rejected immediately
    assert device_registry.revoke_device(device_id) is True
    sig_rev = compute_request_signature(
        device_secret=device_secret,
        timestamp=str(int(time.time())),
        nonce="nonce-revoked-004",
        method="GET",
        path=path,
    )
    r_rev = client.get(
        path,
        headers={
            "X-Device-Id": device_id,
            "X-Timestamp": str(int(time.time())),
            "X-Nonce": "nonce-revoked-004",
            "X-Signature": sig_rev,
        },
    )
    assert r_rev.status_code == 403
    assert "revoked" in r_rev.json()["detail"].lower()


def test_bridge_secret_never_derives_from_telegram_token(monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "LAPTOP_BRIDGE_SECRET", None)
    monkeypatch.setattr(settings, "RUDRA_API_TOKEN", None)
    monkeypatch.delenv("LAPTOP_BRIDGE_SECRET", raising=False)
    monkeypatch.delenv("RUDRA_API_TOKEN", raising=False)
    monkeypatch.setattr(settings, "TELEGRAM_BOT_TOKEN", "123456:FAKE_TELEGRAM_TOKEN_FOR_TEST_ONLY")

    assert laptop_bridge_service.get_bridge_secret() == ""


# ---------------------------------------------------------------------------
# Ticket 05 — Shell Allowlist, Filesystem Root & Sensitive File Protection, R3 Kill Switches
# ---------------------------------------------------------------------------

def test_shell_allowlist_blocks_injection_and_arbitrary_commands():
    for bad_cmd in [
        "Write-Output 'arbitrary'",
        "Get-Date; whoami",
        "hostname | clip",
        "whoami & calc.exe",
        "Get-Date $(whoami)",
        "rmdir /s /q c:\\",
        "",
    ]:
        res = tool_registry.execute_tool("run_command", {"command": bad_cmd})
        assert res["success"] is False, f"Command should be blocked: {bad_cmd!r}"
        assert res.get("blocked") is True

    ok_res = tool_registry.execute_tool("run_command", {"command": "hostname"})
    assert ok_res["success"] is True
    assert ok_res["result"]["status"] == "success"
    assert len(ok_res["result"]["stdout"]) > 0


def test_filesystem_blocks_path_traversal_and_sensitive_files():
    # Reading .env inside approved root must be blocked
    env_res = tool_registry.execute_tool("read_file_content", {"file_path": str(ROOT_DIR / ".env")})
    assert env_res["success"] is False
    assert env_res.get("blocked") is True

    # Traversal into .env or outside approved root must be blocked
    trav_res = tool_registry.execute_tool(
        "read_file_content",
        {"file_path": str(ROOT_DIR / "docs" / ".." / ".env")},
    )
    assert trav_res["success"] is False
    assert trav_res.get("blocked") is True

    outside_path = r"C:\Windows\System32\drivers\etc\hosts" if os.name == "nt" else "/etc/hosts"
    outside_res = tool_registry.execute_tool(
        "read_file_content",
        {"file_path": outside_path},
    )
    assert outside_res["success"] is False
    assert outside_res.get("blocked") is True

    # Reading non-sensitive file inside approved root succeeds
    ok_res = tool_registry.execute_tool(
        "read_file_content",
        {"file_path": str(ROOT_DIR / "README.md"), "max_lines": 5},
    )
    assert ok_res["success"] is True
    assert ok_res["result"]["status"] == "success"


def test_high_risk_r3_tools_blocked_by_default():
    for tool_name, args in [
        ("execute_stock_trade", {"side": "BUY", "ticker": "AAPL", "quantity": 1}),
        ("build_test_and_deploy_code", {"task_description": "test", "auto_deploy": True}),
        ("write_or_edit_code_file", {"relative_path": "x.py", "content": "print(1)"}),
        ("deploy_workspace_to_cloud", {"commit_message": "test"}),
        ("call_or_message_on_phone", {"action": "call", "number": "1234567890"}),
    ]:
        res = tool_registry.execute_tool(tool_name, args)
        assert res["success"] is False, f"Tool '{tool_name}' should be blocked by default"
        assert res.get("blocked") is True
        assert res.get("requires_approval") is True


# ---------------------------------------------------------------------------
# Ticket 07 — Observability: Correlation IDs & Secret Redaction
# ---------------------------------------------------------------------------

def test_correlation_id_echoed_on_responses(auth_headers):
    client = _client()
    r = client.get("/api/v1/health", headers={"X-Correlation-ID": "cid-trace-9988"})
    assert r.status_code == 200
    assert r.headers["X-Correlation-ID"] == "cid-trace-9988"


def test_secret_redaction_strips_telegram_bearer_and_headers():
    sample = (
        "GET https://api.telegram.org/bot123456789:AAFakeSecretTokenValue1234567890/getUpdates "
        "Authorization: Bearer super_secret_token_value hf_AbCdEfGhIjKlMnOpQr "
        "X-Bridge-Secret: topsecretbridge123 password=my_gmail_app_pwd"
    )
    redacted = redact_secrets(sample)
    assert "AAFakeSecretTokenValue1234567890" not in redacted
    assert "super_secret_token_value" not in redacted
    assert "hf_AbCdEfGhIjKlMnOpQr" not in redacted
    assert "topsecretbridge123" not in redacted
    assert "my_gmail_app_pwd" not in redacted
    assert "bot<REDACTED>" in redacted

    filt = SecretRedactionFilter()
    rec = logging.LogRecord(
        name="httpx",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="HTTP Request: GET https://api.telegram.org/bot987654321:AAAnotherSecretTokenXYZ123456/getUpdates",
        args=(),
        exc_info=None,
    )
    assert filt.filter(rec) is True
    assert "AAAnotherSecretTokenXYZ123456" not in rec.getMessage()


def test_x_rudra_token_takes_precedence_over_private_hf_bearer(auth_headers):
    """When Private HF Space requires Authorization: Bearer <hf_token>, X-Rudra-Token must win for RUDRA auth."""
    client = _client()
    rudra_token = auth_headers["Authorization"].split(" ", 1)[1]

    r_ok = client.get(
        "/api/v2/devices",
        headers={
            "Authorization": "Bearer proxy-hf-space-token-ignored-by-rudra",
            "X-Rudra-Token": rudra_token,
        },
    )
    assert r_ok.status_code == 200

    r_bad = client.get(
        "/api/v2/devices",
        headers={
            "Authorization": f"Bearer {rudra_token}",
            "X-Rudra-Token": "wrong-rudra-token",
        },
    )
    assert r_bad.status_code == 403
