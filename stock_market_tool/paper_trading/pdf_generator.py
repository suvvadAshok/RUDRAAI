"""Generates the Paper Trading, Graph Reading & Stock Selection Playbook PDF."""
from __future__ import annotations

import datetime
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from stock_market_tool import OUTPUT_DIR

DEFAULT_PLAYBOOK_PATH = OUTPUT_DIR / "Paper_Trading_And_Chart_Playbook.pdf"

NAVY = colors.HexColor("#0f172a")
BLUE = colors.HexColor("#1d4ed8")
GREEN = colors.HexColor("#15803d")
SLATE = colors.HexColor("#334155")
LIGHT = colors.HexColor("#f8fafc")
CYAN_BG = colors.HexColor("#eff6ff")
AMBER_BG = colors.HexColor("#fffbeb")


def generate_paper_trading_pdf(output_path: Path = DEFAULT_PLAYBOOK_PATH) -> str:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(
        str(output_path),
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title="RUDRA Paper Trading & Chart Analysis Playbook",
        author="RUDRA Personal Assistant",
    )
    base = getSampleStyleSheet()
    styles = {
        "title": ParagraphStyle("t", parent=base["Title"], fontName="Helvetica-Bold", fontSize=19, leading=24, textColor=colors.white, alignment=0),
        "sub": ParagraphStyle("s", parent=base["Normal"], fontName="Helvetica", fontSize=9.5, leading=13.5, textColor=colors.HexColor("#cbd5e1")),
        "h1": ParagraphStyle("h1", parent=base["Heading1"], fontName="Helvetica-Bold", fontSize=13, leading=17, textColor=NAVY, spaceBefore=9, spaceAfter=4),
        "body": ParagraphStyle("b", parent=base["Normal"], fontName="Helvetica", fontSize=9.2, leading=13.5, textColor=SLATE, spaceAfter=4),
        "bullet": ParagraphStyle("bl", parent=base["Normal"], fontName="Helvetica", fontSize=9.0, leading=13, textColor=SLATE, leftIndent=12, spaceAfter=2.5),
        "small": ParagraphStyle("sm", parent=base["Normal"], fontName="Helvetica", fontSize=8.0, leading=11, textColor=SLATE),
    }

    story = []
    banner = Table(
        [
            [Paragraph("PAPER TRADING, GRAPH READING & STOCK SELECTION PLAYBOOK", styles["title"])],
            [Paragraph(f"RUDRA Stock Studio  |  Pure Business Execution System  |  {datetime.datetime.now(tz=datetime.timezone.utc).date().isoformat()}", styles["sub"])],
        ],
        colWidths=[174 * mm],
    )
    banner.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), NAVY),
        ("LEFTPADDING", (0, 0), (-1, -1), 13),
        ("RIGHTPADDING", (0, 0), (-1, -1), 13),
        ("TOPPADDING", (0, 0), (-1, 0), 12),
        ("BOTTOMPADDING", (0, -1), (-1, -1), 10),
    ]))
    story.append(banner)
    story.append(Spacer(1, 5 * mm))

    # Part 1: How to Paper Trade Step by Step
    story.append(Paragraph("Part 1: How to Paper Trade Properly (Treat Virtual Cash Like Real Gold)", styles["h1"]))
    story.append(HRFlowable(width="100%", thickness=1, color=BLUE, spaceAfter=4))
    story.append(Paragraph(
        "Most beginners waste paper trading by randomly clicking BUY on 20 random stocks. That teaches gambling, not business. "
        "Follow this 5-step flight-simulator routine in RUDRA:", styles["body"],
    ))
    for step in [
        "<b>Step 1 — Pick a Realistic Starting Size:</b> Use $10,000 USD or ₹5,00,000 INR virtual cash (realistic scale, never fake $10 million).",
        "<b>Step 2 — Run the 100-Point Stock Selector:</b> Only trade stocks scoring 75+ (Grade A) with clear uptrend and clean support.",
        "<b>Step 3 — Calculate Position Size BEFORE Buying:</b> Formula: Shares = (Account x 1.5% Risk) / (Entry Price - Stop-Loss). Example: On ₹5,00,000 account, max risk = ₹7,500. If Entry = ₹1,000 and Stop = ₹940 (₹60 risk/share), max shares = 7,500 / 60 = 125 shares (capped at 20% = ₹1,00,000 = 100 shares).",
        "<b>Step 4 — Write Your 1-Line Business Thesis:</b> Example: 'Above SMA20 & SMA50, RSI 56, breakout on 1.8x volume, Stop 940, Target 1140 (R:R 1:2.3)'.",
        "<b>Step 5 — Honor Exits Like a Robot:</b> If Stop-Loss hits, SELL immediately and log what happened. Never edit your stop lower. Graduate to small real money ONLY after 25 logged paper trades with positive expectancy.",
    ]:
        story.append(Paragraph(f"• {step}", styles["bullet"]))

    # Part 2: 5-Step Graph Analysis Routine
    story.append(Paragraph("Part 2: How to Analyze Any Stock Graph in 2 Minutes", styles["h1"]))
    story.append(HRFlowable(width="100%", thickness=1, color=BLUE, spaceAfter=4))
    chart_steps = [
        ["Step", "What to Look At", "Green Light (Business Buy)", "Red Light (Skip / Wait)"],
        ["1. Trend", "Price vs SMA 20 & SMA 50", "Price > SMA 20 > SMA 50 (rising)", "Price below falling SMA 50"],
        ["2. Levels", "40-Day Support & Resistance", "Bouncing off Support or breaking Resistance", "Stuck right under heavy ceiling"],
        ["3. Speed", "RSI (14) Panel", "45 to 68 (healthy cruise momentum)", "> 75 (overbought FOMO) or free-fall"],
        ["4. Fuel", "Volume Bars", "Green up-days have 1.5x+ avg volume", "Breakout on tiny weak volume"],
        ["5. Candle", "Last 1-2 Candlesticks", "Bullish Engulfing / Hammer at support", "Shooting Star / Bearish Engulfing"],
    ]
    c_tbl = Table(chart_steps, colWidths=[22 * mm, 42 * mm, 56 * mm, 54 * mm])
    c_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), BLUE),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8.2),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT]),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 4.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4.5),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
    ]))
    story.append(c_tbl)
    story.append(Spacer(1, 4 * mm))

    # Part 3: How to Choose a Stock (100-Point Rubric)
    story.append(Paragraph("Part 3: How to Choose a Stock — The 5-Pillar 100-Point Filter", styles["h1"]))
    story.append(HRFlowable(width="100%", thickness=1, color=BLUE, spaceAfter=4))
    rubric = [
        ["Pillar", "Max Pts", "Exact Measurement Criteria"],
        ["1. Trend Alignment", "25 pts", "Price above SMA 50 (+15), above SMA 20 (+5), SMA 20 > SMA 50 (+5)"],
        ["2. Momentum Health", "20 pts", "RSI(14) in 45-65 sweet spot (+20); overbought >74 penalized (+4)"],
        ["3. Liquidity & Volume", "15 pts", "Average daily volume >= 500k shares + strong up-day volume confirmation"],
        ["4. Risk Tightness", "20 pts", "Clean stop-loss within 4%-7.5% of entry (tight controllable downside)"],
        ["5. Structure & MACD", "20 pts", "Price close to support floor (<=7%) + positive MACD histogram"],
    ]
    r_tbl = Table(rubric, colWidths=[42 * mm, 20 * mm, 112 * mm])
    r_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8.3),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, CYAN_BG]),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
        ("TOPPADDING", (0, 0), (-1, -1), 4.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4.5),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
    ]))
    story.append(r_tbl)
    story.append(Spacer(1, 3 * mm))
    story.append(Paragraph(
        "<b>Scoring Rule:</b> <b>78-100 = Grade A (Execute on Plan)</b>  |  <b>62-77 = Grade B (Watchlist / Wait for Pullback)</b>  |  <b>Below 62 = SKIP (Protect Capital)</b>.",
        styles["body"],
    ))

    # Part 4: 4-Week Graduation Plan + Journal Template
    story.append(Paragraph("Part 4: 4-Week Paper Trading Graduation Plan & Trade Journal", styles["h1"]))
    story.append(HRFlowable(width="100%", thickness=1, color=GREEN, spaceAfter=4))
    for w in [
        "<b>Week 1 (Observation):</b> Customize your 5-stock watchlist in RUDRA. Read 1 chart per day and note Support, Resistance, SMA50, and RSI without trading.",
        "<b>Week 2 (Small Planned Paper Trades):</b> Take 3-5 Grade-A paper buys ONLY with written thesis, stop-loss, and target.",
        "<b>Week 3 (Stop-Loss Discipline):</b> Practice exiting instantly when a stop hits and booking profits at Target 1 — zero hesitation.",
        "<b>Week 4 (Audit Expectancy):</b> Review RUDRA's Business Scorecard (Win Rate, Avg Win vs Avg Loss, Expectancy). Fix your #1 recurring mistake.",
    ]:
        story.append(Paragraph(f"• {w}", styles["bullet"]))

    story.append(Spacer(1, 3 * mm))
    j_rows = [
        ["Date", "Ticker", "Entry", "Stop", "Target", "R:R", "Exit", "P&L %", "Rule Followed? (Y/N)"],
        ["2026-__", "______", "____", "____", "____", "1:2+", "____", "____", "Y / N"],
        ["2026-__", "______", "____", "____", "____", "1:2+", "____", "____", "Y / N"],
        ["2026-__", "______", "____", "____", "____", "1:2+", "____", "____", "Y / N"],
    ]
    j_tbl = Table(j_rows, colWidths=[18 * mm, 20 * mm, 16 * mm, 16 * mm, 17 * mm, 15 * mm, 16 * mm, 16 * mm, 40 * mm])
    j_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), GREEN),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 7.8),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, AMBER_BG]),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
    ]))
    story.append(j_tbl)

    doc.build(story)
    return str(output_path.resolve())
