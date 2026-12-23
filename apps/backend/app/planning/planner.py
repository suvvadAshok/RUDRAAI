"""Pure TaskPlanner layer (Phase 1 / Ticket 10). Never executes any tool directly."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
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

    def get_project_context_hints(self, goal: str, limit: int = 3) -> list[dict[str, Any]]:
        """Retrieves grounded Memory v2 semantic context for any approved project mentioned in the goal."""
        from app.computer_use.projects import approved_project_registry
        from app.memory.project_indexer import project_memory_indexer

        low = (goal or "").lower()
        hints: list[dict[str, Any]] = []
        for proj in approved_project_registry.list_projects():
            if proj.name.lower() in low:
                hints.extend(project_memory_indexer.get_project_context(proj.name, limit=limit))
        return hints[:limit]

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

        # Flagship v1 Workflow (Blueprint Section 19 / Ticket 16):
        # Open approved project -> run predefined safe health check -> observe verified desktop state
        if "project" in lower and any(k in lower for k in ("health", "check", "verify", "open")):
            m_proj = re.search(r"project\s+['\"]?([a-zA-Z0-9_\-]+)['\"]?", goal, re.IGNORECASE)
            project_name = m_proj.group(1).lower() if m_proj else "rudra"
            m_url = re.search(r"(https?://(?:127\.0\.0\.1|localhost)(?::\d+)?/[^\s'\"]*)", goal, re.IGNORECASE)
            health_url = m_url.group(1) if m_url else ""

            steps.append(
                self._enrich_step(
                    sequence=seq,
                    action_type="open_approved_project",
                    tool_name="open_approved_project",
                    arguments={"project_name": project_name, "launch_editor": False},
                    preconditions=[f"Project '{project_name}' is listed in approved_project_registry"],
                    expected_result=f"Approved project '{project_name}' directory verified and opened",
                    idempotent=True,
                    max_retries=1,
                )
            )
            seq += 1

            if any(k in lower for k in ("health", "verify", "check")):
                steps.append(
                    self._enrich_step(
                        sequence=seq,
                        action_type="verify_project_health",
                        tool_name="verify_project_health",
                        arguments={"project_name": project_name, "health_url": health_url},
                        preconditions=["Health target is strictly localhost/127.0.0.1"],
                        expected_result=f"Health endpoint for '{project_name}' responds HTTP 2xx",
                        idempotent=True,
                        max_retries=1,
                    )
                )
                seq += 1

                steps.append(
                    self._enrich_step(
                        sequence=seq,
                        action_type="observe_desktop_state",
                        tool_name="observe_desktop_state",
                        arguments={},
                        preconditions=["On-demand observation redacts sensitive windows"],
                        expected_result="Sanitized postcondition desktop observation captured",
                        idempotent=True,
                        max_retries=0,
                    )
                )
                seq += 1
            return steps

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
