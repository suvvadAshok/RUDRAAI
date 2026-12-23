"""Repeatable Memory v2 Retrieval & Governance Evaluation Harness (Phase 5 / Ticket 18)."""
from __future__ import annotations

from typing import Any

from app.memory.service import MemoryV2Service

# Fixed golden corpus covering all 5 memory types + Telugu-English mixed queries
GOLDEN_MEMORIES: list[dict[str, Any]] = [
    {
        "memory_type": "profile",
        "key": "preferred_language",
        "value": "Telugu-English mixed conversation with concise technical replies",
        "origin_type": "user_stated",
        "source": "user:onboarding",
        "tags": ["language", "telugu", "english", "preference"],
    },
    {
        "memory_type": "semantic",
        "key": "rudra_architecture",
        "value": "FastAPI modular monolith with SQLite, ChromaDB, and authenticated WebSocket Windows agent",
        "origin_type": "user_stated",
        "source": "doc:blueprint_v3",
        "tags": ["rudra", "architecture", "fastapi", "websocket"],
    },
    {
        "memory_type": "episodic",
        "key": "phase4_health_workflow_run",
        "value": "Verified rudra project health endpoint over Tailscale WebSocket in guide mode",
        "origin_type": "task_outcome",
        "source": "task:demo-001",
        "task_id": "demo-001",
        "tags": ["health", "workflow", "tailscale", "phase4"],
    },
    {
        "memory_type": "procedural",
        "key": "run_rudra_tests",
        "value": "Run pytest -v from repo root using apps/backend/.venv/Scripts/pytest.exe",
        "origin_type": "user_stated",
        "source": "user:approved_workflow",
        "verified_by_user": True,
        "tags": ["pytest", "tests", "run", "rudra"],
    },
    {
        "memory_type": "goal",
        "key": "v1_release_milestone",
        "value": "Complete Phases 0-5 with zero unauthenticated sensitive routes and verified Android-to-Windows workflow",
        "origin_type": "user_stated",
        "source": "user:roadmap",
        "tags": ["milestone", "release", "android", "v1"],
    },
]

GOLDEN_QUERIES: list[dict[str, str]] = [
    {"query": "preferred language telugu english", "expected_key": "preferred_language"},
    {"query": "rudra architecture fastapi websocket", "expected_key": "rudra_architecture"},
    {"query": "phase4 health workflow tailscale", "expected_key": "phase4_health_workflow_run"},
    {"query": "how to run rudra pytest tests", "expected_key": "run_rudra_tests"},
    {"query": "v1 release milestone android", "expected_key": "v1_release_milestone"},
]


def run_memory_evaluation(service: MemoryV2Service | None = None) -> dict[str, Any]:
    """
    Runs a deterministic, repeatable evaluation covering:
    1. Top-1 & Top-3 retrieval accuracy across all 5 typed memory categories
    2. 100% source/provenance attribution on returned hits
    3. Conflict guard (unverified model inference never overwrites user-stated fact)
    4. User correction verification (updated value returned at rank 1 with incremented version)
    5. Deletion isolation (deleted record never appears in subsequent search)
    """
    svc = service or MemoryV2Service()
    created_ids: list[str] = []

    try:
        # 1. Seed golden corpus
        key_to_id: dict[str, str] = {}
        for item in GOLDEN_MEMORIES:
            rec = svc.create_memory(**item, caller_id="eval_harness")
            created_ids.append(rec["id"])
            key_to_id[item["key"]] = rec["id"]

        # 2. Evaluate retrieval relevance & provenance attribution
        top1_hits = 0
        top3_hits = 0
        attributed_hits = 0
        total_returned = 0
        query_results: list[dict[str, Any]] = []

        for case in GOLDEN_QUERIES:
            res = svc.search_memories(query=case["query"], limit=3)
            hits = res["hits"]
            keys = [h["record"]["key"] for h in hits]
            is_top1 = bool(keys) and keys[0] == case["expected_key"]
            is_top3 = case["expected_key"] in keys
            if is_top1:
                top1_hits += 1
            if is_top3:
                top3_hits += 1
            for h in hits:
                total_returned += 1
                if h["record"].get("source") and h["record"].get("origin_type"):
                    attributed_hits += 1
            query_results.append({
                "query": case["query"],
                "expected_key": case["expected_key"],
                "returned_keys": keys,
                "top1": is_top1,
                "top3": is_top3,
            })

        # 3. Conflict guard: model inference with contradicting language must be marked uncertain
        conflict_rec = svc.create_memory(
            memory_type="profile",
            key="preferred_language",
            value="French only",
            origin_type="model_inferred",
            source="model:qwen2.5",
            confidence=0.6,
            caller_id="eval_harness",
        )
        created_ids.append(conflict_rec["id"])
        conflict_search = svc.search_memories(query="preferred language", limit=3, include_uncertain=False)
        conflict_guard_passed = (
            conflict_rec["status"] == "uncertain"
            and conflict_rec["conflict_with_id"] == key_to_id["preferred_language"]
            and bool(conflict_search["hits"])
            and "Telugu-English" in conflict_search["hits"][0]["record"]["value"]
        )

        # 4. Correction check: user updates goal -> version bumps & new value retrieved
        updated = svc.update_memory(
            key_to_id["v1_release_milestone"],
            value="Ship Rudra v1 with Memory v2 and verified health check workflow",
            caller_id="eval_harness",
        )
        corr_search = svc.search_memories(query="Memory v2 health check milestone", limit=3)
        correction_passed = (
            updated is not None
            and updated["version"] == 2
            and bool(corr_search["hits"])
            and corr_search["hits"][0]["record"]["id"] == key_to_id["v1_release_milestone"]
        )

        # 5. Deletion isolation check: deleted record must NEVER appear in search
        ep_id = key_to_id["phase4_health_workflow_run"]
        deleted_ok = svc.delete_memory(ep_id, caller_id="eval_harness")
        del_search = svc.search_memories(query="phase4 health workflow tailscale", limit=5, include_uncertain=True)
        deletion_passed = deleted_ok and all(h["record"]["id"] != ep_id for h in del_search["hits"])

        total_q = len(GOLDEN_QUERIES)
        top1_acc = round(top1_hits / total_q, 4)
        top3_rec = round(top3_hits / total_q, 4)
        attr_rate = round(attributed_hits / max(1, total_returned), 4)
        overall_pass = (
            top1_acc >= 0.8
            and top3_rec == 1.0
            and attr_rate == 1.0
            and conflict_guard_passed
            and correction_passed
            and deletion_passed
        )

        return {
            "overall_pass": overall_pass,
            "metrics": {
                "top1_accuracy": top1_acc,
                "top3_recall": top3_rec,
                "source_attribution_rate": attr_rate,
                "conflict_guard_passed": conflict_guard_passed,
                "correction_passed": correction_passed,
                "deletion_passed": deletion_passed,
            },
            "queries": query_results,
        }
    finally:
        for mid in created_ids:
            svc.delete_memory(mid, caller_id="eval_harness_cleanup")
