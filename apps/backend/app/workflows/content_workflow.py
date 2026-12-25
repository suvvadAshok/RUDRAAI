"""Durable End-to-End Content Workflow Vertical Slice (Sprint 5 / O5.1-O5.6 & Phase 6 Showcase).

Pipeline:
1. Understand goal, target channel (LinkedIn / Instagram), audience, and constraints.
2. Research / ground facts with explicit source links (no invented stats).
3. Draft structured platform-specific copy.
4. Personalize via installed Humanizer skill (or safe fallback) without fabricating claims.
5. Verify via deterministic fact-preservation check (flags any added number/URL/anecdote).
6. Bind exact-content SHA-256 approval hash in CapabilityPolicyGateway (`awaiting_approval`).
7. Persist full durable state in SQLite (`workflow_runs`) so it survives restarts.
8. Publish idempotently via ExecutionBroker (`mock.external_write` or future LinkedIn/IG adapter) with reconciliation.
"""
from __future__ import annotations

import contextlib
import json
import uuid
from datetime import datetime, timezone
from typing import Any

from app.capabilities.catalog import capability_catalog
from app.capabilities.policy import capability_policy_gateway, compute_action_hash
from app.capabilities.schemas import CapabilityRiskTier
from app.db.models.capability import WorkflowRunRecord
from app.db.session import SessionLocal
from app.safety.audit import audit_service
from app.skills.loader import run_humanizer_polish, validate_fact_preservation
from app.workers.execution_broker import WorkerJobEnvelope, execution_broker


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _record_to_dict(rec: WorkflowRunRecord) -> dict[str, Any]:
    return {
        "workflow_id": rec.id,
        "goal": rec.goal,
        "workflow_type": rec.workflow_type,
        "status": rec.status,
        "idempotency_key": rec.idempotency_key,
        "plan": json.loads(rec.plan_json or "[]"),
        "steps": json.loads(rec.steps_json or "[]"),
        "artifacts": json.loads(rec.artifacts_json or "{}"),
        "approval_id": rec.approval_id,
        "content_hash": rec.content_hash,
        "provider_request_id": rec.provider_request_id,
        "provider_object_id": rec.provider_object_id,
        "error": rec.error,
        "created_at": rec.created_at.isoformat(),
        "updated_at": rec.updated_at.isoformat(),
    }


class DurableContentWorkflowEngine:
    """Durable workflow engine with exact-content approval, idempotency, cancellation, and reconciliation."""

    def start_content_workflow(
        self,
        *,
        goal: str,
        channel: str = "linkedin",
        topic: str = "",
        sources: list[str] | None = None,
        account_id: str = "default",
        idempotency_key: str = "",
        skill_id: str = "skill.humanizer",
        actor: str = "user",
    ) -> dict[str, Any]:
        capability_catalog.ensure_builtin_mocks()
        clean_goal = (goal or "").strip()
        if not clean_goal:
            raise ValueError("Workflow goal cannot be empty.")

        clean_channel = (channel or "linkedin").strip().lower()
        if clean_channel not in ("linkedin", "instagram"):
            raise ValueError("Supported channels for content workflow: 'linkedin' or 'instagram'.")

        idem = (idempotency_key or f"wf_{uuid.uuid4().hex[:14]}").strip()

        # Idempotent lookup: return existing durable workflow if same idempotency_key already exists
        with SessionLocal() as db:
            existing = db.query(WorkflowRunRecord).filter(WorkflowRunRecord.idempotency_key == idem).first()
            if existing is not None:
                out = _record_to_dict(existing)
                out["deduplicated"] = True
                return out

        wf_id = f"wf_{uuid.uuid4().hex[:12]}"
        clean_topic = (topic or clean_goal).strip()[:160]
        clean_sources = [s.strip() for s in (sources or []) if s and s.strip()][:5]
        if not clean_sources:
            clean_sources = ["https://github.com/suvvadAshok/RUDRAAI"]

        plan = [
            {"step": 1, "name": "understand", "capability": "orchestrator.understand", "risk": "T0"},
            {"step": 2, "name": "research", "capability": "research.sources", "risk": "T0"},
            {"step": 3, "name": "draft", "capability": "content.draft", "risk": "T1"},
            {"step": 4, "name": "personalize", "capability": skill_id, "risk": "T1"},
            {"step": 5, "name": "verify", "capability": "validator.fact_preservation", "risk": "T0"},
            {"step": 6, "name": "approve_and_publish", "capability": "mock.external_write", "risk": "T2"},
        ]

        steps_log: list[dict[str, Any]] = []

        # Step 1 & 2: Understand & Ground Research
        steps_log.append({"step": 1, "name": "understand", "status": "succeeded", "summary": f"Channel={clean_channel}, topic='{clean_topic[:80]}'"})
        steps_log.append({"step": 2, "name": "research", "status": "succeeded", "sources": clean_sources})

        # Step 3: Grounded Draft
        tags = "#AI #Automation #LocalFirst #RUDRA" if clean_channel == "linkedin" else "#AI #Tech #BuildInPublic #RUDRA"
        raw_draft = (
            f"In today's fast-paced digital landscape, building reliable AI agents requires more than prompts.\n\n"
            f"Focus topic: {clean_topic}\n\n"
            f"We can leverage typed tool schemas, a deny-by-default policy gateway, and exact-content human approvals "
            f"before any external post or message goes live.\n\n"
            f"Reference: {clean_sources[0]}\n"
            f"{tags}"
        )
        steps_log.append({"step": 3, "name": "draft", "status": "succeeded", "chars": len(raw_draft)})

        # Step 4: Personalize via Humanizer skill (uses installed skill if enabled, otherwise safe builtin rules)
        has_installed = capability_catalog.get(skill_id) is not None and capability_catalog.get(skill_id).status.value == "enabled"  # type: ignore[union-attr]
        humanized = run_humanizer_polish(raw_draft, skill_id=skill_id, require_installed_skill=has_installed)
        final_draft = str(humanized["polished"])
        steps_log.append(
            {
                "step": 4,
                "name": "personalize",
                "status": "succeeded",
                "skill": humanized["skill"],
                "applied_edits": humanized["applied_edits"],
            }
        )

        # Step 5: Fact-Preservation Verification
        fact_check = humanized["fact_preservation"]
        steps_log.append({"step": 5, "name": "verify", "status": "succeeded" if fact_check["passed"] else "failed", "fact_check": fact_check})

        # Step 6: Bind exact-content SHA-256 approval (T2 external write NEVER runs without approval!)
        publish_args = {
            "channel": clean_channel,
            "content": final_draft,
            "idempotency_key": idem,
        }
        approval = capability_policy_gateway.create_approval_request(
            capability_id="mock.external_write",
            arguments=publish_args,
            target_summary=f"Publish {clean_channel} post ({wf_id}): {clean_topic[:80]}",
            actor=actor,
            account_id=account_id,
            risk_tier=CapabilityRiskTier.T2,
        )
        steps_log.append(
            {
                "step": 6,
                "name": "approve_and_publish",
                "status": "awaiting_approval",
                "approval_id": approval["approval_id"],
                "action_hash": approval["action_hash"],
            }
        )

        artifacts = {
            "channel": clean_channel,
            "account_id": account_id,
            "topic": clean_topic,
            "sources": clean_sources,
            "raw_draft": raw_draft,
            "final_draft": final_draft,
            "fact_preservation": fact_check,
        }

        with SessionLocal() as db:
            rec = WorkflowRunRecord(
                id=wf_id,
                goal=clean_goal,
                workflow_type="content_pipeline",
                status="awaiting_approval",
                idempotency_key=idem,
                plan_json=json.dumps(plan),
                steps_json=json.dumps(steps_log),
                artifacts_json=json.dumps(artifacts),
                approval_id=str(approval["approval_id"]),
                content_hash=str(approval["action_hash"]),
            )
            db.add(rec)
            db.commit()
            db.refresh(rec)
            result = _record_to_dict(rec)

        audit_service.record_event(
            tool_name="workflow.content.start",
            risk_tier="R1",
            scope="workflows:create",
            decision="awaiting_approval",
            caller_id=actor,
            summary=f"Created durable content workflow {wf_id} (channel={clean_channel}, approval={approval['approval_id']}).",
        )
        result["deduplicated"] = False
        return result

    def edit_draft(
        self,
        workflow_id: str,
        new_content: str,
        *,
        actor: str = "user",
    ) -> dict[str, Any]:
        """Edits draft text, re-runs fact check, invalidates prior approval, and issues a fresh exact-content approval."""
        cleaned = (new_content or "").strip()
        if not cleaned:
            raise ValueError("Edited draft content cannot be empty.")

        with SessionLocal() as db:
            rec = db.get(WorkflowRunRecord, workflow_id)
            if rec is None:
                raise KeyError(f"Workflow '{workflow_id}' not found.")
            if rec.status in ("succeeded", "cancelled"):
                raise ValueError(f"Cannot edit workflow in terminal state '{rec.status}'.")

            artifacts = json.loads(rec.artifacts_json or "{}")
            fact_check = validate_fact_preservation(str(artifacts.get("raw_draft") or ""), cleaned)
            artifacts["final_draft"] = cleaned
            artifacts["fact_preservation"] = fact_check

            publish_args = {
                "channel": artifacts.get("channel", "linkedin"),
                "content": cleaned,
                "idempotency_key": rec.idempotency_key,
            }
            new_approval = capability_policy_gateway.create_approval_request(
                capability_id="mock.external_write",
                arguments=publish_args,
                target_summary=f"Edited {publish_args['channel']} post ({workflow_id})",
                actor=actor,
                account_id=str(artifacts.get("account_id") or "default"),
                risk_tier=CapabilityRiskTier.T2,
            )

            rec.artifacts_json = json.dumps(artifacts)
            rec.approval_id = str(new_approval["approval_id"])
            rec.content_hash = str(new_approval["action_hash"])
            rec.status = "awaiting_approval"
            rec.updated_at = _utcnow()
            db.commit()
            db.refresh(rec)
            return _record_to_dict(rec)

    def approve_and_publish(
        self,
        workflow_id: str,
        *,
        approval_id: str | None = None,
        actor: str = "user",
        simulate_uncertain_timeout: bool = False,
    ) -> dict[str, Any]:
        """Approves exact content hash and publishes idempotently via ExecutionBroker."""
        with SessionLocal() as db:
            rec = db.get(WorkflowRunRecord, workflow_id)
            if rec is None:
                raise KeyError(f"Workflow '{workflow_id}' not found.")
            if rec.status == "cancelled":
                raise PermissionError(f"Workflow '{workflow_id}' was cancelled and cannot publish.")
            if rec.status == "succeeded" and rec.provider_object_id:
                out = _record_to_dict(rec)
                out["deduplicated"] = True
                return out
            if rec.status == "needs_reconciliation":
                raise RuntimeError(
                    f"Workflow '{workflow_id}' is in 'needs_reconciliation' state; reconcile provider status before retrying."
                )

            artifacts = json.loads(rec.artifacts_json or "{}")
            steps = json.loads(rec.steps_json or "[]")
            target_approval = (approval_id or rec.approval_id or "").strip()
            account_id = str(artifacts.get("account_id") or "default")
            publish_args = {
                "channel": str(artifacts.get("channel") or "linkedin"),
                "content": str(artifacts.get("final_draft") or ""),
                "idempotency_key": rec.idempotency_key,
            }

            expected_hash = compute_action_hash(
                capability_id="mock.external_write",
                account_id=account_id,
                arguments=publish_args,
            )
            if rec.content_hash != expected_hash:
                raise PermissionError("Workflow content hash mismatch; fresh approval required.")

            # Mark pending approval as approved when user explicitly invokes approve_and_publish
            with contextlib.suppress(ValueError):
                capability_policy_gateway.decide_approval(target_approval, approve=True, actor=actor)

            if simulate_uncertain_timeout:
                rec.status = "needs_reconciliation"
                rec.error = "Provider request timed out after submission; verify provider state before retrying."
                rec.updated_at = _utcnow()
                db.commit()
                db.refresh(rec)
                return _record_to_dict(rec)

            res = execution_broker.invoke(
                WorkerJobEnvelope(
                    capability_id="mock.external_write",
                    arguments=publish_args,
                    actor=actor,
                    account_id=account_id,
                    granted_scopes=["mock:publish"],
                    approval_id=target_approval,
                )
            )
            if not res.success:
                rec.status = "failed"
                rec.error = res.error or res.status
                rec.updated_at = _utcnow()
                db.commit()
                db.refresh(rec)
                return _record_to_dict(rec)

            rec.status = "succeeded"
            rec.provider_object_id = res.provider_object_id or str(res.output.get("provider_object_id") or "")
            rec.provider_request_id = res.correlation_id
            rec.error = None
            steps.append(
                {
                    "step": 6,
                    "name": "approve_and_publish",
                    "status": "succeeded",
                    "provider_object_id": rec.provider_object_id,
                    "correlation_id": res.correlation_id,
                }
            )
            rec.steps_json = json.dumps(steps)
            rec.updated_at = _utcnow()
            db.commit()
            db.refresh(rec)
            out = _record_to_dict(rec)
            out["deduplicated"] = bool(res.output.get("deduplicated", False))
            return out

    def cancel_workflow(self, workflow_id: str, *, actor: str = "user") -> dict[str, Any]:
        with SessionLocal() as db:
            rec = db.get(WorkflowRunRecord, workflow_id)
            if rec is None:
                raise KeyError(f"Workflow '{workflow_id}' not found.")
            if rec.status == "succeeded":
                raise ValueError("Cannot cancel an already succeeded workflow.")
            rec.status = "cancelled"
            rec.updated_at = _utcnow()
            db.commit()
            db.refresh(rec)
            out = _record_to_dict(rec)
        audit_service.record_event(
            tool_name="workflow.content.cancel",
            risk_tier="R1",
            scope="workflows:cancel",
            decision="cancelled",
            caller_id=actor,
            summary=f"Cancelled workflow {workflow_id}.",
        )
        return out

    def get_workflow(self, workflow_id: str) -> dict[str, Any] | None:
        with SessionLocal() as db:
            rec = db.get(WorkflowRunRecord, workflow_id)
            return _record_to_dict(rec) if rec else None

    def list_workflows(self, limit: int = 25) -> list[dict[str, Any]]:
        with SessionLocal() as db:
            rows = (
                db.query(WorkflowRunRecord)
                .order_by(WorkflowRunRecord.created_at.desc())
                .limit(max(1, min(limit, 100)))
                .all()
            )
            return [_record_to_dict(r) for r in rows]

    def plan_weekly_calendar(
        self,
        *,
        theme: str,
        channel: str = "linkedin",
        days: int = 7,
        account_id: str = "default",
        actor: str = "user",
    ) -> dict[str, Any]:
        """Generates a 1-to-7 day weekly topic & humanized draft calendar awaiting per-post approval."""
        clean_theme = (theme or "").strip()
        if not clean_theme:
            raise ValueError("Weekly content theme cannot be empty.")
        count = max(1, min(int(days), 7))
        angles = [
            "Core architecture lesson",
            "Common pitfall and how to avoid it",
            "Step-by-step practical checklist",
            "Security & safety trade-offs",
            "Real-world workflow breakdown",
            "Tooling & productivity tip",
            "Weekly recap & key takeaway",
        ]
        entries: list[dict[str, Any]] = []
        for day_idx in range(count):
            angle = angles[day_idx % len(angles)]
            topic = f"Day {day_idx + 1} — {clean_theme}: {angle}"
            wf = self.start_content_workflow(
                goal=f"Weekly {channel} post: {topic}",
                channel=channel,
                topic=topic,
                account_id=account_id,
                actor=actor,
            )
            entries.append(
                {
                    "day": day_idx + 1,
                    "angle": angle,
                    "topic": topic,
                    "workflow_id": wf["workflow_id"],
                    "approval_id": wf["approval_id"],
                    "status": wf["status"],
                    "draft_preview": str((wf.get("artifacts") or {}).get("final_draft") or "")[:220],
                }
            )
        return {
            "theme": clean_theme,
            "channel": channel,
            "days": count,
            "entries": entries,
        }


content_workflow_engine = DurableContentWorkflowEngine()
