from app.services.trader_service import trader_service
from app.tools.registry import tool_registry


@tool_registry.register(
    name="discover_top_stocks",
    description="Screens and ranks the best stocks to watch or invest in right now using live momentum, moving averages, RSI(14), and 52-week range. Pass market='US' or market='INDIA' (for NSE .NS stocks).",
)
def discover_top_stocks(market: str = "US", top_n: int = 6) -> dict:
    return trader_service.discover_top_stocks(market=market, top_n=top_n)


@tool_registry.register(
    name="analyze_stock",
    description="Performs a 360-degree stock analysis using trader-skill: live price, RSI(14), 20D/50D SMA trend, SEC EDGAR XBRL quarterly financials (trader-analyst), and breaking stock news & 8-K filings (trader-news). For Indian stocks use .NS suffix (e.g. RELIANCE.NS, TCS.NS).",
)
def analyze_stock(ticker: str) -> dict:
    return trader_service.analyze_stock(ticker=ticker)


@tool_registry.register(
    name="copycat_superinvestor_13f",
    description="Uses trader-copycat to reverse-engineer a legendary investor's SEC 13F-HR portfolio (e.g., investor='buffett', 'ackman', 'burry', 'dalio', 'druckenmiller', 'pabrai', 'simons', 'gates', 'marks').",
)
def copycat_superinvestor_13f(investor: str = "buffett", top_n: int = 5) -> dict:
    return trader_service.copycat_investor(investor=investor, top_n=top_n)


@tool_registry.register(
    name="track_congress_pelosi_trades",
    description="Uses trader-pelosi to fetch Congressional stock trade disclosures (House Clerk PTR filings) for Nancy Pelosi or any House member.",
)
def track_congress_pelosi_trades(member: str = "pelosi", year: int | None = None) -> dict:
    return trader_service.get_congress_trades(member=member, year=year)


@tool_registry.register(
    name="size_and_risk_check_portfolio",
    description="Uses trader-budget and trader-risk to size stock positions to a dollar budget with a cash buffer and single-stock cap, then runs risk checks.",
)
def size_and_risk_check_portfolio(
    budget_usd: float = 5000.0,
    weights_str: str | None = None,
    cash_buffer_pct: float = 10.0,
    max_position_pct: float = 25.0,
) -> dict:
    return trader_service.size_portfolio(
        budget_usd=budget_usd,
        weights_str=weights_str,
        cash_buffer_pct=cash_buffer_pct,
        max_position_pct=max_position_pct,
    )


@tool_registry.register(
    name="execute_stock_trade",
    description=(
        "Executes a BUY or SELL stock trade order at live market prices (supports both US tickers like NVDA, AAPL "
        "and Indian NSE tickers like RELIANCE.NS, TCS.NS). Records the fill in the live portfolio ledger and forwards to Alpaca if configured."
    ),
)
def execute_stock_trade(
    side: str,
    ticker: str,
    quantity: float = 1.0,
    notional_usd: float = 0.0,
) -> dict:
    return trader_service.execute_trade(
        side=side,
        ticker=ticker,
        quantity=quantity,
        notional_usd=notional_usd,
    )


@tool_registry.register(
    name="get_portfolio_summary",
    description="Returns the user's current stock portfolio holdings, live market valuation, unrealized P&L, cash balance, and recent trades.",
)
def get_portfolio_summary() -> dict:
    return trader_service.get_portfolio_summary()


