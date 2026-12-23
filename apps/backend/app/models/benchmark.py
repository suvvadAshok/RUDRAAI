"""Repeatable Multi-Provider Model Platform Benchmark Harness (Phase 7 / Ticket 20)."""
from __future__ import annotations

import time
from typing import Any

from app.models.adapters import (
    BaseInferenceAdapter,
    DeterministicRuleAdapter,
    InferenceRequest,
    InferenceResponse,
)
from app.models.registry import ModelRegistry, ModelSpec
from app.models.router import ModelRouter, ModelRoutingError


class _MockLocalLLMAdapter(BaseInferenceAdapter):
    """Deterministic benchmark stub simulating a local Ollama/llama.cpp provider."""

    provider_name = "mock_local_llm"

    def __init__(self, *, available: bool = True, fail_once: bool = False) -> None:
        self._available = available
        self._fail_once = fail_once
        self._calls = 0

    def is_available(self) -> bool:
        return self._available

    def invoke(self, model_id: str, request: InferenceRequest) -> InferenceResponse:
        self._calls += 1
        if self._fail_once and self._calls == 1:
            raise RuntimeError("Simulated primary local provider OOM / timeout")
        t0 = time.perf_counter()
        content = f"[{model_id}] Completed {request.task_type} locally."
        ms = round((time.perf_counter() - t0) * 1000, 3)
        return InferenceResponse(
            model_id=model_id,
            provider=self.provider_name,
            content=content,
            latency_ms=ms,
            tokens_estimated=len(content.split()),
        )


class _MockCloudLLMAdapter(BaseInferenceAdapter):
    """Deterministic benchmark stub simulating an opt-in cloud provider."""

    provider_name = "mock_cloud_llm"

    def is_available(self) -> bool:
        return True

    def invoke(self, model_id: str, request: InferenceRequest) -> InferenceResponse:
        if request.privacy_level == "private_local_only":
            raise PermissionError("Cloud adapter blocked private_local_only data")
        t0 = time.perf_counter()
        content = f"[{model_id}] Completed {request.task_type} via opt-in cloud."
        ms = round((time.perf_counter() - t0) * 1000, 3)
        return InferenceResponse(
            model_id=model_id,
            provider=self.provider_name,
            content=content,
            latency_ms=ms,
            tokens_estimated=len(content.split()),
        )


def run_model_platform_benchmark() -> dict[str, Any]:
    """
    Proves Phase 7 Exit Criteria (Blueprint Section 12):
    - >= 2 providers/models route through one stable contract with measured results
    - Deterministic route avoids LLM for simple commands
    - Local-first & privacy policy strictly block cloud fallback for private_local_only data
    - Cloud fallback activates cleanly for cloud_allowed tasks when primary local model fails
    """
    reg = ModelRegistry()
    reg.register(
        ModelSpec(
            model_id="bench-local-3b",
            provider="mock_local_llm",
            capabilities=["qa", "summary", "planning"],
            context_window=8192,
            quantisation="Q4_K_M",
            ram_gb_required=3.0,
            is_local=True,
            supports_tool_calling=True,
            priority=5,
            enabled=True,
        )
    )
    reg.register(
        ModelSpec(
            model_id="bench-cloud-pro",
            provider="mock_cloud_llm",
            capabilities=["qa", "summary", "planning"],
            context_window=128000,
            quantisation="cloud",
            ram_gb_required=0.0,
            is_local=False,
            supports_tool_calling=True,
            cost_per_1k_tokens=0.002,
            priority=20,
            enabled=True,
        )
    )

    local_adapter = _MockLocalLLMAdapter(available=True, fail_once=False)
    cloud_adapter = _MockCloudLLMAdapter()
    router = ModelRouter(
        registry=reg,
        adapters={
            "deterministic": DeterministicRuleAdapter(),
            "mock_local_llm": local_adapter,
            "mock_cloud_llm": cloud_adapter,
        },
    )

    # Case 1: Simple command -> deterministic provider (zero LLM)
    r_simple = router.route_and_invoke(
        InferenceRequest(messages=[{"role": "user", "content": "2 + 2"}], task_type="simple_command")
    )
    c1_ok = r_simple["selected_provider"] == "deterministic" and r_simple["content"] == "4"

    # Case 2: Private QA -> local LLM (never cloud)
    r_priv = router.route_and_invoke(
        InferenceRequest(
            messages=[{"role": "user", "content": "Summarize private notes"}],
            task_type="qa",
            privacy_level="private_local_only",
        )
    )
    c2_ok = r_priv["selected_provider"] == "mock_local_llm" and r_priv["fallback_used"] is False

    # Case 3: Cloud-allowed planning when local fails -> automatic fallback to cloud
    flaky_router = ModelRouter(
        registry=reg,
        adapters={
            "deterministic": DeterministicRuleAdapter(),
            "mock_local_llm": _MockLocalLLMAdapter(available=True, fail_once=True),
            "mock_cloud_llm": cloud_adapter,
        },
    )
    r_fb = flaky_router.route_and_invoke(
        InferenceRequest(
            messages=[{"role": "user", "content": "Plan complex refactor"}],
            task_type="planning",
            privacy_level="cloud_allowed",
        )
    )
    c3_ok = r_fb["selected_provider"] == "mock_cloud_llm" and r_fb["fallback_used"] is True

    # Case 4: Private data when local is unavailable -> MUST fail closed, NEVER leak to cloud
    offline_local_router = ModelRouter(
        registry=reg,
        adapters={
            "deterministic": DeterministicRuleAdapter(),
            "mock_local_llm": _MockLocalLLMAdapter(available=False),
            "mock_cloud_llm": cloud_adapter,
        },
    )
    c4_ok = False
    try:
        offline_local_router.route_and_invoke(
            InferenceRequest(
                messages=[{"role": "user", "content": "Private diary summary"}],
                task_type="summary",
                privacy_level="private_local_only",
            )
        )
    except ModelRoutingError:
        c4_ok = True

    providers_exercised = sorted({
        r_simple["selected_provider"],
        r_priv["selected_provider"],
        r_fb["selected_provider"],
    })
    overall_pass = c1_ok and c2_ok and c3_ok and c4_ok and len(providers_exercised) >= 2

    return {
        "overall_pass": overall_pass,
        "providers_exercised": providers_exercised,
        "checks": {
            "deterministic_simple_command": c1_ok,
            "private_local_routing": c2_ok,
            "cloud_fallback_when_allowed": c3_ok,
            "private_fail_closed_no_cloud_leak": c4_ok,
        },
        "measured_latencies_ms": {
            "deterministic": r_simple["latency_ms"],
            "local_llm": r_priv["latency_ms"],
            "cloud_fallback": r_fb["latency_ms"],
        },
    }
