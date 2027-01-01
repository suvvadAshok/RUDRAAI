"""Live & Historical Stock Data, News, and SEC Fundamental Fetcher (US + India NSE/BSE).

Uses Yahoo Finance public chart & RSS/search endpoints (zero API key needed) and
optionally wraps RUDRA's bundled `vendor/trader_skill` scripts for US SEC XBRL fundamentals.
"""
from __future__ import annotations

import datetime
import os
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import httpx

REPO_ROOT = Path(__file__).resolve().parents[2]
VENDOR_TRADER_DIR = REPO_ROOT / "apps" / "backend" / "vendor" / "trader_skill"
DEFAULT_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) RudraStockStudio/2.0"
DEFAULT_SEC_UA = os.environ.get("SEC_USER_AGENT", "RudraAI PersonalDesk rudra.investor@proton.me")


def _normalize_symbol(ticker: str) -> str:
    return (ticker or "").strip().upper()


def fetch_stock_history(
    ticker: str,
    range_str: str = "6mo",
    interval: str = "1d",
) -> dict[str, Any] | None:
    """Fetches live quote + OHLCV candle history for a US or Indian (.NS / .BO) stock."""
    sym = _normalize_symbol(ticker)
    if not sym:
        return None

    candidates = [sym]
    if "." not in sym and len(sym) >= 2:
        # Fallback to NSE if user passed an Indian name like RELIANCE or TCS without .NS
        candidates.append(f"{sym}.NS")

    headers = {"User-Agent": DEFAULT_UA}
    for cand in candidates:
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{cand}?range={range_str}&interval={interval}"
        try:
            with httpx.Client(timeout=10.0, headers=headers, follow_redirects=True) as client:
                res = client.get(url)
                if res.status_code != 200:
                    continue
                payload = res.json()
                result = (payload.get("chart", {}).get("result") or [None])[0]
                if not result:
                    continue

                meta = result.get("meta") or {}
                timestamps = result.get("timestamp") or []
                quote = (result.get("indicators", {}).get("quote") or [{}])[0]
                opens = quote.get("open") or []
                highs = quote.get("high") or []
                lows = quote.get("low") or []
                closes = quote.get("close") or []
                volumes = quote.get("volume") or []

                candles: list[dict[str, Any]] = []
                for ts, o, h, low, c, v in zip(timestamps, opens, highs, lows, closes, volumes, strict=False):
                    if c is None or o is None or h is None or low is None:
                        continue
                    dt = datetime.datetime.fromtimestamp(ts, tz=datetime.timezone.utc).strftime("%Y-%m-%d")
                    candles.append(
                        {
                            "date": dt,
                            "timestamp": int(ts),
                            "open": round(float(o), 2),
                            "high": round(float(h), 2),
                            "low": round(float(low), 2),
                            "close": round(float(c), 2),
                            "volume": int(v or 0),
                        }
                    )

                if not candles:
                    continue

                price = float(meta.get("regularMarketPrice") or candles[-1]["close"])
                # Use previous trading session close (not chartPreviousClose which is start of 6mo range!)
                prev_close = float(
                    meta.get("regularMarketPreviousClose")
                    or meta.get("previousClose")
                    or (candles[-2]["close"] if len(candles) > 1 else price)
                )
                day_change = round(price - prev_close, 2)
                day_change_pct = round((day_change / prev_close * 100.0), 2) if prev_close else 0.0
                currency = str(meta.get("currency") or ("INR" if cand.endswith((".NS", ".BO")) else "USD"))
                high_52w = float(meta.get("fiftyTwoWeekHigh") or max(c["high"] for c in candles))
                low_52w = float(meta.get("fiftyTwoWeekLow") or min(c["low"] for c in candles))

                return {
                    "symbol": cand,
                    "name": str(meta.get("shortName") or meta.get("longName") or cand),
                    "exchange": str(meta.get("exchangeName") or ("NSE" if cand.endswith(".NS") else "US")),
                    "currency": currency,
                    "currency_symbol": "₹" if currency == "INR" else "$",
                    "price": round(price, 2),
                    "prev_close": round(prev_close, 2),
                    "day_change": day_change,
                    "day_change_pct": day_change_pct,
                    "high_52w": round(high_52w, 2),
                    "low_52w": round(low_52w, 2),
                    "range": range_str,
                    "interval": interval,
                    "candles": candles,
                    "fetched_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
                }
        except Exception:
            continue
    return None


def fetch_stock_snapshot(ticker: str, range_str: str = "6mo") -> dict[str, Any] | None:
    """Alias returning full history + live snapshot."""
    return fetch_stock_history(ticker=ticker, range_str=range_str, interval="1d")


def fetch_stock_news(ticker: str, limit: int = 6) -> list[dict[str, str]]:
    """Fetches related live news headlines for a ticker via Yahoo Finance RSS & Google News RSS fallback."""
    sym = _normalize_symbol(ticker)
    if not sym:
        return []

    urls = [
        f"https://feeds.finance.yahoo.com/rss/2.0/headline?s={sym}&region=US&lang=en-US",
        f"https://news.google.com/rss/search?q={sym.replace('.NS', ' NSE stock')}+stock&hl=en-US&gl=US&ceid=US:en",
    ]
    headers = {"User-Agent": DEFAULT_UA}
    items: list[dict[str, str]] = []
    seen: set[str] = set()

    for url in urls:
        if len(items) >= limit:
            break
        try:
            with httpx.Client(timeout=8.0, headers=headers, follow_redirects=True) as client:
                res = client.get(url)
                if res.status_code != 200 or not res.text.strip():
                    continue
                root = ET.fromstring(res.text)
                for elem in root.findall(".//item"):
                    title = (elem.findtext("title") or "").strip()
                    link = (elem.findtext("link") or "").strip()
                    pub = (elem.findtext("pubDate") or "").strip()
                    source = (elem.findtext("source") or "Finance News").strip()
                    if not title or title.lower() in seen:
                        continue
                    seen.add(title.lower())
                    items.append(
                        {
                            "title": title,
                            "url": link,
                            "published": pub[:25],
                            "source": source,
                        }
                    )
                    if len(items) >= limit:
                        break
        except Exception:
            continue
    return items


def fetch_vendor_fundamentals(ticker: str, quarters: int = 4) -> str:
    """For US stocks, invokes RUDRA's bundled SEC EDGAR XBRL analyst script if present."""
    sym = _normalize_symbol(ticker)
    if not sym or "." in sym:
        return ""
    script = VENDOR_TRADER_DIR / "trader-analyst" / "facts.py"
    if not script.exists():
        return ""
    env = os.environ.copy()
    env["SEC_USER_AGENT"] = DEFAULT_SEC_UA
    env["PYTHONIOENCODING"] = "utf-8"
    try:
        proc = subprocess.run(
            [sys.executable, str(script), sym, "--quarters", str(quarters), "--user-agent", DEFAULT_SEC_UA],
            cwd=str(REPO_ROOT / "apps" / "backend" / "data"),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=25,
            check=False,
        )
        return (proc.stdout or "").strip()[:1600]
    except Exception:
        return ""
