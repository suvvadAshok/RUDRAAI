"""Isolated Indian-Market Research & Paper-Trading Specialist (Phase 10 — strictly paper-only, zero live execution)."""
from __future__ import annotations

import os
import re
from typing import Any

from app.core.config import settings
from app.db.models.specialists import PaperTradeRecord
from app.db.session import SessionLocal
from app.execution.executor import emergency_stop
from app.observability.redaction import redact_secrets
from app.safety.audit import audit_service

_INDIA_SYMBOL_RE = re.compile(r"^[A-Z0-9&-]{2,20}\.(NS|BO)$")

PAPER_DISCLAIMER = (
    "Simulated Indian-market (NSE/BSE) paper-trading ledger only. "
    "Live brokerage order execution is permanently disabled by RUDRA policy. Not financial advice."
)

# Deterministic offline reference snapshot for major NSE benchmarks (INR)
REFERENCE_NSE_QUOTES_INR: dict[str, dict[str, Any]] = {
    "RELIANCE.NS": {"name": "Reliance Industries", "sector": "Energy & Telecom", "ref_price_inr": 2920.0},
    "TCS.NS": {"name": "Tata Consultancy Services", "sector": "IT Services", "ref_price_inr": 4050.0},
    "INFY.NS": {"name": "Infosys", "sector": "IT Services", "ref_price_inr": 1820.0},
    "HDFCBANK.NS": {"name": "HDFC Bank", "sector": "Banking", "ref_price_inr": 1680.0},
    "ICICIBANK.NS": {"name": "ICICI Bank", "sector": "Banking", "ref_price_inr": 1240.0},
    "SBIN.NS": {"name": "State Bank of India", "sector": "Banking", "ref_price_inr": 815.0},
    "ITC.NS": {"name": "ITC Limited", "sector": "FMCG", "ref_price_inr": 485.0},
    "LT.NS": {"name": "Larsen & Toubro", "sector": "Infrastructure", "ref_price_inr": 3550.0},
    "BHARTIARTL.NS": {"name": "Bharti Airtel", "sector": "Telecom", "ref_price_inr": 1610.0},
    "WIPRO.NS": {"name": "Wipro", "sector": "IT Services", "ref_price_inr": 540.0},
}


def is_india_paper_trading_enabled() -> bool:
    raw = os.environ.get("SPECIALIST_INDIA_PAPER_TRADING_ENABLED", "").strip().lower()
    if raw in ("true", "1", "yes"):
        return True
    if raw in ("false", "0", "no"):
        return False
    return bool(settings.SPECIALIST_INDIA_PAPER_TRADING_ENABLED)


class IndiaPaperTradingService:
    """Risk-gated simulated INR paper portfolio for NSE/BSE research."""

    def get_portfolio_summary(self) -> dict[str, Any]:
        initial_cash = float(settings.PAPER_TRADING_INITIAL_CASH_INR)
        cash = initial_cash
        positions: dict[str, dict[str, Any]] = {}

        with SessionLocal() as db:
            trades = (
                db.query(PaperTradeRecord)
                .filter(PaperTradeRecord.risk_verdict == "PASS")
                .order_by(PaperTradeRecord.created_at.asc())
                .all()
            )
            for t in trades:
                pos = positions.setdefault(
                    t.symbol,
                    {"symbol": t.symbol, "exchange": t.exchange, "quantity": 0, "avg_cost_inr": 0.0, "last_price_inr": t.price_inr},
                )
                if t.side == "BUY":
                    new_qty = pos["quantity"] + t.quantity
                    total_cost = pos["quantity"] * pos["avg_cost_inr"] + t.notional_inr
                    pos["quantity"] = new_qty
                    pos["avg_cost_inr"] = round(total_cost / new_qty, 2) if new_qty > 0 else 0.0
                    pos["last_price_inr"] = t.price_inr
                    cash -= t.notional_inr
                elif t.side == "SELL":
                    pos["quantity"] = max(0, pos["quantity"] - t.quantity)
                    pos["last_price_inr"] = t.price_inr
                    cash += t.notional_inr

            trade_count = len(trades)

        holdings: list[dict[str, Any]] = []
        invested_value = 0.0
        for pos in sorted(positions.values(), key=lambda p: p["symbol"]):
            if pos["quantity"] <= 0:
                continue
            ref = REFERENCE_NSE_QUOTES_INR.get(pos["symbol"])
            mark_price = float(ref["ref_price_inr"]) if ref else float(pos["last_price_inr"])
            market_val = round(pos["quantity"] * mark_price, 2)
            invested_value += market_val
            holdings.append(
                {
                    "symbol": pos["symbol"],
                    "exchange": pos["exchange"],
                    "quantity": int(pos["quantity"]),
                    "avg_cost_inr": round(float(pos["avg_cost_inr"]), 2),
                    "mark_price_inr": round(mark_price, 2),
                    "market_value_inr": market_val,
                }
            )

        total_equity = round(cash + invested_value, 2)
        return {
            "enabled": is_india_paper_trading_enabled(),
            "mode": "paper_only",
            "live_execution_supported": False,
            "currency": "INR",
            "initial_cash_inr": round(initial_cash, 2),
            "cash_inr": round(cash, 2),
            "invested_value_inr": round(invested_value, 2),
            "total_equity_inr": total_equity,
            "holdings": holdings,
            "trade_count": trade_count,
            "disclaimer": PAPER_DISCLAIMER,
        }

    def place_paper_order(
        self,
        *,
        symbol: str,
        side: str,
        quantity: int,
        price_inr: float | None = None,
        mode: str = "paper",
        rationale: str = "",
        caller_id: str = "api",
    ) -> dict[str, Any]:
        if emergency_stop.is_active:
            raise PermissionError("Global emergency stop is active.")

        if not is_india_paper_trading_enabled():
            raise PermissionError(
                "Indian-market paper-trading specialist is disabled by default "
                "(set SPECIALIST_INDIA_PAPER_TRADING_ENABLED=true)."
            )

        if (mode or "").strip().lower() != "paper":
            audit_service.record_event(
                tool_name="specialist:india_paper:order",
                risk_tier="R3",
                scope="specialists:paper_trade",
                decision="blocked",
                caller_id=caller_id,
                summary=f"Blocked non-paper mode '{mode}' for symbol '{symbol}'. Live execution is permanently prohibited.",
            )
            raise PermissionError("Live trading is permanently blocked. Only mode='paper' is permitted.")

        clean_symbol = (symbol or "").strip().upper()
        m = _INDIA_SYMBOL_RE.match(clean_symbol)
        if not m:
            raise ValueError(
                f"Invalid Indian exchange symbol '{symbol}'. Expected NSE/BSE format like 'RELIANCE.NS' or 'TCS.BO'."
            )
        exchange = "NSE" if m.group(1) == "NS" else "BSE"

        clean_side = (side or "").strip().upper()
        if clean_side not in ("BUY", "SELL"):
            raise ValueError("side must be 'BUY' or 'SELL'.")

        if quantity <= 0:
            raise ValueError("quantity must be a positive integer.")

        resolved_price = price_inr
        if resolved_price is None:
            ref = REFERENCE_NSE_QUOTES_INR.get(clean_symbol)
            if ref is None:
                raise ValueError(
                    f"No reference price available for '{clean_symbol}'. Provide explicit simulated price_inr."
                )
            resolved_price = float(ref["ref_price_inr"])

        if resolved_price <= 0:
            raise ValueError("price_inr must be greater than 0.")

        notional = round(float(quantity) * float(resolved_price), 2)
        portfolio = self.get_portfolio_summary()
        total_equity = float(portfolio["total_equity_inr"])
        cash_inr = float(portfolio["cash_inr"])
        max_order_val = total_equity * (float(settings.PAPER_TRADING_MAX_ORDER_PCT) / 100.0)
        min_cash_reserve = total_equity * (float(settings.PAPER_TRADING_MIN_CASH_BUFFER_PCT) / 100.0)

        block_reason: str | None = None
        if clean_side == "BUY":
            if notional > max_order_val:
                block_reason = (
                    f"Order notional ₹{notional:,.2f} exceeds single-order risk cap "
                    f"({settings.PAPER_TRADING_MAX_ORDER_PCT:.0f}% = ₹{max_order_val:,.2f})."
                )
            elif (cash_inr - notional) < min_cash_reserve:
                block_reason = (
                    f"Order would breach minimum cash buffer "
                    f"({settings.PAPER_TRADING_MIN_CASH_BUFFER_PCT:.0f}% = ₹{min_cash_reserve:,.2f})."
                )
        else:
            held_qty = 0
            for h in portfolio["holdings"]:
                if h["symbol"] == clean_symbol:
                    held_qty = int(h["quantity"])
                    break
            if quantity > held_qty:
                block_reason = f"Short selling is disabled in paper mode (requested SELL {quantity}, held {held_qty})."

        safe_rationale = redact_secrets((rationale or "").strip())[:500]
        if block_reason is not None:
            audit_service.record_event(
                tool_name="specialist:india_paper:order",
                risk_tier="R1",
                scope="specialists:paper_trade",
                decision="blocked",
                caller_id=caller_id,
                summary=f"Paper {clean_side} {quantity} {clean_symbol} BLOCKED: {block_reason}",
            )
            raise ValueError(block_reason)

        with SessionLocal() as db:
            rec = PaperTradeRecord(
                symbol=clean_symbol,
                exchange=exchange,
                side=clean_side,
                quantity=int(quantity),
                price_inr=round(float(resolved_price), 2),
                notional_inr=notional,
                mode="paper_only",
                rationale=safe_rationale,
                risk_verdict="PASS",
            )
            db.add(rec)
            db.commit()
            db.refresh(rec)
            trade_view = {
                "id": rec.id,
                "symbol": rec.symbol,
                "exchange": rec.exchange,
                "side": rec.side,
                "quantity": rec.quantity,
                "price_inr": rec.price_inr,
                "notional_inr": rec.notional_inr,
                "mode": rec.mode,
                "rationale": rec.rationale,
                "risk_verdict": rec.risk_verdict,
                "created_at": rec.created_at.isoformat() if rec.created_at else "",
            }

        audit_service.record_event(
            tool_name="specialist:india_paper:order",
            risk_tier="R1",
            scope="specialists:paper_trade",
            decision="executed_paper",
            caller_id=caller_id,
            summary=f"Recorded PAPER {clean_side} {quantity} {clean_symbol} @ ₹{resolved_price:.2f} (₹{notional:,.2f}).",
        )
        return {
            "trade": trade_view,
            "portfolio": self.get_portfolio_summary(),
        }


india_paper_trader = IndiaPaperTradingService()
