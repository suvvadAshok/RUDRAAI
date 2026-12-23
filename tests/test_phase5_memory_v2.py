"""Phase 5 tests: Personal Memory v2 provenance, conflict guard, user controls, and retrieval evaluation harness."""
from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.db.models.memory_v2 import MemoryRecord
from app.db.session import SessionLocal
from app.factory import create_app
from app.memory.evaluator import run_memory_evaluation

ROOT_DIR = Path(__file__).resolve().parent.parent


@pytest.fixture
def mem_client(auth_headers):
    app = create_app(enable_lifespan=False)
    return TestClient(app, headers=auth_headers)


def test_typed_memory_crud_provenance_redaction_and_export(mem_client):
    # Create a semantic memory containing an accidental secret token -> must be redacted
    r_create = mem_client.post(
        "/api/v2/memory",
        json={
            "memory_type": "semantic",
            "key": "backend_stack",
            "value": "FastAPI modular monolith (never store Bearer secret_token_1234567890)",
            "origin_type": "user_stated",
            "source": "user:architecture_review",
            "confidence": 1.0,
            "retention_policy": "90d",
            "tags": ["fastapi", "architecture"],
        },
    )
    assert r_create.status_code == 200
    rec = r_create.json()
    assert rec["memory_type"] == "semantic"
    assert rec["origin_type"] == "user_stated"
    assert rec["verified_by_user"] is True
    assert rec["version"] == 1
    assert rec["expires_at"] is not None
    assert "secret_token_1234567890" not in rec["value"]

    # Inspect via GET /api/v2/memory
    r_list = mem_client.get("/api/v2/memory", params={"memory_type": "semantic"})
    assert r_list.status_code == 200
    assert any(item["id"] == rec["id"] for item in r_list.json()["items"])

    # Search returns traceable provenance
    r_search = mem_client.post("/api/v2/memory/search", json={"query": "fastapi modular monolith", "limit": 5})
    assert r_search.status_code == 200
    hits = r_search.json()["hits"]
    assert len(hits) >= 1
    assert hits[0]["record"]["id"] == rec["id"]
    assert hits[0]["record"]["source"] == "user:architecture_review"

    # Explicit user correction bumps version
    r_patch = mem_client.patch(
        f"/api/v2/memory/{rec['id']}",
        json={"value": "FastAPI modular monolith with SQLite and ChromaDB", "verified_by_user": True},
    )
    assert r_patch.status_code == 200
    assert r_patch.json()["version"] == 2

    # Export returns durable records
    r_exp = mem_client.get("/api/v2/memory/export")
    assert r_exp.status_code == 200
    assert any(item["id"] == rec["id"] for item in r_exp.json()["items"])

    # Delete removes record permanently
    r_del = mem_client.delete(f"/api/v2/memory/{rec['id']}")
    assert r_del.status_code == 200
    assert r_del.json()["deleted"] is True

    # Deleting again returns 404
    assert mem_client.delete(f"/api/v2/memory/{rec['id']}").status_code == 404


def test_conflict_guard_protects_user_stated_fact_from_model_inference(mem_client):
    r_user = mem_client.post(
        "/api/v2/memory",
        json={
            "memory_type": "profile",
            "key": "editor_choice",
            "value": "VS Code",
            "origin_type": "user_stated",
            "source": "user:chat",
        },
    )
    assert r_user.status_code == 200
    user_id = r_user.json()["id"]

    # Contradicting model inference must NOT overwrite user-stated truth
    r_inf = mem_client.post(
        "/api/v2/memory",
        json={
            "memory_type": "profile",
            "key": "editor_choice",
            "value": "Vim only",
            "origin_type": "model_inferred",
            "source": "model:qwen2.5",
            "confidence": 0.55,
        },
    )
    assert r_inf.status_code == 200
    inf = r_inf.json()
    assert inf["status"] == "uncertain"
    assert inf["verified_by_user"] is False
    assert inf["conflict_with_id"] == user_id

    # Appears in conflicts queue
    conflicts = mem_client.get("/api/v2/memory/conflicts").json()["items"]
    assert any(c["id"] == inf["id"] for c in conflicts)

    # Default search still returns user-stated truth
    hits = mem_client.post("/api/v2/memory/search", json={"query": "editor choice"}).json()["hits"]
    assert hits[0]["record"]["id"] == user_id
    assert hits[0]["record"]["value"] == "VS Code"

    # User explicitly resolves conflict in favor of the new record
    r_res = mem_client.patch(f"/api/v2/memory/{inf['id']}", json={"resolve_conflict": True})
    assert r_res.status_code == 200
    assert r_res.json()["status"] == "active"
    assert r_res.json()["verified_by_user"] is True

    # Clean up
    mem_client.delete(f"/api/v2/memory/{user_id}")
    mem_client.delete(f"/api/v2/memory/{inf['id']}")


def test_unverified_procedural_and_expired_memories_are_excluded_from_search(mem_client):
    # 1. Unverified procedural workflow must not be reused until user approves
    r_proc = mem_client.post(
        "/api/v2/memory",
        json={
            "memory_type": "procedural",
            "key": "deploy_shortcut",
            "value": "Run custom deploy workflow automatically",
            "origin_type": "model_inferred",
            "source": "model:inferred",
        },
    )
    proc_id = r_proc.json()["id"]
    assert r_proc.json()["verified_by_user"] is False

    hits_before = mem_client.post("/api/v2/memory/search", json={"query": "custom deploy workflow"}).json()["hits"]
    assert all(h["record"]["id"] != proc_id for h in hits_before)

    # Approve procedural workflow -> now retrievable
    mem_client.patch(f"/api/v2/memory/{proc_id}", json={"verified_by_user": True})
    hits_after = mem_client.post("/api/v2/memory/search", json={"query": "custom deploy workflow"}).json()["hits"]
    assert any(h["record"]["id"] == proc_id for h in hits_after)

    # 2. Expired record excluded
    r_exp = mem_client.post(
        "/api/v2/memory",
        json={
            "memory_type": "goal",
            "key": "ephemeral_reminder",
            "value": "Temporary session reminder alpha_99",
            "retention_policy": "session",
        },
    )
    exp_id = r_exp.json()["id"]
    with SessionLocal() as db:
        row = db.query(MemoryRecord).filter(MemoryRecord.id == exp_id).first()
        assert row is not None
        row.expires_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=2)
        db.commit()

    hits_exp = mem_client.post("/api/v2/memory/search", json={"query": "alpha_99"}).json()["hits"]
    assert all(h["record"]["id"] != exp_id for h in hits_exp)

    mem_client.delete(f"/api/v2/memory/{proc_id}")
    mem_client.delete(f"/api/v2/memory/{exp_id}")


def test_repeatable_memory_evaluation_harness_and_cli():
    report = run_memory_evaluation()
    assert report["overall_pass"] is True
    assert report["metrics"]["top1_accuracy"] == 1.0
    assert report["metrics"]["top3_recall"] == 1.0
    assert report["metrics"]["source_attribution_rate"] == 1.0
    assert report["metrics"]["conflict_guard_passed"] is True
    assert report["metrics"]["correction_passed"] is True
    assert report["metrics"]["deletion_passed"] is True

    # Also verify standalone CLI script passes cleanly
    proc = subprocess.run(
        [sys.executable, str(ROOT_DIR / "scripts" / "eval_memory.py"), "--json"],
        check=False,
        cwd=str(ROOT_DIR),
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert proc.returncode == 0, f"eval_memory.py failed: {proc.stderr}\n{proc.stdout}"
    cli_report = json.loads(proc.stdout)
    assert cli_report["overall_pass"] is True
