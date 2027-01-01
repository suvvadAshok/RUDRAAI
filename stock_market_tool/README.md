# RUDRA Stock Analysis Suite (`stock_market_tool/`)

A standalone, modular, **pure business-mindset** stock learning, paper-trading, and market-analysis system — directly connected to **RUDRA**.

## Core Philosophy
- **Zero Sentiments, Zero FOMO:** Every analysis uses objective math (Trend, SMA 20/50/200, RSI, MACD, Support/Resistance, Volume, ATR Stop-Loss, and >= 1:2 Risk-to-Reward).
- **User Customization First:** Never dumps giant noisy stock lists. Shows only your chosen watchlist, markets (`US` / `INDIA` / `BOTH`), and toggled sections (`price`, `trend`, `patterns`, `news`, `fundamentals`, `suggestion`, `chart`).

## 3 Separate Modules
1. **`learning/`** — Step-by-step curriculum understandable even by kids (pizza-shop analogy, A-Z terms, candlestick & chart reading, DOs & DON'Ts, 60-second business gate) + clean illustrated PDF: `output/Stock_Market_Mastery_Guide.pdf`.
2. **`paper_trading/`** — Virtual USD ($10,000) & INR (₹5,00,000) paper-trading simulator enforcing thesis notes, stop-loss, position limits, 100-point stock selector, win-rate/expectancy scorecard + playbook PDF: `output/Paper_Trading_And_Chart_Playbook.pdf`.
3. **`market_tools/`** — Live quotes, historical OHLCV, related headlines, chart & candlestick pattern detector, cold business suggestions, and 3-panel PNG candlestick/SMA/Volume/RSI charts saved in `output/charts/`.

## Quick CLI Examples
```powershell
.\apps\backend\.venv\Scripts\python.exe stock_market_tool\cli.py dashboard
.\apps\backend\.venv\Scripts\python.exe stock_market_tool\cli.py analyze NVDA --range 6mo
.\apps\backend\.venv\Scripts\python.exe stock_market_tool\cli.py analyze RELIANCE.NS --range 6mo
.\apps\backend\.venv\Scripts\python.exe stock_market_tool\cli.py learn --build-pdfs
.\apps\backend\.venv\Scripts\python.exe stock_market_tool\cli.py paper pick TCS.NS
.\apps\backend\.venv\Scripts\python.exe stock_market_tool\cli.py paper status
```
