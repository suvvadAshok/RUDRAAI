#!/usr/bin/env python3
"""CLI runner for the RUDRA Model Intelligence Platform Benchmark Harness (Phase 7 / Ticket 20)."""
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
    parser = argparse.ArgumentParser(description="Run RUDRA multi-provider model platform benchmark.")
    parser.add_argument("--json", action="store_true", help="Emit machine-readable JSON report.")
    args = parser.parse_args()

    tmp_dir = Path(tempfile.mkdtemp(prefix="rudra_model_bench_"))
    os.environ["DATABASE_URL"] = f"sqlite:///{(tmp_dir / 'bench.db').as_posix()}"
    os.environ["DEBUG"] = "false"

    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        import app.db.models  # noqa: F401
        from app.db.base import Base
        from app.db.database import engine
        from app.models.benchmark import run_model_platform_benchmark

        Base.metadata.create_all(bind=engine)
        report = run_model_platform_benchmark()

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        checks = report["checks"]
        lat = report["measured_latencies_ms"]
        print("=" * 64)
        print(" RUDRA Model Intelligence Platform — Benchmark Report")
        print("=" * 64)
        print(f"Providers Exercised              : {', '.join(report['providers_exercised'])}")
        print(f"Deterministic Simple Command     : {'PASS' if checks['deterministic_simple_command'] else 'FAIL'} ({lat['deterministic']} ms)")
        print(f"Private Local-Only Routing       : {'PASS' if checks['private_local_routing'] else 'FAIL'} ({lat['local_llm']} ms)")
        print(f"Cloud Fallback (when allowed)    : {'PASS' if checks['cloud_fallback_when_allowed'] else 'FAIL'} ({lat['cloud_fallback']} ms)")
        print(f"Private Fail-Closed (No Leak)    : {'PASS' if checks['private_fail_closed_no_cloud_leak'] else 'FAIL'}")
        print("-" * 64)
        print("OVERALL:", "PASS" if report["overall_pass"] else "FAIL")

    return 0 if report["overall_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
