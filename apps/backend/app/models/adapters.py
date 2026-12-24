"""Common provider-independent InferenceAdapter contracts (Phase 7 / Ticket 20)."""
from __future__ import annotations

import os
import re
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.core.config import settings
from app.core.timezone import now_ist


@dataclass
class InferenceRequest:
    messages: list[dict[str, str]]
    task_type: str = "qa"  # simple_command | qa | summary | planning | vision | embeddings
    privacy_level: str = "private_local_only"  # private_local_only | standard | cloud_allowed
    max_tokens: int = 256
    temperature: float = 0.2
    require_tool_calling: bool = False
    estimated_context_tokens: int = 512
    prompt_version: str = "v1"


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
    metadata: dict[str, Any] = field(default_factory=dict)


class BaseInferenceAdapter(ABC):
    provider_name: str = "base"

    @abstractmethod
    def is_available(self) -> bool:
        """Returns True if the provider backend is reachable / configured."""

    @abstractmethod
    def invoke(self, model_id: str, request: InferenceRequest) -> InferenceResponse:
        """Executes an inference request and returns a standardized InferenceResponse."""


class DeterministicRuleAdapter(BaseInferenceAdapter):
    """Zero-LLM deterministic adapter for simple known commands (Blueprint Section 8)."""

    provider_name = "deterministic"
    _ARITH_RE = re.compile(r"^\s*(\d+)\s*([+\-*])\s*(\d+)\s*$")

    def is_available(self) -> bool:
        return True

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
    """Local Ollama adapter with strict HTTP timeout."""

    provider_name = "ollama"

    def __init__(self, timeout_seconds: float = 20.0) -> None:
        self.timeout_seconds = timeout_seconds

    def is_available(self) -> bool:
        try:
            resp = httpx.get(f"{settings.OLLAMA_HOST.rstrip('/')}/api/tags", timeout=1.5)
            return resp.status_code == 200
        except Exception:
            return False

    def invoke(self, model_id: str, request: InferenceRequest) -> InferenceResponse:
        import ollama

        t0 = time.perf_counter()
        client = ollama.Client(host=settings.OLLAMA_HOST, timeout=self.timeout_seconds)
        extra_kwargs: dict[str, Any] = {}
        if "qwen3" in (model_id or "").lower() and os.environ.get("OLLAMA_THINK_MODE", "").strip().lower() != "true":
            extra_kwargs["think"] = False
        resp = client.chat(
            model=model_id,
            messages=request.messages,
            options={
                "num_ctx": settings.OLLAMA_NUM_CTX,
                "num_predict": request.max_tokens,
                "temperature": request.temperature,
            },
            keep_alive=settings.OLLAMA_TEXT_KEEP_ALIVE,
            **extra_kwargs,
        )
        content = str(resp["message"]["content"]).strip()
        ms = round((time.perf_counter() - t0) * 1000, 3)
        return InferenceResponse(
            model_id=model_id,
            provider=self.provider_name,
            content=content,
            latency_ms=ms,
            tokens_estimated=max(1, len(content.split())),
        )


class OpenAICompatibleCloudAdapter(BaseInferenceAdapter):
    """Explicit opt-in OpenAI-compatible cloud adapter. Never invoked for private_local_only data."""

    provider_name = "openai_compatible"

    def __init__(self, timeout_seconds: float = 20.0) -> None:
        self.timeout_seconds = timeout_seconds

    @staticmethod
    def _config() -> tuple[str, str]:
        base = (os.environ.get("CLOUD_LLM_BASE_URL") or settings.CLOUD_LLM_BASE_URL or "").strip().rstrip("/")
        key = (os.environ.get("CLOUD_LLM_API_KEY") or settings.CLOUD_LLM_API_KEY or "").strip()
        return base, key

    def is_available(self) -> bool:
        base, key = self._config()
        return bool(base and key)

    def invoke(self, model_id: str, request: InferenceRequest) -> InferenceResponse:
        if request.privacy_level == "private_local_only":
            raise PermissionError("Privacy policy violation: private_local_only request cannot be sent to cloud provider.")
        base, key = self._config()
        if not (base and key):
            raise RuntimeError("Cloud LLM provider is not configured.")

        t0 = time.perf_counter()
        resp = httpx.post(
            f"{base}/chat/completions",
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            json={
                "model": model_id,
                "messages": request.messages,
                "max_tokens": request.max_tokens,
                "temperature": request.temperature,
            },
            timeout=self.timeout_seconds,
        )
        resp.raise_for_status()
        data = resp.json()
        content = str(data["choices"][0]["message"]["content"]).strip()
        usage = data.get("usage") or {}
        tokens = int(usage.get("total_tokens") or max(1, len(content.split())))
        ms = round((time.perf_counter() - t0) * 1000, 3)
        return InferenceResponse(
            model_id=model_id,
            provider=self.provider_name,
            content=content,
            latency_ms=ms,
            tokens_estimated=tokens,
        )
