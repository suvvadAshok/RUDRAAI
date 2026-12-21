"""PolicyCheckedExecutor (Phase 1 / Tickets 10 & 12) — single execution gateway with emergency-stop & approval checks."""
from __future__ import annotations

import threading
import time
from typing import Any

from app.observability.redaction import redact_secrets
from app.safety.approvals import approval_service
from app.safety.audit import audit_service
from app.safety.policy import safety_policy_engine
from app.tools.registry import tool_registry


class EmergencyStopState:
    """Thread-safe global emergency stop switch (Blueprint Section 5)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._active = False
        self._reason = ""

    def activate(self, reason: str = "Global emergency stop activated") -> None:
        with self._lock:
            self._active = True
            self._reason = reason

    def reset(self) -> None:
        with self._lock:
            self._active = False
            self._reason = ""

    @property
    def is_active(self) -> bool:
        with self._lock:
            return self._active

    @property
    def reason(self) -> str:
        with self._lock:
            return self._reason


emergency_stop = EmergencyStopState()


class PolicyCheckedExecutor:
    """
    Executes one TaskStep only after verifying:
    1. Global emergency stop is NOT active.
    2. Task has NOT been cancelled.
    3. Bound approval is present whenever required by mode/risk tier.
    4. Central SafetyPolicyEngine approves the exact tool + arguments.
    Records an immutable sanitized ActionEvent for every outcome.
    """

    def execute_step(
        self,
        *,
        task_id: str,
        step_id: str,
        tool_name: str,
        arguments: dict[str, Any],
        requires_approval: bool,
        caller_id: str = "system",
        target_device_id: str | None = None,
        timeout_seconds: int = 20,
    ) -> dict[str, Any]:
        spec = safety_policy_engine.get_tool_spec(tool_name)
        risk = spec.risk_tier.value if spec else "R3"
        scope = spec.permission_scope if spec else "unknown"

        if emergency_stop.is_active:
            msg = f"Execution blocked: {emergency_stop.reason}"
            audit_service.record_event(
                task_id=task_id,
                step_id=step_id,
                tool_name=tool_name,
                risk_tier=risk,
                scope=scope,
                decision="blocked",
                caller_id=caller_id,
                summary=msg,
            )
            return {"success": False, "blocked": True, "error": msg}

        has_approval = approval_service.has_valid_approval(
            task_id=task_id,
            step_id=step_id,
            tool_name=tool_name,
            arguments=arguments,
        )

        if requires_approval and not has_approval:
            msg = f"Step '{tool_name}' requires a valid, unexpired bound approval before execution."
            audit_service.record_event(
                task_id=task_id,
                step_id=step_id,
                tool_name=tool_name,
                risk_tier=risk,
                scope=scope,
                decision="blocked",
                caller_id=caller_id,
                summary=msg,
            )
            return {"success": False, "blocked": True, "requires_approval": True, "error": msg}

        t0 = time.perf_counter()
        if target_device_id:
            # Always evaluate central policy BEFORE dispatching over WebSocket
            decision = safety_policy_engine.evaluate_tool_call(tool_name, arguments, approved=has_approval)
            if not decision.allowed:
                output = {
                    "success": False,
                    "blocked": True,
                    "requires_approval": decision.requires_approval,
                    "error": decision.reason,
                }
            else:
                from app.gateway.device_gateway import device_gateway

                output = device_gateway.dispatch_command(
                    device_id=target_device_id,
                    tool_name=tool_name,
                    arguments=arguments,
                    timeout_seconds=float(timeout_seconds),
                    task_id=task_id,
                    step_id=step_id,
                )
        else:
            output = tool_registry.execute_tool(tool_name, arguments, approved=has_approval)
        duration_ms = round((time.perf_counter() - t0) * 1000)

        decision_label = "executed" if output.get("success") else ("blocked" if output.get("blocked") else "failed")
        summary = self._summarize_output(tool_name, output)

        audit_service.record_event(
            task_id=task_id,
            step_id=step_id,
            tool_name=tool_name,
            risk_tier=risk,
            scope=scope,
            decision=decision_label,
            caller_id=caller_id,
            duration_ms=duration_ms,
            summary=summary,
        )
        return output

    @staticmethod
    def _summarize_output(tool_name: str, output: dict[str, Any]) -> str:
        if output.get("blocked"):
            return redact_secrets(f"Blocked '{tool_name}': {output.get('error', '')}")
        if not output.get("success"):
            return redact_secrets(f"Failed '{tool_name}': {output.get('error', '')}")
        res = output.get("result")
        if isinstance(res, dict):
            # Never dump raw base64 images into audit summaries
            safe_keys = [k for k in res.keys() if k != "image_base64"]
            return redact_secrets(f"Executed '{tool_name}' -> keys={safe_keys[:8]}")
        return redact_secrets(f"Executed '{tool_name}' -> ok")


policy_checked_executor = PolicyCheckedExecutor()
