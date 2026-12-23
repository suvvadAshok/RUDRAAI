"""Persistent TaskOrchestrator state machine (Phase 1 / Ticket 11)."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any

from app.db.models.task import TaskRecord, TaskStepRecord
from app.db.session import SessionLocal
from app.decision.engine import DecisionAction, decision_engine
from app.execution.executor import emergency_stop, policy_checked_executor
from app.observability.middleware import get_correlation_id
from app.observability.redaction import redact_secrets
from app.planning.planner import task_planner
from app.safety.approvals import approval_service
from app.safety.audit import audit_service
from app.schemas.v2 import ExplicitStepSpec


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class TaskNotFoundError(LookupError):
    """Raised when a task ID does not exist."""


class TaskOrchestrator:
    """
    Drives the persistent task lifecycle:
    created -> planning -> awaiting_approval -> running -> verifying -> completed | failed | cancelled
    """

    @staticmethod
    def _step_requires_approval(mode: str, risk_tier: str) -> bool:
        if mode == "dry_run":
            return False
        if mode == "guide":
            # In Guide mode, user approves every non-read-only step (R1/R2/R3)
            return risk_tier in ("R1", "R2", "R3")
        # In Drive / Background modes, R2 and R3 always require explicit approval
        return risk_tier in ("R2", "R3")

    def create_and_advance_task(
        self,
        *,
        goal: str,
        mode: str = "guide",
        target_device_id: str | None = None,
        deadline_seconds: int | None = 300,
        explicit_steps: list[ExplicitStepSpec] | None = None,
        caller_id: str = "api",
    ) -> dict[str, Any]:
        cid = get_correlation_id()
        now = _utcnow()
        deadline_at = now + timedelta(seconds=deadline_seconds) if deadline_seconds else None

        if emergency_stop.is_active:
            with SessionLocal() as db:
                task = TaskRecord(
                    user_id=caller_id,
                    goal=goal,
                    status="cancelled",
                    mode=mode,
                    target_device_id=target_device_id,
                    correlation_id=cid,
                    deadline_at=deadline_at,
                    error_message=f"Rejected: {emergency_stop.reason}",
                    completed_at=now,
                )
                db.add(task)
                db.commit()
                db.refresh(task)
                task_id = task.id
            audit_service.record_event(
                task_id=task_id,
                tool_name="orchestrator",
                risk_tier="R0",
                scope="tasks:create",
                decision="blocked",
                caller_id=caller_id,
                summary=f"Task rejected due to active emergency stop: {emergency_stop.reason}",
            )
            return self.get_task_detail(task_id)

        # 1. State: created -> planning
        with SessionLocal() as db:
            task = TaskRecord(
                user_id=caller_id,
                goal=goal,
                status="planning",
                mode=mode,
                target_device_id=target_device_id,
                correlation_id=cid,
                deadline_at=deadline_at,
            )
            db.add(task)
            db.commit()
            db.refresh(task)
            task_id = task.id

        # 2. Planner produces typed steps (NEVER executes tools)
        try:
            planned = task_planner.plan_task(goal=goal, explicit_steps=explicit_steps)
        except Exception as exc:
            with SessionLocal() as db:
                t = db.query(TaskRecord).filter(TaskRecord.id == task_id).first()
                if t:
                    t.status = "failed"
                    t.error_message = f"Planning failed: {exc}"
                    t.completed_at = _utcnow()
                    db.commit()
            audit_service.record_event(
                task_id=task_id,
                tool_name="planner",
                risk_tier="R0",
                scope="tasks:plan",
                decision="failed",
                caller_id=caller_id,
                summary=f"Planning failed: {exc}",
            )
            return self.get_task_detail(task_id)

        with SessionLocal() as db:
            for p in planned:
                step = TaskStepRecord(
                    task_id=task_id,
                    sequence=p.sequence,
                    action_type=p.action_type,
                    tool_name=p.tool_name,
                    arguments_json=json.dumps(p.arguments, default=str),
                    risk_tier=p.risk_tier,
                    permission_scope=p.permission_scope,
                    timeout_seconds=p.timeout_seconds,
                    preconditions_json=json.dumps(p.preconditions),
                    expected_result=p.expected_result,
                    idempotent=p.idempotent,
                    max_retries=p.max_retries,
                    attempts=0,
                    status="pending",
                )
                db.add(step)
            db.commit()

        # 3. Dry-run mode validates the plan without executing any tool
        if mode == "dry_run":
            with SessionLocal() as db:
                steps = (
                    db.query(TaskStepRecord)
                    .filter(TaskStepRecord.task_id == task_id)
                    .order_by(TaskStepRecord.sequence.asc())
                    .all()
                )
                for s in steps:
                    s.status = "skipped"
                    s.evidence_json = json.dumps({"dry_run": True, "executed": False})
                    audit_service.record_event(
                        task_id=task_id,
                        step_id=s.id,
                        tool_name=s.tool_name,
                        risk_tier=s.risk_tier,
                        scope=s.permission_scope,
                        decision="proposed",
                        caller_id=caller_id,
                        summary=f"Dry-run validated step #{s.sequence}: {s.tool_name}",
                    )
                t = db.query(TaskRecord).filter(TaskRecord.id == task_id).first()
                if t:
                    t.status = "completed"
                    t.result_summary = f"Dry-run plan validated ({len(steps)} step(s), 0 tools executed)."
                    t.completed_at = _utcnow()
                db.commit()
            return self.get_task_detail(task_id)

        return self._advance_task(task_id, caller_id=caller_id)

    def _advance_task(self, task_id: str, *, caller_id: str) -> dict[str, Any]:
        """Advances pending steps until task completes, fails, cancels, or pauses at awaiting_approval."""
        while True:
            if emergency_stop.is_active:
                self.cancel_task(task_id, caller_id=caller_id, reason=emergency_stop.reason)
                return self.get_task_detail(task_id)

            with SessionLocal() as db:
                task = db.query(TaskRecord).filter(TaskRecord.id == task_id).first()
                if not task:
                    raise TaskNotFoundError(f"Task '{task_id}' not found.")
                if task.status in ("completed", "failed", "cancelled"):
                    return self.get_task_detail(task_id)

                if task.deadline_at and _utcnow() > task.deadline_at:
                    task.status = "failed"
                    task.error_message = "Task exceeded its configured deadline."
                    task.completed_at = _utcnow()
                    db.commit()
                    return self.get_task_detail(task_id)

                next_step = (
                    db.query(TaskStepRecord)
                    .filter(
                        TaskStepRecord.task_id == task_id,
                        TaskStepRecord.status.in_(["pending", "awaiting_approval"]),
                    )
                    .order_by(TaskStepRecord.sequence.asc())
                    .first()
                )

                if next_step is None:
                    task.status = "completed"
                    task.result_summary = "All planned steps executed and verified."
                    task.completed_at = _utcnow()
                    db.commit()
                    return self.get_task_detail(task_id)

                step_id = next_step.id
                tool_name = next_step.tool_name
                arguments = json.loads(next_step.arguments_json or "{}")
                risk_tier = next_step.risk_tier
                scope = next_step.permission_scope
                expected_result = next_step.expected_result
                max_retries = next_step.max_retries
                timeout_seconds = next_step.timeout_seconds
                idempotent = bool(next_step.idempotent)
                mode = task.mode
                target_device_id = task.target_device_id

            needs_approval = self._step_requires_approval(mode, risk_tier)
            if needs_approval and not approval_service.has_valid_approval(
                task_id=task_id,
                step_id=step_id,
                tool_name=tool_name,
                arguments=arguments,
            ):
                # Pause at awaiting_approval and emit an exact-action bound proposal if not already pending
                existing = [
                    a
                    for a in approval_service.get_approvals_for_task(task_id)
                    if a["step_id"] == step_id and a["decision"] == "pending"
                ]
                if not existing:
                    approval_service.create_proposal(
                        task_id=task_id,
                        step_id=step_id,
                        tool_name=tool_name,
                        arguments=arguments,
                        risk_tier=risk_tier,
                        scope=scope,
                        summary=f"Run '{tool_name}' ({risk_tier})",
                        target_summary=redact_secrets(json.dumps(arguments, sort_keys=True, default=str)),
                        effect_summary=expected_result or f"Executes {tool_name} under scope {scope}",
                        caller_id=caller_id,
                    )
                with SessionLocal() as db:
                    t = db.query(TaskRecord).filter(TaskRecord.id == task_id).first()
                    s = db.query(TaskStepRecord).filter(TaskStepRecord.id == step_id).first()
                    if t:
                        t.status = "awaiting_approval"
                    if s:
                        s.status = "awaiting_approval"
                    db.commit()
                return self.get_task_detail(task_id)

            # Transition to running & execute bounded step with retries
            with SessionLocal() as db:
                t = db.query(TaskRecord).filter(TaskRecord.id == task_id).first()
                s = db.query(TaskStepRecord).filter(TaskStepRecord.id == step_id).first()
                if t:
                    t.status = "running"
                if s:
                    s.status = "running"
                    s.attempts = (s.attempts or 0) + 1
                    attempt_num = s.attempts
                else:
                    attempt_num = 1
                db.commit()

            output = policy_checked_executor.execute_step(
                task_id=task_id,
                step_id=step_id,
                tool_name=tool_name,
                arguments=arguments,
                requires_approval=needs_approval,
                caller_id=caller_id,
                target_device_id=target_device_id,
                timeout_seconds=timeout_seconds,
            )

            # Transition to verifying & evaluate postcondition via DecisionEngine
            with SessionLocal() as db:
                t = db.query(TaskRecord).filter(TaskRecord.id == task_id).first()
                cancelled_now = t is not None and t.status == "cancelled"
                if t and not cancelled_now:
                    t.status = "verifying"
                s = db.query(TaskStepRecord).filter(TaskStepRecord.id == step_id).first()
                if s and not cancelled_now:
                    s.status = "verifying"
                db.commit()

            evaluation = decision_engine.evaluate_step(
                execution_output=output,
                attempts=attempt_num,
                max_retries=max_retries,
                idempotent=idempotent,
                cancelled=cancelled_now,
            )

            sanitized_evidence = self._sanitize_evidence(output)

            if evaluation.action == DecisionAction.CONTINUE:
                with SessionLocal() as db:
                    s = db.query(TaskStepRecord).filter(TaskStepRecord.id == step_id).first()
                    if s:
                        s.status = "completed"
                        s.evidence_json = json.dumps(sanitized_evidence, default=str)
                        s.error_message = None
                    db.commit()
                audit_service.record_event(
                    task_id=task_id,
                    step_id=step_id,
                    tool_name=tool_name,
                    risk_tier=risk_tier,
                    scope=scope,
                    decision="verified",
                    caller_id=caller_id,
                    summary=evaluation.reason,
                )
                continue

            if evaluation.action == DecisionAction.RETRY:
                with SessionLocal() as db:
                    s = db.query(TaskStepRecord).filter(TaskStepRecord.id == step_id).first()
                    if s:
                        s.status = "pending"
                        s.error_message = evaluation.reason
                    db.commit()
                continue

            if evaluation.action == DecisionAction.STOP_CANCELLED:
                return self.get_task_detail(task_id)

            # Failed or blocked by policy
            with SessionLocal() as db:
                s = db.query(TaskStepRecord).filter(TaskStepRecord.id == step_id).first()
                t = db.query(TaskRecord).filter(TaskRecord.id == task_id).first()
                if s:
                    s.status = "failed"
                    s.evidence_json = json.dumps(sanitized_evidence, default=str)
                    s.error_message = evaluation.reason
                if t:
                    t.status = "failed"
                    t.error_message = evaluation.reason
                    t.completed_at = _utcnow()
                db.commit()
            return self.get_task_detail(task_id)

    def approve_and_resume(
        self,
        *,
        task_id: str,
        approval_id: str,
        decision: str,
        caller_id: str,
        expected_target_hash: str | None = None,
    ) -> dict[str, Any]:
        with SessionLocal() as db:
            task = db.query(TaskRecord).filter(TaskRecord.id == task_id).first()
            if not task:
                raise TaskNotFoundError(f"Task '{task_id}' not found.")
            if task.status == "cancelled":
                raise ValueError("Cannot approve a cancelled task.")

        decided = approval_service.decide_proposal(
            task_id=task_id,
            approval_id=approval_id,
            decision=decision,
            caller_id=caller_id,
            expected_target_hash=expected_target_hash,
        )

        if decided["decision"] == "denied":
            with SessionLocal() as db:
                task = db.query(TaskRecord).filter(TaskRecord.id == task_id).first()
                steps = db.query(TaskStepRecord).filter(TaskStepRecord.task_id == task_id).all()
                for s in steps:
                    if s.status in ("pending", "awaiting_approval"):
                        s.status = "cancelled"
                if task:
                    task.status = "cancelled"
                    task.error_message = f"Approval {approval_id[:8]} denied by {caller_id}."
                    task.completed_at = _utcnow()
                db.commit()
            return self.get_task_detail(task_id)

        return self._advance_task(task_id, caller_id=caller_id)

    def cancel_task(self, task_id: str, *, caller_id: str, reason: str = "Cancelled by user") -> dict[str, Any]:
        with SessionLocal() as db:
            task = db.query(TaskRecord).filter(TaskRecord.id == task_id).first()
            if not task:
                raise TaskNotFoundError(f"Task '{task_id}' not found.")
            task.status = "cancelled"
            task.error_message = redact_secrets(reason)
            task.completed_at = _utcnow()
            steps = db.query(TaskStepRecord).filter(TaskStepRecord.task_id == task_id).all()
            for s in steps:
                if s.status in ("pending", "awaiting_approval", "running", "verifying"):
                    s.status = "cancelled"
            db.commit()

        approval_service.cancel_pending_for_task(task_id, caller_id=caller_id)
        audit_service.record_event(
            task_id=task_id,
            tool_name="orchestrator",
            risk_tier="R0",
            scope="tasks:cancel",
            decision="cancelled",
            caller_id=caller_id,
            summary=f"Task cancelled: {reason}",
        )
        return self.get_task_detail(task_id)

    def trigger_emergency_stop(self, *, caller_id: str, reason: str = "Global emergency stop triggered") -> dict[str, Any]:
        emergency_stop.activate(reason)
        cancelled = 0
        with SessionLocal() as db:
            active_tasks = (
                db.query(TaskRecord)
                .filter(TaskRecord.status.in_(["created", "planning", "awaiting_approval", "running", "verifying"]))
                .all()
            )
            active_ids = [t.id for t in active_tasks]
        for tid in active_ids:
            self.cancel_task(tid, caller_id=caller_id, reason=reason)
            cancelled += 1

        audit_service.record_event(
            tool_name="emergency_stop",
            risk_tier="R0",
            scope="safety:emergency_stop",
            decision="emergency_stop",
            caller_id=caller_id,
            summary=f"Emergency stop activated; cancelled {cancelled} active task(s).",
        )
        return {
            "active": True,
            "cancelled_tasks": cancelled,
            "message": f"Emergency stop active. Cancelled {cancelled} active task(s) and blocked queued executions.",
        }

    def reset_emergency_stop(self, *, caller_id: str) -> dict[str, Any]:
        emergency_stop.reset()
        audit_service.record_event(
            tool_name="emergency_stop",
            risk_tier="R0",
            scope="safety:emergency_stop",
            decision="approved",
            caller_id=caller_id,
            summary="Emergency stop reset by authorized caller.",
        )
        return {
            "active": False,
            "cancelled_tasks": 0,
            "message": "Emergency stop cleared. Execution resumed.",
        }

    def get_task_detail(self, task_id: str) -> dict[str, Any]:
        with SessionLocal() as db:
            task = db.query(TaskRecord).filter(TaskRecord.id == task_id).first()
            if not task:
                raise TaskNotFoundError(f"Task '{task_id}' not found.")
            steps = (
                db.query(TaskStepRecord)
                .filter(TaskStepRecord.task_id == task_id)
                .order_by(TaskStepRecord.sequence.asc())
                .all()
            )
            serialized_steps = [
                {
                    "id": s.id,
                    "sequence": s.sequence,
                    "action_type": s.action_type,
                    "tool_name": s.tool_name,
                    "arguments": json.loads(s.arguments_json or "{}"),
                    "risk_tier": s.risk_tier,
                    "permission_scope": s.permission_scope,
                    "timeout_seconds": s.timeout_seconds,
                    "preconditions": json.loads(s.preconditions_json or "[]"),
                    "expected_result": s.expected_result,
                    "idempotent": bool(s.idempotent),
                    "max_retries": s.max_retries,
                    "attempts": s.attempts,
                    "status": s.status,
                    "evidence": json.loads(s.evidence_json) if s.evidence_json else None,
                    "error_message": s.error_message,
                }
                for s in steps
            ]
            task_dict = {
                "id": task.id,
                "user_id": task.user_id,
                "goal": task.goal,
                "status": task.status,
                "mode": task.mode,
                "target_device_id": task.target_device_id,
                "correlation_id": task.correlation_id,
                "deadline_at": task.deadline_at.isoformat() if task.deadline_at else None,
                "result_summary": task.result_summary,
                "error_message": task.error_message,
                "created_at": task.created_at.isoformat() if task.created_at else "",
                "updated_at": task.updated_at.isoformat() if task.updated_at else "",
                "completed_at": task.completed_at.isoformat() if task.completed_at else None,
            }

        task_dict["steps"] = serialized_steps
        task_dict["approvals"] = approval_service.get_approvals_for_task(task_id)
        task_dict["audit_events"] = audit_service.get_events_for_task(task_id)
        return task_dict

    @staticmethod
    def _sanitize_evidence(output: dict[str, Any]) -> dict[str, Any]:
        """Strips raw screenshots/secrets before storing step evidence."""
        clean = dict(output)
        if isinstance(clean.get("result"), dict):
            res_copy = dict(clean["result"])
            if "image_base64" in res_copy:
                res_copy["image_base64"] = "<REDACTED_IMAGE_DATA>"
            clean["result"] = res_copy
        return clean


task_orchestrator = TaskOrchestrator()
