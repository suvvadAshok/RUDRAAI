"""Policy-aware ModelRouter with hardware/privacy filtering and automatic fallback (Phase 7 / Ticket 20)."""
from __future__ import annotations

import os
from typing import Any

from app.core.config import settings
from app.models.adapters import (
    BaseInferenceAdapter,
    DeterministicRuleAdapter,
    InferenceRequest,
    InferenceResponse,
    OllamaInferenceAdapter,
    OpenAICompatibleCloudAdapter,
)
from app.models.registry import ModelRegistry, ModelSpec, model_registry
from app.models.traces import model_trace_service


class ModelRoutingError(RuntimeError):
    """Raised when no eligible provider/model can satisfy a request."""


class ModelRouter:
    """
    Routes requests across providers using:
    1. Task capability match
    2. Privacy policy (`private_local_only` strictly blocks all non-local cloud providers)
    3. Tool-calling & context-window requirements
    4. Hardware RAM constraint (`RUDRA_AVAILABLE_RAM_GB`)
    5. Automatic fallback to next eligible provider on runtime failure
    """

    def __init__(
        self,
        *,
        registry: ModelRegistry | None = None,
        adapters: dict[str, BaseInferenceAdapter] | None = None,
    ) -> None:
        self.registry = registry or model_registry
        self.adapters: dict[str, BaseInferenceAdapter] = adapters or {
            "deterministic": DeterministicRuleAdapter(),
            "ollama": OllamaInferenceAdapter(),
            "openai_compatible": OpenAICompatibleCloudAdapter(),
        }

    def register_adapter(self, provider_name: str, adapter: BaseInferenceAdapter) -> None:
        self.adapters[provider_name] = adapter

    def list_provider_status(self) -> list[dict[str, Any]]:
        """Returns safe availability & live model catalog across all registered adapters (zero secrets)."""
        items: list[dict[str, Any]] = []
        for pname, adapter in self.adapters.items():
            info = adapter.health_info()
            info.setdefault("provider_id", pname)
            items.append(info)
        return items

    def invoke_provider(
        self,
        request: InferenceRequest,
        *,
        provider_id: str | None = None,
        model_id: str | None = None,
    ) -> InferenceResponse:
        """Invokes an explicit provider/model or falls back to policy-aware routing with trace recording."""
        from app.models.contracts import ProviderError, ProviderErrorCode

        chosen_provider = (provider_id or "").strip()
        chosen_model = (model_id or "").strip()

        if chosen_provider:
            adapter = self.adapters.get(chosen_provider)
            if adapter is None:
                raise ProviderError(
                    ProviderErrorCode.INVALID_INPUT,
                    f"Unknown provider '{chosen_provider}'.",
                    provider=chosen_provider,
                    provider_status=400,
                )
            if not chosen_model:
                avail = adapter.list_available_models()
                chosen_model = avail[0] if avail else settings.OLLAMA_TEXT_MODEL
            try:
                resp = adapter.invoke(chosen_model, request)
            except Exception as exc:
                model_trace_service.record_trace(
                    task_type=request.task_type,
                    privacy_level=request.privacy_level,
                    selected_model_id=chosen_model,
                    selected_provider=chosen_provider,
                    prompt_version=request.prompt_version,
                    fallback_used=False,
                    success=False,
                    route_reason=f"explicit provider={chosen_provider}",
                    error_summary=str(exc)[:240],
                )
                raise
            trace = model_trace_service.record_trace(
                task_type=request.task_type,
                privacy_level=request.privacy_level,
                selected_model_id=resp.model_id,
                selected_provider=resp.provider,
                prompt_version=request.prompt_version,
                fallback_used=False,
                success=True,
                latency_ms=resp.latency_ms,
                tokens_estimated=resp.tokens_estimated,
                route_reason=f"explicit provider={chosen_provider}",
            )
            resp.trace_id = trace["id"]
            return resp

        if chosen_model:
            spec = self.registry.get_model(chosen_model)
            inferred_provider = spec.provider if spec else "ollama"
            return self.invoke_provider(request, provider_id=inferred_provider, model_id=chosen_model)

        routed = self.route_and_invoke(request, dry_run=False)
        return InferenceResponse(
            model_id=str(routed["selected_model_id"]),
            provider=str(routed["selected_provider"]),
            content=str(routed.get("content") or ""),
            latency_ms=float(routed.get("latency_ms") or 0.0),
            tokens_estimated=int(routed.get("tokens_estimated") or 0),
            fallback_used=bool(routed.get("fallback_used")),
            route_reason=str(routed.get("route_reason") or ""),
            trace_id=routed.get("trace_id"),
            tool_calls=list(routed.get("tool_calls") or []),
        )

    @staticmethod
    def _available_ram_gb() -> float:
        raw = os.environ.get("RUDRA_AVAILABLE_RAM_GB", "").strip()
        if raw:
            try:
                return float(raw)
            except ValueError:
                pass
        return float(settings.RUDRA_AVAILABLE_RAM_GB)

    def select_candidates(
        self,
        request: InferenceRequest,
        *,
        check_availability: bool = False,
    ) -> list[tuple[ModelSpec, str]]:
        max_ram = self._available_ram_gb()
        eligible: list[tuple[ModelSpec, str]] = []

        for spec in self.registry.list_models():
            if not spec.enabled:
                continue
            if request.task_type not in spec.capabilities:
                continue
            if request.privacy_level == "private_local_only" and not spec.is_local:
                continue
            if request.require_tool_calling and not spec.supports_tool_calling:
                continue
            if spec.context_window < request.estimated_context_tokens:
                continue
            if spec.is_local and spec.ram_gb_required > max_ram:
                continue
            adapter = self.adapters.get(spec.provider)
            if adapter is None:
                continue
            if check_availability and not adapter.is_available():
                continue

            reason = (
                f"Matched task={request.task_type}, privacy={request.privacy_level}, "
                f"local={spec.is_local}, ram={spec.ram_gb_required}GB<={max_ram}GB"
            )
            eligible.append((spec, reason))

        # Prefer local models first when privacy is standard/private; sort by priority then cost
        eligible.sort(
            key=lambda item: (
                0 if item[0].is_local else 1,
                item[0].priority,
                item[0].cost_per_1k_tokens,
            )
        )
        return eligible

    def route_and_invoke(
        self,
        request: InferenceRequest,
        *,
        dry_run: bool = False,
    ) -> dict[str, Any]:
        candidates = self.select_candidates(request, check_availability=False)
        if not candidates:
            model_trace_service.record_trace(
                task_type=request.task_type,
                privacy_level=request.privacy_level,
                selected_model_id="none",
                selected_provider="none",
                prompt_version=request.prompt_version,
                fallback_used=False,
                success=False,
                route_reason="No eligible model matched task, privacy, context, and RAM constraints.",
                error_summary="No eligible model found.",
            )
            raise ModelRoutingError("No eligible model matches the requested task, privacy, and hardware constraints.")

        if dry_run:
            primary, reason = candidates[0]
            trace = model_trace_service.record_trace(
                task_type=request.task_type,
                privacy_level=request.privacy_level,
                selected_model_id=primary.model_id,
                selected_provider=primary.provider,
                prompt_version=request.prompt_version,
                fallback_used=False,
                success=True,
                route_reason=f"dry_run: {reason}",
            )
            return {
                "dry_run": True,
                "selected_model_id": primary.model_id,
                "selected_provider": primary.provider,
                "fallback_used": False,
                "route_reason": reason,
                "candidate_chain": [c[0].model_id for c in candidates],
                "content": None,
                "latency_ms": 0.0,
                "tokens_estimated": 0,
                "trace_id": trace["id"],
            }

        errors: list[str] = []
        for idx, (spec, reason) in enumerate(candidates):
            adapter = self.adapters[spec.provider]
            if not adapter.is_available():
                errors.append(f"{spec.provider}/{spec.model_id}: unavailable")
                continue
            try:
                resp: InferenceResponse = adapter.invoke(spec.model_id, request)
                fallback_used = idx > 0
                full_reason = f"{reason} (fallback after: {'; '.join(errors)})" if fallback_used else reason
                trace = model_trace_service.record_trace(
                    task_type=request.task_type,
                    privacy_level=request.privacy_level,
                    selected_model_id=resp.model_id,
                    selected_provider=resp.provider,
                    prompt_version=request.prompt_version,
                    fallback_used=fallback_used,
                    success=True,
                    latency_ms=resp.latency_ms,
                    tokens_estimated=resp.tokens_estimated,
                    route_reason=full_reason,
                )
                return {
                    "dry_run": False,
                    "selected_model_id": resp.model_id,
                    "selected_provider": resp.provider,
                    "fallback_used": fallback_used,
                    "route_reason": full_reason,
                    "candidate_chain": [c[0].model_id for c in candidates],
                    "content": resp.content,
                    "tool_calls": resp.tool_calls,
                    "latency_ms": resp.latency_ms,
                    "tokens_estimated": resp.tokens_estimated,
                    "trace_id": trace["id"],
                }
            except Exception as exc:
                errors.append(f"{spec.provider}/{spec.model_id}: {type(exc).__name__}: {exc}")

        err_msg = "; ".join(errors) or "All eligible model providers failed."
        model_trace_service.record_trace(
            task_type=request.task_type,
            privacy_level=request.privacy_level,
            selected_model_id=candidates[0][0].model_id,
            selected_provider=candidates[0][0].provider,
            prompt_version=request.prompt_version,
            fallback_used=len(candidates) > 1,
            success=False,
            route_reason=candidates[0][1],
            error_summary=err_msg,
        )
        raise ModelRoutingError(f"All eligible providers failed: {err_msg}")


model_router = ModelRouter()
