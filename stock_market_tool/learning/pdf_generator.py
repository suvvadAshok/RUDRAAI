"""Generates a clean, section-wise, kid-friendly Stock Market Learning PDF with vector diagrams."""
from __future__ import annotations

import datetime
from pathlib import Path

from reportlab.graphics.shapes import Drawing, Line, Rect, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    HRFlowable,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from stock_market_tool import OUTPUT_DIR
from stock_market_tool.learning.curriculum import CURRICULUM_SECTIONS, GLOSSARY_TERMS

DEFAULT_PDF_PATH = OUTPUT_DIR / "Stock_Market_Mastery_Guide.pdf"

NAVY = colors.HexColor("#0f172a")
BLUE = colors.HexColor("#1d4ed8")
CYAN_BG = colors.HexColor("#eff6ff")
CYAN_BORDER = colors.HexColor("#3b82f6")
GREEN = colors.HexColor("#15803d")
GREEN_BG = colors.HexColor("#f0fdf4")
RED = colors.HexColor("#b91c1c")
RED_BG = colors.HexColor("#fef2f2")
AMBER_BG = colors.HexColor("#fffbeb")
AMBER_BORDER = colors.HexColor("#d97706")
SLATE = colors.HexColor("#334155")
MUTED = colors.HexColor("#64748b")
LIGHT_GRAY = colors.HexColor("#f8fafc")


def _candlestick_diagram() -> Drawing:
    """Draws a kid-clear Green (Bullish) vs Red (Bearish) Candlestick visual."""
    d = Drawing(460, 125)
    d.add(Rect(0, 0, 460, 125, fillColor=LIGHT_GRAY, strokeColor=colors.HexColor("#cbd5e1"), strokeWidth=0.8, rx=6, ry=6))
    d.add(String(12, 108, "VISUAL DIAGRAM: HOW TO READ A CANDLESTICK (1 DAY OF BATTLE)", fontName="Helvetica-Bold", fontSize=8.5, fillColor=NAVY))

    # Bullish Green Candle
    gx = 95
    d.add(Line(gx, 18, gx, 94, strokeColor=GREEN, strokeWidth=2))
    d.add(Rect(gx - 14, 34, 28, 42, fillColor=colors.HexColor("#22c55e"), strokeColor=GREEN, strokeWidth=1.2))
    d.add(String(gx + 22, 88, "High (Highest price reached)", fontName="Helvetica", fontSize=7.5, fillColor=SLATE))
    d.add(String(gx + 22, 72, "Close (Ended HIGHER - Buyers won!)", fontName="Helvetica-Bold", fontSize=7.5, fillColor=GREEN))
    d.add(String(gx + 22, 34, "Open (Started here)", fontName="Helvetica", fontSize=7.5, fillColor=SLATE))
    d.add(String(gx + 22, 17, "Low (Lowest price reached)", fontName="Helvetica", fontSize=7.5, fillColor=SLATE))
    d.add(String(gx - 28, 6, "GREEN = BULLISH", fontName="Helvetica-Bold", fontSize=7.5, fillColor=GREEN))

    # Bearish Red Candle
    rx = 295
    d.add(Line(rx, 18, rx, 94, strokeColor=RED, strokeWidth=2))
    d.add(Rect(rx - 14, 34, 28, 42, fillColor=colors.HexColor("#ef4444"), strokeColor=RED, strokeWidth=1.2))
    d.add(String(rx + 22, 88, "High (Wick peak)", fontName="Helvetica", fontSize=7.5, fillColor=SLATE))
    d.add(String(rx + 22, 72, "Open (Started here)", fontName="Helvetica", fontSize=7.5, fillColor=SLATE))
    d.add(String(rx + 22, 34, "Close (Ended LOWER - Sellers won!)", fontName="Helvetica-Bold", fontSize=7.5, fillColor=RED))
    d.add(String(rx + 22, 17, "Low (Wick bottom)", fontName="Helvetica", fontSize=7.5, fillColor=SLATE))
    d.add(String(rx - 26, 6, "RED = BEARISH", fontName="Helvetica-Bold", fontSize=7.5, fillColor=RED))
    return d


def _support_resistance_diagram() -> Drawing:
    """Draws a simple Support (Floor), Resistance (Ceiling), and Breakout visual."""
    d = Drawing(460, 120)
    d.add(Rect(0, 0, 460, 120, fillColor=LIGHT_GRAY, strokeColor=colors.HexColor("#cbd5e1"), strokeWidth=0.8, rx=6, ry=6))
    d.add(String(12, 103, "VISUAL DIAGRAM: SUPPORT (FLOOR), RESISTANCE (CEILING) & BREAKOUT", fontName="Helvetica-Bold", fontSize=8.5, fillColor=NAVY))

    # Resistance line
    d.add(Line(25, 76, 360, 76, strokeColor=RED, strokeWidth=1.3, strokeDashArray=[4, 3]))
    d.add(String(28, 80, "RESISTANCE (Ceiling where sellers take profit)", fontName="Helvetica-Bold", fontSize=7.5, fillColor=RED))

    # Support line
    d.add(Line(25, 28, 360, 28, strokeColor=GREEN, strokeWidth=1.3, strokeDashArray=[4, 3]))
    d.add(String(28, 16, "SUPPORT (Floor where buyers defend & Stop-Loss sits just below)", fontName="Helvetica-Bold", fontSize=7.5, fillColor=GREEN))

    # Price zigzag + breakout
    pts = [(35, 32), (80, 73), (125, 31), (180, 74), (235, 33), (290, 75), (335, 58), (380, 92), (430, 98)]
    for i in range(len(pts) - 1):
        d.add(Line(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1], strokeColor=BLUE, strokeWidth=2.0))
    d.add(String(355, 82, "BREAKOUT!", fontName="Helvetica-Bold", fontSize=8, fillColor=BLUE))
    d.add(String(355, 71, "(Confirm with Volume)", fontName="Helvetica", fontSize=7, fillColor=SLATE))
    return d


def _risk_reward_diagram() -> Drawing:
    """Draws a crisp 1:2.5 Business Risk-to-Reward box diagram."""
    d = Drawing(460, 88)
    d.add(Rect(0, 0, 460, 88, fillColor=LIGHT_GRAY, strokeColor=colors.HexColor("#cbd5e1"), strokeWidth=0.8, rx=6, ry=6))
    d.add(String(12, 72, "BUSINESS MATH: MINIMUM 1 : 2.5 RISK-TO-REWARD RATIO", fontName="Helvetica-Bold", fontSize=8.5, fillColor=NAVY))

    # Risk bar
    d.add(Rect(20, 32, 100, 24, fillColor=colors.HexColor("#fee2e2"), strokeColor=RED, strokeWidth=1.2))
    d.add(String(30, 41, "RISK: -6% (Stop)", fontName="Helvetica-Bold", fontSize=8, fillColor=RED))

    # Entry marker
    d.add(Line(120, 22, 120, 62, strokeColor=NAVY, strokeWidth=2))
    d.add(String(105, 11, "ENTRY", fontName="Helvetica-Bold", fontSize=7.5, fillColor=NAVY))

    # Reward bar
    d.add(Rect(120, 32, 250, 24, fillColor=colors.HexColor("#dcfce7"), strokeColor=GREEN, strokeWidth=1.2))
    d.add(String(175, 41, "TARGET REWARD: +15% to +18% (2.5x+ Risk)", fontName="Helvetica-Bold", fontSize=8, fillColor=GREEN))

    d.add(String(380, 41, "Win 45% =", fontName="Helvetica-Bold", fontSize=7.8, fillColor=NAVY))
    d.add(String(380, 29, "PROFITABLE!", fontName="Helvetica-Bold", fontSize=8, fillColor=GREEN))
    return d


def _callout_box(title: str, body: str, bg: colors.Color, border: colors.Color, styles: dict[str, ParagraphStyle]) -> Table:
    tbl = Table(
        [[Paragraph(f"<b>{title}</b><br/>{body}", styles["box_text"])]],
        colWidths=[172 * mm],
    )
    tbl.setStyle(
        TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), bg),
            ("BOX", (0, 0), (-1, -1), 0.7, border),
            ("LINEBEFORE", (0, 0), (0, -1), 3.5, border),
            ("LEFTPADDING", (0, 0), (-1, -1), 9),
            ("RIGHTPADDING", (0, 0), (-1, -1), 9),
            ("TOPPADDING", (0, 0), (-1, -1), 6),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ])
    )
    return tbl


def generate_learning_pdf(output_path: Path = DEFAULT_PDF_PATH) -> str:
    """Builds the clean, illustrated, section-wise Stock Market Mastery PDF."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(
        str(output_path),
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title="RUDRA Stock Market Mastery Guide",
        author="RUDRA Personal Assistant",
    )

    base = getSampleStyleSheet()
    styles = {
        "cover_title": ParagraphStyle("cover_title", parent=base["Title"], fontName="Helvetica-Bold", fontSize=22, leading=27, textColor=colors.white, alignment=0),
        "cover_sub": ParagraphStyle("cover_sub", parent=base["Normal"], fontName="Helvetica", fontSize=10.5, leading=15, textColor=colors.HexColor("#cbd5e1")),
        "h1": ParagraphStyle("h1", parent=base["Heading1"], fontName="Helvetica-Bold", fontSize=13.5, leading=18, textColor=NAVY, spaceBefore=10, spaceAfter=5),
        "h2": ParagraphStyle("h2", parent=base["Heading2"], fontName="Helvetica-Bold", fontSize=10.5, leading=14, textColor=BLUE, spaceBefore=6, spaceAfter=3),
        "body": ParagraphStyle("body", parent=base["Normal"], fontName="Helvetica", fontSize=9.3, leading=13.5, textColor=SLATE, spaceAfter=4),
        "bullet": ParagraphStyle("bullet", parent=base["Normal"], fontName="Helvetica", fontSize=9.0, leading=13.0, textColor=SLATE, leftIndent=12, bulletIndent=3, spaceAfter=2.5),
        "box_text": ParagraphStyle("box_text", parent=base["Normal"], fontName="Helvetica", fontSize=8.9, leading=12.8, textColor=NAVY),
        "small": ParagraphStyle("small", parent=base["Normal"], fontName="Helvetica", fontSize=8.0, leading=11, textColor=MUTED),
    }

    story = []

    # Cover Header Banner
    banner = Table(
        [[
            Paragraph("STOCK MARKET MASTERY GUIDE<br/><font size='11' color='#93c5fd'>Step-by-Step • Kid-Simple Explanations • Pure Business Mindset</font>", styles["cover_title"]),
        ], [
            Paragraph(
                f"Prepared by RUDRA Stock Studio for Ashok  |  Generated: {datetime.datetime.now(tz=datetime.timezone.utc).date().isoformat()}<br/>"
                "Zero sentiments. Zero heart feelings. Zero hype. Just clear business logic, charts, risk math, and repeatable rules.",
                styles["cover_sub"],
            )
        ]],
        colWidths=[174 * mm],
    )
    banner.setStyle(
        TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), NAVY),
            ("LEFTPADDING", (0, 0), (-1, -1), 14),
            ("RIGHTPADDING", (0, 0), (-1, -1), 14),
            ("TOPPADDING", (0, 0), (-1, 0), 14),
            ("BOTTOMPADDING", (0, -1), (-1, -1), 12),
        ])
    )
    story.append(banner)
    story.append(Spacer(1, 6 * mm))

    # Table of Contents Card
    toc_rows = [["#", "Section", "What You Will Master"]]
    toc_desc = [
        "Pizza-shop analogy, ownership, Market Cap, exchanges",
        "14 core scoreboard terms every investor must know",
        "Candlesticks, SMA 20/50/200, RSI, MACD, Volume & Patterns",
        "Combining Fundamentals (WHAT) + Technicals (WHEN)",
        "Zero emotion, expectancy math, stop-loss & position sizing",
        "The repeatable winning habits checklist",
        "The 6 deadly mistakes that wipe out beginners",
        "Your 60-second 6-gate Green-Light pre-trade filter",
    ]
    for sec, desc in zip(CURRICULUM_SECTIONS, toc_desc, strict=False):
        toc_rows.append([
            Paragraph(f"<b>{sec['id']}</b>", styles["small"]),
            Paragraph(f"<b>{sec['title'].split(': ', 1)[-1]}</b>", styles["small"]),
            Paragraph(desc, styles["small"]),
        ])
    toc_tbl = Table(toc_rows, colWidths=[10 * mm, 80 * mm, 84 * mm])
    toc_tbl.setStyle(
        TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), BLUE),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 8.5),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT_GRAY]),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 0), (-1, -1), 4.5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4.5),
            ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ])
    )
    story.append(Paragraph("Table of Contents — Your 8-Step Roadmap", styles["h1"]))
    story.append(toc_tbl)
    story.append(Spacer(1, 5 * mm))
    story.append(_callout_box(
        "THE GOLDEN RULE OF THIS HANDBOOK",
        "Treat stock trading and investing like running a clean, profitable business. Inventory that grows makes money; spoiled inventory gets cut fast via Stop-Loss. Never fall in love with a ticker.",
        AMBER_BG, AMBER_BORDER, styles,
    ))
    story.append(PageBreak())

    # Render All 8 Curriculum Sections
    for idx, sec in enumerate(CURRICULUM_SECTIONS):
        story.append(Paragraph(sec["title"], styles["h1"]))
        story.append(HRFlowable(width="100%", thickness=1, color=CYAN_BORDER, spaceAfter=5))

        story.append(_callout_box("KID-SIMPLE ANALOGY (30-SECOND EXPLANATION)", sec["kid_analogy"], CYAN_BG, CYAN_BORDER, styles))
        story.append(Spacer(1, 3 * mm))

        story.append(Paragraph("<b>Business Reality:</b> " + sec["business_truth"], styles["body"]))
        story.append(Paragraph("Key Concepts & Rules:", styles["h2"]))
        for kp in sec["key_points"]:
            safe_kp = kp.replace("&", "&amp;")
            if ":" in safe_kp:
                head, tail = safe_kp.split(":", 1)
                story.append(Paragraph(f"• <b>{head}:</b>{tail}", styles["bullet"]))
            else:
                story.append(Paragraph(f"• {safe_kp}", styles["bullet"]))

        story.append(Spacer(1, 2.5 * mm))
        story.append(_callout_box("DO THIS (ACTION RULE)", sec["action_rule"], GREEN_BG, GREEN, styles))
        story.append(Spacer(1, 2 * mm))
        story.append(_callout_box("AVOID THIS TRAP", sec["trap_to_avoid"], RED_BG, RED, styles))

        # Embed visual diagrams in matching sections!
        if sec["id"] == 3:
            story.append(Spacer(1, 4 * mm))
            story.append(_candlestick_diagram())
            story.append(Spacer(1, 3 * mm))
            story.append(_support_resistance_diagram())
        elif sec["id"] == 5:
            story.append(Spacer(1, 4 * mm))
            story.append(_risk_reward_diagram())

        if idx < len(CURRICULUM_SECTIONS) - 1 and sec["id"] in (2, 3, 5, 7):
            story.append(PageBreak())
        else:
            story.append(Spacer(1, 5 * mm))

    # Do vs Don't Side-by-Side Comparison Sheet
    story.append(PageBreak())
    story.append(Paragraph("Quick Reference: Business DOs vs Emotional DON'Ts", styles["h1"]))
    do_dont_rows = [
        ["DO (Pure Business Mindset)", "DON'T (Emotional Account Destroyers)"],
        ["Paper trade 20-30 planned trades first", "Jump in with real money after 1 YouTube video"],
        ["Set hard Stop-Loss BEFORE entering", "Hold losing stocks hoping 'it will come back'"],
        ["Check Trend (SMA 50) + RSI + Support", "FOMO-buy after a +25% vertical spike"],
        ["Risk max 1%-1.5% of account per trade", "Put 80% of savings into one 'hot tip'"],
        ["Keep 15% cash buffer for real opportunities", "Use margin loans or naked options as a beginner"],
        ["Keep a clean trade journal & review weekly", "Stare at 1-minute candles every 5 minutes"],
    ]
    dd_tbl = Table(do_dont_rows, colWidths=[86 * mm, 86 * mm])
    dd_tbl.setStyle(
        TableStyle([
            ("BACKGROUND", (0, 0), (0, 0), GREEN),
            ("BACKGROUND", (1, 0), (1, 0), RED),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 8.5),
            ("ROWBACKGROUNDS", (0, 1), (0, -1), [GREEN_BG, colors.white]),
            ("ROWBACKGROUNDS", (1, 1), (1, -1), [RED_BG, colors.white]),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ("LEFTPADDING", (0, 0), (-1, -1), 7),
        ])
    )
    story.append(dd_tbl)
    story.append(Spacer(1, 6 * mm))

    # Glossary A-Z Table
    story.append(Paragraph("Pocket Glossary — Terms Even a Kid Can Explain", styles["h1"]))
    g_rows = [["Term", "Kid-Simple Explanation", "Business Use"]]
    for val in GLOSSARY_TERMS.values():
        g_rows.append([
            Paragraph(f"<b>{val['term']}</b>", styles["small"]),
            Paragraph(val["kid_version"], styles["small"]),
            Paragraph(val["business_note"], styles["small"]),
        ])
    g_tbl = Table(g_rows, colWidths=[38 * mm, 68 * mm, 66 * mm], repeatRows=1)
    g_tbl.setStyle(
        TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), NAVY),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, 0), 8.5),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT_GRAY]),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ])
    )
    story.append(g_tbl)
    story.append(Spacer(1, 5 * mm))
    story.append(Paragraph("Educational material generated by RUDRA Stock Studio. Not licensed financial advice.", styles["small"]))

    doc.build(story)
    return str(output_path.resolve())
