"""Phase 7 tests: Model Registry, Policy-Aware Routing, Privacy Guard, RAM Filter, Sanitized Traces, and Benchmark Harness."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.factory import create_app
from app.models.adapters import BaseInferenceAdapter, InferenceRequest, InferenceResponse
from app.models.benchmark import run_model_platform_benchmark
from app.models.registry import ModelRegistry, ModelSpec
from app.models.router import ModelRouter, ModelRoutingError

ROOT_DIR = Path(__file__).resolve().parent.parent


@pytest.fixture
def model_client(auth_headers):
    app = create_app(enable_lifespan=False)
    return TestClient(app, headers=auth_headers)


def test_model_registry_lists_local_and_disabled_by_default_cloud(model_client, monkeypatch):
    monkeypatch.setenv("CLOUD_LLM_ENABLED", "false")
    r = model_client.get("/api/v2/models/registry")
    assert r.status_code == 200
    body = r.json()
    assert body["cloud_llm_enabled"] is False
    assert body["count"] >= 4
    by_id = {m["model_id"]: m for m in body["models"]}
    assert "deterministic-rules" in by_id
    assert by_id["deterministic-rules"]["provider"] == "deterministic"
    assert by_id["deterministic-rules"]["provider_available"] is True

    cloud_models = [m for m in body["models"] if not m["is_local"]]
    assert len(cloud_models) >= 1
    assert all(m["enabled"] is False for m in cloud_models)


def test_route_simple_command_uses_deterministic_and_records_sanitized_trace(model_client):
    r = model_client.post(
        "/api/v2/models/route",
        json={
            "messages": [{"role": "user", "content": "12 + 30"}],
            "task_type": "simple_command",
            "privacy_level": "private_local_only",
            "prompt_version": "v1-math",
        },
    )
    assert r.status_code == 200
    body = r.json()
    assert body["dry_run"] is False
    assert body["selected_provider"] == "deterministic"
    assert body["selected_model_id"] == "deterministic-rules"
    assert body["content"] == "42"
    assert body["fallback_used"] is False
    trace_id = body["trace_id"]

    # Confirm sanitized trace is persisted and inspectable via GET /api/v2/models/traces
    r_traces = model_client.get("/api/v2/models/traces?limit=10")
    assert r_traces.status_code == 200
    traces = r_traces.json()["traces"]
    matched = [t for t in traces if t["id"] == trace_id]
    assert len(matched) == 1
    assert matched[0]["selected_provider"] == "deterministic"
    assert matched[0]["prompt_version"] == "v1-math"
    assert matched[0]["success"] is True


def test_route_dry_run_respects_ram_constraint_and_privacy_policy(model_client, monkeypatch):
    # With normal 8GB RAM, local text model is selectable in dry_run for qa
    monkeypatch.setenv("RUDRA_AVAILABLE_RAM_GB", "8.0")
    r_ok = model_client.post(
        "/api/v2/models/route",
        json={
            "messages": [{"role": "user", "content": "Explain local routing"}],
            "task_type": "qa",
            "privacy_level": "private_local_only",
            "dry_run": True,
        },
    )
    assert r_ok.status_code == 200
    data = r_ok.json()
    assert data["dry_run"] is True
    assert data["selected_provider"] == "ollama"
    assert data["content"] is None

    # With constrained 1GB RAM and cloud disabled, 3GB local model is filtered out -> 503
    monkeypatch.setenv("RUDRA_AVAILABLE_RAM_GB", "1.0")
    monkeypatch.setenv("CLOUD_LLM_ENABLED", "false")
    r_oom = model_client.post(
        "/api/v2/models/route",
        json={
            "messages": [{"role": "user", "content": "Explain local routing"}],
            "task_type": "qa",
            "privacy_level": "private_local_only",
            "dry_run": True,
        },
    )
    assert r_oom.status_code == 503


def test_private_local_only_never_leaks_to_cloud_and_redacts_error_trace(model_client):
    class _FailingLocalAdapter(BaseInferenceAdapter):
        provider_name = "mock_local"

        def is_available(self) -> bool:
            return True

        def invoke(self, model_id: str, request: InferenceRequest) -> InferenceResponse:
            raise RuntimeError("Upstream failed with Bearer sk-secret-token-1234567890")

    class _CloudSpyAdapter(BaseInferenceAdapter):
        provider_name = "mock_cloud"

        def __init__(self) -> None:
            self.called = False

        def is_available(self) -> bool:
            return True

        def invoke(self, model_id: str, request: InferenceRequest) -> InferenceResponse:
            self.called = True
            return InferenceResponse(model_id=model_id, provider="mock_cloud", content="leaked")

    reg = ModelRegistry()
    reg.register(
        ModelSpec(
            model_id="local-test-3b",
            provider="mock_local",
            capabilities=["summary"],
            ram_gb_required=2.0,
            is_local=True,
            priority=1,
            enabled=True,
        )
    )
    reg.register(
        ModelSpec(
            model_id="cloud-test-pro",
            provider="mock_cloud",
            capabilities=["summary"],
            ram_gb_required=0.0,
            is_local=False,
            priority=2,
            enabled=True,
        )
    )
    cloud_spy = _CloudSpyAdapter()
    router = ModelRouter(
        registry=reg,
        adapters={"mock_local": _FailingLocalAdapter(), "mock_cloud": cloud_spy},
    )

    with pytest.raises(ModelRoutingError):
        router.route_and_invoke(
            InferenceRequest(
                messages=[{"role": "user", "content": "Private personal tax notes"}],
                task_type="summary",
                privacy_level="private_local_only",
            )
        )

    assert cloud_spy.called is False

    # Verify the recorded failure trace redacted the bearer secret
    r_traces = model_client.get("/api/v2/models/traces?limit=5")
    assert r_traces.status_code == 200
    failed = [t for t in r_traces.json()["traces"] if not t["success"]]
    assert len(failed) >= 1
    assert "sk-secret-token-1234567890" not in (failed[0]["error_summary"] or "")


def test_model_platform_benchmark_harness_and_cli():
    report = run_model_platform_benchmark()
    assert report["overall_pass"] is True
    assert len(report["providers_exercised"]) >= 2
    assert all(report["checks"].values())

    proc = subprocess.run(
        [sys.executable, str(ROOT_DIR / "scripts" / "benchmark_models.py"), "--json"],
        cwd=str(ROOT_DIR),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    cli_report = json.loads(proc.stdout)
    assert cli_report["overall_pass"] is True
    assert len(cli_report["providers_exercised"]) >= 2
