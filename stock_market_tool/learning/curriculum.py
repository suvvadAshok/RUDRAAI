"""Step-by-Step Stock Market Curriculum (Understandable for Kids, Built for Business).

Every lesson follows a 4-part formula:
1. Kid-Simple Analogy (so anyone — even a 10-year-old — grasps it in 30 seconds).
2. Real Business Meaning (zero hype, zero feelings — pure numbers and ownership).
3. Step-by-Step Action Rule (how to apply it in the real market).
4. Common Trap to Avoid (what loses beginners money).
"""
from __future__ import annotations

from typing import Any

CURRICULUM_SECTIONS: list[dict[str, Any]] = [
    {
        "id": 1,
        "slug": "what-is-a-stock",
        "title": "Section 1: What Is a Stock? (The Pizza Shop Analogy)",
        "kid_analogy": (
            "Imagine your friend opens a super-busy pizza shop worth Rs. 1,000. "
            "They slice ownership of the shop into 100 equal tickets worth Rs. 10 each. "
            "If you buy 5 tickets (Rs. 50), you own 5% of the pizza shop! "
            "If the shop sells more pizzas and becomes worth Rs. 2,000, your 5 tickets are now worth Rs. 100."
        ),
        "business_truth": (
            "A stock is NOT a lottery ticket or a blinking number on a phone screen. "
            "It is fractional ownership in a real business. Over the long run, stock prices follow "
            "business profits (earnings), cash flow, and growth. A stock exchange (NSE/BSE in India, "
            "NYSE/NASDAQ in the US) is simply the supermarket where buyers and sellers trade those ownership tickets."
        ),
        "key_points": [
            "Share / Stock = 1 slice of ownership in a real company.",
            "Market Cap = Total Price of the Whole Company (Share Price x Total Shares).",
            "Two ways to make money: Capital Gain (price goes up) + Dividends (company shares profits in cash).",
            "Price moves every second because of Supply (sellers) vs Demand (buyers).",
        ],
        "action_rule": "Before buying ANY ticker, ask: 'Would I be proud to own 100% of this business with my own cash?'",
        "trap_to_avoid": "Thinking a Rs. 50 stock is 'cheaper' than a Rs. 3,000 stock. A small pizza cut into 100 slices is NOT bigger than a jumbo pizza cut into 4 slices!",
    },
    {
        "id": 2,
        "slug": "essential-terms",
        "title": "Section 2: Must-Know Stock Market Terms (A to Z, Plain English)",
        "kid_analogy": (
            "Playing cricket without knowing 'runs', 'wickets', and 'run rate' makes the scoreboard confusing. "
            "Stock terms are just the scoreboard of a business!"
        ),
        "business_truth": (
            "Every professional investor speaks a compact language of valuation, liquidity, and risk. "
            "Master these 14 core terms and you will understand 90% of financial reports and charts."
        ),
        "key_points": [
            "Ticker Symbol: Short nickname of a company (AAPL = Apple, TCS.NS = Tata Consultancy Services on NSE).",
            "Market Cap: Company size — Large Cap (giants, steadier), Mid Cap (growing), Small Cap (high growth, high risk).",
            "Revenue (Top Line): Total money collected from customers before paying expenses.",
            "Net Profit / Earnings (Bottom Line): Money left after ALL expenses, salaries, and taxes.",
            "EPS (Earnings Per Share): Total Net Profit divided by total shares — profit earned by ONE slice.",
            "P/E Ratio (Price / Earnings): How many years of current profit you are paying upfront. P/E 20 = paying Rs. 20 for Rs. 1 of yearly profit.",
            "Volume: How many shares changed hands today. Big price moves WITH high volume are much more trustworthy.",
            "52-Week High / Low: Highest and lowest price the stock traded at over the past 1 year.",
            "Support & Resistance: Support = price floor where buyers step in. Resistance = price ceiling where sellers take profits.",
            "Stop-Loss: Your automatic safety exit price. If price drops here, you sell immediately — no hoping, no praying.",
            "Risk-to-Reward Ratio (R:R): Comparing how much you could lose vs win. Always aim for at least 1:2 (risk Rs. 100 to potentially make Rs. 200+).",
            "Bull vs Bear Market: Bull = prices rising (bull thrusts horns UP). Bear = prices falling (bear swipes paws DOWN).",
            "Dividend Yield: Yearly cash payout divided by stock price (e.g., 3% cash back per year just for holding).",
            "Liquidity & Bid-Ask Spread: How easily you can buy/sell without losing money on the gap between buyer and seller prices.",
        ],
        "action_rule": "Never put money into a stock if you cannot read its Price, Volume, Trend, P/E (or growth), and Stop-Loss in 60 seconds.",
        "trap_to_avoid": "Confusing Revenue with Profit. A shop selling Rs. 100 crore of goods while spending Rs. 120 crore is LOSING Rs. 20 crore!",
    },
    {
        "id": 3,
        "slug": "reading-graphs-and-candles",
        "title": "Section 3: Reading Stock Graphs & Candlesticks Like a Pro",
        "kid_analogy": (
            "A candlestick is a mini weather report for ONE day (or 1 hour) of battle between Buyers (green team) "
            "and Sellers (red team). The thick box shows where the match started and ended; the thin wicks show the highest and lowest points reached."
        ),
        "business_truth": (
            "Charts show footprints of big institutional money (mutual funds, banks, hedge funds). "
            "Retail traders guess; institutions leave clues in Trend, Moving Averages, Support/Resistance, and Volume."
        ),
        "key_points": [
            "OHLC (Open, High, Low, Close): Every candle packs 4 exact numbers. Green candle = Close > Open (buyers won). Red candle = Close < Open (sellers won).",
            "SMA 20 (20-Day Simple Moving Average): Average price of last ~1 month — shows short-term trend.",
            "SMA 50 & SMA 200: Medium-term (~2.5 months) and long-term (~1 year) trend lines. Price ABOVE rising SMA 50/200 = healthy uptrend.",
            "Golden Cross vs Death Cross: SMA 50 crossing ABOVE SMA 200 = bullish long-term shift. Below = bearish warning.",
            "RSI (Relative Strength Index, 0-100): Speedometer of the stock. Above 70 = overheated/overbought. Below 30 = heavily sold/oversold. 45-68 in an uptrend = sweet spot.",
            "MACD: Momentum gauge showing whether buying energy is accelerating or fading.",
            "Volume Bars: Think of volume as fuel in a car. A breakout on 2x normal volume has real fuel; a breakout on tiny volume often fakes out.",
            "Key Patterns: Breakout above Resistance (strong), Pullback to Support/SMA20 (smart entry), Hammer at Support (buyers defending floor), Double Top (warning ceiling).",
        ],
        "action_rule": "Always read a chart in 3 steps: (1) Big Trend (is price above SMA 50?), (2) Key Floor & Ceiling (Support/Resistance), (3) Fuel & Speed (Volume + RSI).",
        "trap_to_avoid": "Zooming into 1-minute charts and panicking over tiny wiggles. Daily and weekly charts filter out noise and reveal real trends.",
    },
    {
        "id": 4,
        "slug": "how-to-analyze-a-stock",
        "title": "Section 4: The 2-Engine Stock Analysis System (Fundamentals + Technicals)",
        "kid_analogy": (
            "Buying a stock is like buying a race car. Fundamentals tell you WHAT car is strong (engine, brakes, fuel). "
            "Technicals (the chart) tell you WHEN to press the gas pedal (clear road vs traffic jam)."
        ),
        "business_truth": (
            "Great companies bought at terrible chart timings can trap your cash for years. "
            "Junk companies on temporary chart spikes can crash 60% overnight. Combine BOTH engines."
        ),
        "key_points": [
            "Engine 1 — Fundamentals (WHAT to buy): Growing revenue (10%+ YoY), positive/expanding profit margins, manageable debt, strong competitive moat, consistent cash flow.",
            "Engine 2 — Technicals (WHEN to buy): Price in uptrend (above SMA 50), healthy RSI (40-68, not wildly overbought), clear Support level for placing a tight Stop-Loss.",
            "Catalyst & News Check: Check recent earnings (10-Q / quarterly results) and major news. Never enter blindly right before an uncertain earnings gambling event without a plan.",
            "Risk-Reward Math: Entry = 100, Stop-Loss = 94 (risk = 6), Target = 115 (reward = 15) -> R:R = 1:2.5 (GOOD business trade).",
        ],
        "action_rule": "Score every candidate out of 100 across Trend, Momentum, Support/Risk-Reward, Volume, and Business Quality. Only act on A-grade setups (70+).",
        "trap_to_avoid": "Relying on ONE indicator (e.g., 'RSI is 25 so I will buy!'). A dying company can stay at RSI 20 all the way to zero.",
    },
    {
        "id": 5,
        "slug": "business-mindset-zero-emotion",
        "title": "Section 5: Pure Business Mindset (No Sentiments, No Heart Feelings)",
        "kid_analogy": (
            "A grocery shop owner does not cry or fall in love with a crate of tomatoes. "
            "If tomatoes start rotting, they clear them out fast so the rest of the shop stays profitable. "
            "Stocks are inventory — NOT family members!"
        ),
        "business_truth": (
            "The stock market does not know your name, your entry price, or how badly you want to break even. "
            "Losses happen in every business (rent, spoiled stock, failed ads). Your job is NOT to win 100% of trades; "
            "your job is to make sure your WINNERS are much bigger than your LOSERS."
        ),
        "key_points": [
            "Expectancy Formula: (Win% x Avg Win) - (Loss% x Avg Loss). Even winning only 45% of trades makes serious money if winners are +18% and losers are cut at -6%!",
            "Zero Attachment: Never say 'I love this company' or 'It owes me my money back.' Judge strictly by today's numbers.",
            "Pre-Defined Exit: Decide your Stop-Loss and Target BEFORE clicking Buy. Once money is live, emotions distort judgment.",
            "Position Sizing = Survival: Never risk more than 1%-2% of your total capital on a single trade's stop-loss. One bad trade must NEVER blow up your account.",
            "Cash Is a Position: When setups are weak or market is crashing, sitting in cash is a smart, active business decision.",
        ],
        "action_rule": "Write a 1-sentence business thesis + Stop-Loss + Target before every trade. If the stop hits, exit like a robot — zero debate.",
        "trap_to_avoid": "Revenge trading (doubling your bet immediately after a loss to 'win it back'). That turns a paper cut into surgery.",
    },
    {
        "id": 6,
        "slug": "what-you-must-do",
        "title": "Section 6: What You MUST Do (The Winning Checklist)",
        "kid_analogy": (
            "Airline pilots fly planes for 20 years and STILL use a printed checklist before every single takeoff. "
            "Smart investors use a checklist so they never forget safety steps."
        ),
        "business_truth": (
            "Consistency beats brilliance. Boring, repeatable discipline outperforms impulsive genius every decade."
        ),
        "key_points": [
            "DO paper trade first for 20-30 documented trades until your process is calm and consistent.",
            "DO keep a 10%-20% cash buffer for crashes and high-conviction opportunities.",
            "DO diversify intelligently (e.g., max 15%-25% in any single stock, spread across 4-8 uncorrelated businesses/sectors).",
            "DO check Risk-to-Reward (>= 1:2) and set a hard Stop-Loss on every swing/active trade.",
            "DO log every trade in a journal: Entry, Exit, Thesis, Mistake, Lesson.",
            "DO review your portfolio weekly/monthly on a schedule — NOT every 5 minutes.",
        ],
        "action_rule": "Keep a compact customized watchlist (5-10 quality stocks you actually track) instead of staring at 500 random tickers.",
        "trap_to_avoid": "Skipping the journal because you 'remember why you bought it.' Memory lies to protect our ego; written logs tell the truth.",
    },
    {
        "id": 7,
        "slug": "what-you-should-never-do",
        "title": "Section 7: What You Must NEVER Do (The Wealth Destroyers)",
        "kid_analogy": (
            "You win a video game faster by learning which traps kill you instantly than by chasing bonus coins."
        ),
        "business_truth": (
            "Avoiding catastrophic mistakes is mathematically more powerful than finding lucky 10x winners. "
            "A 50% loss requires a +100% gain just to get back to zero; an 80% loss requires +400%!"
        ),
        "key_points": [
            "DON'T buy because of WhatsApp tips, Telegram groups, YouTube hype thumbnails, or a friend's 'guaranteed' tip.",
            "DON'T use leverage, margin loans, or naked options as a beginner (they multiply losses fast and can wipe out 100%).",
            "DON'T average down blindly on a crashing stock ('it fell 40%, let me put MORE money in!'). Only add to winners or verified quality at planned levels.",
            "DON'T FOMO-buy a stock that already spiked +25% in 3 days straight.",
            "DON'T invest rent money, emergency savings, or money you need within the next 1-2 years.",
            "DON'T move your Stop-Loss LOWER just to avoid booking a small planned loss.",
        ],
        "action_rule": "If someone promises 'guaranteed 10% every month' in stocks, treat it as a 100% scam or hidden blow-up risk.",
        "trap_to_avoid": "Turning a failed short-term trade into an accidental 'long-term investment' because you refused to take a small 6% stop-loss.",
    },
    {
        "id": 8,
        "slug": "60-second-decision-framework",
        "title": "Section 8: The 60-Second Pre-Trade Business Gate",
        "kid_analogy": (
            "Before crossing a busy street, you look Left, Right, and Left again. "
            "Before buying a stock, run these 6 green-light checks — if 2+ are red, DO NOT CROSS."
        ),
        "business_truth": (
            "A structured gate eliminates 80% of bad trades before a single rupee or dollar leaves your account."
        ),
        "key_points": [
            "Gate 1 — Business Quality: Real growing revenue/profits or top market leader? (Yes / No)",
            "Gate 2 — Trend Alignment: Is price above its 50-day SMA or bouncing off verified major Support? (Yes / No)",
            "Gate 3 — Not Overheated: Is RSI below 72 (not vertical FOMO spike)? (Yes / No)",
            "Gate 4 — Clear Stop-Loss: Do I know the EXACT price where my thesis is wrong? (Yes / No)",
            "Gate 5 — Math Works: Is potential Reward at least 2x my Risk (R:R >= 2.0)? (Yes / No)",
            "Gate 6 — Position Cap: Does this keep single-stock exposure <= 20% and account risk <= 1.5%? (Yes / No)",
        ],
        "action_rule": "6/6 Green = Execute according to plan. 4-5/6 = Put on Watchlist and wait for better price. <=3/6 = HARD PASS.",
        "trap_to_avoid": "Bending your own rules 'just this once.' Every broken rule trains a bad habit.",
    },
]

GLOSSARY_TERMS: dict[str, dict[str, str]] = {
    "stock": {
        "term": "Stock / Share",
        "kid_version": "One small ownership ticket of a real company, like 1 slice of a 100-slice pizza shop.",
        "business_note": "Gives you a claim on future profits and growth. Value rises when the business grows earnings.",
    },
    "market cap": {
        "term": "Market Capitalization (Market Cap)",
        "kid_version": "The price tag to buy the ENTIRE company — Share Price x Total Shares.",
        "business_note": "Always compare companies by Market Cap, never by raw share price alone.",
    },
    "pe": {
        "term": "P/E Ratio (Price-to-Earnings)",
        "kid_version": "If a lemonade stand earns Rs. 10/year and sells for Rs. 150, its P/E is 15 (15 years of profit).",
        "business_note": "Compare P/E against the company's growth rate and sector peers — lower isn't always better if profits are shrinking.",
    },
    "eps": {
        "term": "EPS (Earnings Per Share)",
        "kid_version": "How much profit ONE single share earned for its owner this year.",
        "business_note": "Consistent YoY EPS growth is one of the strongest drivers of long-term stock price gains.",
    },
    "rsi": {
        "term": "RSI (Relative Strength Index)",
        "kid_version": "A 0-to-100 speedometer. Above 70 = running too hot; below 30 = heavily beaten down; 45-68 = healthy cruise speed.",
        "business_note": "Never use RSI alone; combine it with trend (SMA 50) and support levels.",
    },
    "sma": {
        "term": "SMA (Simple Moving Average — 20, 50, 200)",
        "kid_version": "A smooth trail showing the average price over the last 20, 50, or 200 trading days — like a team's average score.",
        "business_note": "Price above rising SMA 20 and SMA 50 = bullish uptrend. Price below falling SMA 50 = downtrend/caution.",
    },
    "macd": {
        "term": "MACD (Moving Average Convergence Divergence)",
        "kid_version": "Measures whether buyers or sellers are gaining speed right now.",
        "business_note": "MACD line crossing above Signal line indicates building upward momentum.",
    },
    "support": {
        "term": "Support",
        "kid_version": "A price floor (trampoline) where buyers repeatedly jump in and push the stock back up.",
        "business_note": "Ideal reference point for entries and for placing stop-losses slightly underneath.",
    },
    "resistance": {
        "term": "Resistance",
        "kid_version": "A price ceiling where sellers repeatedly cash out and push the stock back down.",
        "business_note": "A strong break ABOVE resistance on high volume is a Breakout signal.",
    },
    "stop loss": {
        "term": "Stop-Loss",
        "kid_version": "An automatic seatbelt that gets you out of a bad trade before a small scratch becomes a crash.",
        "business_note": "Non-negotiable in business-mindset trading. Set BEFORE entering; never move it lower.",
    },
    "volume": {
        "term": "Volume",
        "kid_version": "The number of people trading tickets today — high volume means big players are active.",
        "business_note": "Price breakouts backed by 1.5x+ average volume have far higher follow-through rates.",
    },
    "candlestick": {
        "term": "Candlestick",
        "kid_version": "One bar showing Open, High, Low, Close. Green = buyers won the day; Red = sellers won.",
        "business_note": "Patterns like Hammer, Bullish Engulfing, and Shooting Star signal shifts in buyer/seller control.",
    },
    "risk reward": {
        "term": "Risk-to-Reward Ratio (R:R)",
        "kid_version": "Never risk Rs. 100 just to win Rs. 50. Risk Rs. 100 only when the realistic upside is Rs. 200+.",
        "business_note": "Minimum 1:2 R:R lets you stay profitable even if only 40%-45% of your trades succeed.",
    },
    "paper trading": {
        "term": "Paper Trading",
        "kid_version": "A flight simulator for stocks — practice with virtual money using real live prices so mistakes cost Rs. 0.",
        "business_note": "Treat paper money with the exact same discipline, stop-losses, and journal as real capital.",
    },
}


def list_lessons() -> list[dict[str, Any]]:
    return [{"id": s["id"], "slug": s["slug"], "title": s["title"]} for s in CURRICULUM_SECTIONS]


def get_lesson(topic: str | int = 1) -> dict[str, Any]:
    if isinstance(topic, int) or (isinstance(topic, str) and topic.strip().isdigit()):
        idx = int(topic)
        for sec in CURRICULUM_SECTIONS:
            if sec["id"] == idx:
                return sec
        return CURRICULUM_SECTIONS[0]

    q = str(topic or "").strip().lower()
    for sec in CURRICULUM_SECTIONS:
        if q in sec["slug"] or q in sec["title"].lower():
            return sec
    for key, val in GLOSSARY_TERMS.items():
        if q in key or q in val["term"].lower():
            return {
                "id": 0,
                "slug": key,
                "title": f"Term Explained: {val['term']}",
                "kid_analogy": val["kid_version"],
                "business_truth": val["business_note"],
                "key_points": [f"{val['term']}: {val['kid_version']}"],
                "action_rule": val["business_note"],
                "trap_to_avoid": "Never memorize jargon without checking it on a real chart.",
            }
    return CURRICULUM_SECTIONS[0]


def get_glossary_term(term: str) -> dict[str, str] | None:
    q = (term or "").strip().lower()
    for k, v in GLOSSARY_TERMS.items():
        if q == k or q in k or q in v["term"].lower():
            return v
    return None
