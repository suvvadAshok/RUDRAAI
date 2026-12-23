"""Sanitized Model Trace Service (Phase 7 / Ticket 20 — never stores secrets or raw private prompts)."""
from __future__ import annotations

from typing import Any

from app.db.models.model_trace import ModelTraceRecord
from app.db.session import SessionLocal
from app.observability.middleware import get_correlation_id
from app.observability.redaction import redact_secrets


class ModelTraceService:
    def record_trace(
        self,
        *,
        task_type: str,
        privacy_level: str,
        selected_model_id: str,
        selected_provider: str,
        prompt_version: str = "v1",
        fallback_used: bool = False,
        success: bool = True,
        latency_ms: float = 0.0,
        tokens_estimated: int = 0,
        route_reason: str = "",
        error_summary: str | None = None,
    ) -> dict[str, Any]:
        cid = get_correlation_id()
        safe_reason = redact_secrets(route_reason or "")[:500]
        safe_err = redact_secrets(error_summary)[:500] if error_summary else None

        with SessionLocal() as db:
            rec = ModelTraceRecord(
                correlation_id=cid,
                task_type=task_type,
                privacy_level=privacy_level,
                selected_model_id=selected_model_id,
                selected_provider=selected_provider,
                prompt_version=prompt_version,
                fallback_used=fallback_used,
                success=success,
                latency_ms=round(float(latency_ms), 3),
                tokens_estimated=int(tokens_estimated),
                route_reason=safe_reason,
                error_summary=safe_err,
            )
            db.add(rec)
            db.commit()
            db.refresh(rec)
            return self._serialize(rec)

    def list_recent_traces(self, limit: int = 25) -> list[dict[str, Any]]:
        with SessionLocal() as db:
            rows = (
                db.query(ModelTraceRecord)
                .order_by(ModelTraceRecord.created_at.desc())
                .limit(max(1, min(limit, 100)))
                .all()
            )
            return [self._serialize(r) for r in rows]

    @staticmethod
    def _serialize(r: ModelTraceRecord) -> dict[str, Any]:
        return {
            "id": r.id,
            "correlation_id": r.correlation_id,
            "task_type": r.task_type,
            "privacy_level": r.privacy_level,
            "selected_model_id": r.selected_model_id,
            "selected_provider": r.selected_provider,
            "prompt_version": r.prompt_version,
            "fallback_used": bool(r.fallback_used),
            "success": bool(r.success),
            "latency_ms": float(r.latency_ms),
            "tokens_estimated": int(r.tokens_estimated),
            "route_reason": r.route_reason,
            "error_summary": r.error_summary,
            "created_at": r.created_at.isoformat(),
        }


model_trace_service = ModelTraceService()
