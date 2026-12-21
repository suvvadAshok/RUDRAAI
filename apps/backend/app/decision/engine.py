"""DecisionEngine & postcondition verifier (Phase 1 / Ticket 10)."""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any


class DecisionAction(str, Enum):
    CONTINUE = "continue"
    RETRY = "retry"
    ASK_USER = "ask_user"
    STOP_FAILED = "stop_failed"
    STOP_CANCELLED = "stop_cancelled"


@dataclass(frozen=True)
class StepEvaluation:
    action: DecisionAction
    verified: bool
    reason: str


class DecisionEngine:
    """
    Inspects step execution results and postconditions to decide whether to continue,
    retry (only if idempotent and retries remain), ask the user, or stop.
    """

    def verify_postcondition(self, execution_output: dict[str, Any]) -> tuple[bool, str]:
        if not isinstance(execution_output, dict):
            return False, "Executor returned malformed non-dict output."

        if execution_output.get("blocked"):
            return False, f"Blocked by policy: {execution_output.get('error', 'denied')}"

        if not execution_output.get("success"):
            return False, f"Execution failed: {execution_output.get('error', 'unknown error')}"

        inner = execution_output.get("result")
        if isinstance(inner, dict):
            inner_status = str(inner.get("status", "")).lower()
            if inner_status in ("error", "failed", "blocked", "timeout"):
                msg = inner.get("error") or inner.get("message") or f"Tool reported status='{inner_status}'"
                return False, str(msg)

        return True, "Postcondition verified: tool succeeded with valid evidence."

    def evaluate_step(
        self,
        *,
        execution_output: dict[str, Any],
        attempts: int,
        max_retries: int,
        idempotent: bool,
        cancelled: bool = False,
    ) -> StepEvaluation:
        if cancelled:
            return StepEvaluation(
                action=DecisionAction.STOP_CANCELLED,
                verified=False,
                reason="Task was cancelled.",
            )

        ok, reason = self.verify_postcondition(execution_output)
        if ok:
            return StepEvaluation(action=DecisionAction.CONTINUE, verified=True, reason=reason)

        if execution_output.get("requires_approval"):
            return StepEvaluation(action=DecisionAction.ASK_USER, verified=False, reason=reason)

        if idempotent and attempts <= max_retries:
            return StepEvaluation(
                action=DecisionAction.RETRY,
                verified=False,
                reason=f"Transient failure on idempotent step (attempt {attempts}/{max_retries + 1}): {reason}",
            )

        return StepEvaluation(action=DecisionAction.STOP_FAILED, verified=False, reason=reason)


decision_engine = DecisionEngine()
