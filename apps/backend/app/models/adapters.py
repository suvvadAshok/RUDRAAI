"""Common provider-independent InferenceAdapter contracts (Phase 7 / Ticket 20)."""
from __future__ import annotations

import json
import os
import re
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.core.config import settings
from app.core.timezone import now_ist
from app.models.contracts import ProviderError, ProviderErrorCode, translate_provider_exception


@dataclass
class InferenceRequest:
    messages: list[dict[str, Any]]
    task_type: str = "qa"  # simple_command | qa | summary | planning | vision | embeddings
    privacy_level: str = "private_local_only"  # private_local_only | standard | cloud_allowed
    max_tokens: int = 256
    temperature: float = 0.2
    require_tool_calling: bool = False
    estimated_context_tokens: int = 512
    prompt_version: str = "v1"
    tools: list[dict[str, Any]] | None = None
    num_ctx: int | None = None
    repeat_penalty: float | None = None
    correlation_id: str | None = None


@dataclass
class InferenceResponse:
    model_id: str
    provider: str
    content: str
    latency_ms: float
    tokens_estimated: int
    fallback_used: bool = False
    route_reason: str = ""
    trace_id: str | None = None
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


class BaseInferenceAdapter(ABC):
    provider_name: str = "base"
    is_local: bool = True

    @abstractmethod
    def is_available(self) -> bool:
        """Returns True if the provider backend is reachable / configured."""

    @abstractmethod
    def invoke(self, model_id: str, request: InferenceRequest) -> InferenceResponse:
        """Executes an inference request and returns a standardized InferenceResponse."""

    def list_available_models(self) -> list[str]:
        """Returns live or configured model IDs supported by this provider (no secrets)."""
        return []

    def health_info(self) -> dict[str, Any]:
        """Returns safe provider status metadata for UI & API inspection (never exposes keys/URLs)."""
        available = self.is_available()
        return {
            "provider_id": self.provider_name,
            "is_local": self.is_local,
            "available": available,
            "models": self.list_available_models() if available else [],
        }


class DeterministicRuleAdapter(BaseInferenceAdapter):
    """Zero-LLM deterministic adapter for simple known commands (Blueprint Section 8)."""

    provider_name = "deterministic"
    is_local = True
    _ARITH_RE = re.compile(r"^\s*(\d+)\s*([+\-*])\s*(\d+)\s*$")

    def is_available(self) -> bool:
        return True

    def list_available_models(self) -> list[str]:
        return ["deterministic-rules"]

    def invoke(self, model_id: str, request: InferenceRequest) -> InferenceResponse:
        t0 = time.perf_counter()
        last_user = ""
        for msg in reversed(request.messages):
            if msg.get("role") == "user":
                last_user = (msg.get("content") or "").strip()
                break
        low = last_user.lower()

        if any(p in low for p in ("time", "date")):
            now = now_ist()
            reply = f"Current local time is {now.strftime('%I:%M %p IST')} ({now.strftime('%Y-%m-%d')})."
        elif any(p in low for p in ("ping", "health", "status")):
            reply = "Deterministic engine online. Use /api/v1/health or /api/v2/tasks for live diagnostics."
        else:
            m = self._ARITH_RE.match(last_user)
            if m:
                a, op, b = int(m.group(1)), m.group(2), int(m.group(3))
                ans = a + b if op == "+" else (a - b if op == "-" else a * b)
                reply = str(ans)
            else:
                reply = f"Deterministic rule route acknowledged: {last_user[:120]}"

        ms = round((time.perf_counter() - t0) * 1000, 3)
        return InferenceResponse(
            model_id=model_id,
            provider=self.provider_name,
            content=reply,
            latency_ms=ms,
            tokens_estimated=max(1, len(reply.split())),
        )


class OllamaInferenceAdapter(BaseInferenceAdapter):
    """Local Ollama adapter with strict HTTP timeout, tool-calling, and normalized ProviderError mapping."""

    provider_name = "ollama"
    is_local = True

    def __init__(self, timeout_seconds: float | None = None, client: Any = None) -> None:
        self.timeout_seconds = float(timeout_seconds if timeout_seconds is not None else settings.OLLAMA_TIMEOUT_SECONDS)
        self._client_override = client

    def is_available(self) -> bool:
        if self._client_override is not None:
            return True
        try:
            resp = httpx.get(f"{settings.OLLAMA_HOST.rstrip('/')}/api/tags", timeout=1.5)
            return resp.status_code == 200
        except Exception:
            return False

    def list_available_models(self) -> list[str]:
        try:
            resp = httpx.get(f"{settings.OLLAMA_HOST.rstrip('/')}/api/tags", timeout=2.0)
            if resp.status_code == 200:
                models = resp.json().get("models") or []
                names = [str(m.get("name") or "") for m in models if m.get("name")]
                if names:
                    return names
        except Exception:
            pass
        return [settings.OLLAMA_TEXT_MODEL, settings.OLLAMA_VISION_MODEL]

    def invoke(self, model_id: str, request: InferenceRequest) -> InferenceResponse:
        import ollama

        t0 = time.perf_counter()
        client = self._client_override or ollama.Client(host=settings.OLLAMA_HOST, timeout=self.timeout_seconds)
        extra_kwargs: dict[str, Any] = {}
        if "qwen3" in (model_id or "").lower() and os.environ.get("OLLAMA_THINK_MODE", "").strip().lower() != "true":
            extra_kwargs["think"] = False

        options: dict[str, Any] = {
            "num_ctx": int(request.num_ctx or settings.OLLAMA_NUM_CTX),
            "num_predict": int(request.max_tokens),
            "temperature": float(request.temperature),
        }
        if int(getattr(settings, "OLLAMA_NUM_THREAD", 0) or 0) > 0:
            options["num_thread"] = int(settings.OLLAMA_NUM_THREAD)
        if request.repeat_penalty is not None:
            options["repeat_penalty"] = float(request.repeat_penalty)

        chat_kwargs: dict[str, Any] = {
            "model": model_id,
            "messages": request.messages,
            "options": options,
            "keep_alive": settings.OLLAMA_TEXT_KEEP_ALIVE,
            **extra_kwargs,
        }
        if request.tools:
            chat_kwargs["tools"] = request.tools

        try:
            resp = client.chat(**chat_kwargs)
        except Exception as exc:
            raise translate_provider_exception(exc, provider=self.provider_name) from exc

        msg_obj = resp.get("message") or {}
        content = str(msg_obj.get("content") or "").strip()
        raw_calls = msg_obj.get("tool_calls") or []
        norm_calls: list[dict[str, Any]] = []
        for tc in raw_calls:
            fn = tc.get("function") if isinstance(tc, dict) else getattr(tc, "function", None)
            if not fn:
                continue
            fn_name = fn.get("name") if isinstance(fn, dict) else getattr(fn, "name", "")
            fn_args = fn.get("arguments") if isinstance(fn, dict) else getattr(fn, "arguments", {})
            if isinstance(fn_args, str):
                try:
                    fn_args = json.loads(fn_args)
                except Exception:
                    fn_args = {}
            norm_calls.append({"function": {"name": str(fn_name or "").strip(), "arguments": fn_args or {}}})

        ms = round((time.perf_counter() - t0) * 1000, 3)
        return InferenceResponse(
            model_id=str(resp.get("model") or model_id),
            provider=self.provider_name,
            content=content,
            latency_ms=ms,
            tokens_estimated=max(1, len(content.split())) if content else 1,
            tool_calls=norm_calls,
            metadata={"correlation_id": request.correlation_id},
        )


class OpenAICompatibleCloudAdapter(BaseInferenceAdapter):
    """Explicit opt-in OpenAI-compatible cloud adapter with tool-calling & normalized errors. Never invoked for private_local_only data."""

    provider_name = "openai_compatible"
    is_local = False

    def __init__(self, timeout_seconds: float = 25.0) -> None:
        self.timeout_seconds = timeout_seconds

    @staticmethod
    def _config() -> tuple[str, str]:
        base = (os.environ.get("CLOUD_LLM_BASE_URL") or settings.CLOUD_LLM_BASE_URL or "").strip().rstrip("/")
        key = (os.environ.get("CLOUD_LLM_API_KEY") or settings.CLOUD_LLM_API_KEY or "").strip()
        return base, key

    def is_available(self) -> bool:
        base, key = self._config()
        return bool(base and key)

    def list_available_models(self) -> list[str]:
        if not self.is_available():
            return []
        configured = (os.environ.get("CLOUD_LLM_MODEL") or settings.CLOUD_LLM_MODEL or "gpt-4o-mini").strip()
        return [configured]

    def invoke(self, model_id: str, request: InferenceRequest) -> InferenceResponse:
        if request.privacy_level == "private_local_only":
            raise PermissionError("Privacy policy violation: private_local_only request cannot be sent to cloud provider.")
        base, key = self._config()
        if not (base and key):
            raise ProviderError(
                ProviderErrorCode.AUTH_FAILED,
                "Cloud LLM provider is not configured (set CLOUD_LLM_ENABLED, CLOUD_LLM_BASE_URL, CLOUD_LLM_API_KEY).",
                retryable=False,
                provider=self.provider_name,
            )

        payload: dict[str, Any] = {
            "model": model_id,
            "messages": request.messages,
            "max_tokens": request.max_tokens,
            "temperature": request.temperature,
        }
        if request.tools:
            payload["tools"] = request.tools

        t0 = time.perf_counter()
        try:
            resp = httpx.post(
                f"{base}/chat/completions",
                headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                json=payload,
                timeout=self.timeout_seconds,
            )
            if resp.status_code >= 400:
                raise translate_provider_exception(
                    RuntimeError(resp.text[:300] or f"HTTP {resp.status_code}"),
                    provider=self.provider_name,
                    status_code=resp.status_code,
                )
            data = resp.json()
        except ProviderError:
            raise
        except Exception as exc:
            raise translate_provider_exception(exc, provider=self.provider_name) from exc

        choice = (data.get("choices") or [{}])[0]
        msg_obj = choice.get("message") or {}
        content = str(msg_obj.get("content") or "").strip()
        norm_calls: list[dict[str, Any]] = []
        for tc in (msg_obj.get("tool_calls") or []):
            fn = tc.get("function") or {}
            fn_args = fn.get("arguments") or {}
            if isinstance(fn_args, str):
                try:
                    fn_args = json.loads(fn_args)
                except Exception:
                    fn_args = {}
            norm_calls.append({"function": {"name": str(fn.get("name") or "").strip(), "arguments": fn_args}})

        usage = data.get("usage") or {}
        tokens = int(usage.get("total_tokens") or max(1, len(content.split())))
        ms = round((time.perf_counter() - t0) * 1000, 3)
        return InferenceResponse(
            model_id=str(data.get("model") or model_id),
            provider=self.provider_name,
            content=content,
            latency_ms=ms,
            tokens_estimated=tokens,
            tool_calls=norm_calls,
            metadata={"correlation_id": request.correlation_id, "finish_reason": choice.get("finish_reason")},
        )
