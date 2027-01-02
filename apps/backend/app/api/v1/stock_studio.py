"""FastAPI v1 Router for RUDRA Stock Analysis Suite (Customization, Learning PDFs, Paper Trading, Charts)."""
from __future__ import annotations

import sys
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

REPO_ROOT = Path(__file__).resolve().parents[4]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

router = APIRouter(prefix="/stock-studio", tags=["Stock Analysis Studio (Learning, Paper Trading, Custom Desk & Charts)"])


class CustomizeRequest(BaseModel):
    market: str | None = None
    watchlist: list[str] | None = None
    add_tickers: list[str] | None = None
    remove_tickers: list[str] | None = None
    visible_sections: list[str] | None = None
    max_items_to_show: int | None = None
    default_range: str | None = None


class PaperOrderRequest(BaseModel):
    side: str
    ticker: str
    quantity: float = 0.0
    amount: float = 0.0
    thesis: str = ""
    stop_loss: float | None = None
    target_1: float | None = None


@router.get("/preferences")
def get_preferences():
    from stock_market_tool.config import load_preferences

    return load_preferences()


@router.post("/preferences")
def set_preferences(payload: CustomizeRequest):
    from stock_market_tool.config import update_preferences

    return update_preferences(**payload.model_dump())


@router.get("/dashboard")
def get_custom_dashboard(market: str | None = None, generate_charts: bool = False):
    from stock_market_tool.market_tools.advisor import run_customized_dashboard

    return run_customized_dashboard(market=market, generate_charts=generate_charts)


@router.get("/analyze/{ticker}")
def analyze_stock_full(ticker: str, range_str: str = "6mo", include_news: bool = True, generate_chart: bool = True):
    from stock_market_tool.market_tools.advisor import analyze_single_stock_complete

    return analyze_single_stock_complete(
        ticker=ticker,
        range_str=range_str,
        include_news=include_news,
        generate_chart=generate_chart,
    )


@router.get("/chart/{filename}")
def get_chart_image(filename: str):
    from stock_market_tool import CHARTS_DIR

    safe = Path(filename).name
    target = CHARTS_DIR / safe
    if not target.exists() or target.suffix.lower() != ".png":
        raise HTTPException(status_code=404, detail="Chart not found.")
    return FileResponse(str(target), media_type="image/png", filename=safe)


@router.get("/learning/lessons")
def list_learning_lessons():
    from stock_market_tool.learning.curriculum import list_lessons

    return {"lessons": list_lessons()}


@router.get("/learning/lesson/{topic}")
def read_learning_lesson(topic: str):
    from stock_market_tool.learning.curriculum import get_lesson

    return get_lesson(topic)


@router.get("/learning/pdf/{doc_type}")
def download_learning_pdf(doc_type: str = "mastery"):
    from stock_market_tool.learning.pdf_generator import DEFAULT_PDF_PATH, generate_learning_pdf
    from stock_market_tool.paper_trading.pdf_generator import DEFAULT_PLAYBOOK_PATH, generate_paper_trading_pdf

    if doc_type.lower() == "playbook":
        if not DEFAULT_PLAYBOOK_PATH.exists():
            generate_paper_trading_pdf()
        return FileResponse(str(DEFAULT_PLAYBOOK_PATH), media_type="application/pdf", filename=DEFAULT_PLAYBOOK_PATH.name)
    if not DEFAULT_PDF_PATH.exists():
        generate_learning_pdf()
    return FileResponse(str(DEFAULT_PDF_PATH), media_type="application/pdf", filename=DEFAULT_PDF_PATH.name)


@router.get("/paper/status")
def paper_portfolio_status(live_refresh: bool = True):
    from stock_market_tool.paper_trading.engine import paper_engine

    return paper_engine.get_portfolio_status(live_refresh=live_refresh)


@router.get("/paper/pick/{ticker}")
def paper_pick_stock(ticker: str):
    from stock_market_tool.paper_trading.stock_selector import evaluate_stock_for_paper_trade

    return evaluate_stock_for_paper_trade(ticker)


@router.post("/paper/order")
def paper_place_order(payload: PaperOrderRequest):
    from stock_market_tool.paper_trading.engine import paper_engine

    return paper_engine.place_order(**payload.model_dump())
