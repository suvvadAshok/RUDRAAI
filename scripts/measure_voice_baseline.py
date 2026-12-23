#!/usr/bin/env python3
"""CLI runner measuring Telugu-English voice normalization, barge-in interruption latency, and TTS prep (Ticket 19)."""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "apps" / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


def main() -> int:
    parser = argparse.ArgumentParser(description="Measure RUDRA Phase 6 voice baseline (Telugu-English + latency).")
    parser.add_argument("--json", action="store_true", help="Emit machine-readable JSON report.")
    args = parser.parse_args()

    tmp_dir = Path(tempfile.mkdtemp(prefix="rudra_voice_eval_"))
    os.environ["DATABASE_URL"] = f"sqlite:///{(tmp_dir / 'voice_eval.db').as_posix()}"
    os.environ["DEBUG"] = "false"

    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        import app.db.models  # noqa: F401
        from app.db.base import Base
        from app.db.database import engine
        from app.services.voice_service import voice_service
        from app.voice.session import voice_session_manager
        from app.voice.telugu_english import evaluate_telugu_english_baseline

        Base.metadata.create_all(bind=engine)
        te_report = evaluate_telugu_english_baseline()

        # Measure TTS text-cleaning latency
        t0 = time.perf_counter()
        cleaned = voice_service.clean_text_for_speech(
            "⚙️ _Executed: `verify_project_health`_\n**RUDRA project is healthy!** https://127.0.0.1:8000"
        )
        tts_clean_ms = round((time.perf_counter() - t0) * 1000, 3)

        # Measure barge-in interruption latency
        intr = voice_session_manager.interrupt(reason="baseline_measurement", caller_id="voice_eval")

    report = {
        "overall_pass": bool(te_report["overall_pass"] and intr["interrupted"] and bool(cleaned)),
        "telugu_english": te_report["metrics"],
        "interruption_latency_ms": intr["interruption_latency_ms"],
        "tts_text_clean_ms": tts_clean_ms,
        "samples": te_report["samples"],
    }

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        m = report["telugu_english"]
        print("=" * 60)
        print(" RUDRA Voice & Multimodal — Baseline Report (Ticket 19)")
        print("=" * 60)
        print(f"Telugu-English Intent Accuracy : {m['telugu_english_intent_accuracy'] * 100:.1f}%")
        print(f"Barge-In Detection Accuracy    : {m['barge_in_detection_accuracy'] * 100:.1f}%")
        print(f"Confirmation Exact Repeat      : {'PASS' if m['confirmation_repeats_action_and_target'] else 'FAIL'}")
        print(f"Median / p95 Normalize Latency : {m['median_normalize_ms']}ms / {m['p95_normalize_ms']}ms")
        print(f"Barge-In Interrupt Latency     : {report['interruption_latency_ms']}ms")
        print(f"TTS Text Clean Latency         : {report['tts_text_clean_ms']}ms")
        print("-" * 60)
        print("OVERALL:", "PASS" if report["overall_pass"] else "FAIL")

    return 0 if report["overall_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
