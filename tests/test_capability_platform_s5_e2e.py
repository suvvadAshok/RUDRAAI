"""End-to-end tests for Sprint 5 Durable Content Workflow, Capability Platform REST API, and HUD Hub."""
from __future__ import annotations

import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.factory import create_app
from app.workflows.content_workflow import content_workflow_engine


@pytest.fixture()
def cap_client(monkeypatch):
    monkeypatch.setenv("RUDRA_API_TOKEN", "sprint5-test-token")
    app = create_app(enable_lifespan=False, enforce_auth=True)
    client = TestClient(app)
    headers = {"X-Rudra-Token": "sprint5-test-token"}
    return client, headers


def test_capability_platform_http_surface_catalog_vault_skills_and_hud(cap_client, tmp_path: Path):
    client, headers = cap_client

    # 1. Auth enforced on /api/v2/capabilities
    unauth = client.get("/api/v2/capabilities")
    assert unauth.status_code in (401, 403)

    # 2. Catalog & progressive discovery return builtin mocks + Vidora adapters
    cat = client.get("/api/v2/capabilities", headers=headers)
    assert cat.status_code == 200
    ids = {c["id"] for c in cat.json()["capabilities"]}
    assert "mock.echo_read" in ids
    assert "mock.external_write" in ids
    assert "vidora.check_health" in ids

    disc = client.get("/api/v2/capabilities?query=vidora+summary&enabled_only=true", headers=headers)
    assert disc.status_code == 200
    assert disc.json()["mode"] == "progressive_discovery"
    assert any(c["id"] == "vidora.get_summary" for c in disc.json()["capabilities"])

    # 3. Invoke T0 mock capability through ExecutionBroker via API
    inv = client.post(
        "/api/v2/capabilities/invoke",
        headers=headers,
        json={"capability_id": "mock.echo_read", "arguments": {"message": "e2e ok"}, "granted_scopes": ["mock:read"]},
    )
    assert inv.status_code == 200
    assert inv.json()["success"] is True
    assert inv.json()["output"]["echo"] == "e2e ok"

    # 4. Vault store -> list (zero secret leak) -> revoke
    secret_val = f"tok_{uuid.uuid4().hex}"
    st = client.post(
        "/api/v2/vault/store",
        headers=headers,
        json={"provider": "github", "account_id": "ashok", "secret_payload": {"access_token": secret_val}, "scopes": ["repo:read"]},
    )
    assert st.status_code == 200
    handle = st.json()["handle"]
    assert secret_val not in st.text

    refs = client.get("/api/v2/vault/references?provider=github", headers=headers)
    assert refs.status_code == 200
    assert secret_val not in refs.text

    rev = client.post(f"/api/v2/vault/{handle}/revoke", headers=headers)
    assert rev.status_code == 200
    assert rev.json()["status"] == "revoked"

    # 5. Quarantine & approve Humanizer local bundle via HTTP
    bundle = tmp_path / "humanizer_http"
    bundle.mkdir()
    (bundle / "LICENSE").write_text("MIT License\nPermission is hereby granted, free of charge.", encoding="utf-8")
    (bundle / "SKILL.md").write_text(
        "---\nname: Humanizer\ndescription: Polish prose without inventing facts.\nversion: 1.0.0\ntriggers: [humanize, rewrite]\n---\n"
        "# Humanizer\nKeep facts intact.\n",
        encoding="utf-8",
    )
    q_resp = client.post(
        "/api/v2/skills/quarantine",
        headers=headers,
        json={"source": str(bundle), "skill_id_override": f"skill.humanizer_api_{uuid.uuid4().hex[:5]}"},
    )
    assert q_resp.status_code == 200
    imp_id = q_resp.json()["import_id"]

    ap_resp = client.post("/api/v2/skills/approve", headers=headers, json={"import_id": imp_id})
    assert ap_resp.status_code == 200
    assert ap_resp.json()["status"] == "installed"

    # 6. Visual HUD /ui contains Capability Hub & Workflows UI
    hud = client.get("/ui")
    assert hud.status_code == 200
    assert "Capability Hub" in hud.text
    assert "End-to-End Content Workflow" in hud.text


def test_durable_content_workflow_approval_edit_invalidation_idempotency_reconciliation_and_cancel(cap_client):
    client, headers = cap_client
    idem = f"idem_e2e_{uuid.uuid4().hex[:10]}"

    # 1. Start content workflow -> runs Research, Draft, Humanizer, Fact-Check, pauses at awaiting_approval
    create_resp = client.post(
        "/api/v2/workflows/content",
        headers=headers,
        json={
            "goal": "Create a LinkedIn post about how AI agents safely use tools.",
            "channel": "linkedin",
            "topic": "How AI agents safely use tools with a policy gateway",
            "idempotency_key": idem,
        },
    )
    assert create_resp.status_code == 200
    wf = create_resp.json()
    wf_id = wf["workflow_id"]
    assert wf["status"] == "awaiting_approval"
    assert wf["approval_id"] is not None
    assert wf["artifacts"]["fact_preservation"]["passed"] is True
    assert "leverage" not in wf["artifacts"]["final_draft"].lower()  # Humanizer replaced stiff filler!

    # 2. Idempotent creation with same key returns same workflow without duplication
    dup_resp = client.post(
        "/api/v2/workflows/content",
        headers=headers,
        json={
            "goal": "Create a LinkedIn post about how AI agents safely use tools.",
            "channel": "linkedin",
            "idempotency_key": idem,
        },
    )
    assert dup_resp.status_code == 200
    assert dup_resp.json()["workflow_id"] == wf_id
    assert dup_resp.json()["deduplicated"] is True

    # 3. Editing draft invalidates old approval & produces a new content_hash + approval_id
    old_approval = wf["approval_id"]
    old_hash = wf["content_hash"]
    edited = content_workflow_engine.edit_draft(wf_id, wf["artifacts"]["final_draft"] + "\n\nEdited by Ashok.")
    assert edited["approval_id"] != old_approval
    assert edited["content_hash"] != old_hash

    # 4. Approve & publish idempotently -> succeeds with provider_object_id; second call deduplicates!
    pub1 = client.post(f"/api/v2/workflows/{wf_id}/publish", headers=headers, json={})
    assert pub1.status_code == 200
    assert pub1.json()["status"] == "succeeded"
    obj_id = pub1.json()["provider_object_id"]
    assert obj_id

    pub2 = client.post(f"/api/v2/workflows/{wf_id}/publish", headers=headers, json={})
    assert pub2.status_code == 200
    assert pub2.json()["deduplicated"] is True
    assert pub2.json()["provider_object_id"] == obj_id

    # 5. Uncertain timeout enters needs_reconciliation & blocks blind retry!
    wf_rec = content_workflow_engine.start_content_workflow(
        goal="Instagram post on local AI safety",
        channel="instagram",
        topic="Local AI safety",
    )
    timed_out = content_workflow_engine.approve_and_publish(wf_rec["workflow_id"], simulate_uncertain_timeout=True)
    assert timed_out["status"] == "needs_reconciliation"
    with pytest.raises(RuntimeError, match="needs_reconciliation"):
        content_workflow_engine.approve_and_publish(wf_rec["workflow_id"])

    # 6. Cancellation blocks subsequent publishing
    wf_can = content_workflow_engine.start_content_workflow(goal="Cancelable LinkedIn post", channel="linkedin")
    c_resp = client.post(f"/api/v2/workflows/{wf_can['workflow_id']}/cancel", headers=headers)
    assert c_resp.status_code == 200
    assert c_resp.json()["status"] == "cancelled"
    pub_after_cancel = client.post(f"/api/v2/workflows/{wf_can['workflow_id']}/publish", headers=headers, json={})
    assert pub_after_cancel.status_code == 403
