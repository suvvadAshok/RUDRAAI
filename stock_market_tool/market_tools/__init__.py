"""Market Tools Module — Live Data, History, News, Pattern Detection, Business Suggestions & Charts."""
from __future__ import annotations

from stock_market_tool.market_tools.advisor import generate_business_suggestion, run_customized_dashboard
from stock_market_tool.market_tools.charts import render_stock_chart
from stock_market_tool.market_tools.fetcher import (
    fetch_stock_history,
    fetch_stock_news,
    fetch_stock_snapshot,
    fetch_vendor_fundamentals,
)
from stock_market_tool.market_tools.patterns import analyze_technicals_and_patterns

__all__ = [
    "analyze_technicals_and_patterns",
    "fetch_stock_history",
    "fetch_stock_news",
    "fetch_stock_snapshot",
    "fetch_vendor_fundamentals",
    "generate_business_suggestion",
    "render_stock_chart",
    "run_customized_dashboard",
]
