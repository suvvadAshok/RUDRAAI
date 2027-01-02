"""RUDRA Stock Analysis Suite — Pure Business-Mindset Investing, Learning, Paper Trading & Market Tools.

Modules:
- config: User customization preferences (no noisy full dumps; show only what you configure).
- learning: Kid-friendly, step-by-step stock market education + clean illustrated PDF guide.
- paper_trading: Zero-emotion simulated trading engine, stock picker rubric & playbook PDF.
- market_tools: Live/historical market fetcher, pattern detector, visual chart renderer & business advisor.
"""
from __future__ import annotations

from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parent
DATA_DIR = PACKAGE_ROOT / "data"
OUTPUT_DIR = PACKAGE_ROOT / "output"
CHARTS_DIR = OUTPUT_DIR / "charts"

DATA_DIR.mkdir(parents=True, exist_ok=True)
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
CHARTS_DIR.mkdir(parents=True, exist_ok=True)
