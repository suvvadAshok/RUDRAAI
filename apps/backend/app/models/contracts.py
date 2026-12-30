"""Unified AI Provider Architecture — Contracts, Normalized Errors & AI Capability Registry.

Implements the core boundaries:
  Capability -> Provider Adapter -> Execution Job -> NormalizedResult
"""
from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field

from app.observability.redaction import redact_secrets


class ProviderErrorCode(str, Enum):
    AUTH_FAILED = "AUTH_FAILED"
    RATE_LIMITED = "RATE_LIMITED"
    INVALID_INPUT = "INVALID_INPUT"
    PROVIDER_UNAVAILABLE = "PROVIDER_UNAVAILABLE"
    TIMEOUT = "TIMEOUT"
    CONTENT_REJECTED = "CONTENT_REJECTED"
    UNKNOWN_PROVIDER_ERROR = "UNKNOWN_PROVIDER_ERROR"


class ProviderError(Exception):
    """Normalized provider-independent error surfaced safely across orchestration, API, and UI."""

    def __init__(
        self,
        code: ProviderErrorCode | str,
        safe_message: str,
        *,
        retryable: bool = False,
        provider_status: int | None = None,
        provider: str = "unknown",
    ) -> None:
        self.code = code.value if isinstance(code, ProviderErrorCode) else str(code)
        self.retryable = bool(retryable)
        self.safe_message = redact_secrets((safe_message or "Provider error.").strip())
        self.provider_status = provider_status
        self.provider = provider
        super().__init__(f"[{self.code}] {self.safe_message}")

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "retryable": self.retryable,
            "message": self.safe_message,
            "provider_status": self.provider_status,
            "provider": self.provider,
        }


def translate_provider_exception(
    exc: Exception,
    *,
    provider: str,
    status_code: int | None = None,
) -> ProviderError:
    """Translates raw HTTP/client exceptions into safe, normalized ProviderError codes."""
    if isinstance(exc, ProviderError):
        return exc

    raw_msg = redact_secrets(str(exc) or type(exc).__name__)
    low = raw_msg.lower()

    if status_code is None:
        resp_obj = getattr(exc, "response", None)
        if resp_obj is not None:
            sc = getattr(resp_obj, "status_code", None)
            if isinstance(sc, int):
                status_code = sc
    if status_code is None:
        val = getattr(exc, "status_code", None)
        if isinstance(val, int):
            status_code = val

    if status_code in (401, 403) or any(k in low for k in ("unauthorized", "invalid api key", "authentication", "forbidden")):
        return ProviderError(
            ProviderErrorCode.AUTH_FAILED,
            f"Provider '{provider}' rejected credentials or access.",
            retryable=False,
            provider_status=status_code,
            provider=provider,
        )
    if status_code == 429 or "rate limit" in low or "quota" in low or "too many requests" in low:
        return ProviderError(
            ProviderErrorCode.RATE_LIMITED,
            f"Provider '{provider}' rate limit reached. Please retry shortly.",
            retryable=True,
            provider_status=status_code or 429,
            provider=provider,
        )
    if any(k in low for k in ("timed out", "timeout", "deadline")):
        return ProviderError(
            ProviderErrorCode.TIMEOUT,
            f"Provider '{provider}' timed out before completing the request.",
            retryable=True,
            provider_status=status_code or 504,
            provider=provider,
        )
    if status_code in (400, 422) or any(k in low for k in ("invalid input", "bad request", "model not found", "not installed")):
        return ProviderError(
            ProviderErrorCode.INVALID_INPUT,
            f"Invalid request for provider '{provider}': {raw_msg[:220]}",
            retryable=False,
            provider_status=status_code or 400,
            provider=provider,
        )
    if any(k in low for k in ("content policy", "safety", "content_filter", "moderation", "rejected")):
        return ProviderError(
            ProviderErrorCode.CONTENT_REJECTED,
            f"Provider '{provider}' rejected the request due to safety or policy constraints.",
            retryable=False,
            provider_status=status_code,
            provider=provider,
        )
    if (status_code is not None and status_code >= 500) or any(
        k in low for k in ("connection", "refused", "unreachable", "failed to establish", "service unavailable", "connect")
    ):
        return ProviderError(
            ProviderErrorCode.PROVIDER_UNAVAILABLE,
            f"Provider '{provider}' is currently unreachable or unavailable.",
            retryable=True,
            provider_status=status_code or 503,
            provider=provider,
        )

    return ProviderError(
        ProviderErrorCode.UNKNOWN_PROVIDER_ERROR,
        f"Provider '{provider}' returned an unexpected error: {raw_msg[:220]}",
        retryable=False,
        provider_status=status_code,
        provider=provider,
    )


class CapabilitySettingSpec(BaseModel):
    id: str
    label: str
    type: str  # number | integer | enum | boolean | string
    default: Any = None
    min: float | None = None
    max: float | None = None
    options: list[Any] | None = None


class AICapabilityDefinition(BaseModel):
    id: str
    label: str
    description: str
    execution_mode: str = "sync"  # sync | async | both
    providers: list[str] = Field(default_factory=list)
    input_schema: str
    settings: list[CapabilitySettingSpec] = Field(default_factory=list)


class ChatCompletionInput(BaseModel):
    messages: list[dict[str, Any]] = Field(..., min_length=1)
    tools: list[dict[str, Any]] | None = None
    privacy_level: str = "standard"
    task_type: str = "qa"
    prompt_version: str = "v1"


class CapabilityRequest(BaseModel):
    capability_id: str = Field(..., min_length=2)
    provider_id: str | None = None
    model_id: str | None = None
    input: dict[str, Any] = Field(default_factory=dict)
    settings: dict[str, Any] = Field(default_factory=dict)
    idempotency_key: str | None = Field(default=None, max_length=120)
    sync: bool = False


class NormalizedResult(BaseModel):
    output_type: str = "text"  # text | tool_calls | json | asset
    text: str | None = None
    tool_calls: list[dict[str, Any]] = Field(default_factory=list)
    asset_ids: list[str] = Field(default_factory=list)
    provider_id: str
    model_id: str
    latency_ms: float = 0.0
    tokens_estimated: int = 0
    trace_id: str | None = None
    provider_metadata: dict[str, Any] = Field(default_factory=dict)


class AICapabilityRegistry:
    """Backend source of truth for AI capabilities, supported providers, and validated settings."""

    def __init__(self) -> None:
        self._definitions: dict[str, AICapabilityDefinition] = {}
        self._register_defaults()

    def _register_defaults(self) -> None:
        self.register(
            AICapabilityDefinition(
                id="chat.completion",
                label="Chat Completion",
                description="Synchronous or asynchronous text & tool-calling inference across local Ollama and optional cloud providers.",
                execution_mode="both",
                providers=["ollama", "openai_compatible", "deterministic"],
                input_schema="ChatCompletionInput",
                settings=[
                    CapabilitySettingSpec(id="temperature", label="Temperature", type="number", default=0.4, min=0.0, max=2.0),
                    CapabilitySettingSpec(id="max_tokens", label="Max Output Tokens", type="integer", default=450, min=16, max=4096),
                    CapabilitySettingSpec(
                        id="privacy_level",
                        label="Privacy Mode",
                        type="enum",
                        default="private_local_only",
                        options=["private_local_only", "standard", "cloud_allowed"],
                    ),
                ],
            )
        )
        self.register(
            AICapabilityDefinition(
                id="vision.analyze",
                label="Vision Analysis",
                description="Local multimodal image understanding via Ollama vision models.",
                execution_mode="both",
                providers=["ollama"],
                input_schema="VisionAnalyzeInput",
                settings=[
                    CapabilitySettingSpec(id="max_tokens", label="Max Output Tokens", type="integer", default=650, min=64, max=2048),
                ],
            )
        )
        self.register(
            AICapabilityDefinition(
                id="embeddings.create",
                label="Text Embeddings",
                description="Vector embeddings for semantic memory and retrieval.",
                execution_mode="sync",
                providers=["ollama"],
                input_schema="EmbeddingsInput",
                settings=[],
            )
        )

    def register(self, definition: AICapabilityDefinition) -> None:
        self._definitions[definition.id] = definition

    def get(self, capability_id: str) -> AICapabilityDefinition | None:
        return self._definitions.get(capability_id)

    def list_all(self) -> list[AICapabilityDefinition]:
        return list(self._definitions.values())

    def validate_request(self, req: CapabilityRequest) -> tuple[AICapabilityDefinition, dict[str, Any]]:
        cap = self.get(req.capability_id)
        if cap is None:
            raise ProviderError(
                ProviderErrorCode.INVALID_INPUT,
                f"Unknown AI capability '{req.capability_id}'.",
                provider="registry",
                provider_status=400,
            )
        if req.provider_id and req.provider_id not in cap.providers:
            raise ProviderError(
                ProviderErrorCode.INVALID_INPUT,
                f"Provider '{req.provider_id}' does not support capability '{req.capability_id}'. Supported: {', '.join(cap.providers)}.",
                provider=req.provider_id,
                provider_status=400,
            )

        # Validate capability-specific settings strictly on the backend
        validated_settings: dict[str, Any] = {}
        spec_by_id = {s.id: s for s in cap.settings}
        for sid, spec in spec_by_id.items():
            val = req.settings.get(sid, spec.default)
            if val is None:
                continue
            if spec.type == "enum" and spec.options and val not in spec.options:
                raise ProviderError(
                    ProviderErrorCode.INVALID_INPUT,
                    f"Invalid setting '{sid}={val}'. Allowed: {spec.options}.",
                    provider="registry",
                    provider_status=400,
                )
            if spec.type in ("number", "integer"):
                try:
                    num = int(val) if spec.type == "integer" else float(val)
                except (TypeError, ValueError) as exc:
                    raise ProviderError(
                        ProviderErrorCode.INVALID_INPUT,
                        f"Setting '{sid}' must be a valid {spec.type}.",
                        provider="registry",
                        provider_status=400,
                    ) from exc
                if spec.min is not None and num < spec.min:
                    raise ProviderError(
                        ProviderErrorCode.INVALID_INPUT,
                        f"Setting '{sid}' must be >= {spec.min}.",
                        provider="registry",
                        provider_status=400,
                    )
                if spec.max is not None and num > spec.max:
                    raise ProviderError(
                        ProviderErrorCode.INVALID_INPUT,
                        f"Setting '{sid}' must be <= {spec.max}.",
                        provider="registry",
                        provider_status=400,
                    )
                val = num
            validated_settings[sid] = val

        # Validate capability-specific input shape
        if cap.id == "chat.completion":
            try:
                raw_in = dict(req.input or {})
                if "message" in raw_in and "messages" not in raw_in:
                    raw_in["messages"] = [{"role": "user", "content": str(raw_in["message"])}]
                ChatCompletionInput.model_validate(raw_in)
            except Exception as exc:
                raise ProviderError(
                    ProviderErrorCode.INVALID_INPUT,
                    f"Invalid chat.completion input: {exc}",
                    provider="registry",
                    provider_status=400,
                ) from exc

        return cap, validated_settings


ai_capability_registry = AICapabilityRegistry()
