"""Paper Trading Module — Zero-Emotion Simulated Trading, Stock Selection Rubric & Playbook PDF."""
from __future__ import annotations

from stock_market_tool.paper_trading.engine import PaperTradingEngine, paper_engine
from stock_market_tool.paper_trading.stock_selector import evaluate_stock_for_paper_trade

__all__ = [
    "PaperTradingEngine",
    "evaluate_stock_for_paper_trade",
    "paper_engine",
]
