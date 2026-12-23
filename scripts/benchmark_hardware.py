#!/usr/bin/env python3
"""
RUDRA AI — Hardware & Workload Benchmark Harness (Phase 11 — Production Hardening).
Measures real host specs and core RUDRA workloads (Memory v2 SQLite/search, SafetyPolicyEngine,
and deterministic ModelRouter) and produces a data-backed workstation upgrade recommendation
before purchasing hardware (Blueprint Section 12).
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import platform
import shutil
import statistics
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import psutil

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "apps" / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


def run_hardware_benchmark() -> dict[str, Any]:
    tmp_dir = Path(tempfile.mkdtemp(prefix="rudra_hw_bench_"))
    os.environ["DATABASE_URL"] = f"sqlite:///{(tmp_dir / 'hw_bench.db').as_posix()}"
    os.environ["DEBUG"] = "false"

    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        import app.db.models  # noqa: F401
        from app.db.base import Base
        from app.db.database import engine
        from app.memory.service import MemoryV2Service
        from app.models.adapters import DeterministicRuleAdapter, InferenceRequest
        from app.models.registry import ModelRegistry
        from app.models.router import ModelRouter
        from app.safety.policy import safety_policy_engine

        Base.metadata.create_all(bind=engine)

        # Workload 1: Memory v2 write + hybrid search (30 writes + 15 searches)
        mem = MemoryV2Service()
        t0 = time.perf_counter()
        for idx in range(30):
            mem.create_memory(
                memory_type="semantic",
                key=f"bench_fact_{idx}",
                value=f"Benchmark fact #{idx} covering RUDRA local architecture and safety tiers.",
                origin_type="user_stated",
                source="benchmark:hw",
                verified_by_user=True,
            )
        mem_write_ms = round((time.perf_counter() - t0) * 1000, 2)

        search_samples: list[float] = []
        for _ in range(15):
            ts = time.perf_counter()
            res_search = mem.search_memories(query="RUDRA safety tiers", limit=5)
            assert len(res_search["hits"]) >= 1
            search_samples.append((time.perf_counter() - ts) * 1000)
        mem_search_p50_ms = round(statistics.median(search_samples), 3)

        # Workload 2: Central SafetyPolicyEngine throughput (200 checks)
        tp = time.perf_counter()
        for _ in range(200):
            d_ok = safety_policy_engine.evaluate_tool_call("get_system_status", {})
            d_blk = safety_policy_engine.evaluate_tool_call("run_command", {"command": "whoami; calc"})
            assert d_ok.allowed is True and d_blk.allowed is False
        policy_per_call_ms = round(((time.perf_counter() - tp) * 1000) / 400.0, 4)

        # Workload 3: Deterministic ModelRouter throughput (20 calls)
        router = ModelRouter(registry=ModelRegistry(), adapters={"deterministic": DeterministicRuleAdapter()})
        tr = time.perf_counter()
        for i in range(20):
            res = router.route_and_invoke(
                InferenceRequest(messages=[{"role": "user", "content": f"{i} + 10"}], task_type="simple_command")
            )
            assert res["content"] == str(i + 10)
        route_per_call_ms = round(((time.perf_counter() - tr) * 1000) / 20.0, 3)

    vm = psutil.virtual_memory()
    total_ram_gb = round(vm.total / (1024**3), 2)
    avail_ram_gb = round(vm.available / (1024**3), 2)
    disk_free_gb = round(shutil.disk_usage(str(ROOT_DIR)).free / (1024**3), 2)
    cores = os.cpu_count() or 1

    # Evidence-based hardware recommendation (Blueprint Section 12)
    if total_ram_gb < 12.0:
        rec_code = "stay_on_3b_profile_upgrade_ram_for_7b_plus"
        rec_text = (
            f"Host has {total_ram_gb} GB RAM. Stay on 3B Q4 local models, lazy-loaded Whisper, "
            "and 1 concurrent Ollama model. Upgrade to >=16 GB RAM (or dedicated 8-12 GB VRAM GPU) "
            "only if you routinely need 7B-8B local models or simultaneous voice+vision."
        )
    else:
        rec_code = "host_ram_sufficient_for_7b_local_models"
        rec_text = (
            f"Host has {total_ram_gb} GB RAM ({avail_ram_gb} GB available) and {cores} logical cores. "
            "Sufficient for local 3B-7B quantised models without immediate workstation purchase."
        )

    overall_pass = (
        mem_search_p50_ms < 500.0
        and policy_per_call_ms < 10.0
        and route_per_call_ms < 250.0
    )

    return {
        "overall_pass": overall_pass,
        "host": {
            "platform": platform.platform(),
            "python_version": sys.version.split()[0],
            "cpu_logical_cores": cores,
            "ram_total_gb": total_ram_gb,
            "ram_available_gb": avail_ram_gb,
            "disk_free_gb": disk_free_gb,
        },
        "workloads": {
            "memory_v2_30_writes_ms": mem_write_ms,
            "memory_v2_search_p50_ms": mem_search_p50_ms,
            "safety_policy_avg_ms": policy_per_call_ms,
            "deterministic_route_avg_ms": route_per_call_ms,
        },
        "recommendation": {
            "code": rec_code,
            "summary": rec_text,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run RUDRA hardware and core workload benchmark.")
    parser.add_argument("--json", action="store_true", help="Emit machine-readable JSON report.")
    args = parser.parse_args()

    report = run_hardware_benchmark()
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        h = report["host"]
        w = report["workloads"]
        print("=" * 66)
        print(" RUDRA Production Hardening — Hardware & Workload Benchmark")
        print("=" * 66)
        print(f"Host               : {h['platform']} (Python {h['python_version']})")
        print(f"CPU / RAM / Disk   : {h['cpu_logical_cores']} cores | {h['ram_available_gb']}/{h['ram_total_gb']} GB RAM | {h['disk_free_gb']} GB free")
        print(f"Memory v2 (30 wr)  : {w['memory_v2_30_writes_ms']} ms")
        print(f"Memory v2 Search   : {w['memory_v2_search_p50_ms']} ms (p50)")
        print(f"Safety Policy Avg  : {w['safety_policy_avg_ms']} ms/call")
        print(f"Model Router Avg   : {w['deterministic_route_avg_ms']} ms/call")
        print("-" * 66)
        print(f"Recommendation     : {report['recommendation']['code']}")
        print(f"Summary            : {report['recommendation']['summary']}")
        print("OVERALL:", "PASS" if report["overall_pass"] else "FAIL")

    return 0 if report["overall_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
