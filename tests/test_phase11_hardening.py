"""Phase 11 tests: Zero-secret diagnostics bundle, sanitized crash reporting, hardware benchmark, and installers."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.db.models.diagnostics import CrashReportRecord
from app.db.session import SessionLocal
from app.factory import create_app

ROOT_DIR = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def clean_crash_reports():
    with SessionLocal() as db:
        db.query(CrashReportRecord).delete()
        db.commit()
    yield


@pytest.fixture
def ops_client(auth_headers):
    app = create_app(enable_lifespan=False)
    return TestClient(app, headers=auth_headers)


def test_diagnostics_bundle_reports_posture_and_never_leaks_secrets(ops_client, monkeypatch):
    fake_api_secret = "rudra-ultra-secret-token-99999"
    fake_tg_secret = "123456789:ABCDEFGHIJKLMNOPQRSTUVWXYZ12345"
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", fake_tg_secret)
    monkeypatch.setenv("CLOUD_LLM_API_KEY", fake_api_secret)

    r = ops_client.get("/api/v2/ops/diagnostics")
    assert r.status_code == 200
    body = r.json()
    raw_json = json.dumps(body)

    assert body["health"]["database_reachable"] is True
    assert body["hardware"]["cpu_logical_cores"] >= 1
    assert body["hardware"]["ram_total_gb"] > 0
    assert body["security_posture"]["require_auth"] is True
    assert body["security_posture"]["live_trading_enabled"] is False
    assert fake_api_secret not in raw_json
    assert fake_tg_secret not in raw_json


def test_crash_reporting_redacts_secrets_and_lists_unresolved(ops_client):
    r_post = ops_client.post(
        "/api/v2/ops/crashes",
        json={
            "component": "windows_agent",
            "error_type": "ConnectionError",
            "message": "Auth failed using Bearer sk-prod-secret-1234567890",
            "traceback_text": "GET https://api.telegram.org/bot12345678:SecretBotTokenValue1234567890/getUpdates",
            "severity": "error",
        },
    )
    assert r_post.status_code == 200
    rec = r_post.json()
    assert rec["component"] == "windows_agent"
    assert "sk-prod-secret-1234567890" not in rec["sanitized_message"]
    assert "SecretBotTokenValue1234567890" not in rec["sanitized_traceback"]

    r_list = ops_client.get("/api/v2/ops/crashes?unresolved_only=true")
    assert r_list.status_code == 200
    assert r_list.json()["count"] == 1
    assert r_list.json()["crashes"][0]["id"] == rec["id"]

    # Diagnostics reflects the 1 unresolved crash report
    r_diag = ops_client.get("/api/v2/ops/diagnostics")
    assert r_diag.status_code == 200
    assert r_diag.json()["health"]["unresolved_crash_reports"] == 1


def test_hardware_benchmark_cli_and_reproducible_installers():
    proc = subprocess.run(
        [sys.executable, str(ROOT_DIR / "scripts" / "benchmark_hardware.py"), "--json"],
        cwd=str(ROOT_DIR),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    report = json.loads(proc.stdout)
    assert report["overall_pass"] is True
    assert report["host"]["ram_total_gb"] > 0
    assert report["workloads"]["safety_policy_avg_ms"] >= 0
    assert report["recommendation"]["code"]

    ps1 = ROOT_DIR / "scripts" / "install_rudra.ps1"
    sh = ROOT_DIR / "scripts" / "install_rudra.sh"
    doc = ROOT_DIR / "docs" / "production-hardening.md"
    assert ps1.exists() and "generate_inventory.py" in ps1.read_text(encoding="utf-8")
    assert sh.exists() and "generate_inventory.py" in sh.read_text(encoding="utf-8")
    assert doc.exists() and "benchmark_hardware.py" in doc.read_text(encoding="utf-8")
