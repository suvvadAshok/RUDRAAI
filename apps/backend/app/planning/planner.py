"""Pure TaskPlanner layer (Phase 1 / Ticket 10). Never executes any tool directly."""
from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Any

from app.safety.policy import RiskTier, safety_policy_engine
from app.schemas.v2 import ExplicitStepSpec
from app.tools.registry import tool_registry


@dataclass
class PlannedStep:
    sequence: int
    action_type: str
    tool_name: str
    arguments: dict[str, Any]
    risk_tier: str
    permission_scope: str
    timeout_seconds: int
    preconditions: list[str] = field(default_factory=list)
    expected_result: str = "Tool returns success"
    idempotent: bool = True
    max_retries: int = 1


class TaskPlanner:
    """
    Converts a user goal (or caller-supplied step specs) into typed, policy-annotated PlannedSteps.
    Hard architectural rule (Blueprint Section 3.2): Planner NEVER executes tools directly.
    """

    def plan_task(
        self,
        *,
        goal: str,
        explicit_steps: list[ExplicitStepSpec] | None = None,
    ) -> list[PlannedStep]:
        if explicit_steps:
            return self._build_from_explicit(explicit_steps)
        return self._plan_from_goal(goal)

    def _enrich_step(
        self,
        *,
        sequence: int,
        action_type: str,
        tool_name: str,
        arguments: dict[str, Any],
        expected_result: str,
        preconditions: list[str] | None = None,
        idempotent: bool = True,
        max_retries: int = 1,
        timeout_seconds: int | None = None,
    ) -> PlannedStep:
        if tool_registry.get_tool(tool_name) is None:
            raise ValueError(f"Unknown tool in plan: '{tool_name}'")

        spec = safety_policy_engine.get_tool_spec(tool_name)
        risk = spec.risk_tier.value if spec else RiskTier.R3.value
        scope = spec.permission_scope if spec else "unknown"
        timeout = timeout_seconds if timeout_seconds is not None else (spec.timeout_seconds if spec else 20)

        return PlannedStep(
            sequence=sequence,
            action_type=action_type,
            tool_name=tool_name,
            arguments=arguments,
            risk_tier=risk,
            permission_scope=scope,
            timeout_seconds=timeout,
            preconditions=list(preconditions or []),
            expected_result=expected_result,
            idempotent=idempotent,
            max_retries=max_retries,
        )

    def _build_from_explicit(self, specs: list[ExplicitStepSpec]) -> list[PlannedStep]:
        steps: list[PlannedStep] = []
        for idx, s in enumerate(specs, start=1):
            steps.append(
                self._enrich_step(
                    sequence=idx,
                    action_type=s.action_type,
                    tool_name=s.tool_name,
                    arguments=dict(s.arguments),
                    expected_result=s.expected_result,
                    preconditions=s.preconditions,
                    idempotent=s.idempotent,
                    max_retries=s.max_retries,
                    timeout_seconds=s.timeout_seconds,
                )
            )
        return steps

    def _plan_from_goal(self, goal: str) -> list[PlannedStep]:
        lower = goal.lower().strip()
        steps: list[PlannedStep] = []
        seq = 1

        # Deterministic safe multi-step plans for known core workflows
        if any(k in lower for k in ("system status", "health check", "laptop status", "battery", "vitals")):
            steps.append(
                self._enrich_step(
                    sequence=seq,
                    action_type="device_status",
                    tool_name="get_system_status",
                    arguments={},
                    expected_result="Returns OS, CPU, RAM, and disk metrics",
                    idempotent=True,
                )
            )
            seq += 1

        if any(k in lower for k in ("running apps", "list apps", "open apps")):
            steps.append(
                self._enrich_step(
                    sequence=seq,
                    action_type="list_applications",
                    tool_name="list_running_applications",
                    arguments={},
                    expected_result="Returns list of running desktop applications",
                    idempotent=True,
                )
            )
            seq += 1

        m_search = re.search(r"(?:search|find)\s+(?:files?\s+(?:for|named)\s+)?['\"]?([a-zA-Z0-9_.\-]+)['\"]?", goal, re.IGNORECASE)
        if m_search and any(k in lower for k in ("file", "search", "find")):
            steps.append(
                self._enrich_step(
                    sequence=seq,
                    action_type="filesystem_search",
                    tool_name="search_files",
                    arguments={"query": m_search.group(1)},
                    expected_result=f"Returns matching approved files for '{m_search.group(1)}'",
                    idempotent=True,
                )
            )
            seq += 1

        m_open = re.search(r"\bopen\s+(notepad|calculator|calc|chrome|edge|vscode|code|explorer)\b", lower)
        if m_open:
            app_name = m_open.group(1)
            steps.append(
                self._enrich_step(
                    sequence=seq,
                    action_type="open_application",
                    tool_name="open_application",
                    arguments={"app_name": app_name},
                    expected_result=f"Launches '{app_name}' successfully",
                    idempotent=False,
                    max_retries=0,
                )
            )
            seq += 1

        if not steps:
            # Safe read-only diagnostic fallback step when goal doesn't match a deterministic template
            steps.append(
                self._enrich_step(
                    sequence=1,
                    action_type="device_status",
                    tool_name="get_system_status",
                    arguments={},
                    expected_result="Baseline device telemetry collected",
                    idempotent=True,
                )
            )

        return steps


task_planner = TaskPlanner()
