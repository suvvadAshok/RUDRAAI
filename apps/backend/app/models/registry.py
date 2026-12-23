"""Provider-independent Model Registry (Phase 7 / Ticket 20 — Blueprint Section 8)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any

from app.core.config import settings


@dataclass
class ModelSpec:
    model_id: str
    provider: str  # deterministic | ollama | openai_compatible
    capabilities: list[str] = field(default_factory=list)
    context_window: int = 4096
    quantisation: str = "none"
    ram_gb_required: float = 0.0
    is_local: bool = True
    supports_tool_calling: bool = False
    licence: str = "Apache-2.0"
    cost_per_1k_tokens: float = 0.0
    priority: int = 10  # lower is preferred when all constraints match
    enabled: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "model_id": self.model_id,
            "provider": self.provider,
            "capabilities": list(self.capabilities),
            "context_window": self.context_window,
            "quantisation": self.quantisation,
            "ram_gb_required": self.ram_gb_required,
            "is_local": self.is_local,
            "supports_tool_calling": self.supports_tool_calling,
            "licence": self.licence,
            "cost_per_1k_tokens": self.cost_per_1k_tokens,
            "priority": self.priority,
            "enabled": self.enabled,
        }


def is_cloud_llm_enabled() -> bool:
    env_flag = os.environ.get("CLOUD_LLM_ENABLED", "").strip().lower()
    if env_flag in ("true", "1", "yes"):
        enabled = True
    elif env_flag in ("false", "0", "no"):
        enabled = False
    else:
        enabled = bool(settings.CLOUD_LLM_ENABLED)
    base_url = (os.environ.get("CLOUD_LLM_BASE_URL") or settings.CLOUD_LLM_BASE_URL or "").strip()
    api_key = (os.environ.get("CLOUD_LLM_API_KEY") or settings.CLOUD_LLM_API_KEY or "").strip()
    return enabled and bool(base_url) and bool(api_key)


class ModelRegistry:
    """Stores available local and optional cloud models with capability & hardware metadata."""

    def __init__(self) -> None:
        self._custom_models: dict[str, ModelSpec] = {}

    def register(self, spec: ModelSpec) -> None:
        self._custom_models[spec.model_id] = spec

    def unregister(self, model_id: str) -> None:
        self._custom_models.pop(model_id, None)

    def _default_models(self) -> list[ModelSpec]:
        cloud_model_id = (os.environ.get("CLOUD_LLM_MODEL") or settings.CLOUD_LLM_MODEL or "cloud-llm-default").strip()
        return [
            ModelSpec(
                model_id="deterministic-rules",
                provider="deterministic",
                capabilities=["simple_command"],
                context_window=8192,
                quantisation="rule-engine",
                ram_gb_required=0.05,
                is_local=True,
                supports_tool_calling=False,
                licence="MIT",
                cost_per_1k_tokens=0.0,
                priority=1,
                enabled=True,
            ),
            ModelSpec(
                model_id=settings.OLLAMA_TEXT_MODEL,
                provider="ollama",
                capabilities=["simple_command", "qa", "summary", "planning"],
                context_window=max(2048, int(settings.OLLAMA_NUM_CTX)),
                quantisation="Q4_K_M",
                ram_gb_required=3.0,
                is_local=True,
                supports_tool_calling=True,
                licence="Apache-2.0",
                cost_per_1k_tokens=0.0,
                priority=10,
                enabled=True,
            ),
            ModelSpec(
                model_id=settings.OLLAMA_VISION_MODEL,
                provider="ollama",
                capabilities=["vision", "qa"],
                context_window=max(2048, int(settings.OLLAMA_NUM_CTX)),
                quantisation="Q4_K_M",
                ram_gb_required=3.5,
                is_local=True,
                supports_tool_calling=False,
                licence="Apache-2.0",
                cost_per_1k_tokens=0.0,
                priority=20,
                enabled=True,
            ),
            ModelSpec(
                model_id="nomic-embed-text",
                provider="ollama",
                capabilities=["embeddings"],
                context_window=8192,
                quantisation="F16",
                ram_gb_required=0.5,
                is_local=True,
                supports_tool_calling=False,
                licence="Apache-2.0",
                cost_per_1k_tokens=0.0,
                priority=15,
                enabled=True,
            ),
            ModelSpec(
                model_id=cloud_model_id,
                provider="openai_compatible",
                capabilities=["qa", "summary", "planning", "vision"],
                context_window=128000,
                quantisation="cloud-managed",
                ram_gb_required=0.0,
                is_local=False,
                supports_tool_calling=True,
                licence="Commercial-API",
                cost_per_1k_tokens=0.0015,
                priority=50,
                enabled=is_cloud_llm_enabled(),
            ),
        ]

    def list_models(self) -> list[ModelSpec]:
        by_id = {m.model_id: m for m in self._default_models()}
        by_id.update(self._custom_models)
        return sorted(by_id.values(), key=lambda m: (m.priority, m.model_id))

    def get_model(self, model_id: str) -> ModelSpec | None:
        for m in self.list_models():
            if m.model_id == model_id:
                return m
        return None


model_registry = ModelRegistry()
