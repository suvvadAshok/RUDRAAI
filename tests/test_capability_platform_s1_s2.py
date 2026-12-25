"""Tests for Sprint 1 (Capability Core, Vault, Policy) and Sprint 2 (Isolated Execution Broker)."""
from __future__ import annotations

import os
import uuid

import pytest
from pydantic import ValidationError

from app.capabilities.catalog import capability_catalog
from app.capabilities.discovery import discover_capabilities
from app.capabilities.policy import capability_policy_gateway
from app.capabilities.schemas import (
    CapabilityEffect,
    CapabilityExecutionMode,
    CapabilityKind,
    CapabilityManifest,
    CapabilityRiskTier,
    CapabilitySource,
    CapabilityStatus,
    TrustState,
)
from app.capabilities.vault import credential_vault
from app.db.database import engine
from app.db.migrations import run_migrations
from app.db.models.capability import CredentialReferenceRecord
from app.db.session import SessionLocal
from app.workers.execution_broker import WorkerJobEnvelope, execution_broker


@pytest.fixture(autouse=True)
def _ensure_migrations():
    run_migrations(engine)
    capability_catalog.ensure_builtin_mocks()


def test_capability_manifest_validation_rejects_invalid_id_version_and_wildcard_scopes():
    with pytest.raises(ValidationError):
        CapabilityManifest(
            id="INVALID ID!!",
            kind=CapabilityKind.SKILL,
            name="Bad",
            description="Invalid id should fail validation.",
            source=CapabilitySource(type="local"),
        )

    with pytest.raises(ValidationError):
        CapabilityManifest(
            id="test.bad_ver",
            kind=CapabilityKind.SKILL,
            name="Bad Version",
            description="Invalid semver should fail validation.",
            version="not-semver",
            source=CapabilitySource(type="local"),
        )

    with pytest.raises(ValidationError):
        CapabilityManifest(
            id="test.wildcard",
            kind=CapabilityKind.API_ADAPTER,
            name="Wildcard Scope",
            description="Wildcard scopes must be rejected by least-privilege validation.",
            required_scopes=["gmail:*"],
            source=CapabilitySource(type="local"),
        )


def test_catalog_crud_version_uniqueness_and_progressive_discovery():
    cap_id = f"test.cap_{uuid.uuid4().hex[:8]}"
    mf = CapabilityManifest(
        id=cap_id,
        kind=CapabilityKind.SKILL,
        name="Test Writing Skill",
        description="Improves clarity of engineering memos cleanly.",
        version="1.0.0",
        source=CapabilitySource(type="local", license="MIT"),
        risk_tier=CapabilityRiskTier.T1,
        execution_mode=CapabilityExecutionMode.INSTRUCTION,
        status=CapabilityStatus.QUARANTINED,
        trust_state=TrustState.UNREVIEWED,
        triggers=["clarity", "memo"],
    )
    capability_catalog.register(mf)

    # Duplicate (id, version) rejected unless overwrite=True
    with pytest.raises(ValueError, match="already registered"):
        capability_catalog.register(mf)

    # Unreviewed capability cannot be enabled
    with pytest.raises(PermissionError, match="unreviewed"):
        capability_catalog.enable(cap_id)

    # Mark reviewed + enabled
    enabled = capability_catalog.set_status(
        cap_id,
        status=CapabilityStatus.ENABLED,
        trust_state=TrustState.APPROVED,
    )
    assert enabled.status == CapabilityStatus.ENABLED

    # Progressive discovery returns compact summary matched by trigger
    summaries = discover_capabilities(query="clarity memo")
    assert any(s.id == cap_id for s in summaries)

    # Disable and uninstall cleanly
    disabled = capability_catalog.disable(cap_id)
    assert disabled.status == CapabilityStatus.DISABLED
    assert capability_catalog.uninstall(cap_id) == 1
    assert capability_catalog.get(cap_id) is None


def test_encrypted_credential_vault_hides_plaintext_enforces_isolation_and_revokes():
    secret_val = f"super_secret_oauth_token_{uuid.uuid4().hex}"
    ref = credential_vault.store_secret(
        provider="linkedin",
        account_id="acct_ashok",
        secret_payload={"access_token": secret_val, "refresh_token": "ref_123"},
        scopes=["w_member_social"],
        ttl_seconds=600,
    )
    handle = ref["handle"]
    assert handle.startswith("cred_")
    assert secret_val not in str(ref)

    # Verify DB ciphertext does not contain raw plaintext token
    with SessionLocal() as db:
        row = db.get(CredentialReferenceRecord, handle)
        assert row is not None
        assert secret_val not in row.ciphertext_b64

    # Broker resolution succeeds with matching provider & account
    resolved = credential_vault.resolve_secret(handle, expected_provider="linkedin", expected_account="acct_ashok")
    assert resolved["access_token"] == secret_val

    # Account & provider isolation violations blocked
    with pytest.raises(PermissionError, match="provider isolation"):
        credential_vault.resolve_secret(handle, expected_provider="gmail", expected_account="acct_ashok")
    with pytest.raises(PermissionError, match="account isolation"):
        credential_vault.resolve_secret(handle, expected_provider="linkedin", expected_account="other_user")

    # Listing references returns safe metadata only
    listed = credential_vault.list_references(provider="linkedin")
    assert any(r["handle"] == handle for r in listed)
    assert secret_val not in str(listed)

    # Revoking wipes ciphertext and blocks further resolution
    assert credential_vault.revoke_handle(handle) is True
    with pytest.raises(PermissionError, match="revoked"):
        credential_vault.resolve_secret(handle)


def test_policy_gateway_exact_content_approval_hash_and_broker_execution():
    # 1. Unknown capability denied by default
    unk = execution_broker.invoke(WorkerJobEnvelope(capability_id="unknown.tool", arguments={}))
    assert unk.success is False
    assert unk.status == "denied"

    # 2. T0 mock.echo_read runs in an isolated child process (separate PID!)
    echo = execution_broker.invoke(
        WorkerJobEnvelope(
            capability_id="mock.echo_read",
            arguments={"message": "hello isolated rudra"},
            granted_scopes=["mock:read"],
        )
    )
    assert echo.success is True
    assert echo.output["echo"] == "hello isolated rudra"
    assert echo.output["sandbox_pid"] != os.getpid()
    assert echo.untrusted_data is True

    # 3. T2 mock.external_write blocked without approval -> returns approval_id
    idem_key = f"idem_{uuid.uuid4().hex[:10]}"
    args_v1 = {"channel": "linkedin", "content": "Original approved post text", "idempotency_key": idem_key}
    unapproved = execution_broker.invoke(
        WorkerJobEnvelope(
            capability_id="mock.external_write",
            arguments=args_v1,
            granted_scopes=["mock:publish"],
        )
    )
    assert unapproved.success is False
    assert unapproved.status == "approval_required"
    assert unapproved.approval_id is not None

    # Approve exact content
    capability_policy_gateway.decide_approval(unapproved.approval_id, approve=True)

    # 4. Material edit to content INVALIDATES prior approval!
    tampered = execution_broker.invoke(
        WorkerJobEnvelope(
            capability_id="mock.external_write",
            arguments={"channel": "linkedin", "content": "TAMPERED POST TEXT", "idempotency_key": idem_key},
            granted_scopes=["mock:publish"],
            approval_id=unapproved.approval_id,
        )
    )
    assert tampered.success is False
    assert tampered.status == "approval_required"
    assert "hash" in (tampered.error or "").lower()

    # 5. Exact original content executes & returns provider_object_id
    ok_res = execution_broker.invoke(
        WorkerJobEnvelope(
            capability_id="mock.external_write",
            arguments=args_v1,
            granted_scopes=["mock:publish"],
            approval_id=unapproved.approval_id,
        )
    )
    assert ok_res.success is True
    assert ok_res.output["published"] is True
    assert ok_res.provider_object_id is not None

    # 6. Reusing consumed single-use approval is rejected
    replay = execution_broker.invoke(
        WorkerJobEnvelope(
            capability_id="mock.external_write",
            arguments=args_v1,
            granted_scopes=["mock:publish"],
            approval_id=unapproved.approval_id,
        )
    )
    assert replay.success is False


def test_sandbox_isolation_blocks_ambient_secrets_caps_output_handles_crash_and_timeout(monkeypatch):
    monkeypatch.setenv("RUDRA_TEST_TOP_SECRET", "do_not_leak_12345")
    monkeypatch.setenv("RUDRA_API_TOKEN", "fake_host_token_999")

    def _make_probe_manifest(cap_id: str) -> CapabilityManifest:
        return CapabilityManifest(
            id=cap_id,
            kind=CapabilityKind.LOCAL_TOOL,
            name=cap_id,
            description="Security isolation probe tool.",
            version="1.0.0",
            source=CapabilitySource(type="builtin", license="MIT"),
            effects=[CapabilityEffect.READ],
            risk_tier=CapabilityRiskTier.T0,
            execution_mode=CapabilityExecutionMode.ISOLATED_PROCESS,
            status=CapabilityStatus.ENABLED,
            trust_state=TrustState.APPROVED,
        )

    # 1. Stripped environment: ZERO host secrets visible inside sandbox!
    env_res = execution_broker.invoke(
        WorkerJobEnvelope(capability_id="sandbox.probe_env", arguments={}),
        manifest_override=_make_probe_manifest("sandbox.probe_env"),
    )
    assert env_res.success is True
    env_keys = env_res.output["env_keys"]
    assert "RUDRA_TEST_TOP_SECRET" not in env_keys
    assert "RUDRA_API_TOKEN" not in env_keys
    assert "HF_TOKEN" not in env_keys
    assert "rudra_sandbox_" in env_res.output["cwd"]

    # 2. Oversized output capped and flagged truncated
    big_res = execution_broker.invoke(
        WorkerJobEnvelope(capability_id="sandbox.probe_oversized", arguments={"bytes": 150000}, max_output_bytes=2048),
        manifest_override=_make_probe_manifest("sandbox.probe_oversized"),
    )
    assert big_res.success is True
    assert big_res.truncated is True
    assert big_res.status == "truncated"

    # 3. Worker crash produces structured error without crashing host
    crash_res = execution_broker.invoke(
        WorkerJobEnvelope(capability_id="sandbox.probe_crash", arguments={}),
        manifest_override=_make_probe_manifest("sandbox.probe_crash"),
    )
    assert crash_res.success is False
    assert crash_res.status == "error"
    assert "Simulated worker crash" in (crash_res.error or "")

    # 4. Runaway worker killed cleanly at timeout
    timeout_res = execution_broker.invoke(
        WorkerJobEnvelope(capability_id="sandbox.probe_sleep", arguments={"seconds": 4.0}, timeout_seconds=0.5),
        manifest_override=_make_probe_manifest("sandbox.probe_sleep"),
    )
    assert timeout_res.success is False
    assert timeout_res.status == "timeout"
