"""Publication-Grade Stock Graph Renderer (Candlesticks + SMA20/50 + Support/Resistance + Stop/Target + Volume + RSI-14)."""
from __future__ import annotations

import datetime
import re
from pathlib import Path
from typing import Any

from stock_market_tool import CHARTS_DIR


def render_stock_chart(
    history: dict[str, Any],
    analysis: dict[str, Any],
    suggestion: dict[str, Any] | None = None,
    output_path: Path | None = None,
) -> str | None:
    """Renders a clean dark-theme 3-panel stock graph PNG and returns its absolute path."""
    candles = history.get("candles") or []
    if len(candles) < 5:
        return None

    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from matplotlib.patches import Rectangle
    except Exception:
        return None

    # Show up to last 90 trading sessions for crisp readability
    view = candles[-90:]
    offset = len(candles) - len(view)
    xs = list(range(len(view)))
    dates = [c["date"] for c in view]
    opens = [c["open"] for c in view]
    highs = [c["high"] for c in view]
    lows = [c["low"] for c in view]
    closes = [c["close"] for c in view]
    vols = [c["volume"] for c in view]

    series = analysis.get("series") or {}
    sma20 = (series.get("sma_20") or [None] * len(candles))[offset:]
    sma50 = (series.get("sma_50") or [None] * len(candles))[offset:]
    rsi = (series.get("rsi_14") or [None] * len(candles))[offset:]
    sr = analysis.get("support_resistance") or {}
    sym = history.get("symbol", "STOCK")
    cs = "$" if history.get("currency") != "INR" else "Rs."

    plt.rcParams.update({
        "figure.facecolor": "#0b1120",
        "axes.facecolor": "#0f172a",
        "axes.edgecolor": "#334155",
        "axes.labelcolor": "#cbd5e1",
        "xtick.color": "#94a3b8",
        "ytick.color": "#94a3b8",
        "text.color": "#f8fafc",
        "grid.color": "#1e293b",
    })

    fig, (ax_price, ax_vol, ax_rsi) = plt.subplots(
        3, 1, figsize=(12, 8), dpi=140, sharex=True,
        gridspec_kw={"height_ratios": [3.2, 1.0, 1.1], "hspace": 0.08},
    )

    # Panel 1: Candlesticks
    bar_w = 0.62
    for i, (o, h, low, c) in enumerate(zip(opens, highs, lows, closes, strict=False)):
        up = c >= o
        color = "#22c55e" if up else "#ef4444"
        ax_price.plot([i, i], [low, h], color=color, linewidth=1.0, zorder=2)
        body_bottom = min(o, c)
        body_height = max(abs(c - o), (max(highs) - min(lows)) * 0.0025)
        rect = Rectangle((i - bar_w / 2, body_bottom), bar_w, body_height, facecolor=color, edgecolor=color, zorder=3)
        ax_price.add_patch(rect)

    # SMA overlays
    sma20_x = [i for i, v in enumerate(sma20) if v is not None]
    sma20_y = [v for v in sma20 if v is not None]
    sma50_x = [i for i, v in enumerate(sma50) if v is not None]
    sma50_y = [v for v in sma50 if v is not None]
    if sma20_x:
        ax_price.plot(sma20_x, sma20_y, color="#38bdf8", linewidth=1.6, label="SMA 20", zorder=4)
    if sma50_x:
        ax_price.plot(sma50_x, sma50_y, color="#f59e0b", linewidth=1.8, label="SMA 50", zorder=4)

    # Support, Resistance, Stop-Loss, Target
    if sr.get("support"):
        ax_price.axhline(sr["support"], color="#10b981", linestyle="--", linewidth=1.0, alpha=0.75, label=f"Support ({cs}{sr['support']})")
    if sr.get("resistance"):
        ax_price.axhline(sr["resistance"], color="#f43f5e", linestyle="--", linewidth=1.0, alpha=0.75, label=f"Resistance ({cs}{sr['resistance']})")
    if suggestion:
        if suggestion.get("stop_loss"):
            ax_price.axhline(suggestion["stop_loss"], color="#ef4444", linestyle=":", linewidth=1.3, alpha=0.9, label=f"Stop-Loss ({cs}{suggestion['stop_loss']})")
        if suggestion.get("target_1"):
            ax_price.axhline(suggestion["target_1"], color="#34d399", linestyle=":", linewidth=1.3, alpha=0.9, label=f"Target 1 ({cs}{suggestion['target_1']})")

    verdict = suggestion.get("verdict", "") if suggestion else ""
    score = analysis.get("technical_score", 0)
    title_str = f"{sym} ({history.get('name', '')})  |  {cs}{history.get('price', 0):,.2f} ({history.get('day_change_pct', 0):+.2f}%)  |  Score: {score}/100  |  {verdict}"
    ax_price.set_title(title_str, fontsize=11.5, fontweight="bold", pad=10, color="#f8fafc")
    ax_price.set_ylabel(f"Price ({history.get('currency', 'USD')})", fontsize=9)
    ax_price.grid(True, alpha=0.5)
    ax_price.legend(loc="upper left", fontsize=8, framealpha=0.65, facecolor="#0b1120", edgecolor="#334155", ncol=3)

    # Annotate top detected patterns on top-right box
    pats = analysis.get("patterns") or []
    if pats:
        pat_txt = "Detected Patterns:\n" + "\n".join(f"• [{p['bias']}] {p['name']}" for p in pats[:4])
        ax_price.text(
            0.99, 0.04, pat_txt, transform=ax_price.transAxes,
            fontsize=8, ha="right", va="bottom", color="#e2e8f0",
            bbox=dict(boxstyle="round,pad=0.45", facecolor="#0b1120", edgecolor="#38bdf8", alpha=0.82),
        )

    # Panel 2: Volume
    vol_colors = ["#22c55e" if c >= o else "#ef4444" for o, c in zip(opens, closes, strict=False)]
    ax_vol.bar(xs, vols, color=vol_colors, width=0.65, alpha=0.8)
    ax_vol.set_ylabel("Volume", fontsize=8.5)
    ax_vol.grid(True, alpha=0.4)

    # Panel 3: RSI (14)
    rsi_x = [i for i, v in enumerate(rsi) if v is not None]
    rsi_y = [v for v in rsi if v is not None]
    if rsi_x:
        ax_rsi.plot(rsi_x, rsi_y, color="#a855f7", linewidth=1.6, label="RSI (14)")
    ax_rsi.axhline(70, color="#ef4444", linestyle="--", linewidth=0.9, alpha=0.7)
    ax_rsi.axhline(30, color="#22c55e", linestyle="--", linewidth=0.9, alpha=0.7)
    ax_rsi.fill_between(xs, 30, 70, color="#334155", alpha=0.18)
    ax_rsi.set_ylim(0, 100)
    ax_rsi.set_ylabel("RSI (14)", fontsize=8.5)
    ax_rsi.grid(True, alpha=0.4)

    # Clean X-axis date ticks
    step = max(1, len(dates) // 8)
    tick_idx = list(range(0, len(dates), step))
    if tick_idx[-1] != len(dates) - 1:
        if (len(dates) - 1) - tick_idx[-1] < max(2, step // 2):
            tick_idx[-1] = len(dates) - 1
        else:
            tick_idx.append(len(dates) - 1)
    ax_rsi.set_xticks(tick_idx)
    ax_rsi.set_xticklabels([dates[i][5:] for i in tick_idx], fontsize=8)

    fig.text(
        0.5, 0.01,
        f"RUDRA Stock Studio — Pure Business Analysis (Generated {datetime.datetime.now(tz=datetime.timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}) | Educational only, not financial advice.",
        ha="center", fontsize=8, color="#64748b",
    )

    safe_sym = re.sub(r"[^A-Za-z0-9._-]+", "_", sym)
    out = output_path or (CHARTS_DIR / f"{safe_sym}_{history.get('range', '6mo')}.png")
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(str(out), bbox_inches="tight", facecolor=fig.get_facecolor())
    plt.close(fig)
    return str(out.resolve())
