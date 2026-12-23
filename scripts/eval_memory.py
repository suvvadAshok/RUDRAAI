#!/usr/bin/env python3
"""CLI runner for the RUDRA Personal Memory v2 Retrieval Evaluation Harness (Phase 5 / Ticket 18)."""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "apps" / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


def main() -> int:
    parser = argparse.ArgumentParser(description="Run RUDRA Memory v2 repeatable retrieval evaluation.")
    parser.add_argument("--json", action="store_true", help="Emit machine-readable JSON report.")
    args = parser.parse_args()

    # Always run evaluation against an isolated temp SQLite DB with SQL echo disabled
    tmp_dir = Path(tempfile.mkdtemp(prefix="rudra_mem_eval_"))
    os.environ["DATABASE_URL"] = f"sqlite:///{(tmp_dir / 'eval.db').as_posix()}"
    os.environ["DEBUG"] = "false"

    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        import app.db.models  # noqa: F401
        from app.db.base import Base
        from app.db.database import engine
        from app.memory.evaluator import run_memory_evaluation

        Base.metadata.create_all(bind=engine)
        report = run_memory_evaluation()

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        m = report["metrics"]
        print("=" * 60)
        print(" RUDRA Memory v2 — Retrieval Evaluation Report")
        print("=" * 60)
        print(f"Top-1 Accuracy         : {m['top1_accuracy'] * 100:.1f}%")
        print(f"Top-3 Recall           : {m['top3_recall'] * 100:.1f}%")
        print(f"Source Attribution Rate: {m['source_attribution_rate'] * 100:.1f}%")
        print(f"Conflict Guard         : {'PASS' if m['conflict_guard_passed'] else 'FAIL'}")
        print(f"Correction Check       : {'PASS' if m['correction_passed'] else 'FAIL'}")
        print(f"Deletion Isolation     : {'PASS' if m['deletion_passed'] else 'FAIL'}")
        print("-" * 60)
        print("OVERALL:", "PASS" if report["overall_pass"] else "FAIL")

    return 0 if report["overall_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
