"""Unified Integration Gateway — routes Gmail/Telegram/Organizer calls through kill switches, policy, and audit."""
from __future__ import annotations

import time
from typing import Any

from app.execution.executor import emergency_stop
from app.integrations.registry import TOOL_TO_INTEGRATION, integration_registry
from app.safety.audit import audit_service
from app.safety.policy import safety_policy_engine
from app.tools.registry import tool_registry


class IntegrationGateway:
    """Single policy-checked execution wrapper for built-in integration tools."""

    def invoke_builtin_tool(
        self,
        *,
        tool_name: str,
        arguments: dict[str, Any] | None = None,
        caller_id: str = "api",
        approved: bool = False,
    ) -> dict[str, Any]:
        args = arguments or {}
        if emergency_stop.is_active:
            raise PermissionError("Global emergency stop is active.")

        integ_id = TOOL_TO_INTEGRATION.get(tool_name)
        if integ_id:
            ok, _, reason = integration_registry.check_tool_allowed(tool_name)
            if not ok:
                audit_service.record_event(
                    tool_name=tool_name,
                    risk_tier="R2",
                    scope=f"{integ_id}:blocked",
                    decision="blocked",
                    caller_id=caller_id,
                    summary=reason,
                )
                raise PermissionError(reason)
            rate_ok, rate_reason = integration_registry.check_rate_limit(integ_id)
            if not rate_ok:
                raise PermissionError(rate_reason)

        decision = safety_policy_engine.evaluate_tool_call(tool_name, args, approved=approved)
        if not decision.allowed:
            audit_service.record_event(
                tool_name=tool_name,
                risk_tier=decision.risk_tier.value,
                scope=decision.scope,
                decision="blocked",
                caller_id=caller_id,
                summary=decision.reason,
            )
            raise PermissionError(decision.reason)

        t0 = time.perf_counter()
        result = tool_registry.execute_tool(tool_name, args, approved=approved)
        ms = round((time.perf_counter() - t0) * 1000)

        audit_service.record_event(
            tool_name=tool_name,
            risk_tier=decision.risk_tier.value,
            scope=decision.scope,
            decision="executed" if result.get("success") else "failed",
            caller_id=caller_id,
            duration_ms=ms,
            summary=f"IntegrationGateway executed '{tool_name}' -> success={result.get('success')}",
        )
        return result


integration_gateway = IntegrationGateway()
