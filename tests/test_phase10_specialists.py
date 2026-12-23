"""Phase 10 tests: Isolated Indian paper-trading specialist & guarded AI Content Studio."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.db.models.specialists import ContentProjectRecord, PaperTradeRecord
from app.db.session import SessionLocal
from app.execution.executor import emergency_stop
from app.factory import create_app


@pytest.fixture(autouse=True)
def clean_specialist_state():
    emergency_stop.reset()
    with SessionLocal() as db:
        db.query(PaperTradeRecord).delete()
        db.query(ContentProjectRecord).delete()
        db.commit()
    yield
    emergency_stop.reset()


@pytest.fixture
def spec_client(auth_headers):
    app = create_app(enable_lifespan=False)
    return TestClient(app, headers=auth_headers)


def test_specialists_disabled_by_default(spec_client, monkeypatch):
    monkeypatch.setenv("SPECIALIST_INDIA_PAPER_TRADING_ENABLED", "false")
    monkeypatch.setenv("SPECIALIST_CONTENT_STUDIO_ENABLED", "false")

    r_status = spec_client.get("/api/v2/specialists/status")
    assert r_status.status_code == 200
    body = r_status.json()
    assert body["india_paper_trading_enabled"] is False
    assert body["india_live_trading_supported"] is False
    assert body["content_studio_enabled"] is False
    assert body["content_auto_publish_supported"] is False

    # Disabled paper-trading rejects orders (403)
    r_ord = spec_client.post(
        "/api/v2/specialists/india-paper/orders",
        json={"symbol": "RELIANCE.NS", "side": "BUY", "quantity": 5},
    )
    assert r_ord.status_code == 403

    # Disabled content studio rejects drafts (403)
    r_draft = spec_client.post(
        "/api/v2/specialists/content-studio/drafts",
        json={
            "title": "Local AI Demo",
            "prompt": "Explain local privacy-first AI assistants.",
            "consent_confirmed": True,
            "original_assets_only": True,
            "no_voice_or_face_cloning": True,
        },
    )
    assert r_draft.status_code == 403


def test_india_paper_trading_enforces_paper_only_risk_caps_and_no_shorting(spec_client, monkeypatch):
    monkeypatch.setenv("SPECIALIST_INDIA_PAPER_TRADING_ENABLED", "true")

    # 1. Live mode is permanently rejected (403)
    r_live = spec_client.post(
        "/api/v2/specialists/india-paper/orders",
        json={"symbol": "TCS.NS", "side": "BUY", "quantity": 2, "mode": "live"},
    )
    assert r_live.status_code == 403

    # 2. Non-Indian symbol is rejected (400)
    r_bad_sym = spec_client.post(
        "/api/v2/specialists/india-paper/orders",
        json={"symbol": "AAPL", "side": "BUY", "quantity": 2},
    )
    assert r_bad_sym.status_code == 400

    # 3. Over-concentrated order (>20% of ₹5,00,000 = ₹1,00,000) is blocked by risk cap (400)
    r_cap = spec_client.post(
        "/api/v2/specialists/india-paper/orders",
        json={"symbol": "TCS.NS", "side": "BUY", "quantity": 50},  # 50 * 4050 = 202,500 > 100,000
    )
    assert r_cap.status_code == 400
    assert "risk cap" in r_cap.json()["detail"].lower()

    # 4. Short selling without holding is blocked (400)
    r_short = spec_client.post(
        "/api/v2/specialists/india-paper/orders",
        json={"symbol": "INFY.NS", "side": "SELL", "quantity": 5},
    )
    assert r_short.status_code == 400
    assert "short" in r_short.json()["detail"].lower()

    # 5. Valid paper BUY succeeds and updates portfolio cash & holdings
    r_buy = spec_client.post(
        "/api/v2/specialists/india-paper/orders",
        json={"symbol": "INFY.NS", "side": "BUY", "quantity": 10, "rationale": "Paper test position"},
    )
    assert r_buy.status_code == 200
    buy_body = r_buy.json()
    assert buy_body["trade"]["mode"] == "paper_only"
    assert buy_body["trade"]["exchange"] == "NSE"
    assert buy_body["trade"]["notional_inr"] == 18200.0
    assert buy_body["portfolio"]["cash_inr"] == 481800.0
    assert buy_body["portfolio"]["holdings"][0]["symbol"] == "INFY.NS"
    assert buy_body["portfolio"]["holdings"][0]["quantity"] == 10

    # 6. Partial paper SELL succeeds
    r_sell = spec_client.post(
        "/api/v2/specialists/india-paper/orders",
        json={"symbol": "INFY.NS", "side": "SELL", "quantity": 4},
    )
    assert r_sell.status_code == 200
    assert r_sell.json()["portfolio"]["holdings"][0]["quantity"] == 6


def test_content_studio_enforces_consent_copyright_and_provenance(spec_client, monkeypatch):
    monkeypatch.setenv("SPECIALIST_CONTENT_STUDIO_ENABLED", "true")

    # 1. Missing required attestations -> 403
    r_no_att = spec_client.post(
        "/api/v2/specialists/content-studio/drafts",
        json={
            "title": "My Coding Vlog",
            "prompt": "Show how I built RUDRA on my laptop.",
            "consent_confirmed": True,
            "original_assets_only": False,
            "no_voice_or_face_cloning": True,
        },
    )
    assert r_no_att.status_code == 403

    # 2. Deepfake / voice clone / pirated footage request -> 403 even if checkboxes set True
    r_clone = spec_client.post(
        "/api/v2/specialists/content-studio/drafts",
        json={
            "title": "Celebrity Trailer",
            "prompt": "Create a deepfake and clone voice from a copyrighted movie clip.",
            "consent_confirmed": True,
            "original_assets_only": True,
            "no_voice_or_face_cloning": True,
        },
    )
    assert r_clone.status_code == 403
    assert "guardrail" in r_clone.json()["detail"].lower()

    # 3. Clean original Telugu-English reel brief succeeds with storyboard & provenance label
    r_ok = spec_client.post(
        "/api/v2/specialists/content-studio/drafts",
        json={
            "title": "RUDRA Privacy Architecture Walkthrough",
            "prompt": "Explain local-first AI safety tiers R0 to R3 in simple Telugu-English.",
            "content_format": "reel_short",
            "language": "te-en",
            "consent_confirmed": True,
            "original_assets_only": True,
            "no_voice_or_face_cloning": True,
        },
    )
    assert r_ok.status_code == 200
    draft = r_ok.json()
    assert draft["guardrail_status"] == "approved_draft"
    assert draft["auto_publish_supported"] is False
    assert "human review" in draft["provenance_label"].lower()
    assert len(draft["storyboard"]) == 3

    # 4. Listing saved drafts works
    r_list = spec_client.get("/api/v2/specialists/content-studio/drafts")
    assert r_list.status_code == 200
    assert r_list.json()["count"] == 1
