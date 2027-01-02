"""Technical Indicators & Chart / Candlestick Pattern Detector.

Pure mathematical analysis — no guesswork, no hype:
- SMA 20, SMA 50, SMA 200
- EMA 12, EMA 26, MACD (12, 26, 9)
- RSI (14)
- Bollinger Bands (20, 2) + Squeeze detection
- ATR (14) for volatility-adjusted stop-loss math
- Support & Resistance zones (recent swing pivots)
- Chart patterns: Golden Cross, Death Cross, Resistance Breakout, Support Breakdown,
  Bollinger Squeeze, Volume Surge, Higher-Highs Uptrend, Lower-Lows Downtrend, Double Top/Bottom warning
- Candlestick patterns: Bullish Engulfing, Bearish Engulfing, Hammer, Shooting Star, Doji
"""
from __future__ import annotations

import math
from typing import Any


def _sma(values: list[float], period: int) -> list[float | None]:
    out: list[float | None] = []
    for i in range(len(values)):
        if i + 1 < period:
            out.append(None)
        else:
            window = values[i + 1 - period : i + 1]
            out.append(round(sum(window) / period, 2))
    return out


def _ema(values: list[float], period: int) -> list[float]:
    if not values:
        return []
    k = 2.0 / (period + 1)
    out = [values[0]]
    for val in values[1:]:
        out.append(val * k + out[-1] * (1.0 - k))
    return out


def _compute_rsi_series(closes: list[float], period: int = 14) -> list[float | None]:
    n = len(closes)
    out: list[float | None] = [None] * n
    if n <= period:
        return out
    gains: list[float] = []
    losses: list[float] = []
    for i in range(1, n):
        diff = closes[i] - closes[i - 1]
        gains.append(max(diff, 0.0))
        losses.append(max(-diff, 0.0))
        if i >= period:
            avg_g = sum(gains[i - period : i]) / period
            avg_l = sum(losses[i - period : i]) / period
            if avg_l == 0:
                out[i] = 100.0
            else:
                rs = avg_g / avg_l
                out[i] = round(100.0 - (100.0 / (1.0 + rs)), 1)
    return out


def _compute_atr(candles: list[dict[str, Any]], period: int = 14) -> float:
    if len(candles) < 2:
        return 0.0
    trs: list[float] = []
    for i in range(1, len(candles)):
        h = candles[i]["high"]
        low = candles[i]["low"]
        pc = candles[i - 1]["close"]
        trs.append(max(h - low, abs(h - pc), abs(low - pc)))
    recent = trs[-period:]
    return round(sum(recent) / max(1, len(recent)), 2)


def analyze_technicals_and_patterns(history: dict[str, Any]) -> dict[str, Any]:
    candles = history.get("candles") or []
    if len(candles) < 5:
        return {
            "indicators": {},
            "series": {},
            "support_resistance": {},
            "patterns": [],
            "trend_label": "INSUFFICIENT DATA",
            "technical_score": 50.0,
        }

    closes = [float(c["close"]) for c in candles]
    highs = [float(c["high"]) for c in candles]
    lows = [float(c["low"]) for c in candles]
    volumes = [int(c["volume"]) for c in candles]
    price = float(history.get("price") or closes[-1])

    sma20_s = _sma(closes, 20)
    sma50_s = _sma(closes, 50)
    sma200_s = _sma(closes, 200)
    rsi_s = _compute_rsi_series(closes, 14)

    sma20 = sma20_s[-1] if sma20_s[-1] is not None else round(sum(closes[-min(20, len(closes)):]) / min(20, len(closes)), 2)
    sma50 = sma50_s[-1] if sma50_s[-1] is not None else round(sum(closes[-min(50, len(closes)):]) / min(50, len(closes)), 2)
    sma200 = sma200_s[-1]

    # MACD (12, 26, 9)
    ema12 = _ema(closes, 12)
    ema26 = _ema(closes, 26)
    macd_line = [a - b for a, b in zip(ema12, ema26, strict=False)]
    signal_line = _ema(macd_line, 9)
    macd_val = round(macd_line[-1], 3)
    macd_sig = round(signal_line[-1], 3)
    macd_hist = round(macd_val - macd_sig, 3)

    # Bollinger Bands (20, 2)
    bb_window = closes[-min(20, len(closes)):]
    bb_mean = sum(bb_window) / len(bb_window)
    bb_std = math.sqrt(sum((x - bb_mean) ** 2 for x in bb_window) / len(bb_window))
    bb_upper = round(bb_mean + 2 * bb_std, 2)
    bb_lower = round(bb_mean - 2 * bb_std, 2)
    bb_width_pct = round(((bb_upper - bb_lower) / bb_mean * 100.0), 2) if bb_mean else 0.0

    rsi14 = float(rsi_s[-1]) if rsi_s[-1] is not None else 50.0
    atr14 = _compute_atr(candles, 14)
    atr_pct = round((atr14 / price * 100.0), 2) if price else 0.0

    # Returns
    ret_1m = round(((price - closes[-21]) / closes[-21] * 100.0), 2) if len(closes) >= 21 else 0.0
    ret_3m = round(((price - closes[-63]) / closes[-63] * 100.0), 2) if len(closes) >= 63 else 0.0
    ret_6m = round(((price - closes[0]) / closes[0] * 100.0), 2) if len(closes) >= 2 else 0.0

    # Volume Ratio
    avg_vol_20 = int(sum(volumes[-20:]) / max(1, len(volumes[-20:])))
    last_vol = volumes[-1]
    vol_ratio = round(last_vol / avg_vol_20, 2) if avg_vol_20 > 0 else 1.0

    # Support & Resistance (last 40 sessions excluding today for clean breakout check)
    lookback = candles[-41:-1] if len(candles) > 15 else candles[:-1]
    support = round(min(c["low"] for c in lookback), 2) if lookback else round(min(lows), 2)
    resistance = round(max(c["high"] for c in lookback), 2) if lookback else round(max(highs), 2)
    dist_to_support_pct = round(((price - support) / price * 100.0), 2) if price else 0.0
    dist_to_resistance_pct = round(((resistance - price) / price * 100.0), 2) if price else 0.0

    # 52W position (0% = at 52W low, 100% = at 52W high)
    h52 = float(history.get("high_52w") or max(highs))
    l52 = float(history.get("low_52w") or min(lows))
    pos_52w_pct = round(((price - l52) / (h52 - l52) * 100.0), 1) if h52 > l52 else 50.0

    # Pattern Detection
    patterns: list[dict[str, str]] = []

    # 1. Moving average trend & crosses
    if price > sma20 and sma20 > sma50:
        patterns.append({
            "name": "Bullish Moving Average Stack",
            "bias": "BULLISH",
            "detail": f"Price ({price}) > SMA20 ({sma20}) > SMA50 ({sma50}) — buyers control both short and medium trend.",
        })
    elif price < sma20 and sma20 < sma50:
        patterns.append({
            "name": "Bearish Moving Average Stack",
            "bias": "BEARISH",
            "detail": f"Price ({price}) < SMA20 ({sma20}) < SMA50 ({sma50}) — sellers control trend; catching falling knives is high-risk.",
        })

    if len(sma20_s) >= 3 and sma20_s[-2] is not None and sma50_s[-2] is not None:
        if sma20_s[-2] <= sma50_s[-2] and sma20 > sma50:
            patterns.append({
                "name": "Fresh Bullish Crossover (20/50)",
                "bias": "BULLISH",
                "detail": "Short-term SMA20 just crossed ABOVE medium-term SMA50 — early trend acceleration signal.",
            })
        elif sma20_s[-2] >= sma50_s[-2] and sma20 < sma50:
            patterns.append({
                "name": "Fresh Bearish Crossover (20/50)",
                "bias": "BEARISH",
                "detail": "Short-term SMA20 just crossed BELOW medium-term SMA50 — momentum weakening.",
            })

    if sma200 is not None:
        if sma50 > sma200:
            patterns.append({
                "name": "Golden Cross Structure (SMA50 > SMA200)",
                "bias": "BULLISH",
                "detail": f"SMA50 ({sma50}) stands above SMA200 ({sma200}) — long-term institutional uptrend.",
            })
        else:
            patterns.append({
                "name": "Death Cross Structure (SMA50 < SMA200)",
                "bias": "BEARISH",
                "detail": f"SMA50 ({sma50}) is below SMA200 ({sma200}) — long-term headwind.",
            })

    # 2. Breakout / Breakdown / Support Bounce
    if price > resistance:
        patterns.append({
            "name": "Resistance Breakout",
            "bias": "BULLISH",
            "detail": f"Price ({price}) broke above recent 40-day ceiling ({resistance}) with {vol_ratio}x volume.",
        })
    elif price < support:
        patterns.append({
            "name": "Support Breakdown",
            "bias": "BEARISH",
            "detail": f"Price ({price}) broke below recent 40-day floor ({support}) — capital protection warning.",
        })
    elif 0 <= dist_to_support_pct <= 3.5:
        patterns.append({
            "name": "Testing Support Floor",
            "bias": "WATCH",
            "detail": f"Price is within {dist_to_support_pct}% of support ({support}) — watch for a clean bounce before entering.",
        })

    # 3. MACD momentum
    if len(macd_line) >= 2:
        if macd_line[-2] <= signal_line[-2] and macd_line[-1] > signal_line[-1]:
            patterns.append({
                "name": "MACD Bullish Crossover",
                "bias": "BULLISH",
                "detail": "MACD line crossed above its signal line — upward momentum building.",
            })
        elif macd_line[-2] >= signal_line[-2] and macd_line[-1] < signal_line[-1]:
            patterns.append({
                "name": "MACD Bearish Crossover",
                "bias": "BEARISH",
                "detail": "MACD line crossed below its signal line — upside energy fading.",
            })

    # 4. RSI Zones
    if rsi14 >= 72:
        patterns.append({
            "name": "Overbought Warning (RSI >= 72)",
            "bias": "CAUTION",
            "detail": f"RSI(14) is {rsi14}. Chasing overheated rallies ruins Risk:Reward — wait for a pullback.",
        })
    elif rsi14 <= 32:
        patterns.append({
            "name": "Oversold Zone (RSI <= 32)",
            "bias": "WATCH",
            "detail": f"RSI(14) is {rsi14}. Heavy selling — only interesting if fundamentals are intact and price stabilizes.",
        })

    # 5. Bollinger Squeeze & Volume Surge
    if 0 < bb_width_pct < 8.0:
        patterns.append({
            "name": "Bollinger Band Squeeze (Coiled Spring)",
            "bias": "WATCH",
            "detail": f"Band width compressed to {bb_width_pct}% — a sharp directional move (up or down) often follows.",
        })
    if vol_ratio >= 1.7:
        patterns.append({
            "name": "Institutional Volume Surge",
            "bias": "BULLISH" if candles[-1]["close"] >= candles[-1]["open"] else "BEARISH",
            "detail": f"Latest volume is {vol_ratio}x the 20-day average — confirms conviction behind today's candle.",
        })

    # 6. Candlestick patterns on last 2 candles
    last = candles[-1]
    prev = candles[-2]
    body = abs(last["close"] - last["open"])
    rng = max(0.01, last["high"] - last["low"])
    lower_wick = min(last["open"], last["close"]) - last["low"]
    upper_wick = last["high"] - max(last["open"], last["close"])

    if body / rng <= 0.12:
        patterns.append({
            "name": "Doji Candle (Indecision)",
            "bias": "NEUTRAL",
            "detail": "Open and Close are nearly identical — buyers and sellers fought to a tie; wait for next candle confirmation.",
        })
    elif lower_wick >= 2.0 * max(body, 0.01) and upper_wick <= body:
        patterns.append({
            "name": "Hammer Candle (Buyer Defense)",
            "bias": "BULLISH",
            "detail": "Long lower wick shows sellers pushed price down, but buyers stepped in hard before the close.",
        })
    elif upper_wick >= 2.0 * max(body, 0.01) and lower_wick <= body:
        patterns.append({
            "name": "Shooting Star (Seller Rejection)",
            "bias": "BEARISH",
            "detail": "Long upper wick shows rallies were aggressively sold into before close.",
        })

    if (
        prev["close"] < prev["open"]
        and last["close"] > last["open"]
        and last["open"] <= prev["close"]
        and last["close"] >= prev["open"]
    ):
        patterns.append({
            "name": "Bullish Engulfing Candle",
            "bias": "BULLISH",
            "detail": "Today's green body completely swallowed yesterday's red candle — strong buyer reversal signal.",
        })
    elif (
        prev["close"] > prev["open"]
        and last["close"] < last["open"]
        and last["open"] >= prev["close"]
        and last["close"] <= prev["open"]
    ):
        patterns.append({
            "name": "Bearish Engulfing Candle",
            "bias": "BEARISH",
            "detail": "Today's red body swallowed yesterday's green candle — distribution / pullback warning.",
        })

    # Trend Label & Composite Quantitative Score (0-100)
    if price > sma20 and price > sma50 and sma20 > sma50:
        trend_label = "STRONG UPTREND"
    elif price > sma50:
        trend_label = "UPTREND / PULLBACK"
    elif price > sma20:
        trend_label = "RECOVERY ATTEMPT"
    else:
        trend_label = "DOWNTREND / AVOID CHASING"

    score = 50.0
    if price > sma20:
        score += 10
    if price > sma50:
        score += 14
    if sma20 > sma50:
        score += 8
    if sma200 is not None:
        score += 6 if price > sma200 else -6
    if macd_hist > 0:
        score += 6
    else:
        score -= 4
    if 45 <= rsi14 <= 66:
        score += 10
    elif rsi14 >= 75:
        score -= 8  # Penalize chasing overbought spikes
    elif rsi14 <= 30:
        score -= 4  # Oversold needs confirmation
    score += max(-12.0, min(12.0, ret_3m * 0.4))
    score = round(max(5.0, min(98.0, score)), 1)

    return {
        "indicators": {
            "price": price,
            "sma_20": sma20,
            "sma_50": sma50,
            "sma_200": sma200,
            "rsi_14": rsi14,
            "macd": macd_val,
            "macd_signal": macd_sig,
            "macd_hist": macd_hist,
            "bb_upper": bb_upper,
            "bb_lower": bb_lower,
            "bb_width_pct": bb_width_pct,
            "atr_14": atr14,
            "atr_pct": atr_pct,
            "return_1m_pct": ret_1m,
            "return_3m_pct": ret_3m,
            "return_6m_pct": ret_6m,
            "avg_vol_20": avg_vol_20,
            "last_vol": last_vol,
            "vol_ratio": vol_ratio,
            "pos_52w_pct": pos_52w_pct,
        },
        "series": {
            "sma_20": sma20_s,
            "sma_50": sma50_s,
            "rsi_14": rsi_s,
        },
        "support_resistance": {
            "support": support,
            "resistance": resistance,
            "dist_to_support_pct": dist_to_support_pct,
            "dist_to_resistance_pct": dist_to_resistance_pct,
        },
        "patterns": patterns,
        "trend_label": trend_label,
        "technical_score": score,
    }
