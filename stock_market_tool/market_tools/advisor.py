"""Pure Business-Mindset Stock Suggestion Engine & Customized Dashboard.

Zero sentiments. Zero FOMO. Zero emotional storytelling.
Every suggestion is computed from:
- Trend structure (Price vs SMA20 / SMA50 / SMA200)
- Momentum health (RSI sweet spot vs overbought penalty, MACD)
- Volatility & Support-based Hard Stop-Loss (ATR / Support floor)
- Realistic Target & Risk-to-Reward Ratio (>= 2.0 minimum gate)
- User's customized watchlist & visible sections (never dumps unwanted lists!)
"""
from __future__ import annotations

from typing import Any

from stock_market_tool.config import filter_watchlist_by_market, load_preferences
from stock_market_tool.market_tools.charts import render_stock_chart
from stock_market_tool.market_tools.fetcher import (
    fetch_stock_history,
    fetch_stock_news,
    fetch_vendor_fundamentals,
)
from stock_market_tool.market_tools.patterns import analyze_technicals_and_patterns


def generate_business_suggestion(
    history: dict[str, Any],
    analysis: dict[str, Any],
    prefs: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Produces a cold, numbers-first business action plan with exact entry, stop-loss, target, and R:R."""
    cfg = prefs or load_preferences()
    risk_cfg = cfg.get("risk_rules") or {}
    default_sl_pct = float(risk_cfg.get("default_stop_loss_pct", 6.0))
    min_rr = float(risk_cfg.get("min_risk_reward_ratio", 2.0))
    max_risk_pct = float(risk_cfg.get("max_risk_per_trade_pct", 1.5))
    max_pos_pct = float(risk_cfg.get("max_position_size_pct", 20.0))

    ind = analysis.get("indicators") or {}
    sr = analysis.get("support_resistance") or {}
    score = float(analysis.get("technical_score", 50.0))
    price = float(ind.get("price") or history.get("price") or 0.0)
    sma20 = float(ind.get("sma_20") or price)
    sma50 = float(ind.get("sma_50") or price)
    rsi14 = float(ind.get("rsi_14") or 50.0)
    atr14 = float(ind.get("atr_14") or (price * 0.02))
    support = float(sr.get("support") or (price * 0.94))
    resistance = float(sr.get("resistance") or (price * 1.12))

    # Calculate disciplined Stop-Loss (tightest logical floor between 2x ATR and Support, capped at default_sl_pct..10%)
    atr_stop = round(price - (2.0 * atr14), 2)
    pct_stop = round(price * (1.0 - default_sl_pct / 100.0), 2)
    support_stop = round(support * 0.985, 2)
    candidate_stop = max(min(atr_stop, pct_stop), price * 0.90)
    if support_stop < price and (price - support_stop) / max(price, 0.01) <= 0.09:
        stop_loss = min(candidate_stop, support_stop)
    else:
        stop_loss = candidate_stop
    stop_loss = round(max(0.01, stop_loss), 2)

    risk_per_share = max(0.01, round(price - stop_loss, 2))
    risk_pct = round((risk_per_share / price * 100.0), 2) if price else 0.0

    # Target 1 (2x risk minimum) and Target 2 (3x risk or resistance extension)
    target_1 = round(price + (risk_per_share * max(min_rr, 2.0)), 2)
    target_2 = round(max(resistance * 1.05, price + risk_per_share * 3.0), 2)
    reward_per_share = round(target_1 - price, 2)
    rr_ratio = round(reward_per_share / risk_per_share, 2)

    # 6-Gate Business Checklist
    gates = {
        "uptrend_above_sma50": price > sma50,
        "short_term_aligned": price >= sma20 * 0.985,
        "not_overheated_rsi": rsi14 < float((cfg.get("filters") or {}).get("avoid_overbought_rsi", 75)),
        "positive_score": score >= float((cfg.get("filters") or {}).get("min_score", 60)),
        "acceptable_volatility": risk_pct <= 9.5,
        "math_meets_min_rr": rr_ratio >= min_rr,
    }
    passed_gates = sum(1 for v in gates.values() if v)

    # Cold Business Verdict
    reasons: list[str] = []
    if passed_gates >= 5 and score >= 70 and rsi14 <= 70:
        verdict = "BUY / ACCUMULATE ON PLAN"
        reasons.append(f"Passed {passed_gates}/6 business gates with quantitative score {score}/100.")
        reasons.append(f"Trend is intact (Price above SMA50 {sma50}) and RSI ({rsi14}) is not overheated.")
    elif price > sma50 and rsi14 > 70:
        verdict = "WAIT FOR PULLBACK (DO NOT CHASE)"
        reasons.append(f"Strong trend, but RSI is stretched at {rsi14}. Business rule: never pay peak FOMO prices.")
        reasons.append(f"Ideal pullback entry zone near SMA20 ({sma20}).")
    elif passed_gates >= 4:
        verdict = "WATCHLIST — WAIT FOR CONFIRMATION"
        reasons.append(f"Passed {passed_gates}/6 gates (Score {score}/100). Setup is developing, not yet A-grade.")
    else:
        verdict = "AVOID / CAPITAL PROTECTION"
        reasons.append(f"Only passed {passed_gates}/6 gates (Score {score}/100). Price structure is weak or below SMA50 ({sma50}).")
        reasons.append("Business rule: cash is a position. Do not buy weak stocks hoping for a miracle.")

    # Position Sizing Math (example per 100,000 unit capital)
    max_capital_by_risk_pct = round(min(max_pos_pct, (max_risk_pct / max(risk_pct, 0.5)) * 100.0), 1)

    return {
        "verdict": verdict,
        "gates_passed": f"{passed_gates}/6",
        "gates": gates,
        "entry_reference": price,
        "pullback_zone": f"{round(sma20 * 0.99, 2)} – {round(sma20 * 1.01, 2)}",
        "stop_loss": stop_loss,
        "stop_loss_pct": risk_pct,
        "target_1": target_1,
        "target_2": target_2,
        "risk_reward_ratio": f"1:{rr_ratio}",
        "suggested_max_allocation_pct": max_capital_by_risk_pct,
        "business_rationale": reasons,
        "mindset_reminder": "Execute the math, honor the stop-loss, zero emotional attachment. Educational analysis, not financial advice.",
    }


def analyze_single_stock_complete(
    ticker: str,
    *,
    range_str: str | None = None,
    include_news: bool = True,
    include_fundamentals: bool = False,
    generate_chart: bool = True,
    prefs: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Runs the complete business-mindset analysis for one stock + optional PNG graph."""
    cfg = prefs or load_preferences()
    rng = range_str or str(cfg.get("default_range") or "6mo")
    history = fetch_stock_history(ticker, range_str=rng)
    if not history:
        return {
            "success": False,
            "ticker": ticker.upper(),
            "error": f"Could not fetch live market data for '{ticker}'. For Indian NSE stocks use '.NS' (e.g. RELIANCE.NS, TCS.NS).",
        }

    analysis = analyze_technicals_and_patterns(history)
    suggestion = generate_business_suggestion(history, analysis, prefs=cfg)
    news = fetch_stock_news(history["symbol"], limit=5) if include_news else []
    fundamentals = fetch_vendor_fundamentals(history["symbol"]) if include_fundamentals else ""
    chart_path = render_stock_chart(history, analysis, suggestion) if generate_chart else None

    cs = history["currency_symbol"]
    ind = analysis["indicators"]
    sr = analysis["support_resistance"]

    lines = [
        f"📊 **BUSINESS STOCK BRIEF: {history['symbol']} — {history['name']}**",
        "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━",
        f"**Verdict:** `{suggestion['verdict']}` *(Score: **{analysis['technical_score']}/100** | Gates: **{suggestion['gates_passed']}** | Trend: **{analysis['trend_label']}**)*",
        f"**Live Price:** **{cs}{history['price']:,.2f}** ({history['day_change_pct']:+.2f}% today) | **52W Range:** {cs}{history['low_52w']:,.2f} – {cs}{history['high_52w']:,.2f} *(Position: {ind['pos_52w_pct']}%)*",
        f"**Returns:** 1M `{ind['return_1m_pct']:+.1f}%` | 3M `{ind['return_3m_pct']:+.1f}%` | 6M `{ind['return_6m_pct']:+.1f}%`",
        f"**Indicators:** SMA20 `{cs}{ind['sma_20']}` | SMA50 `{cs}{ind['sma_50']}` | RSI(14) `{ind['rsi_14']}` | MACD `{ind['macd']}` | Vol `{ind['vol_ratio']}x`",
        f"**Key Levels:** Support `{cs}{sr['support']}` | Resistance `{cs}{sr['resistance']}`",
        "",
        "**💼 Pure Business Execution Plan (Zero Emotion):**",
        f"• **Entry Ref / Pullback Zone:** {cs}{suggestion['entry_reference']:,.2f} *(Pullback zone: {cs}{suggestion['pullback_zone']})*",
        f"• **Hard Stop-Loss:** `{cs}{suggestion['stop_loss']:,.2f}` *(-{suggestion['stop_loss_pct']}% max downside)*",
        f"• **Targets:** T1 `{cs}{suggestion['target_1']:,.2f}` | T2 `{cs}{suggestion['target_2']:,.2f}` *(R:R `{suggestion['risk_reward_ratio']}`)*",
        f"• **Max Position Size:** Up to `{suggestion['suggested_max_allocation_pct']}%` of portfolio (keeping max {cfg['risk_rules']['max_risk_per_trade_pct']}% account risk)",
    ]
    for r in suggestion["business_rationale"]:
        lines.append(f"• {r}")

    if analysis["patterns"]:
        lines.append("\n**🔍 Detected Chart & Candlestick Patterns:**")
        for p in analysis["patterns"][:6]:
            lines.append(f"• **[{p['bias']}] {p['name']}:** {p['detail']}")

    if news:
        lines.append("\n**📰 Related Headlines:**")
        for n in news[:4]:
            lines.append(f"• {n['title']} *({n['source']})*")

    if fundamentals:
        lines.append(f"\n**🏛️ SEC XBRL Fundamentals:**\n```\n{fundamentals[:900]}\n```")

    if chart_path:
        lines.append(f"\n📈 **Chart Saved:** `{chart_path}`")

    return {
        "success": True,
        "ticker": history["symbol"],
        "snapshot": {k: v for k, v in history.items() if k != "candles"},
        "candle_count": len(history["candles"]),
        "indicators": ind,
        "support_resistance": sr,
        "patterns": analysis["patterns"],
        "trend_label": analysis["trend_label"],
        "technical_score": analysis["technical_score"],
        "suggestion": suggestion,
        "news": news,
        "fundamentals": fundamentals,
        "chart_path": chart_path,
        "display_text": "\n".join(lines),
    }


def run_customized_dashboard(
    *,
    market: str | None = None,
    tickers: list[str] | None = None,
    sections: list[str] | None = None,
    generate_charts: bool | None = None,
) -> dict[str, Any]:
    """Shows ONLY the user's customized stocks & chosen sections — never dumps bloated default lists."""
    prefs = load_preferences()
    if market:
        prefs["market"] = market.upper()
    active_tickers = [t.strip().upper() for t in tickers if t.strip()] if tickers else filter_watchlist_by_market(prefs)
    visible = [s.lower() for s in sections] if sections else list(prefs.get("visible_sections") or ["price", "trend", "patterns", "suggestion"])
    make_charts = bool(generate_charts) if generate_charts is not None else ("chart" in visible)

    items: list[dict[str, Any]] = []
    blocks = [
        f"🎯 **RUDRA CUSTOM STOCK DESK** *(Market: `{prefs['market']}` | Sections: `{', '.join(visible)}` | Mindset: Pure Business)*",
        "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━",
    ]

    for sym in active_tickers:
        res = analyze_single_stock_complete(
            sym,
            include_news=("news" in visible),
            include_fundamentals=("fundamentals" in visible),
            generate_chart=make_charts,
            prefs=prefs,
        )
        if not res.get("success"):
            blocks.append(f"⚠️ **{sym}:** {res.get('error')}")
            continue

        snap = res["snapshot"]
        ind = res["indicators"]
        sug = res["suggestion"]
        cs = snap["currency_symbol"]
        card = [f"### {snap['symbol']} — {snap['name']}"]
        if "price" in visible:
            card.append(f"• **Price:** {cs}{snap['price']:,.2f} ({snap['day_change_pct']:+.2f}%) | 3M: `{ind['return_3m_pct']:+.1f}%`")
        if "trend" in visible:
            card.append(f"• **Trend:** `{res['trend_label']}` (Score `{res['technical_score']}/100`) | RSI `{ind['rsi_14']}` | SMA20 `{cs}{ind['sma_20']}` | SMA50 `{cs}{ind['sma_50']}`")
        if "patterns" in visible and res["patterns"]:
            top_pats = ", ".join(f"{p['name']} [{p['bias']}]" for p in res["patterns"][:3])
            card.append(f"• **Patterns:** {top_pats}")
        if "suggestion" in visible:
            card.append(
                f"• **Business Call:** `{sug['verdict']}` | Stop `{cs}{sug['stop_loss']}` | T1 `{cs}{sug['target_1']}` ({sug['risk_reward_ratio']})"
            )
        if "news" in visible and res["news"]:
            card.append(f"• **Top News:** {res['news'][0]['title']}")
        if res.get("chart_path"):
            card.append(f"• **Chart:** `{res['chart_path']}`")
        blocks.append("\n".join(card))
        items.append(res)

    blocks.append(
        "\n*Customize anytime: tell RUDRA to add/remove tickers, switch market (`US`/`INDIA`/`BOTH`), or toggle sections (`price, trend, patterns, news, fundamentals, suggestion, chart`).*"
    )
    return {
        "success": True,
        "preferences": prefs,
        "visible_sections": visible,
        "count": len(items),
        "items": items,
        "display_text": "\n\n".join(blocks),
    }
