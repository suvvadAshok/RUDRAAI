"""Unit, Shared Adapter Contract, Orchestration Independence, Lifecycle & Security tests
for RUDRA Unified AI Provider Architecture (Slices 1-4).
"""
from __future__ import annotations

import json
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.factory import create_app
from app.models.adapters import (
    BaseInferenceAdapter,
    DeterministicRuleAdapter,
    InferenceRequest,
    InferenceResponse,
    OllamaInferenceAdapter,
    OpenAICompatibleCloudAdapter,
)
from app.models.contracts import (
    CapabilityRequest,
    ProviderError,
    ProviderErrorCode,
    ai_capability_registry,
    translate_provider_exception,
)
from app.models.router import model_router
from app.services.agent_service import agent_service


class _FakeProviderAdapter(BaseInferenceAdapter):
    """Test double proving RUDRA orchestration does not depend on Ollama or live APIs."""

    provider_name = "fake_provider"
    is_local = False

    def __init__(self, *, fail_times: int = 0, error_code: ProviderErrorCode | None = None, retryable: bool = False) -> None:
        self.calls: list[tuple[str, InferenceRequest]] = []
        self._fail_times = fail_times
        self._error_code = error_code
        self._retryable = retryable

    def is_available(self) -> bool:
        return True

    def list_available_models(self) -> list[str]:
        return ["fake-chat-v1"]

    def invoke(self, model_id: str, request: InferenceRequest) -> InferenceResponse:
        self.calls.append((model_id, request))
        if len(self.calls) <= self._fail_times and self._error_code is not None:
            raise ProviderError(
                self._error_code,
                f"Simulated {self._error_code.value} failure",
                retryable=self._retryable,
                provider=self.provider_name,
            )
        last_user = ""
        for m in reversed(request.messages):
            if m.get("role") == "user":
                last_user = str(m.get("content") or "")
                break
        return InferenceResponse(
            model_id=model_id,
            provider=self.provider_name,
            content=f"FakeAdapter reply to: {last_user}",
            latency_ms=4.2,
            tokens_estimated=6,
            tool_calls=[],
        )


def test_registry_validation_and_normalized_error_translation():
    # Valid chat.completion request
    cap, validated = ai_capability_registry.validate_request(
        CapabilityRequest(
            capability_id="chat.completion",
            provider_id="ollama",
            input={"message": "hello"},
            settings={"temperature": 0.5, "max_tokens": 200},
        )
    )
    assert cap.id == "chat.completion"
    assert validated["temperature"] == 0.5
    assert validated["max_tokens"] == 200

    # Unknown capability rejected with INVALID_INPUT
    with pytest.raises(ProviderError) as exc_cap:
        ai_capability_registry.validate_request(CapabilityRequest(capability_id="nonexistent.cap", input={}))
    assert exc_cap.value.code == ProviderErrorCode.INVALID_INPUT.value

    # Out-of-range setting rejected by backend source of truth
    with pytest.raises(ProviderError) as exc_set:
        ai_capability_registry.validate_request(
            CapabilityRequest(
                capability_id="chat.completion",
                input={"message": "hi"},
                settings={"temperature": 9.9},
            )
        )
    assert exc_set.value.code == ProviderErrorCode.INVALID_INPUT.value

    # Normalized error codes & secret redaction
    e_auth = translate_provider_exception(RuntimeError("Unauthorized key sk-supersecretkey123456"), provider="cloud", status_code=401)
    assert e_auth.code == ProviderErrorCode.AUTH_FAILED.value
    assert e_auth.retryable is False
    assert "sk-supersecretkey123456" not in e_auth.safe_message

    e_rate = translate_provider_exception(RuntimeError("429 Too Many Requests"), provider="cloud", status_code=429)
    assert e_rate.code == ProviderErrorCode.RATE_LIMITED.value
    assert e_rate.retryable is True

    e_timeout = translate_provider_exception(TimeoutError("Read timed out"), provider="ollama")
    assert e_timeout.code == ProviderErrorCode.TIMEOUT.value
    assert e_timeout.retryable is True

    e_unavail = translate_provider_exception(ConnectionError("Connection refused"), provider="ollama")
    assert e_unavail.code == ProviderErrorCode.PROVIDER_UNAVAILABLE.value
    assert e_unavail.retryable is True


def test_shared_adapter_contract_across_fake_ollama_deterministic_and_openai(monkeypatch):
    # 1. Mock OpenAI-compatible HTTP endpoint
    class _OpenAIHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def do_POST(self) -> None:
            raw = json.dumps(
                {
                    "model": "gpt-4o-mini",
                    "choices": [
                        {
                            "finish_reason": "tool_calls",
                            "message": {
                                "role": "assistant",
                                "content": "Checking directory",
                                "tool_calls": [
                                    {
                                        "id": "call_1",
                                        "type": "function",
                                        "function": {
                                            "name": "list_directory",
                                            "arguments": json.dumps({"dir_path": "makeacall-mcp"}),
                                        },
                                    }
                                ],
                            },
                        }
                    ],
                    "usage": {"total_tokens": 42},
                }
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), _OpenAIHandler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()

    monkeypatch.setenv("CLOUD_LLM_BASE_URL", f"http://127.0.0.1:{srv.server_address[1]}")
    monkeypatch.setenv("CLOUD_LLM_API_KEY", "sk-secret-test-key-never-leak")
    monkeypatch.setenv("CLOUD_LLM_MODEL", "gpt-4o-mini")

    class _MockOllamaClient:
        def chat(self, **kwargs):
            return {
                "model": kwargs["model"],
                "message": {
                    "role": "assistant",
                    "content": "Ollama normalized response",
                    "tool_calls": [{"function": {"name": "list_directory", "arguments": {"dir_path": "makeacall-mcp"}}}],
                },
            }

    try:
        adapters_and_models: list[tuple[BaseInferenceAdapter, str, str]] = [
            (_FakeProviderAdapter(), "fake-chat-v1", "cloud_allowed"),
            (DeterministicRuleAdapter(), "deterministic-rules", "private_local_only"),
            (OllamaInferenceAdapter(client=_MockOllamaClient()), "qwen2.5:3b", "private_local_only"),
            (OpenAICompatibleCloudAdapter(), "gpt-4o-mini", "cloud_allowed"),
        ]

        for adapter, model_id, privacy in adapters_and_models:
            health = adapter.health_info()
            assert health["available"] is True
            assert "sk-secret-test-key-never-leak" not in json.dumps(health)

            resp = adapter.invoke(
                model_id,
                InferenceRequest(
                    messages=[{"role": "user", "content": "2 + 2"}],
                    privacy_level=privacy,
                    max_tokens=128,
                ),
            )
            assert isinstance(resp, InferenceResponse)
            assert resp.provider == adapter.provider_name
            assert resp.model_id == model_id
            assert resp.content
            assert resp.latency_ms >= 0.0
            assert resp.tokens_estimated >= 1

        # Verify OpenAI & Ollama tool_calls normalization
        oai_resp = OpenAICompatibleCloudAdapter().invoke(
            "gpt-4o-mini",
            InferenceRequest(messages=[{"role": "user", "content": "list dir"}], privacy_level="cloud_allowed"),
        )
        assert oai_resp.tool_calls[0]["function"]["name"] == "list_directory"
        assert oai_resp.tool_calls[0]["function"]["arguments"] == {"dir_path": "makeacall-mcp"}

        # Privacy boundary: private_local_only must NEVER be sent to cloud adapter
        with pytest.raises(PermissionError):
            OpenAICompatibleCloudAdapter().invoke(
                "gpt-4o-mini",
                InferenceRequest(messages=[{"role": "user", "content": "secret"}], privacy_level="private_local_only"),
            )
    finally:
        srv.shutdown()
        srv.server_close()


def test_orchestrator_and_api_work_with_fake_adapter_and_job_lifecycle(monkeypatch):
    fake = _FakeProviderAdapter()
    retry_fake = _FakeProviderAdapter(fail_times=1, error_code=ProviderErrorCode.RATE_LIMITED, retryable=True)
    fatal_fake = _FakeProviderAdapter(fail_times=3, error_code=ProviderErrorCode.AUTH_FAILED, retryable=False)

    # Register fake provider temporarily on model_router & ai_capability_registry
    model_router.register_adapter("fake_provider", fake)
    model_router.register_adapter("retry_provider", retry_fake)
    model_router.register_adapter("fatal_provider", fatal_fake)
    cap_chat = ai_capability_registry.get("chat.completion")
    assert cap_chat is not None
    orig_providers = list(cap_chat.providers)
    cap_chat.providers = list(dict.fromkeys([*orig_providers, "fake_provider", "retry_provider", "fatal_provider"]))

    try:
        # 1. Agent orchestration works with FakeProviderAdapter (zero Ollama dependency!)
        agent_res = agent_service.run_agent(
            user_message="explain dependency injection briefly",
            persona="jarvis",
            provider_id="fake_provider",
            model_id="fake-chat-v1",
        )
        assert "FakeAdapter reply to:" in agent_res["response"]
        assert agent_res["provider"] == "fake_provider"
        assert agent_res["model"] == "fake-chat-v1"
        assert agent_res["trace_id"]

        # 2. HTTP API endpoints: /api/v1/capabilities, /api/v1/providers, /api/v1/chat/, /api/v1/jobs
        app = create_app(include_voice=False, include_telegram=False, enable_lifespan=False, enforce_auth=False)
        client = TestClient(app)

        r_caps = client.get("/api/v1/capabilities")
        assert r_caps.status_code == 200
        caps_body = r_caps.json()
        assert any(c["id"] == "chat.completion" for c in caps_body["capabilities"])

        r_provs = client.get("/api/v1/providers")
        assert r_provs.status_code == 200
        provs_body = r_provs.json()
        assert any(p["provider_id"] == "fake_provider" and p["available"] for p in provs_body["providers"])

        # Unified /api/v1/chat/ routed through fake_provider
        r_chat = client.post(
            "/api/v1/chat/",
            json={"message": "hello provider layer", "provider_id": "fake_provider", "model_id": "fake-chat-v1"},
        )
        assert r_chat.status_code == 200
        chat_body = r_chat.json()
        assert chat_body["provider"] == "fake_provider"
        assert chat_body["trace_id"]
        assert "hello provider layer" in chat_body["response"]

        # 3. Sync job + Idempotency deduplication + Immutable terminal state
        idem = f"idem_{uuid.uuid4().hex[:10]}"
        before_calls = len(fake.calls)
        r_job1 = client.post(
            "/api/v1/jobs",
            json={
                "capability_id": "chat.completion",
                "provider_id": "fake_provider",
                "model_id": "fake-chat-v1",
                "input": {"message": "run durable job"},
                "idempotency_key": idem,
                "sync": True,
            },
        )
        assert r_job1.status_code == 200
        j1 = r_job1.json()
        assert j1["status"] == "succeeded"
        assert j1["result"]["text"] == "FakeAdapter reply to: run durable job"
        assert len(fake.calls) == before_calls + 1

        # Duplicate submission with same idempotency_key does NOT re-invoke provider!
        r_job2 = client.post(
            "/api/v1/jobs",
            json={
                "capability_id": "chat.completion",
                "provider_id": "fake_provider",
                "model_id": "fake-chat-v1",
                "input": {"message": "run durable job"},
                "idempotency_key": idem,
                "sync": True,
            },
        )
        assert r_job2.status_code == 200
        j2 = r_job2.json()
        assert j2["job_id"] == j1["job_id"]
        assert j2.get("deduplicated") is True
        assert len(fake.calls) == before_calls + 1

        # Terminal state immutability: cancel on succeeded job must keep status='succeeded'
        r_cancel = client.post(f"/api/v1/jobs/{j1['job_id']}/cancel")
        assert r_cancel.status_code == 200
        assert r_cancel.json()["status"] == "succeeded"

        # 4. Bounded retry on retryable transient error (RATE_LIMITED -> retries once and succeeds!)
        r_retry = client.post(
            "/api/v1/jobs",
            json={
                "capability_id": "chat.completion",
                "provider_id": "retry_provider",
                "model_id": "fake-chat-v1",
                "input": {"message": "retry me"},
                "sync": True,
            },
        )
        assert r_retry.status_code == 200
        assert r_retry.json()["status"] == "succeeded"
        assert r_retry.json()["retry_count"] == 1

        # 5. Non-retryable error (AUTH_FAILED) fails immediately with retry_count == 0
        r_fatal = client.post(
            "/api/v1/jobs",
            json={
                "capability_id": "chat.completion",
                "provider_id": "fatal_provider",
                "model_id": "fake-chat-v1",
                "input": {"message": "fail fast"},
                "sync": True,
            },
        )
        assert r_fatal.status_code == 200
        jf = r_fatal.json()
        assert jf["status"] == "failed"
        assert jf["error_code"] == ProviderErrorCode.AUTH_FAILED.value
        assert jf["retry_count"] == 0
        assert len(fatal_fake.calls) == 1

        # 6. Async job completes in background worker and can be polled via GET /api/v1/jobs/{job_id}
        r_async = client.post(
            "/api/v1/jobs",
            json={
                "capability_id": "chat.completion",
                "provider_id": "fake_provider",
                "model_id": "fake-chat-v1",
                "input": {"message": "async check"},
                "sync": False,
            },
        )
        assert r_async.status_code == 200
        async_id = r_async.json()["job_id"]
        final_job = None
        for _ in range(30):
            polled = client.get(f"/api/v1/jobs/{async_id}").json()
            if polled["status"] == "succeeded":
                final_job = polled
                break
            time.sleep(0.05)
        assert final_job is not None
        assert final_job["result"]["text"] == "FakeAdapter reply to: async check"
    finally:
        cap_chat.providers = orig_providers
        for pname in ("fake_provider", "retry_provider", "fatal_provider"):
            model_router.adapters.pop(pname, None)


def test_conversation_pin_rename_and_paginated_content_reading(monkeypatch):
    import shutil

    from app.core.config import ROOT_DIR
    from app.db.models.conversation import Conversation
    from app.db.session import SessionLocal
    from app.tools.registry import tool_registry

    app = create_app(include_voice=False, include_telegram=False, enable_lifespan=False, enforce_auth=False)
    client = TestClient(app)

    # Create two conversations and verify pin + rename + pinned-first sorting
    with SessionLocal() as db:
        c1 = Conversation(title=f"Older Thread {uuid.uuid4().hex[:6]}")
        c2 = Conversation(title=f"Newer Thread {uuid.uuid4().hex[:6]}")
        db.add_all([c1, c2])
        db.commit()
        db.refresh(c1)
        db.refresh(c2)
        c1_id, c2_id = c1.id, c2.id

    try:
        r_upd = client.patch(
            f"/api/v1/agent/conversations/{c1_id}",
            json={"title": "Pinned MakeACall Debug", "is_pinned": True},
        )
        assert r_upd.status_code == 200
        assert r_upd.json()["title"] == "Pinned MakeACall Debug"
        assert r_upd.json()["is_pinned"] is True

        # Reject blank rename
        r_bad = client.patch(f"/api/v1/agent/conversations/{c1_id}", json={"title": "   "})
        assert r_bad.status_code == 400

        # Pinned thread appears before unpinned threads
        r_list = client.get("/api/v1/agent/conversations?limit=50")
        assert r_list.status_code == 200
        convs = r_list.json()["conversations"]
        idx_c1 = next(i for i, item in enumerate(convs) if item["id"] == c1_id)
        idx_c2 = next(i for i, item in enumerate(convs) if item["id"] == c2_id)
        assert idx_c1 < idx_c2
    finally:
        client.delete(f"/api/v1/agent/conversations/{c1_id}")
        client.delete(f"/api/v1/agent/conversations/{c2_id}")

    # Paginated full-content reading for files and documents
    sandbox = ROOT_DIR / "projects" / f"_test_page_{uuid.uuid4().hex[:8]}"
    sandbox.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("RUDRA_APPROVED_ROOTS", str(sandbox))
    try:
        big_txt = sandbox / "big.txt"
        big_txt.write_text("\n".join(f"line-{i}" for i in range(1, 26)), encoding="utf-8")
        p1 = tool_registry.execute_tool("read_file_content", {"file_path": str(big_txt), "start_line": 1, "max_lines": 10})
        assert p1["success"] is True
        assert p1["result"]["has_more"] is True
        assert p1["result"]["next_start_line"] == 11
        assert "line-10" in p1["result"]["content"]

        p2 = tool_registry.execute_tool("read_file_content", {"file_path": str(big_txt), "start_line": 11, "max_lines": 20})
        assert p2["success"] is True
        assert p2["result"]["has_more"] is False
        assert "line-25" in p2["result"]["content"]

        doc_p = sandbox / "notes.md"
        doc_p.write_text("A" * 600 + "B" * 600, encoding="utf-8")
        d1 = tool_registry.execute_tool("read_document", {"file_path": str(doc_p), "max_chars": 600, "char_offset": 0})
        assert d1["success"] is True
        assert d1["result"]["has_more"] is True
        assert d1["result"]["next_offset"] == 600
        d2 = tool_registry.execute_tool("read_document", {"file_path": str(doc_p), "max_chars": 600, "char_offset": 600})
        assert d2["success"] is True
        assert d2["result"]["has_more"] is False
        assert d2["result"]["content"].startswith("B" * 10)
    finally:
        shutil.rmtree(sandbox, ignore_errors=True)

