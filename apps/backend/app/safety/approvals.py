"""Exact-action bound approval service with expiry & tamper detection (Phase 1 / Ticket 12)."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone
from typing import Any

from app.db.models.task import ApprovalRecord
from app.db.session import SessionLocal
from app.observability.redaction import redact_secrets
from app.safety.audit import audit_service


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def compute_action_hash(tool_name: str, arguments: dict[str, Any] | None) -> str:
    """Canonical SHA-256 hash binding an approval strictly to one exact tool + argument payload."""
    canonical = json.dumps(
        {"tool_name": tool_name, "arguments": arguments or {}},
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class ApprovalError(ValueError):
    """Raised when an approval cannot be applied (missing, already decided, expired, or hash mismatch)."""


class ApprovalService:
    def create_proposal(
        self,
        *,
        task_id: str,
        step_id: str,
        tool_name: str,
        arguments: dict[str, Any],
        risk_tier: str,
        scope: str,
        summary: str,
        target_summary: str,
        effect_summary: str,
        caller_id: str = "system",
        ttl_seconds: int = 300,
    ) -> dict[str, Any]:
        target_hash = compute_action_hash(tool_name, arguments)
        expires_at = _utcnow() + timedelta(seconds=max(5, ttl_seconds))

        with SessionLocal() as db:
            rec = ApprovalRecord(
                task_id=task_id,
                step_id=step_id,
                tool_name=tool_name,
                summary=redact_secrets(summary),
                target_summary=redact_secrets(target_summary),
                target_hash=target_hash,
                effect_summary=redact_secrets(effect_summary),
                risk_tier=risk_tier,
                decision="pending",
                expires_at=expires_at,
            )
            db.add(rec)
            db.commit()
            db.refresh(rec)
            serialized = self._serialize(rec)

        audit_service.record_event(
            task_id=task_id,
            step_id=step_id,
            tool_name=tool_name,
            risk_tier=risk_tier,
            scope=scope,
            decision="proposed",
            caller_id=caller_id,
            summary=f"Approval proposed ({rec.id[:8]}): {summary}",
        )
        return serialized

    def decide_proposal(
        self,
        *,
        task_id: str,
        approval_id: str,
        decision: str,
        caller_id: str,
        expected_target_hash: str | None = None,
    ) -> dict[str, Any]:
        if decision not in ("approved", "denied"):
            raise ApprovalError("Decision must be 'approved' or 'denied'.")

        now = _utcnow()
        with SessionLocal() as db:
            rec = (
                db.query(ApprovalRecord)
                .filter(ApprovalRecord.id == approval_id, ApprovalRecord.task_id == task_id)
                .first()
            )
            if not rec:
                raise ApprovalError("Approval proposal not found for this task.")

            if rec.decision != "pending":
                raise ApprovalError(f"Approval proposal already decided as '{rec.decision}'.")

            if rec.expires_at <= now:
                rec.decision = "expired"
                rec.decided_at = now
                db.commit()
                audit_service.record_event(
                    task_id=task_id,
                    step_id=rec.step_id,
                    tool_name=rec.tool_name,
                    risk_tier=rec.risk_tier,
                    scope="approval",
                    decision="expired",
                    caller_id=caller_id,
                    summary=f"Approval {approval_id[:8]} expired before decision.",
                )
                raise ApprovalError("Approval proposal has expired.")

            if expected_target_hash and expected_target_hash != rec.target_hash:
                raise ApprovalError("Approval target hash mismatch; proposal does not match expected action.")

            rec.decision = decision
            rec.decided_by = caller_id
            rec.decided_at = now
            db.commit()
            db.refresh(rec)
            serialized = self._serialize(rec)

        audit_service.record_event(
            task_id=task_id,
            step_id=rec.step_id,
            tool_name=rec.tool_name,
            risk_tier=rec.risk_tier,
            scope="approval",
            decision=decision,
            caller_id=caller_id,
            summary=f"Approval {approval_id[:8]} marked '{decision}' by {caller_id}.",
        )
        return serialized

    def has_valid_approval(
        self,
        *,
        task_id: str,
        step_id: str,
        tool_name: str,
        arguments: dict[str, Any],
    ) -> bool:
        expected_hash = compute_action_hash(tool_name, arguments)
        now = _utcnow()
        with SessionLocal() as db:
            rec = (
                db.query(ApprovalRecord)
                .filter(
                    ApprovalRecord.task_id == task_id,
                    ApprovalRecord.step_id == step_id,
                    ApprovalRecord.decision == "approved",
                    ApprovalRecord.target_hash == expected_hash,
                )
                .order_by(ApprovalRecord.decided_at.desc())
                .first()
            )
            return rec is not None and rec.expires_at > now

    def get_approvals_for_task(self, task_id: str) -> list[dict[str, Any]]:
        with SessionLocal() as db:
            rows = (
                db.query(ApprovalRecord)
                .filter(ApprovalRecord.task_id == task_id)
                .order_by(ApprovalRecord.created_at.asc())
                .all()
            )
            return [self._serialize(r) for r in rows]

    def cancel_pending_for_task(self, task_id: str, caller_id: str) -> int:
        now = _utcnow()
        count = 0
        with SessionLocal() as db:
            rows = (
                db.query(ApprovalRecord)
                .filter(ApprovalRecord.task_id == task_id, ApprovalRecord.decision == "pending")
                .all()
            )
            for r in rows:
                r.decision = "denied"
                r.decided_by = caller_id
                r.decided_at = now
                count += 1
            db.commit()
        return count

    @staticmethod
    def _serialize(r: ApprovalRecord) -> dict[str, Any]:
        return {
            "id": r.id,
            "task_id": r.task_id,
            "step_id": r.step_id,
            "tool_name": r.tool_name,
            "summary": r.summary,
            "target_summary": r.target_summary,
            "target_hash": r.target_hash,
            "effect_summary": r.effect_summary,
            "risk_tier": r.risk_tier,
            "decision": r.decision,
            "decided_by": r.decided_by,
            "expires_at": r.expires_at.isoformat() if r.expires_at else "",
            "decided_at": r.decided_at.isoformat() if r.decided_at else None,
        }


approval_service = ApprovalService()
