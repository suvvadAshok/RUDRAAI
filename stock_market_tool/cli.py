"""Standalone CLI for RUDRA Stock Analysis Suite."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

# Ensure repo root is on sys.path when executed directly
REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from stock_market_tool.config import update_preferences  # noqa: E402
from stock_market_tool.learning.curriculum import get_lesson, list_lessons  # noqa: E402
from stock_market_tool.learning.pdf_generator import generate_learning_pdf  # noqa: E402
from stock_market_tool.market_tools.advisor import analyze_single_stock_complete, run_customized_dashboard  # noqa: E402
from stock_market_tool.paper_trading.engine import paper_engine  # noqa: E402
from stock_market_tool.paper_trading.pdf_generator import generate_paper_trading_pdf  # noqa: E402
from stock_market_tool.paper_trading.stock_selector import evaluate_stock_for_paper_trade  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="RUDRA Stock Analysis Suite (Pure Business Mindset)")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("dashboard", help="Show your customized stock desk (only your chosen stocks & sections)")

    p_an = sub.add_parser("analyze", help="Deep business analysis + patterns + news + PNG chart for one stock")
    p_an.add_argument("ticker")
    p_an.add_argument("--range", default="6mo")
    p_an.add_argument("--no-chart", action="store_true")

    p_cust = sub.add_parser("customize", help="Customize your watchlist, market, or visible sections")
    p_cust.add_argument("--market", choices=["US", "INDIA", "BOTH"])
    p_cust.add_argument("--add", nargs="*")
    p_cust.add_argument("--remove", nargs="*")
    p_cust.add_argument("--sections", nargs="*")

    p_learn = sub.add_parser("learn", help="Read a kid-friendly stock lesson or generate PDFs")
    p_learn.add_argument("--topic", default="1")
    p_learn.add_argument("--build-pdfs", action="store_true")

    p_paper = sub.add_parser("paper", help="Paper trading actions: status | pick | buy | sell | reset")
    p_paper.add_argument("action", choices=["status", "pick", "buy", "sell", "reset"])
    p_paper.add_argument("--ticker", default="")
    p_paper.add_argument("--qty", type=float, default=0.0)
    p_paper.add_argument("--amount", type=float, default=0.0)
    p_paper.add_argument("--thesis", default="")

    args = parser.parse_args()

    if args.cmd == "dashboard":
        res = run_customized_dashboard()
        print(res["display_text"])
    elif args.cmd == "analyze":
        res = analyze_single_stock_complete(args.ticker, range_str=args.range, generate_chart=not args.no_chart)
        print(res.get("display_text") or res.get("error"))
    elif args.cmd == "customize":
        updated = update_preferences(
            market=args.market,
            add_tickers=args.add,
            remove_tickers=args.remove,
            visible_sections=args.sections,
        )
        print("Updated preferences:", updated)
    elif args.cmd == "learn":
        if args.build_pdfs:
            p1 = generate_learning_pdf()
            p2 = generate_paper_trading_pdf()
            print(f"Learning PDF: {p1}")
            print(f"Paper Playbook PDF: {p2}")
        else:
            sec = get_lesson(args.topic)
            print(f"\n=== {sec['title']} ===")
            print(f"\nKid Analogy:\n{sec['kid_analogy']}")
            print(f"\nBusiness Truth:\n{sec['business_truth']}")
            print("\nKey Points:")
            for kp in sec["key_points"]:
                print(" -", kp)
            print(f"\nDO: {sec['action_rule']}")
            print(f"AVOID: {sec['trap_to_avoid']}")
            print("\nAll sections:", [f"{s['id']}. {s['slug']}" for s in list_lessons()])
    elif args.cmd == "paper":
        if args.action == "status":
            print(paper_engine.get_portfolio_status()["display_text"])
        elif args.action == "pick":
            res = evaluate_stock_for_paper_trade(args.ticker)
            print(res.get("display_text") or res.get("error"))
        elif args.action in ("buy", "sell"):
            res = paper_engine.place_order(
                side=args.action.upper(),
                ticker=args.ticker,
                quantity=args.qty,
                amount=args.amount,
                thesis=args.thesis,
            )
            print(res.get("display_text") or res.get("error"))
        elif args.action == "reset":
            print(paper_engine.reset_account()["message"])


if __name__ == "__main__":
    main()
