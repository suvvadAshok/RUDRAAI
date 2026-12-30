# RUDRA — Unified AI Provider Onboarding Guide

This guide explains how to add a new AI provider (LLM, vision, embeddings, or future async image/video generator) to RUDRA **without editing the chat UI or core orchestration loop**.

## Architecture Boundaries

```text
Frontend / HUD (/api/v1/providers & /api/v1/capabilities)
  └── POST /api/v1/agent/chat  or  POST /api/v1/chat/  or  POST /api/v1/jobs
        └── AICapabilityRegistry (app/models/contracts.py)
              └── ModelRouter / ExecutionJobEngine (app/models/router.py, job_engine.py)
                    └── BaseInferenceAdapter (app/models/adapters.py)
                          └── Provider API / Local Runtime (Ollama, OpenAI-compatible, etc.)
```

## How to Onboard a New Provider (4 Steps)

1. **Implement `BaseInferenceAdapter`** in `apps/backend/app/models/adapters.py` (or a dedicated module under `apps/backend/app/models/`):
   - Set `provider_name` and `is_local`.
   - Implement `is_available() -> bool`, `list_available_models() -> list[str]`, and `invoke(model_id: str, request: InferenceRequest) -> InferenceResponse`.
   - Translate provider exceptions using `translate_provider_exception(exc, provider=self.provider_name)` so callers always receive normalized `ProviderErrorCode` values (`AUTH_FAILED`, `RATE_LIMITED`, `INVALID_INPUT`, `PROVIDER_UNAVAILABLE`, `TIMEOUT`, `CONTENT_REJECTED`, `UNKNOWN_PROVIDER_ERROR`) with secrets redacted.
   - Enforce `if request.privacy_level == "private_local_only": raise PermissionError(...)` for any cloud/remote provider.

2. **Register the Adapter & Models**:
   - Register the adapter instance on `model_router.register_adapter("<provider_id>", MyAdapter())`.
   - Register model specs in `model_registry.register(ModelSpec(...))` and include `"<provider_id>"` in the matching `AICapabilityDefinition.providers` list in `ai_capability_registry` (`apps/backend/app/models/contracts.py`).
   - Keep credentials server-side only (`.env` or `EncryptedCredentialVault`) — **never** return keys or raw tokens in `health_info()`.

3. **Run the Shared Contract Tests**:
   - Add your mocked adapter to `tests/test_unified_provider_architecture.py` so it passes the same contract, error-normalization, secret-redaction, and job-lifecycle assertions as `OllamaInferenceAdapter`, `OpenAICompatibleCloudAdapter`, and `_FakeProviderAdapter`.

4. **Dynamic UI Discovery**:
   - No frontend edits are needed: `dashboard.html` automatically queries `GET /api/v1/providers` and renders available models in the Provider/Model selector.
