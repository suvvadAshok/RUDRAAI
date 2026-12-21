"""Append-only immutable audit log service (Phase 1 / Ticket 12)."""
from __future__ import annotations

from typing import Any

from app.db.models.task import ActionEventRecord
from app.db.session import SessionLocal
from app.observability.middleware import get_correlation_id
from app.observability.redaction import redact_secrets


class AuditService:
    """Records immutable, secret-redacted action events for every lifecycle transition."""

    def record_event(
        self,
        *,
        tool_name: str,
        risk_tier: str,
        scope: str,
        decision: str,
        caller_id: str = "system",
        task_id: str | None = None,
        step_id: str | None = None,
        correlation_id: str | None = None,
        duration_ms: int | None = None,
        summary: str = "",
    ) -> dict[str, Any]:
        cid = correlation_id or get_correlation_id()
        safe_summary = redact_secrets(summary or "")[:1000]

        with SessionLocal() as db:
            ev = ActionEventRecord(
                task_id=task_id,
                step_id=step_id,
                tool_name=tool_name,
                risk_tier=risk_tier,
                scope=scope,
                decision=decision,
                caller_id=caller_id,
                correlation_id=cid,
                duration_ms=duration_ms,
                sanitized_summary=safe_summary,
            )
            db.add(ev)
            db.commit()
            db.refresh(ev)
            return self._serialize(ev)

    def get_events_for_task(self, task_id: str) -> list[dict[str, Any]]:
        with SessionLocal() as db:
            rows = (
                db.query(ActionEventRecord)
                .filter(ActionEventRecord.task_id == task_id)
                .order_by(ActionEventRecord.created_at.asc())
                .all()
            )
            return [self._serialize(r) for r in rows]

    @staticmethod
    def _serialize(r: ActionEventRecord) -> dict[str, Any]:
        return {
            "id": r.id,
            "task_id": r.task_id,
            "step_id": r.step_id,
            "tool_name": r.tool_name,
            "risk_tier": r.risk_tier,
            "scope": r.scope,
            "decision": r.decision,
            "caller_id": r.caller_id,
            "correlation_id": r.correlation_id,
            "duration_ms": r.duration_ms,
            "sanitized_summary": r.sanitized_summary,
            "created_at": r.created_at.isoformat() if r.created_at else "",
        }


audit_service = AuditService()
