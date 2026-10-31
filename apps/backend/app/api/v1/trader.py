from pydantic import BaseModel
from fastapi import APIRouter

from app.services.trader_service import trader_service

router = APIRouter(prefix="/trader", tags=["Trader Skill Suite (Stock Screener, 13F Copycat, XBRL Analyst, Pelosi, Budget & Risk)"])


class PortfolioSizeRequest(BaseModel):
    budget_usd: float = 5000.0
    weights_str: str | None = None
    cash_buffer_pct: float = 10.0
    max_position_pct: float = 25.0


@router.get("/discover")
def discover_stocks(market: str = "US", top_n: int = 6):
    return trader_service.discover_top_stocks(market=market, top_n=top_n)


@router.get("/analyze/{ticker}")
def analyze_stock(ticker: str):
    return trader_service.analyze_stock(ticker=ticker)


@router.get("/copycat")
def copycat_investor(investor: str = "buffett", top_n: int = 5):
    return trader_service.copycat_investor(investor=investor, top_n=top_n)


@router.get("/pelosi")
def get_congress_trades(member: str = "pelosi", year: int | None = None):
    return trader_service.get_congress_trades(member=member, year=year)


@router.post("/size")
def size_portfolio(payload: PortfolioSizeRequest):
    return trader_service.size_portfolio(
        budget_usd=payload.budget_usd,
        weights_str=payload.weights_str,
        cash_buffer_pct=payload.cash_buffer_pct,
        max_position_pct=payload.max_position_pct,
    )


@router.get("/clock")
def get_market_clock():
    return trader_service.get_market_clock()

