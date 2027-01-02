"""RUDRA Agent Tools bridging the standalone `stock_market_tool/` suite directly into RUDRA chat & voice."""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from app.tools.registry import tool_registry

REPO_ROOT = Path(__file__).resolve().parents[4]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


@tool_registry.register(
    name="stock_customized_dashboard",
    description=(
        "Shows ONLY the user's customized stock watchlist and selected sections (price, trend, patterns, news, "
        "fundamentals, suggestion, chart) with a cold, pure business mindset (zero emotions). Never dumps bloated default lists."
    ),
)
def stock_customized_dashboard(
    market: str = "",
    tickers: list[str] | None = None,
    sections: list[str] | None = None,
    generate_charts: bool = False,
) -> dict[str, Any]:
    from stock_market_tool.market_tools.advisor import run_customized_dashboard

    return run_customized_dashboard(
        market=market or None,
        tickers=tickers,
        sections=sections,
        generate_charts=generate_charts,
    )


@tool_registry.register(
    name="stock_customize_view",
    description=(
        "Customizes the user's stock desk preferences: set market ('US', 'INDIA', 'BOTH'), add/remove watchlist tickers, "
        "choose visible sections ('price','trend','patterns','news','fundamentals','suggestion','chart'), or update risk rules."
    ),
)
def stock_customize_view(
    market: str = "",
    add_tickers: list[str] | None = None,
    remove_tickers: list[str] | None = None,
    visible_sections: list[str] | None = None,
    max_items_to_show: int | None = None,
) -> dict[str, Any]:
    from stock_market_tool.config import update_preferences

    updated = update_preferences(
        market=market or None,
        add_tickers=add_tickers,
        remove_tickers=remove_tickers,
        visible_sections=visible_sections,
        max_items_to_show=max_items_to_show,
    )
    return {
        "success": True,
        "preferences": updated,
        "display_text": (
            f"⚙️ **Stock Desk Customized:**\n"
            f"• **Market:** `{updated['market']}`\n"
            f"• **Watchlist:** `{', '.join(updated['watchlist'])}`\n"
            f"• **Visible Sections:** `{', '.join(updated['visible_sections'])}`\n"
            f"• **Max Items:** `{updated['max_items_to_show']}`"
        ),
    }


@tool_registry.register(
    name="stock_analyze_with_chart",
    description=(
        "Runs complete business-mindset analysis on a US or Indian (.NS/.BO) stock: live price, historical returns, "
        "chart/candlestick pattern detection, related news, stop-loss/target math (R:R), and generates a 3-panel PNG stock graph."
    ),
)
def stock_analyze_with_chart(
    ticker: str,
    range_str: str = "6mo",
    include_news: bool = True,
    include_fundamentals: bool = False,
    generate_chart: bool = True,
) -> dict[str, Any]:
    from stock_market_tool.market_tools.advisor import analyze_single_stock_complete

    return analyze_single_stock_complete(
        ticker=ticker,
        range_str=range_str,
        include_news=include_news,
        include_fundamentals=include_fundamentals,
        generate_chart=generate_chart,
    )


@tool_registry.register(
    name="stock_learn_lesson",
    description=(
        "Teaches stock market concepts step-by-step in kid-simple language with pure business mindset (sections 1-8 or any "
        "term like 'RSI', 'candlestick', 'P/E', 'support', 'stop loss'). Can also regenerate the clean illustrated Learning & Paper Trading PDFs."
    ),
)
def stock_learn_lesson(topic: str = "1", build_pdfs: bool = False) -> dict[str, Any]:
    from stock_market_tool.learning.curriculum import get_lesson, list_lessons
    from stock_market_tool.learning.pdf_generator import DEFAULT_PDF_PATH, generate_learning_pdf
    from stock_market_tool.paper_trading.pdf_generator import DEFAULT_PLAYBOOK_PATH, generate_paper_trading_pdf

    if build_pdfs or not DEFAULT_PDF_PATH.exists():
        pdf_learn = generate_learning_pdf()
        pdf_paper = generate_paper_trading_pdf()
    else:
        pdf_learn = str(DEFAULT_PDF_PATH.resolve())
        pdf_paper = str(DEFAULT_PLAYBOOK_PATH.resolve())

    sec = get_lesson(topic)
    display = (
        f"📘 **{sec['title']}**\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"**🧒 Kid-Simple Analogy:**\n{sec['kid_analogy']}\n\n"
        f"**💼 Pure Business Reality:**\n{sec['business_truth']}\n\n"
        f"**📌 Key Takeaways:**\n"
        + "\n".join(f"• {kp}" for kp in sec["key_points"])
        + f"\n\n**✅ DO:** {sec['action_rule']}\n"
        f"**🚫 AVOID:** {sec['trap_to_avoid']}\n\n"
        f"**📄 Clean Illustrated PDFs Ready:**\n"
        f"• Mastery Guide: `{pdf_learn}`\n"
        f"• Paper Trading & Chart Playbook: `{pdf_paper}`"
    )
    return {
        "success": True,
        "lesson": sec,
        "all_sections": list_lessons(),
        "learning_pdf": pdf_learn,
        "paper_playbook_pdf": pdf_paper,
        "display_text": display,
    }


@tool_registry.register(
    name="stock_paper_trade",
    description=(
        "Virtual paper-trading desk (USD & INR). Supports action='status' (portfolio + stop-loss alerts + expectancy), "
        "action='pick' (100-point stock selection scorecard), action='buy', action='sell', or action='reset'."
    ),
)
def stock_paper_trade(
    action: str = "status",
    ticker: str = "",
    quantity: float = 0.0,
    amount: float = 0.0,
    thesis: str = "",
) -> dict[str, Any]:
    from stock_market_tool.paper_trading.engine import paper_engine
    from stock_market_tool.paper_trading.stock_selector import evaluate_stock_for_paper_trade

    act = (action or "status").strip().lower()
    if act == "status":
        return paper_engine.get_portfolio_status(live_refresh=True)
    if act == "pick":
        if not ticker:
            return {"success": False, "error": "Provide a ticker to evaluate (e.g. NVDA or TCS.NS)."}
        return evaluate_stock_for_paper_trade(ticker)
    if act in ("buy", "sell"):
        if not ticker:
            return {"success": False, "error": "Provide a ticker for paper trade."}
        return paper_engine.place_order(side=act.upper(), ticker=ticker, quantity=quantity, amount=amount, thesis=thesis)
    if act == "reset":
        return paper_engine.reset_account()
    return {"success": False, "error": f"Unknown paper trading action '{action}'."}
