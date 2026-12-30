"""Durable Async Execution Job Lifecycle Engine (Unified AI Provider Architecture).

State machine:
    created -> queued -> running -> succeeded
                              |--> failed
                              |--> cancelled
                              +--> timed_out

Guarantees:
- Immutable terminal states (succeeded, failed, cancelled, timed_out).
- Idempotency key deduplication preventing duplicate executions after client retries.
- Bounded retries strictly for retryable transient errors (never blindly retries non-retryable/paid errors).
- Secret redaction on persisted inputs/errors.
"""
from __future__ import annotations

import json
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any

from app.core.config import settings
from app.core.logger import logger
from app.db.models.execution_job import ExecutionJobRecord
from app.db.session import SessionLocal
from app.models.adapters import InferenceRequest
from app.models.contracts import (
    CapabilityRequest,
    NormalizedResult,
    ProviderError,
    ProviderErrorCode,
    ai_capability_registry,
    translate_provider_exception,
)
from app.models.router import ModelRouter, model_router
from app.observability.redaction import redact_secrets

TERMINAL_STATES: frozenset[str] = frozenset({"succeeded", "failed", "cancelled", "timed_out"})


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _serialize_job(rec: ExecutionJobRecord) -> dict[str, Any]:
    result_obj = None
    if rec.result_json:
        try:
            result_obj = json.loads(rec.result_json)
        except Exception:
            result_obj = {"raw": rec.result_json}
    return {
        "job_id": rec.id,
        "user_id": rec.user_id,
        "capability_id": rec.capability_id,
        "provider_id": rec.provider_id,
        "model_id": rec.model_id,
        "provider_job_id": rec.provider_job_id,
        "status": rec.status,
        "result": result_obj,
        "error_code": rec.error_code,
        "error_message": rec.error_message,
        "idempotency_key": rec.idempotency_key,
        "trace_id": rec.trace_id,
        "retry_count": rec.retry_count,
        "created_at": rec.created_at.isoformat() if rec.created_at else None,
        "started_at": rec.started_at.isoformat() if rec.started_at else None,
        "last_checked_at": rec.last_checked_at.isoformat() if rec.last_checked_at else None,
        "completed_at": rec.completed_at.isoformat() if rec.completed_at else None,
    }


class ExecutionJobEngine:
    """Manages sync & async AI capability jobs with persistence, retries, idempotency, and cancellation."""

    def __init__(
        self,
        *,
        router: ModelRouter | None = None,
        max_workers: int = 4,
        max_retries: int = 1,
    ) -> None:
        self._router = router or model_router
        self._executor = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="rudra-ai-job")
        self._max_retries = max_retries
        self._cancel_flags: set[str] = set()
        self._lock = threading.Lock()

    def _resolve_provider_and_model(self, req: CapabilityRequest) -> tuple[str, str]:
        cap = ai_capability_registry.get(req.capability_id)
        provider_id = (req.provider_id or (cap.providers[0] if cap and cap.providers else "ollama")).strip()
        model_id = (req.model_id or "").strip()
        if not model_id:
            if provider_id == "ollama":
                model_id = settings.OLLAMA_VISION_MODEL if req.capability_id == "vision.analyze" else settings.OLLAMA_TEXT_MODEL
            else:
                adapter = self._router.adapters.get(provider_id)
                avail = adapter.list_available_models() if adapter else []
                model_id = avail[0] if avail else settings.OLLAMA_TEXT_MODEL
        return provider_id, model_id

    def submit_job(
        self,
        req: CapabilityRequest,
        *,
        user_id: str = "owner",
        router: ModelRouter | None = None,
    ) -> dict[str, Any]:
        active_router = router or self._router
        # 1. Strictly validate capability, provider, settings, and input on backend
        _, validated_settings = ai_capability_registry.validate_request(req)
        provider_id, model_id = self._resolve_provider_and_model(req)

        # 2. Idempotency deduplication: return existing job instead of re-running
        clean_idem = (req.idempotency_key or "").strip() or None
        if clean_idem:
            with SessionLocal() as db:
                existing = db.query(ExecutionJobRecord).filter(ExecutionJobRecord.idempotency_key == clean_idem).first()
                if existing is not None:
                    out = _serialize_job(existing)
                    out["deduplicated"] = True
                    return out

        trace_id = f"tr_{uuid.uuid4().hex[:12]}"
        safe_input_payload = redact_secrets(
            json.dumps({"input": req.input, "settings": validated_settings}, ensure_ascii=False)
        )
        job_id = f"job_{uuid.uuid4().hex[:16]}"
        with SessionLocal() as db:
            rec = ExecutionJobRecord(
                id=job_id,
                user_id=user_id,
                capability_id=req.capability_id,
                provider_id=provider_id,
                model_id=model_id,
                status="queued",
                input_json=safe_input_payload,
                idempotency_key=clean_idem,
                trace_id=trace_id,
                retry_count=0,
            )
            db.add(rec)
            db.commit()
            db.refresh(rec)
            queued_snapshot = _serialize_job(rec)

        if req.sync:
            self._run_job(job_id, req, validated_settings, provider_id, model_id, trace_id, active_router)
            return self.get_job(job_id) or queued_snapshot

        self._executor.submit(
            self._run_job,
            job_id,
            req,
            validated_settings,
            provider_id,
            model_id,
            trace_id,
            active_router,
        )
        return queued_snapshot

    def _is_cancelled(self, job_id: str) -> bool:
        with self._lock:
            if job_id in self._cancel_flags:
                return True
        with SessionLocal() as db:
            rec = db.query(ExecutionJobRecord).filter(ExecutionJobRecord.id == job_id).first()
            return bool(rec and rec.status == "cancelled")

    def _run_job(
        self,
        job_id: str,
        req: CapabilityRequest,
        validated_settings: dict[str, Any],
        provider_id: str,
        model_id: str,
        trace_id: str,
        active_router: ModelRouter,
    ) -> None:
        if self._is_cancelled(job_id):
            return

        now = _utcnow()
        with SessionLocal() as db:
            rec = db.query(ExecutionJobRecord).filter(ExecutionJobRecord.id == job_id).first()
            if rec is None or rec.status in TERMINAL_STATES:
                return
            rec.status = "running"
            rec.started_at = now
            rec.last_checked_at = now
            db.commit()

        attempts = 0
        last_err: ProviderError | None = None
        while attempts <= self._max_retries:
            if self._is_cancelled(job_id):
                return
            try:
                norm_result = self._execute_capability(
                    req=req,
                    validated_settings=validated_settings,
                    provider_id=provider_id,
                    model_id=model_id,
                    trace_id=trace_id,
                    active_router=active_router,
                )
                done_at = _utcnow()
                with SessionLocal() as db:
                    rec = db.query(ExecutionJobRecord).filter(ExecutionJobRecord.id == job_id).first()
                    if rec is None or rec.status in TERMINAL_STATES:
                        return
                    rec.status = "succeeded"
                    rec.model_id = norm_result.model_id
                    rec.provider_id = norm_result.provider_id
                    rec.result_json = norm_result.model_dump_json()
                    rec.retry_count = attempts
                    rec.last_checked_at = done_at
                    rec.completed_at = done_at
                    db.commit()
                return
            except Exception as exc:
                pe = translate_provider_exception(exc, provider=provider_id)
                last_err = pe
                logger.warning(f"ExecutionJob {job_id} [{trace_id}] attempt {attempts + 1} failed: {pe}")
                if not pe.retryable or attempts >= self._max_retries:
                    break
                attempts += 1
                time.sleep(min(0.25 * attempts, 1.0))

        err_code = last_err.code if last_err else ProviderErrorCode.UNKNOWN_PROVIDER_ERROR.value
        err_msg = last_err.safe_message if last_err else "Execution failed."
        final_status = "timed_out" if err_code == ProviderErrorCode.TIMEOUT.value else "failed"
        done_at = _utcnow()
        with SessionLocal() as db:
            rec = db.query(ExecutionJobRecord).filter(ExecutionJobRecord.id == job_id).first()
            if rec is None or rec.status in TERMINAL_STATES:
                return
            rec.status = final_status
            rec.error_code = err_code
            rec.error_message = redact_secrets(err_msg)
            rec.retry_count = attempts
            rec.last_checked_at = done_at
            rec.completed_at = done_at
            db.commit()

    def _execute_capability(
        self,
        *,
        req: CapabilityRequest,
        validated_settings: dict[str, Any],
        provider_id: str,
        model_id: str,
        trace_id: str,
        active_router: ModelRouter,
    ) -> NormalizedResult:
        if req.capability_id == "chat.completion":
            raw_in = dict(req.input or {})
            raw_messages = raw_in.get("messages")
            messages: list[dict[str, Any]]
            if isinstance(raw_messages, list) and raw_messages:
                messages = [dict(m) if isinstance(m, dict) else {"role": "user", "content": str(m)} for m in raw_messages]
            elif raw_in.get("message"):
                messages = [{"role": "user", "content": str(raw_in["message"])}]
            else:
                raise ProviderError(
                    ProviderErrorCode.INVALID_INPUT,
                    "chat.completion requires non-empty 'messages' or 'message'.",
                    provider=provider_id,
                    provider_status=400,
                )
            privacy = str(validated_settings.get("privacy_level") or ("cloud_allowed" if provider_id == "openai_compatible" else "private_local_only"))
            raw_max_tokens = validated_settings.get("max_tokens")
            max_tokens = int(raw_max_tokens) if raw_max_tokens is not None else 450
            raw_temp = validated_settings.get("temperature")
            temperature = float(raw_temp) if raw_temp is not None else 0.4
            raw_tools = raw_in.get("tools")
            tools_list: list[dict[str, Any]] | None = list(raw_tools) if isinstance(raw_tools, list) else None
            inf_req = InferenceRequest(
                messages=messages,
                task_type=str(raw_in.get("task_type") or "qa"),
                privacy_level=privacy,
                max_tokens=max_tokens,
                temperature=temperature,
                tools=tools_list,
                require_tool_calling=bool(tools_list),
                correlation_id=trace_id,
            )
            resp = active_router.invoke_provider(inf_req, provider_id=provider_id, model_id=model_id)
            return NormalizedResult(
                output_type="tool_calls" if resp.tool_calls else "text",
                text=resp.content,
                tool_calls=resp.tool_calls,
                provider_id=resp.provider,
                model_id=resp.model_id,
                latency_ms=resp.latency_ms,
                tokens_estimated=resp.tokens_estimated,
                trace_id=resp.trace_id or trace_id,
                provider_metadata=dict(resp.metadata or {}),
            )

        raise ProviderError(
            ProviderErrorCode.INVALID_INPUT,
            f"Async execution handler for capability '{req.capability_id}' is not enabled yet.",
            provider=provider_id,
            provider_status=400,
        )

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        with SessionLocal() as db:
            rec = db.query(ExecutionJobRecord).filter(ExecutionJobRecord.id == job_id).first()
            if rec is None:
                return None
            return _serialize_job(rec)

    def list_jobs(self, limit: int = 25) -> list[dict[str, Any]]:
        cap = max(1, min(int(limit), 100))
        with SessionLocal() as db:
            rows = (
                db.query(ExecutionJobRecord)
                .order_by(ExecutionJobRecord.created_at.desc())
                .limit(cap)
                .all()
            )
            return [_serialize_job(r) for r in rows]

    def cancel_job(self, job_id: str) -> dict[str, Any] | None:
        with self._lock:
            self._cancel_flags.add(job_id)
        with SessionLocal() as db:
            rec = db.query(ExecutionJobRecord).filter(ExecutionJobRecord.id == job_id).first()
            if rec is None:
                return None
            # Terminal states are immutable!
            if rec.status in TERMINAL_STATES:
                out = _serialize_job(rec)
                out["cancel_note"] = f"Job is already in terminal state '{rec.status}' (immutable)."
                return out
            now = _utcnow()
            rec.status = "cancelled"
            rec.last_checked_at = now
            rec.completed_at = now
            db.commit()
            db.refresh(rec)
            return _serialize_job(rec)


execution_job_engine = ExecutionJobEngine()
