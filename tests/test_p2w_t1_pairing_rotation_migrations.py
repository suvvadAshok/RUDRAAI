"""Ticket P2W-1 tests: One-time expiring pairing challenges, device credential rotation, and versioned SQLite migrations."""
from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.db.migrations import list_applied_migrations, run_migrations
from app.db.models.device import PairingChallengeRecord
from app.db.models.task import ActionEventRecord
from app.db.session import SessionLocal
from app.factory import create_app
from app.safety.devices import compute_request_signature


@pytest.fixture
def p2w_client(auth_headers):
    app = create_app(enable_lifespan=False)
    return TestClient(app, headers=auth_headers)


def test_versioned_migrations_are_idempotent_and_inspectable(p2w_client):
    first = run_migrations()
    second = run_migrations()
    assert len(first) == len(second)
    versions = [m["version"] for m in list_applied_migrations()]
    assert "0001_initial_schema" in versions
    assert "0002_pairing_challenges_and_device_rotation" in versions

    r = p2w_client.get("/api/v2/ops/migrations")
    assert r.status_code == 200
    body = r.json()
    assert body["count"] >= 2
    assert any(m["version"] == "0002_pairing_challenges_and_device_rotation" for m in body["migrations"])


def test_one_time_pairing_challenge_redeem_replay_wrong_code_and_expiry(p2w_client):
    # 1. Issue a one-time pairing challenge
    r_ch = p2w_client.post(
        "/api/v2/devices/pairing-challenge",
        json={"label_hint": "Ashok Android", "device_type": "android", "ttl_seconds": 120},
    )
    assert r_ch.status_code == 200
    ch = r_ch.json()
    cid = ch["challenge_id"]
    raw_code = ch["pairing_code"]

    # Raw pairing code must NOT be stored in DB or audit logs
    with SessionLocal() as db:
        row = db.query(PairingChallengeRecord).filter(PairingChallengeRecord.id == cid).first()
        assert row is not None
        assert row.code_hash != raw_code
        assert raw_code not in row.code_hash
        audit_rows = db.query(ActionEventRecord).filter(ActionEventRecord.tool_name == "device_pairing_challenge").all()
        assert all(raw_code not in (ev.sanitized_summary or "") for ev in audit_rows)

    # 2. Wrong pairing code -> 403
    r_wrong = p2w_client.post(
        "/api/v2/devices/pair",
        json={"label": "Ashok Android", "device_type": "android", "challenge_id": cid, "pairing_code": "wrong-code"},
    )
    assert r_wrong.status_code == 403

    # 3. Valid challenge + code -> succeeds once
    r_ok = p2w_client.post(
        "/api/v2/devices/pair",
        json={"label": "Ashok Android", "device_type": "android", "challenge_id": cid, "pairing_code": raw_code},
    )
    assert r_ok.status_code == 200
    assert r_ok.json()["device"]["status"] == "active"

    # 4. Replaying the same challenge -> 403
    r_replay = p2w_client.post(
        "/api/v2/devices/pair",
        json={"label": "Attacker Clone", "device_type": "android", "challenge_id": cid, "pairing_code": raw_code},
    )
    assert r_replay.status_code == 403

    # 5. Expired challenge -> 403
    r_ch2 = p2w_client.post(
        "/api/v2/devices/pairing-challenge",
        json={"label_hint": "Expired Phone", "device_type": "android", "ttl_seconds": 60},
    )
    ch2 = r_ch2.json()
    with SessionLocal() as db:
        rec2 = db.query(PairingChallengeRecord).filter(PairingChallengeRecord.id == ch2["challenge_id"]).first()
        assert rec2 is not None
        rec2.expires_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=5)
        db.commit()

    r_exp = p2w_client.post(
        "/api/v2/devices/pair",
        json={
            "label": "Expired Phone",
            "device_type": "android",
            "challenge_id": ch2["challenge_id"],
            "pairing_code": ch2["pairing_code"],
        },
    )
    assert r_exp.status_code == 403


def test_device_credential_rotation_immediately_invalidates_old_secret(p2w_client):
    app = create_app(enable_lifespan=False)
    raw_client = TestClient(app)

    # Pair device
    r_pair = p2w_client.post("/api/v2/devices/pair", json={"label": "Rotate Test Laptop", "device_type": "windows_agent"})
    assert r_pair.status_code == 200
    dev_id = r_pair.json()["device"]["id"]
    old_secret = r_pair.json()["device_secret"]

    # Helper to make HMAC-signed GET /api/v2/devices request
    def signed_get(secret: str, nonce: str):
        ts = str(time.time())
        sig = compute_request_signature(
            device_secret=secret,
            timestamp=ts,
            nonce=nonce,
            method="GET",
            path="/api/v2/devices",
            body=b"",
        )
        return raw_client.get(
            "/api/v2/devices",
            headers={
                "X-Device-Id": dev_id,
                "X-Timestamp": ts,
                "X-Nonce": nonce,
                "X-Signature": sig,
            },
        )

    # Old secret works before rotation
    assert signed_get(old_secret, "nonce-before-rot").status_code == 200

    # Rotate device credentials
    r_rot = p2w_client.post(f"/api/v2/devices/{dev_id}/rotate")
    assert r_rot.status_code == 200
    rot_body = r_rot.json()
    new_secret = rot_body["device_secret"]
    assert new_secret != old_secret
    assert rot_body["device"]["rotated_at"] is not None

    # Old secret is immediately rejected (both HMAC signed and direct token auth)
    assert signed_get(old_secret, "nonce-after-rot-old").status_code in (401, 403)
    assert raw_client.get("/api/v2/devices", headers={"X-Device-Id": dev_id, "X-Device-Secret": old_secret}).status_code in (401, 403)

    # New secret works immediately
    assert signed_get(new_secret, "nonce-after-rot-new").status_code == 200

    # Rotating a revoked device is forbidden (403)
    assert p2w_client.post(f"/api/v2/devices/{dev_id}/revoke").status_code == 200
    assert p2w_client.post(f"/api/v2/devices/{dev_id}/rotate").status_code == 403
