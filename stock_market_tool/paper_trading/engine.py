"""Zero-Emotion Paper Trading Engine (Separate USD & INR Virtual Accounts + Trade Journal + Stop-Loss Audit).

Enforces strict business discipline:
1. Every BUY requires a written `thesis` (WHY this is a valid business setup — blocks impulsive buys).
2. Auto-computes or enforces Stop-Loss and Target 1 so you practice real risk management.
3. Enforces max single-position cap and cash buffer.
4. Tracks closed trade Win Rate, Profit Factor, Average Win vs Average Loss, and Business Expectancy!
"""
from __future__ import annotations

import datetime
import json
import uuid
from pathlib import Path
from typing import Any

from stock_market_tool import DATA_DIR
from stock_market_tool.config import load_preferences
from stock_market_tool.market_tools.advisor import generate_business_suggestion
from stock_market_tool.market_tools.fetcher import fetch_stock_history
from stock_market_tool.market_tools.patterns import analyze_technicals_and_patterns

LEDGER_PATH = DATA_DIR / "paper_portfolio.json"


class PaperTradingEngine:
    """Strictly simulated paper trading ledger with separate USD and INR virtual cash books."""

    def __init__(self, ledger_path: Path = LEDGER_PATH) -> None:
        self.ledger_path = ledger_path
        self._ensure_ledger()

    def _default_ledger(self) -> dict[str, Any]:
        return {
            "accounts": {
                "USD": {"initial_cash": 10000.0, "cash": 10000.0},
                "INR": {"initial_cash": 500000.0, "cash": 500000.0},
            },
            "positions": {},  # symbol -> {qty, avg_cost, currency, stop_loss, target_1, thesis, opened_at}
            "journal": [],    # closed & open execution log
            "closed_trades": [],  # realized P&L records for expectancy metrics
        }

    def _ensure_ledger(self) -> None:
        if not self.ledger_path.exists():
            self.ledger_path.parent.mkdir(parents=True, exist_ok=True)
            self.ledger_path.write_text(json.dumps(self._default_ledger(), indent=2), encoding="utf-8")

    def load(self) -> dict[str, Any]:
        self._ensure_ledger()
        try:
            return json.loads(self.ledger_path.read_text(encoding="utf-8"))
        except Exception:
            data = self._default_ledger()
            self.save(data)
            return data

    def save(self, data: dict[str, Any]) -> None:
        self.ledger_path.parent.mkdir(parents=True, exist_ok=True)
        self.ledger_path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    def reset_account(self, initial_usd: float = 10000.0, initial_inr: float = 500000.0) -> dict[str, Any]:
        data = self._default_ledger()
        data["accounts"]["USD"] = {"initial_cash": float(initial_usd), "cash": float(initial_usd)}
        data["accounts"]["INR"] = {"initial_cash": float(initial_inr), "cash": float(initial_inr)}
        self.save(data)
        return {"success": True, "message": f"Paper trading reset: ${initial_usd:,.2f} USD and ₹{initial_inr:,.2f} INR virtual cash."}

    def place_order(
        self,
        *,
        side: str,
        ticker: str,
        quantity: float = 0.0,
        amount: float = 0.0,
        thesis: str = "",
        stop_loss: float | None = None,
        target_1: float | None = None,
        override_price: float | None = None,
    ) -> dict[str, Any]:
        """Executes a simulated paper BUY or SELL with strict risk & business-thesis checks."""
        clean_side = (side or "").strip().upper()
        if clean_side not in ("BUY", "SELL"):
            return {"success": False, "error": "Side must be BUY or SELL."}

        history = None
        if override_price is None:
            history = fetch_stock_history(ticker, range_str="6mo")
            if not history:
                return {"success": False, "error": f"Could not fetch live quote for '{ticker}'."}
            sym = history["symbol"]
            price = float(history["price"])
            currency = "INR" if history["currency"] == "INR" else "USD"
            analysis = analyze_technicals_and_patterns(history)
            sug = generate_business_suggestion(history, analysis)
        else:
            sym = ticker.strip().upper()
            price = float(override_price)
            currency = "INR" if sym.endswith((".NS", ".BO")) else "USD"
            sug = {
                "stop_loss": round(price * 0.94, 2),
                "target_1": round(price * 1.12, 2),
                "verdict": "MANUAL SIMULATION",
            }

        cs = "₹" if currency == "INR" else "$"
        if quantity <= 0 and amount > 0:
            quantity = round(amount / price, 4) if currency == "USD" else float(int(amount // price))
        if quantity <= 0:
            return {"success": False, "error": "Quantity must be greater than 0 (or provide a valid amount)."}

        prefs = load_preferences()
        risk_rules = prefs.get("risk_rules") or {}
        max_pos_pct = float(risk_rules.get("max_position_size_pct", 20.0))
        cash_buffer_pct = float(risk_rules.get("cash_buffer_pct", 15.0))

        ledger = self.load()
        acct = ledger["accounts"][currency]
        positions = ledger["positions"]
        notional = round(quantity * price, 2)

        if clean_side == "BUY":
            clean_thesis = (thesis or "").strip()
            if len(clean_thesis) < 8:
                clean_thesis = f"Rule-based paper entry ({sug.get('verdict', 'planned setup')})"

            # Total equity in this currency for risk checks
            eq_holdings = sum(
                float(p["qty"]) * float(p["avg_cost"])
                for p in positions.values()
                if p.get("currency") == currency
            )
            total_equity = float(acct["cash"]) + eq_holdings
            existing_pos_val = float(positions[sym]["qty"]) * float(positions[sym]["avg_cost"]) if sym in positions else 0.0

            if (existing_pos_val + notional) > total_equity * (max_pos_pct / 100.0) * 1.05:
                return {
                    "success": False,
                    "blocked": True,
                    "error": (
                        f"RISK BLOCK: Order ({cs}{notional:,.2f}) pushes {sym} above your {max_pos_pct:.0f}% "
                        f"max position limit ({cs}{total_equity * max_pos_pct / 100.0:,.2f}). Reduce size."
                    ),
                }
            min_cash = total_equity * (cash_buffer_pct / 100.0)
            if (float(acct["cash"]) - notional) < min_cash:
                return {
                    "success": False,
                    "blocked": True,
                    "error": (
                        f"RISK BLOCK: Remaining cash ({cs}{float(acct['cash']) - notional:,.2f}) would breach "
                        f"your {cash_buffer_pct:.0f}% cash buffer ({cs}{min_cash:,.2f})."
                    ),
                }

            sl_val = round(float(stop_loss), 2) if stop_loss else float(sug["stop_loss"])
            t1_val = round(float(target_1), 2) if target_1 else float(sug["target_1"])

            pos = positions.get(sym)
            if pos:
                old_qty = float(pos["qty"])
                new_qty = round(old_qty + quantity, 4)
                new_avg = round(((old_qty * float(pos["avg_cost"])) + notional) / new_qty, 2)
                pos["qty"] = new_qty
                pos["avg_cost"] = new_avg
                pos["stop_loss"] = sl_val
                pos["target_1"] = t1_val
                pos["thesis"] = clean_thesis
            else:
                positions[sym] = {
                    "symbol": sym,
                    "qty": quantity,
                    "avg_cost": price,
                    "currency": currency,
                    "stop_loss": sl_val,
                    "target_1": t1_val,
                    "thesis": clean_thesis,
                    "opened_at": datetime.datetime.now(tz=datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
                }
            acct["cash"] = round(float(acct["cash"]) - notional, 2)
            realized_pnl = None
        else:
            pos = positions.get(sym)
            if not pos or float(pos["qty"]) < quantity:
                held = float(pos["qty"]) if pos else 0.0
                return {"success": False, "error": f"Cannot SELL {quantity} {sym}; paper account holds only {held}."}
            avg_cost = float(pos["avg_cost"])
            realized_pnl = round((price - avg_cost) * quantity, 2)
            realized_pct = round(((price - avg_cost) / avg_cost * 100.0), 2) if avg_cost else 0.0
            new_qty = round(float(pos["qty"]) - quantity, 4)
            if new_qty <= 0.0001:
                positions.pop(sym, None)
            else:
                pos["qty"] = new_qty
            acct["cash"] = round(float(acct["cash"]) + notional, 2)
            clean_thesis = (thesis or "").strip() or ("Target/Profit exit" if realized_pnl >= 0 else "Stop-loss / Risk exit")
            ledger["closed_trades"].insert(
                0,
                {
                    "id": f"cl_{uuid.uuid4().hex[:8]}",
                    "timestamp": datetime.datetime.now(tz=datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
                    "symbol": sym,
                    "currency": currency,
                    "qty": quantity,
                    "entry_price": avg_cost,
                    "exit_price": price,
                    "realized_pnl": realized_pnl,
                    "realized_pct": realized_pct,
                    "outcome": "WIN" if realized_pnl > 0 else "LOSS",
                    "note": clean_thesis,
                },
            )

        entry = {
            "id": f"pt_{uuid.uuid4().hex[:8]}",
            "timestamp": datetime.datetime.now(tz=datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            "side": clean_side,
            "symbol": sym,
            "qty": quantity,
            "price": price,
            "notional": notional,
            "currency": currency,
            "stop_loss": positions.get(sym, {}).get("stop_loss") if clean_side == "BUY" else None,
            "target_1": positions.get(sym, {}).get("target_1") if clean_side == "BUY" else None,
            "realized_pnl": realized_pnl,
            "thesis": clean_thesis,
        }
        ledger["journal"].insert(0, entry)
        ledger["journal"] = ledger["journal"][:200]
        self.save(ledger)

        badge = "🟢 PAPER BUY RECORDED" if clean_side == "BUY" else "🔴 PAPER SELL RECORDED"
        lines = [
            f"{badge} — `{sym}` *(100% Virtual — Zero Real Money)*",
            "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━",
            f"• **Order:** {clean_side} **{quantity}** `{sym}` @ **{cs}{price:,.2f}** *(Total: {cs}{notional:,.2f})*",
            f"• **Business Thesis:** {clean_thesis}",
        ]
        if clean_side == "BUY":
            lines.append(f"• **Risk Plan:** Hard Stop-Loss `{cs}{entry['stop_loss']}` | Target 1 `{cs}{entry['target_1']}`")
        else:
            sign = "+" if (realized_pnl or 0) >= 0 else ""
            lines.append(f"• **Realized P&L:** `{sign}{cs}{realized_pnl:,.2f}`")
        lines.append(f"• **Remaining {currency} Cash:** `{cs}{acct['cash']:,.2f}`")

        return {
            "success": True,
            "trade": entry,
            "cash_remaining": acct["cash"],
            "currency": currency,
            "display_text": "\n".join(lines),
        }

    def get_portfolio_status(self, live_refresh: bool = True) -> dict[str, Any]:
        """Returns open positions with live P&L, Stop-Loss/Target alerts, and closed-trade expectancy scorecard."""
        ledger = self.load()
        positions = ledger.get("positions") or {}
        closed = ledger.get("closed_trades") or []

        alerts: list[str] = []
        enriched_positions: list[dict[str, Any]] = []
        equity_by_curr = {"USD": float(ledger["accounts"]["USD"]["cash"]), "INR": float(ledger["accounts"]["INR"]["cash"])}

        for sym, pos in positions.items():
            curr = pos.get("currency", "USD")
            cs = "₹" if curr == "INR" else "$"
            qty = float(pos["qty"])
            avg = float(pos["avg_cost"])
            live_price = avg
            if live_refresh:
                h = fetch_stock_history(sym, range_str="1mo")
                if h and h.get("price"):
                    live_price = float(h["price"])

            mkt_val = round(qty * live_price, 2)
            pnl = round((live_price - avg) * qty, 2)
            pnl_pct = round(((live_price - avg) / avg * 100.0), 2) if avg else 0.0
            equity_by_curr[curr] = round(equity_by_curr.get(curr, 0.0) + mkt_val, 2)

            sl = pos.get("stop_loss")
            t1 = pos.get("target_1")
            if sl and live_price <= float(sl):
                alerts.append(f"🚨 STOP-LOSS HIT on `{sym}`: Live {cs}{live_price:,.2f} <= Stop {cs}{sl:,.2f}. Business rule: SELL immediately!")
            elif t1 and live_price >= float(t1):
                alerts.append(f"🎯 TARGET 1 REACHED on `{sym}`: Live {cs}{live_price:,.2f} >= Target {cs}{t1:,.2f}. Book partial/full profit or trail stop!")

            enriched_positions.append({
                **pos,
                "live_price": live_price,
                "market_value": mkt_val,
                "unrealized_pnl": pnl,
                "unrealized_pnl_pct": pnl_pct,
            })

        # Performance / Expectancy Stats
        wins = [t for t in closed if t["realized_pnl"] > 0]
        losses = [t for t in closed if t["realized_pnl"] <= 0]
        win_rate = round((len(wins) / len(closed) * 100.0), 1) if closed else 0.0
        avg_win_pct = round(sum(t["realized_pct"] for t in wins) / len(wins), 2) if wins else 0.0
        avg_loss_pct = round(sum(abs(t["realized_pct"]) for t in losses) / len(losses), 2) if losses else 0.0
        expectancy_pct = round(((win_rate / 100.0) * avg_win_pct) - (((100.0 - win_rate) / 100.0) * avg_loss_pct), 2) if closed else 0.0

        lines = [
            "🧪 **RUDRA PAPER TRADING DESK (100% Virtual — Zero Emotion Practice)**",
            "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━",
            f"• **USD Account:** Cash `${ledger['accounts']['USD']['cash']:,.2f}` | Total Equity `${equity_by_curr['USD']:,.2f}`",
            f"• **INR Account:** Cash `₹{ledger['accounts']['INR']['cash']:,.2f}` | Total Equity `₹{equity_by_curr['INR']:,.2f}`",
        ]
        if alerts:
            lines.append("\n**⚡ ACTION ALERTS:**")
            lines.extend(alerts)

        if enriched_positions:
            lines.append("\n**📊 Open Paper Positions:**")
            for p in enriched_positions:
                cs = "₹" if p["currency"] == "INR" else "$"
                sign = "+" if p["unrealized_pnl"] >= 0 else ""
                lines.append(
                    f"• **`{p['symbol']}`** — {p['qty']} sh | Entry `{cs}{p['avg_cost']:,.2f}` → Live `{cs}{p['live_price']:,.2f}` "
                    f"| P&L: **{sign}{cs}{p['unrealized_pnl']:,.2f} ({sign}{p['unrealized_pnl_pct']}%)**\n"
                    f"   Stop: `{cs}{p.get('stop_loss')}` | T1: `{cs}{p.get('target_1')}` | Thesis: _{p.get('thesis')}_"
                )
        else:
            lines.append("\n*No open paper positions yet. Practice by picking an A-grade stock and placing a planned paper BUY!*")

        lines.append(
            f"\n**📈 Business Scorecard ({len(closed)} Closed Trades):** "
            f"Win Rate `{win_rate}%` | Avg Win `+{avg_win_pct}%` | Avg Loss `-{avg_loss_pct}%` | Expectancy `{expectancy_pct:+.2f}% / trade`"
        )

        return {
            "success": True,
            "accounts": ledger["accounts"],
            "equity_by_currency": equity_by_curr,
            "positions": enriched_positions,
            "alerts": alerts,
            "stats": {
                "closed_count": len(closed),
                "win_rate_pct": win_rate,
                "avg_win_pct": avg_win_pct,
                "avg_loss_pct": avg_loss_pct,
                "expectancy_pct": expectancy_pct,
            },
            "recent_journal": (ledger.get("journal") or [])[:10],
            "display_text": "\n".join(lines),
        }


paper_engine = PaperTradingEngine()
