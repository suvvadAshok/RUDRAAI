"""Phase 6 tests: Push-to-talk consent, visible mic indicator, barge-in interruption, Telugu-English, and screen pipeline."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.factory import create_app
from app.voice.telugu_english import evaluate_telugu_english_baseline

ROOT_DIR = Path(__file__).resolve().parent.parent


@pytest.fixture
def voice_client(auth_headers):
    app = create_app(enable_lifespan=False)
    return TestClient(app, headers=auth_headers)


def test_voice_session_enforces_mic_consent_visible_indicator_and_text_fallback(voice_client):
    # 1. Activating microphone without consent must be rejected (403)
    r_deny = voice_client.post(
        "/api/v2/voice/session",
        json={"mode": "push_to_talk", "mic_active": True, "consent_granted": False},
    )
    assert r_deny.status_code == 403

    # 2. Consented push-to-talk forces indicator_visible=True
    r_ok = voice_client.post(
        "/api/v2/voice/session",
        json={"mode": "push_to_talk", "mic_active": True, "consent_granted": True},
    )
    assert r_ok.status_code == 200
    body = r_ok.json()
    assert body["mic_active"] is True
    assert body["indicator_visible"] is True
    assert body["text_only_fallback_available"] is True

    # 3. Graceful text-only fallback disables mic and indicator
    r_text = voice_client.post(
        "/api/v2/voice/session",
        json={"mode": "text_only", "mic_active": False, "consent_granted": False},
    )
    assert r_text.status_code == 200
    assert r_text.json()["mode"] == "text_only"
    assert r_text.json()["mic_active"] is False
    assert r_text.json()["indicator_visible"] is False


def test_voice_barge_in_interruption_and_telugu_english_confirmations(voice_client):
    r_intr = voice_client.post("/api/v2/voice/interrupt", json={"reason": "User said aapu"})
    assert r_intr.status_code == 200
    intr = r_intr.json()
    assert intr["interrupted"] is True
    assert intr["interruption_latency_ms"] >= 0.0

    # Status reflects recorded interruption count
    st = voice_client.get("/api/v2/voice/status").json()
    assert st["interruption_count"] >= 1

    # Telugu-English normalization & sensitive confirmation repeat
    r_norm = voice_client.post(
        "/api/v2/voice/normalize",
        json={
            "transcript": "Rudra naa laptop status cheppu",
            "confirm_tool": "delete_memory",
            "confirm_target": "profile/user_name",
            "confirm_effect": "permanently remove saved name",
            "confirm_risk_tier": "R2",
        },
    )
    assert r_norm.status_code == 200
    norm = r_norm.json()
    assert norm["detected_intent"] == "system_status"
    assert norm["barge_in_detected"] is False
    assert "delete memory" in norm["spoken_confirmation"].lower()
    assert "profile/user_name" in norm["spoken_confirmation"]

    # Barge-in phrase in Telugu script detected immediately
    r_stop = voice_client.post("/api/v2/voice/normalize", json={"transcript": "ఆపు వద్దు"})
    assert r_stop.status_code == 200
    assert r_stop.json()["barge_in_detected"] is True
    assert r_stop.json()["detected_intent"] == "barge_in_stop"


def test_multimodal_screen_pipeline_enforces_consent_and_sensitive_redaction(voice_client):
    # 1. Without an active ObservationSession -> 403
    r_unconsented = voice_client.post(
        "/api/v2/voice/multimodal/propose",
        json={"observation_session_id": "nonexistent-session", "user_prompt": "laptop status cheppu", "mode": "dry_run"},
    )
    assert r_unconsented.status_code == 403

    # 2. Start a consented ObservationSession
    obs = voice_client.post("/api/v2/observation/session", json={"mode": "on_demand", "consent_granted": True}).json()

    # 3. Sensitive window blocks automated proposal (403)
    r_sens = voice_client.post(
        "/api/v2/voice/multimodal/propose",
        json={
            "observation_session_id": obs["id"],
            "user_prompt": "laptop status cheppu",
            "mode": "dry_run",
            "override_window_title": "Bitwarden Password Manager",
        },
    )
    assert r_sens.status_code == 403
    assert "redacted" in r_sens.json()["detail"].lower()

    # 4. Safe window produces redacted observation + validated dry_run plan
    r_ok = voice_client.post(
        "/api/v2/voice/multimodal/propose",
        json={
            "observation_session_id": obs["id"],
            "user_prompt": "Rudra naa laptop status cheppu",
            "mode": "dry_run",
            "override_window_title": "RUDRA - VS Code",
        },
    )
    assert r_ok.status_code == 200
    body = r_ok.json()
    assert body["observation"]["redacted"] is False
    assert body["normalized_prompt"]["detected_intent"] == "system_status"
    assert body["task"]["status"] == "completed"
    assert body["task"]["mode"] == "dry_run"

    # 5. Stopping observation session immediately blocks subsequent multimodal proposals
    voice_client.post(f"/api/v2/observation/session/{obs['id']}/stop")
    r_after_stop = voice_client.post(
        "/api/v2/voice/multimodal/propose",
        json={"observation_session_id": obs["id"], "user_prompt": "laptop status cheppu", "mode": "dry_run"},
    )
    assert r_after_stop.status_code == 403


def test_telugu_english_voice_baseline_and_cli():
    rep = evaluate_telugu_english_baseline()
    assert rep["overall_pass"] is True
    assert rep["metrics"]["telugu_english_intent_accuracy"] == 1.0
    assert rep["metrics"]["barge_in_detection_accuracy"] == 1.0

    proc = subprocess.run(
        [sys.executable, str(ROOT_DIR / "scripts" / "measure_voice_baseline.py"), "--json"],
        check=False,
        cwd=str(ROOT_DIR),
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert proc.returncode == 0, f"measure_voice_baseline failed: {proc.stderr}\n{proc.stdout}"
    payload = json.loads(proc.stdout)
    assert payload["overall_pass"] is True
