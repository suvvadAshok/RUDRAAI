"""Objective Stock Selection Rubric (How to Choose a Stock — Pure Business Scoring)."""
from __future__ import annotations

from typing import Any

from stock_market_tool.market_tools.advisor import generate_business_suggestion
from stock_market_tool.market_tools.fetcher import fetch_stock_history
from stock_market_tool.market_tools.patterns import analyze_technicals_and_patterns


def evaluate_stock_for_paper_trade(ticker: str, range_str: str = "6mo") -> dict[str, Any]:
    """Scores a candidate stock on 5 cold business pillars (100 points total) for paper-trading eligibility."""
    history = fetch_stock_history(ticker, range_str=range_str)
    if not history:
        return {"success": False, "ticker": ticker.upper(), "error": f"Unable to fetch quote for '{ticker}'."}

    analysis = analyze_technicals_and_patterns(history)
    suggestion = generate_business_suggestion(history, analysis)
    ind = analysis["indicators"]
    sr = analysis["support_resistance"]
    price = history["price"]

    # Pillar 1: Trend Direction (25 pts)
    trend_pts = 0
    if price > ind["sma_50"]:
        trend_pts += 15
    if price > ind["sma_20"]:
        trend_pts += 5
    if ind["sma_20"] > ind["sma_50"]:
        trend_pts += 5

    # Pillar 2: Momentum Sweet Spot (20 pts)
    rsi = ind["rsi_14"]
    if 45 <= rsi <= 65:
        mom_pts = 20
    elif 38 <= rsi < 45 or 65 < rsi <= 70:
        mom_pts = 14
    elif rsi > 74:
        mom_pts = 4  # Overbought penalty
    else:
        mom_pts = 8

    # Pillar 3: Volume & Liquidity (15 pts)
    vol_pts = 15 if ind["avg_vol_20"] >= 500_000 else (10 if ind["avg_vol_20"] >= 100_000 else 5)
    if ind["vol_ratio"] >= 1.2 and history["day_change_pct"] > 0:
        vol_pts = min(15, vol_pts + 3)

    # Pillar 4: Volatility / Stop-Loss Tightness (20 pts)
    sl_pct = suggestion["stop_loss_pct"]
    if sl_pct <= 5.5:
        risk_pts = 20
    elif sl_pct <= 7.5:
        risk_pts = 15
    elif sl_pct <= 9.5:
        risk_pts = 10
    else:
        risk_pts = 4

    # Pillar 5: Chart Structure & Support Proximity (20 pts)
    dist_sup = sr["dist_to_support_pct"]
    struct_pts = 20 if 0 <= dist_sup <= 7.0 else (14 if dist_sup <= 14.0 else 8)
    if ind["macd_hist"] > 0:
        struct_pts = min(20, struct_pts + 4)

    total = trend_pts + mom_pts + vol_pts + risk_pts + struct_pts
    grade = "A (EXECUTABLE)" if total >= 78 else ("B (WATCH / PULLBACK)" if total >= 62 else "C / D (SKIP)")

    cs = history["currency_symbol"]
    summary = (
        f"🎯 **STOCK SELECTION SCORECARD: {history['symbol']} ({history['name']})**\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"• **Total Score:** **{total}/100** — Grade: **{grade}**\n"
        f"• **Pillar Breakdown:** Trend `{trend_pts}/25` | Momentum `{mom_pts}/20` | Liquidity `{vol_pts}/15` | Risk Tightness `{risk_pts}/20` | Structure `{struct_pts}/20`\n"
        f"• **Business Call:** `{suggestion['verdict']}` | Entry `{cs}{price:,.2f}` | Stop-Loss `{cs}{suggestion['stop_loss']:,.2f}` (-{sl_pct}%) | T1 `{cs}{suggestion['target_1']:,.2f}` ({suggestion['risk_reward_ratio']})\n"
        f"• **Next Step:** "
        + (
            "Meets A-grade criteria — eligible for a planned paper-trade entry with stop-loss set."
            if total >= 78
            else "Do NOT force a trade. Either wait for pullback to SMA20/Support or skip."
        )
    )

    return {
        "success": True,
        "ticker": history["symbol"],
        "name": history["name"],
        "total_score": total,
        "grade": grade,
        "pillars": {
            "trend": trend_pts,
            "momentum": mom_pts,
            "liquidity": vol_pts,
            "risk_tightness": risk_pts,
            "structure": struct_pts,
        },
        "suggestion": suggestion,
        "display_text": summary,
    }
