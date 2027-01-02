"""User Customization Engine for Stock Market Tool.

Design principle:
- Never dump giant noisy lists by default.
- Show ONLY the markets, tickers, indicators, and sections the user has customized.
- Enforce cold, business-mindset risk defaults (stop-loss, max position %, minimum risk:reward).
"""
from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import Any

from stock_market_tool import DATA_DIR

PREFS_PATH = DATA_DIR / "user_preferences.json"

AVAILABLE_SECTIONS: tuple[str, ...] = (
    "price",
    "trend",
    "patterns",
    "news",
    "fundamentals",
    "suggestion",
    "chart",
)

DEFAULT_PREFERENCES: dict[str, Any] = {
    "owner": "Ashok",
    "mindset": "pure_business_zero_emotion",
    "market": "BOTH",  # US | INDIA | BOTH
    "watchlist": ["NVDA", "MSFT", "RELIANCE.NS", "TCS.NS"],
    "max_items_to_show": 4,
    "visible_sections": ["price", "trend", "patterns", "suggestion"],
    "default_range": "6mo",  # 1mo | 3mo | 6mo | 1y | 2y
    "auto_generate_chart": True,
    "risk_rules": {
        "max_risk_per_trade_pct": 1.5,
        "max_position_size_pct": 20.0,
        "min_risk_reward_ratio": 2.0,
        "default_stop_loss_pct": 6.0,
        "default_take_profit_pct": 15.0,
        "cash_buffer_pct": 15.0,
    },
    "filters": {
        "min_score": 55,
        "only_uptrend": False,
        "avoid_overbought_rsi": 78,
    },
    "currency_preference": "AUTO",  # AUTO | USD | INR
}


def load_preferences(path: Path = PREFS_PATH) -> dict[str, Any]:
    if path.exists():
        try:
            saved = json.loads(path.read_text(encoding="utf-8"))
            merged = deepcopy(DEFAULT_PREFERENCES)
            for k, v in saved.items():
                if isinstance(v, dict) and isinstance(merged.get(k), dict):
                    merged[k].update(v)
                else:
                    merged[k] = v
            return merged
        except Exception:
            pass
    save_preferences(DEFAULT_PREFERENCES, path=path)
    return deepcopy(DEFAULT_PREFERENCES)


def save_preferences(prefs: dict[str, Any], path: Path = PREFS_PATH) -> dict[str, Any]:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(prefs, indent=2), encoding="utf-8")
    return prefs


def update_preferences(
    *,
    market: str | None = None,
    watchlist: list[str] | None = None,
    add_tickers: list[str] | None = None,
    remove_tickers: list[str] | None = None,
    visible_sections: list[str] | None = None,
    max_items_to_show: int | None = None,
    default_range: str | None = None,
    auto_generate_chart: bool | None = None,
    risk_rules: dict[str, float] | None = None,
    filters: dict[str, Any] | None = None,
    path: Path = PREFS_PATH,
) -> dict[str, Any]:
    prefs = load_preferences(path=path)

    if market:
        m = market.strip().upper()
        if m in ("US", "INDIA", "BOTH"):
            prefs["market"] = m

    if watchlist is not None:
        cleaned = []
        for t in watchlist:
            s = str(t).strip().upper()
            if s and s not in cleaned:
                cleaned.append(s)
        prefs["watchlist"] = cleaned

    if add_tickers:
        wl = list(prefs.get("watchlist") or [])
        for t in add_tickers:
            s = str(t).strip().upper()
            if s and s not in wl:
                wl.append(s)
        prefs["watchlist"] = wl

    if remove_tickers:
        rem = {str(t).strip().upper() for t in remove_tickers}
        prefs["watchlist"] = [t for t in (prefs.get("watchlist") or []) if t.upper() not in rem]

    if visible_sections is not None:
        valid = [s.strip().lower() for s in visible_sections if s.strip().lower() in AVAILABLE_SECTIONS]
        if valid:
            prefs["visible_sections"] = valid

    if max_items_to_show is not None:
        prefs["max_items_to_show"] = max(1, min(int(max_items_to_show), 20))

    if default_range in ("1mo", "3mo", "6mo", "1y", "2y", "5y"):
        prefs["default_range"] = default_range

    if auto_generate_chart is not None:
        prefs["auto_generate_chart"] = bool(auto_generate_chart)

    if risk_rules:
        prefs.setdefault("risk_rules", {}).update(risk_rules)

    if filters:
        prefs.setdefault("filters", {}).update(filters)

    return save_preferences(prefs, path=path)


def filter_watchlist_by_market(prefs: dict[str, Any]) -> list[str]:
    wl = list(prefs.get("watchlist") or [])
    mkt = str(prefs.get("market") or "BOTH").upper()
    if mkt == "INDIA":
        wl = [t for t in wl if t.endswith(".NS") or t.endswith(".BO")]
    elif mkt == "US":
        wl = [t for t in wl if not (t.endswith(".NS") or t.endswith(".BO"))]
    limit = int(prefs.get("max_items_to_show") or 4)
    return wl[:limit]
