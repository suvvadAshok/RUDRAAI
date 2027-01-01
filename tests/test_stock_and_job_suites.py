"""End-to-end tests for Stock Analysis Studio, Job Search Suite, and RUDRA backend integration."""
from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "apps" / "backend"
for p in (str(REPO_ROOT), str(BACKEND_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)


def test_stock_customization_and_learning_pdf(tmp_path: Path):
    from stock_market_tool.config import filter_watchlist_by_market, load_preferences, update_preferences
    from stock_market_tool.learning.curriculum import get_lesson, list_lessons
    from stock_market_tool.learning.pdf_generator import generate_learning_pdf
    from stock_market_tool.paper_trading.pdf_generator import generate_paper_trading_pdf

    prefs_file = tmp_path / "prefs.json"
    prefs = load_preferences(path=prefs_file)
    assert prefs["mindset"] == "pure_business_zero_emotion"

    updated = update_preferences(
        market="INDIA",
        add_tickers=["INFY.NS"],
        visible_sections=["price", "patterns", "suggestion"],
        max_items_to_show=3,
        path=prefs_file,
    )
    wl = filter_watchlist_by_market(updated)
    assert all(t.endswith((".NS", ".BO")) for t in wl)
    assert len(wl) <= 3

    lessons = list_lessons()
    assert len(lessons) == 8
    assert "pizza" in get_lesson(1)["kid_analogy"].lower()
    assert "speedometer" in get_lesson("rsi")["kid_analogy"].lower()

    pdf1 = Path(generate_learning_pdf(tmp_path / "mastery.pdf"))
    pdf2 = Path(generate_paper_trading_pdf(tmp_path / "playbook.pdf"))
    assert pdf1.exists() and pdf1.stat().st_size > 10_000
    assert pdf2.exists() and pdf2.stat().st_size > 5_000


def test_stock_patterns_advisor_chart_and_paper_engine(tmp_path: Path):
    from stock_market_tool.market_tools.advisor import generate_business_suggestion
    from stock_market_tool.market_tools.charts import render_stock_chart
    from stock_market_tool.market_tools.patterns import analyze_technicals_and_patterns
    from stock_market_tool.paper_trading.engine import PaperTradingEngine

    # Synthetic clean 60-day uptrend history
    candles = []
    px = 100.0
    for i in range(60):
        o = px
        c = round(px + (0.9 if i % 3 != 0 else -0.35), 2)
        h = round(max(o, c) + 0.8, 2)
        l = round(min(o, c) - 0.6, 2)
        candles.append({
            "date": f"2026-{(i // 28) + 1:02d}-{(i % 28) + 1:02d}",
            "timestamp": 1767225600 + i * 86400,
            "open": o,
            "high": h,
            "low": l,
            "close": c,
            "volume": 1_200_000 + i * 15_000,
        })
        px = c

    history = {
        "symbol": "TEST.NS",
        "name": "Test India Corp",
        "currency": "INR",
        "currency_symbol": "₹",
        "price": candles[-1]["close"],
        "day_change_pct": 1.1,
        "high_52w": max(c["high"] for c in candles),
        "low_52w": min(c["low"] for c in candles),
        "range": "6mo",
        "candles": candles,
    }
    analysis = analyze_technicals_and_patterns(history)
    assert analysis["trend_label"] in ("STRONG UPTREND", "UPTREND / PULLBACK")
    assert analysis["technical_score"] >= 65.0
    assert len(analysis["patterns"]) >= 1

    sug = generate_business_suggestion(history, analysis)
    assert sug["stop_loss"] < history["price"] < sug["target_1"]

    chart_file = Path(render_stock_chart(history, analysis, sug, output_path=tmp_path / "test_chart.png"))
    assert chart_file.exists() and chart_file.stat().st_size > 20_000

    # Paper trading engine enforces position cap & tracks realized P&L
    eng = PaperTradingEngine(ledger_path=tmp_path / "paper.json")
    buy = eng.place_order(side="BUY", ticker="TEST.NS", quantity=20, thesis="Uptrend breakout above SMA50", override_price=150.0)
    assert buy["success"] is True
    sell = eng.place_order(side="SELL", ticker="TEST.NS", quantity=20, thesis="Target 1 hit", override_price=175.0)
    assert sell["success"] is True
    assert sell["trade"]["realized_pnl"] == 500.0

    status = eng.get_portfolio_status(live_refresh=False)
    assert status["stats"]["win_rate_pct"] == 100.0
    assert status["stats"]["expectancy_pct"] > 0


def test_job_search_resume_matcher_and_prep(tmp_path: Path):
    from job_search_tool.prep.coach import analyze_candidate_readiness, build_interview_prep_kit
    from job_search_tool.profile import load_profile
    from job_search_tool.resume.pdf_generator import generate_resume_pdf
    from job_search_tool.scout.matcher import score_listing_for_ashok

    prof = load_profile()
    assert "Ashok" in prof["full_name"]
    assert "Full-Stack" in prof["headline"]

    pdf_out = Path(generate_resume_pdf(prof, variant="fullstack", output_path=tmp_path / "resume.pdf"))
    assert pdf_out.exists() and pdf_out.stat().st_size > 5_000

    sample_job = {
        "title": "Full-Stack Software Engineer (Next.js + Python FastAPI)",
        "company": "Acme Remote AI",
        "location": "Worldwide",
        "description": "Build production React, Next.js, TypeScript, Node.js, Python FastAPI and AWS AI workflows.",
        "tags": ["full-stack", "react", "python", "aws"],
    }
    scored = score_listing_for_ashok(sample_job, prof)
    assert scored["score"] >= 80
    assert "next.js" in scored["matched_skills"] or "react" in scored["matched_skills"]
    assert scored["suspicious"] is False

    readiness = analyze_candidate_readiness()
    assert readiness["success"] is True and len(readiness["strengths"]) >= 3

    prep = build_interview_prep_kit(company="Acme Remote AI", role="Full-Stack Engineer", required_skills=["Next.js", "FastAPI"])
    assert prep["success"] is True
    assert "TrialNest" in prep["display_text"]
    assert "AdManager" in prep["display_text"]


def test_rudra_tools_and_api_routes_registered():
    import app.tools  # noqa: F401
    from app.factory import create_app
    from app.safety.policy import TOOL_POLICY_MAP
    from app.tools.registry import tool_registry

    expected_tools = [
        "stock_customized_dashboard",
        "stock_customize_view",
        "stock_analyze_with_chart",
        "stock_learn_lesson",
        "stock_paper_trade",
        "job_scout_remote_and_freelance",
        "job_build_or_tailor_resume",
        "job_prepare_for_role",
        "job_analyze_my_fit",
    ]
    for name in expected_tools:
        assert tool_registry.get_tool(name) is not None, f"Tool {name} missing from registry"
        assert name in TOOL_POLICY_MAP, f"Tool {name} missing from TOOL_POLICY_MAP"

    # Execute a safe R0 tool through the real safety policy gate!
    res = tool_registry.execute_tool("job_analyze_my_fit", {})
    assert res["success"] is True
    assert "ASHOK" in res["result"]["display_text"].upper()

    # Verify FastAPI app mounts all new routes & responds cleanly over HTTP
    from fastapi.testclient import TestClient

    app = create_app(include_voice=False, include_telegram=False, enable_lifespan=False, enforce_auth=False)
    openapi_paths = set(app.openapi().get("paths", {}).keys())
    assert "/api/v1/stock-studio/dashboard" in openapi_paths
    assert "/api/v1/stock-studio/learning/pdf/{doc_type}" in openapi_paths
    assert "/api/v1/job-hunter/scout" in openapi_paths
    assert "/api/v1/job-hunter/download/{doc_name}" in openapi_paths

    client = TestClient(app)
    r_stock = client.get("/api/v1/stock-studio/preferences")
    assert r_stock.status_code == 200
    assert r_stock.json()["mindset"] == "pure_business_zero_emotion"

    r_job = client.get("/api/v1/job-hunter/profile")
    assert r_job.status_code == 200
    assert "Ashok" in r_job.json()["full_name"]
