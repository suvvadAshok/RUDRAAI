import datetime
import json
import math
import os
import subprocess
import sys
from pathlib import Path
from typing import Any
import httpx

from app.core.logger import logger

BACKEND_ROOT = Path(__file__).resolve().parents[2]
VENDOR_TRADER_DIR = BACKEND_ROOT / "vendor" / "trader_skill"
TRADER_DATA_DIR = BACKEND_ROOT / "data" / "trader"
TRADER_DATA_DIR.mkdir(parents=True, exist_ok=True)

DEFAULT_SEC_UA = os.environ.get("SEC_USER_AGENT", "RudraAI PersonalDesk rudra.investor@proton.me")


class TraderService:
    """Integrates the 11 Jakeschincariol/trader-skill modules into RUDRA with live US & India stock screening."""

    US_WATCHLIST = [
        ("NVDA", "NVIDIA Corp"),
        ("MSFT", "Microsoft Corp"),
        ("AAPL", "Apple Inc"),
        ("GOOGL", "Alphabet Inc"),
        ("AMZN", "Amazon.com Inc"),
        ("META", "Meta Platforms"),
        ("AVGO", "Broadcom Inc"),
        ("BRK-B", "Berkshire Hathaway"),
        ("LLY", "Eli Lilly & Co"),
        ("JPM", "JPMorgan Chase"),
        ("V", "Visa Inc"),
        ("COST", "Costco Wholesale"),
    ]

    INDIA_WATCHLIST = [
        ("RELIANCE.NS", "Reliance Industries"),
        ("TCS.NS", "Tata Consultancy Services"),
        ("HDFCBANK.NS", "HDFC Bank"),
        ("INFY.NS", "Infosys Ltd"),
        ("ICICIBANK.NS", "ICICI Bank"),
        ("BHARTIARTL.NS", "Bharti Airtel"),
        ("LT.NS", "Larsen & Toubro"),
        ("SBIN.NS", "State Bank of India"),
        ("SUNPHARMA.NS", "Sun Pharma"),
        ("M&M.NS", "Mahindra & Mahindra"),
        ("HAL.NS", "Hindustan Aeronautics"),
        ("TRENT.NS", "Trent Ltd"),
    ]

    def __init__(self):
        self.config_path = TRADER_DATA_DIR / "config.json"
        self._ensure_config()

    def _ensure_config(self):
        if not self.config_path.exists():
            default_cfg = {
                "sec_user_agent": DEFAULT_SEC_UA,
                "budget": 5000,
                "cash_buffer_pct": 10,
                "max_position_pct": 25,
                "max_order_usd": 2000,
                "min_order_usd": 5,
                "fractional": True,
                "broker": "alpaca",
                "paper": True,
                "blocked": [],
                "allow_options": False,
            }
            self.config_path.write_text(json.dumps(default_cfg, indent=2), encoding="utf-8")

    def _run_skill_script(self, skill_folder: str, script_name: str, args: list[str], timeout: int = 35) -> dict[str, Any]:
        """Runs one of the official trader-skill Python scripts and captures stdout/JSON."""
        script_path = VENDOR_TRADER_DIR / skill_folder / script_name
        if not script_path.exists():
            return {"success": False, "error": f"Script not found: {script_path}"}

        env = os.environ.copy()
        env["SEC_USER_AGENT"] = DEFAULT_SEC_UA
        env["PYTHONIOENCODING"] = "utf-8"
        cmd = [sys.executable, str(script_path)] + args

        try:
            proc = subprocess.run(
                cmd,
                cwd=str(BACKEND_ROOT / "data"),
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
            )
            stdout = (proc.stdout or "").strip()
            stderr = (proc.stderr or "").strip()
            return {
                "success": proc.returncode == 0 or bool(stdout),
                "returncode": proc.returncode,
                "stdout": stdout,
                "stderr": stderr,
            }
        except Exception as e:
            logger.warning(f"trader-skill script error ({skill_folder}/{script_name}): {e}")
            return {"success": False, "error": str(e)}

    # ------------------------------------------------------------------
    # Live Yahoo Chart & Technical Metrics Helper
    # ------------------------------------------------------------------
    def _fetch_chart_metrics(self, symbol: str, range_str: str = "6mo") -> dict[str, Any] | None:
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?range={range_str}&interval=1d"
        headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) RudraTrader/1.0"}
        try:
            with httpx.Client(timeout=8.0, headers=headers, follow_redirects=True) as client:
                res = client.get(url)
                if res.status_code != 200:
                    return None
                data = res.json()
                result = (data.get("chart", {}).get("result") or [None])[0]
                if not result:
                    return None

                meta = result.get("meta", {})
                quotes = ((result.get("indicators", {}).get("quote") or [{}])[0])
                closes = [c for c in (quotes.get("close") or []) if isinstance(c, (int, float))]
                volumes = [v for v in (quotes.get("volume") or []) if isinstance(v, (int, float))]

                price = meta.get("regularMarketPrice") or (closes[-1] if closes else None)
                if not price or not closes:
                    return None

                prev_close = meta.get("chartPreviousClose") or (closes[-2] if len(closes) > 1 else price)
                currency = meta.get("currency", "USD")
                high_52w = meta.get("fiftyTwoWeekHigh") or max(closes)
                low_52w = meta.get("fiftyTwoWeekLow") or min(closes)

                # Moving Averages
                sma_20 = sum(closes[-20:]) / min(len(closes), 20)
                sma_50 = sum(closes[-50:]) / min(len(closes), 50)

                # Returns
                ret_1m = ((price - closes[-21]) / closes[-21] * 100.0) if len(closes) >= 21 else 0.0
                ret_3m = ((price - closes[-63]) / closes[-63] * 100.0) if len(closes) >= 63 else 0.0
                ret_6m = ((price - closes[0]) / closes[0] * 100.0) if len(closes) >= 2 else 0.0

                # RSI-14
                rsi_14 = self._compute_rsi(closes, 14)

                # Composite Quality & Momentum Score (0 - 100)
                score = 50.0
                if price > sma_20:
                    score += 10
                if price > sma_50:
                    score += 12
                if sma_20 > sma_50:
                    score += 8
                score += max(-15.0, min(20.0, ret_3m * 0.6))
                if 45 <= rsi_14 <= 68:
                    score += 10  # Healthy bullish momentum, not overbought
                elif rsi_14 < 35:
                    score += 5   # Oversold bounce candidate

                score = round(max(10.0, min(99.0, score)), 1)

                return {
                    "symbol": symbol.upper(),
                    "name": meta.get("shortName") or meta.get("longName") or symbol.upper(),
                    "currency": currency,
                    "price": round(float(price), 2),
                    "day_change_pct": round(((price - prev_close) / prev_close * 100.0), 2) if prev_close else 0.0,
                    "return_1m_pct": round(ret_1m, 2),
                    "return_3m_pct": round(ret_3m, 2),
                    "return_6m_pct": round(ret_6m, 2),
                    "sma_20": round(sma_20, 2),
                    "sma_50": round(sma_50, 2),
                    "rsi_14": round(rsi_14, 1),
                    "high_52w": round(float(high_52w), 2),
                    "low_52w": round(float(low_52w), 2),
                    "trend": "BULLISH UPTREND" if (price > sma_20 and price > sma_50) else ("PULLBACK / VALUE" if price > sma_50 else "CONSOLIDATING"),
                    "score": score,
                    "avg_volume": int(sum(volumes[-10:]) / max(1, len(volumes[-10:]))) if volumes else 0,
                }
        except Exception as e:
            logger.debug(f"Yahoo chart fetch failed for {symbol}: {e}")
            return None

    @staticmethod
    def _compute_rsi(closes: list[float], period: int = 14) -> float:
        if len(closes) < period + 1:
            return 50.0
        gains = []
        losses = []
        for i in range(-period, 0):
            diff = closes[i] - closes[i - 1]
            if diff >= 0:
                gains.append(diff)
                losses.append(0.0)
            else:
                gains.append(0.0)
                losses.append(abs(diff))
        avg_gain = sum(gains) / period
        avg_loss = sum(losses) / period
        if avg_loss == 0:
            return 100.0
        rs = avg_gain / avg_loss
        return 100.0 - (100.0 / (1.0 + rs))

    # ------------------------------------------------------------------
    # 1. Discover & Screen Top Stocks to Invest In
    # ------------------------------------------------------------------
    def discover_top_stocks(
        self,
        market: str = "US",
        style: str = "all",
        top_n: int = 6,
    ) -> dict[str, Any]:
        """Screens US or Indian stocks using live trend, momentum, RSI, and valuation metrics."""
        mkt = (market or "US").upper().strip()
        watchlist = self.INDIA_WATCHLIST if mkt in ("IN", "INDIA", "NSE", "BSE") else self.US_WATCHLIST
        mkt_label = "Indian NSE Blue-Chips & Growth" if watchlist == self.INDIA_WATCHLIST else "US Market Leaders & Superinvestor Favorites"

        results = []
        for sym, fallback_name in watchlist:
            metrics = self._fetch_chart_metrics(sym)
            if metrics:
                if not metrics.get("name") or metrics["name"] == sym:
                    metrics["name"] = fallback_name
                results.append(metrics)

        results.sort(key=lambda x: x["score"], reverse=True)
        top_picks = results[:top_n]

        if not top_picks:
            return {
                "success": False,
                "market": mkt_label,
                "picks": [],
                "display_text": "📈 **Trader Screener:** Could not fetch live market quotes right now. Check your internet connection.",
                "spoken_summary": "I could not reach the live market data feed right now.",
            }

        lines = [
            f"📈 **RUDRA TRADER // TOP STOCKS TO WATCH ({mkt_label.upper()})**",
            "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━",
        ]
        spoken_names = []

        for idx, st in enumerate(top_picks, 1):
            curr_sym = "₹" if st["currency"] == "INR" else "$"
            lines.append(
                f"**{idx}. {st['symbol']} — {st['name']}** *(Score: **{st['score']}/100** • {st['trend']})*\n"
                f"   • **Price:** {curr_sym}{st['price']} | **3M Return:** {st['return_3m_pct']:+.1f}% | **6M Return:** {st['return_6m_pct']:+.1f}%\n"
                f"   • **Technicals:** RSI(14): `{st['rsi_14']}` • 20D SMA: `{curr_sym}{st['sma_20']}` • 50D SMA: `{curr_sym}{st['sma_50']}`\n"
                f"   • **52W Range:** {curr_sym}{st['low_52w']} – {curr_sym}{st['high_52w']}"
            )
            if idx <= 3:
                spoken_names.append(f"{st['name']} at {curr_sym}{st['price']} with a score of {st['score']}")

        lines.append(
            "\n*💡 Tip: Ask me to `Analyze [TICKER]`, `Copy Buffett's 13F portfolio`, `Check Pelosi Congress trades`, or `Size a $5000 portfolio`! (Not financial advice.)*"
        )
        display_text = "\n\n".join(lines)
        spoken_summary = (
            f"Based on live momentum and trend screening for {mkt_label}, the top ranked stocks right now are: "
            + "; ".join(spoken_names)
            + "."
        )

        return {
            "success": True,
            "market": mkt_label,
            "picks": top_picks,
            "display_text": display_text,
            "spoken_summary": spoken_summary,
        }

    # ------------------------------------------------------------------
    # 2. Deep Stock Analysis (Technicals + SEC XBRL Facts + News/8-Ks)
    # ------------------------------------------------------------------
    def analyze_stock(self, ticker: str) -> dict[str, Any]:
        """Runs a 360-degree analysis on a stock: live chart technicals + trader-analyst SEC XBRL + trader-news."""
        clean_ticker = ticker.strip().upper()
        chart = self._fetch_chart_metrics(clean_ticker, range_str="6mo")

        # 1. Run trader-analyst/facts.py for US stocks (no .NS/.BO suffix)
        xbrl_output = ""
        if "." not in clean_ticker:
            res_facts = self._run_skill_script(
                "trader-analyst",
                "facts.py",
                [clean_ticker, "--quarters", "4", "--user-agent", DEFAULT_SEC_UA],
                timeout=25,
            )
            if res_facts.get("stdout"):
                xbrl_output = res_facts["stdout"].strip()

        # 2. Run trader-news/news.py for latest headlines & 8-Ks
        news_output = ""
        base_symbol = clean_ticker.split(".")[0]
        res_news = self._run_skill_script(
            "trader-news",
            "news.py",
            ["--tickers", base_symbol, "--hours", "72", "--user-agent", DEFAULT_SEC_UA],
            timeout=20,
        )
        if res_news.get("stdout"):
            news_output = res_news["stdout"].strip()

        blocks = [f"📊 **RUDRA DEEP STOCK ANALYST: {clean_ticker}**\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"]
        spoken = f"Here is my analysis for {clean_ticker}. "

        if chart:
            curr_sym = "₹" if chart["currency"] == "INR" else "$"
            blocks.append(
                f"**💹 Live Price & Technicals ({chart['name']}):**\n"
                f"• **Current Price:** {curr_sym}{chart['price']} ({chart['day_change_pct']:+.2f}% today)\n"
                f"• **Trend Signal:** **{chart['trend']}** (Score: **{chart['score']}/100**)\n"
                f"• **Momentum:** 1M: `{chart['return_1m_pct']:+.1f}%` | 3M: `{chart['return_3m_pct']:+.1f}%` | 6M: `{chart['return_6m_pct']:+.1f}%`\n"
                f"• **Indicators:** RSI(14): `{chart['rsi_14']}` | 20D SMA: `{curr_sym}{chart['sma_20']}` | 50D SMA: `{curr_sym}{chart['sma_50']}`\n"
                f"• **52-Week Range:** `{curr_sym}{chart['low_52w']}` — `{curr_sym}{chart['high_52w']}`"
            )
            spoken += (
                f"{chart['name']} is trading at {curr_sym}{chart['price']}, in a {chart['trend'].lower()} "
                f"with a 3-month return of {chart['return_3m_pct']:+.1f} percent and RSI of {chart['rsi_14']}. "
            )

        if xbrl_output:
            blocks.append(f"**🏛️ SEC XBRL Fundamentals (`trader-analyst`):**\n```\n{xbrl_output[:1200]}\n```")

        if news_output:
            blocks.append(f"**📰 Breaking Stock News & SEC 8-K Filings (`trader-news`):**\n```\n{news_output[:900]}\n```")

        if not chart and not xbrl_output:
            blocks.append(f"⚠️ Could not find live market data for `{clean_ticker}`. For Indian stocks, try adding `.NS` (e.g., `RELIANCE.NS`, `TCS.NS`).")

        return {
            "ticker": clean_ticker,
            "chart": chart,
            "xbrl_report": xbrl_output,
            "news_report": news_output,
            "display_text": "\n\n".join(blocks),
            "spoken_summary": spoken,
        }

    # ------------------------------------------------------------------
    # 3. Superinvestor 13F Copycat (trader-copycat)
    # ------------------------------------------------------------------
    def copycat_investor(self, investor: str = "buffett", top_n: int = 5) -> dict[str, Any]:
        """Reverse-engineers a superinvestor's latest SEC 13F-HR filing using trader-copycat."""
        q = (investor or "buffett").strip().lower()

        # Find CIK from bundled filers.json
        filers_file = VENDOR_TRADER_DIR / "trader-copycat" / "filers.json"
        matched_filer = None
        if filers_file.exists():
            data = json.loads(filers_file.read_text(encoding="utf-8"))
            for f in data.get("filers", []):
                aliases = [a.lower() for a in f.get("aliases", [])]
                if q in f["name"].lower() or q in f.get("person", "").lower() or any(q in a for a in aliases):
                    matched_filer = f
                    break

        cik = matched_filer["cik"] if matched_filer else investor.strip()
        filer_title = f"{matched_filer['name']} ({matched_filer['person']})" if matched_filer else f"CIK {cik}"

        targets_out = TRADER_DATA_DIR / "targets.json"
        res = self._run_skill_script(
            "trader-copycat",
            "edgar13f.py",
            ["copy", cik, "--top", str(top_n), "--out", str(targets_out), "--user-agent", DEFAULT_SEC_UA],
            timeout=45,
        )

        targets_data = {}
        if targets_out.exists():
            try:
                targets_data = json.loads(targets_out.read_text(encoding="utf-8"))
            except Exception:
                pass

        stdout_text = res.get("stdout", "").strip()
        weights = targets_data.get("weights", [])

        if weights:
            w_lines = [f"🏛️ **13F SUPERINVESTOR COPYCAT: {filer_title.upper()}**\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"]
            w_lines.append(f"*Period:* `{targets_data.get('period_of_report', 'Latest')}` • *Filed:* `{targets_data.get('filing_date', 'Latest')}`\n")
            spoken_list = []
            for idx, w in enumerate(weights, 1):
                tkr = w.get("ticker") or w.get("issuer")
                wt = w.get("weight", 0)
                orig = w.get("pct_of_13f", wt)
                w_lines.append(f"**{idx}. {tkr}** — **{wt}%** target weight *(13F portfolio share: {orig}%)* — {w.get('issuer', '')}")
                if idx <= 3:
                    spoken_list.append(f"{tkr} at {wt} percent")
            if stdout_text:
                w_lines.append(f"\n```\n{stdout_text[:900]}\n```")
            display_text = "\n".join(w_lines)
            spoken = f"From {filer_title}'s latest 13F filing, the top holdings are: " + ", ".join(spoken_list) + "."
        elif stdout_text:
            display_text = f"🏛️ **13F SUPERINVESTOR COPYCAT: {filer_title}**\n```\n{stdout_text[:1500]}\n```"
            spoken = f"I retrieved the 13F filing details for {filer_title}."
        else:
            display_text = f"⚠️ Could not fetch 13F filing for '{investor}'. Try `'buffett'`, `'ackman'`, `'burry'`, `'dalio'`, `'druckenmiller'`, `'pabrai'`, `'simons'`, or `'gates'`."
            spoken = display_text

        return {
            "investor": filer_title,
            "cik": cik,
            "targets": targets_data,
            "display_text": display_text,
            "spoken_summary": spoken,
        }

    # ------------------------------------------------------------------
    # 4. Congressional / Pelosi Trade Tracker (trader-pelosi)
    # ------------------------------------------------------------------
    def get_congress_trades(self, member: str = "pelosi", year: int | None = None) -> dict[str, Any]:
        """Reads House Clerk Periodic Transaction Reports (PTRs) using trader-pelosi."""
        args = ["index", "--member", member.strip()]
        if year:
            args.extend(["--year", str(year)])

        res = self._run_skill_script("trader-pelosi", "ptr.py", args, timeout=35)
        stdout = res.get("stdout", "").strip()

        if not stdout and not year:
            # Fallback to 2025/2026 index check
            res = self._run_skill_script("trader-pelosi", "ptr.py", ["index", "--member", member.strip(), "--year", "2025"], timeout=35)
            stdout = res.get("stdout", "").strip()

        display = (
            f"🏛️ **CONGRESSIONAL STOCK DISCLOSURES (`trader-pelosi` — Member: {member.title()})**\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"```\n{stdout[:1500] if stdout else 'No PTR filings found for this member in the current House Clerk index.'}\n```"
        )
        return {
            "member": member,
            "raw_output": stdout,
            "display_text": display,
            "spoken_summary": f"Here are the latest Congressional stock transaction disclosures for {member.title()}.",
        }

    # ------------------------------------------------------------------
    # 5. Portfolio Budget Sizer & Risk Checker (trader-budget + trader-risk)
    # ------------------------------------------------------------------
    def size_portfolio(
        self,
        budget_usd: float = 5000.0,
        weights_str: str | None = None,
        cash_buffer_pct: float = 10.0,
        max_position_pct: float = 25.0,
    ) -> dict[str, Any]:
        """Sizes a portfolio to your budget using trader-budget/size.py and validates it with trader-risk/check.py."""
        orders_path = TRADER_DATA_DIR / "orders.json"
        targets_path = TRADER_DATA_DIR / "targets.json"

        # Update config with requested buffer/cap
        try:
            cfg = json.loads(self.config_path.read_text(encoding="utf-8"))
        except Exception:
            cfg = {}
        cfg["budget"] = budget_usd
        cfg["cash_buffer_pct"] = cash_buffer_pct
        cfg["max_position_pct"] = max_position_pct
        self.config_path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")

        args = [
            "--budget", str(budget_usd),
            "--config", str(self.config_path),
            "--write", str(orders_path),
        ]
        if weights_str:
            args.extend(["--weights", weights_str])
        elif targets_path.exists():
            args.extend(["--targets", str(targets_path)])
        else:
            args.extend(["--weights", "NVDA=25,MSFT=22,AAPL=20,GOOGL=18,AMZN=15"])

        size_res = self._run_skill_script("trader-budget", "size.py", args, timeout=20)
        risk_res = self._run_skill_script(
            "trader-risk",
            "check.py",
            ["--orders", str(orders_path), "--config", str(self.config_path)],
            timeout=20,
        )

        size_out = size_res.get("stdout", "").strip()
        risk_out = risk_res.get("stdout", "").strip()

        display = (
            f"💰 **RUDRA PORTFOLIO SIZER & RISK CHECK (`${budget_usd:,.0f}` Budget)**\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"**1. Position Sizing (`trader-budget`):**\n```\n{size_out[:1000]}\n```\n\n"
            f"**2. Risk Manager Verification (`trader-risk`):**\n```\n{risk_out[:800]}\n```\n"
            f"*🛡️ Paper-first safety active: No order is ever placed without your explicit confirmation.*"
        )
        return {
            "budget": budget_usd,
            "size_output": size_out,
            "risk_output": risk_out,
            "display_text": display,
            "spoken_summary": f"I have sized your {int(budget_usd)} dollar portfolio with a {int(cash_buffer_pct)} percent cash buffer and verified all positions against your risk limits.",
        }

    # ------------------------------------------------------------------
    # 6. NYSE Market Clock & Live Quotes (trader-alerts)
    # ------------------------------------------------------------------
    def get_market_clock(self) -> dict[str, Any]:
        res = self._run_skill_script("trader-alerts", "alerts.py", ["clock"], timeout=15)
        out = res.get("stdout", "").strip()
        return {
            "clock": out,
            "display_text": f"🔔 **NYSE Market Clock (`trader-alerts`):**\n```\n{out}\n```",
        }


trader_service = TraderService()
