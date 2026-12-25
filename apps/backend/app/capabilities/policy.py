"""Deny-by-default Capability Policy Gateway with exact-content SHA-256 approval binding (Sprint 1 / C1.5-C1.6)."""
from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from app.capabilities.catalog import capability_catalog
from app.capabilities.schemas import (
    CapabilityManifest,
    CapabilityRiskTier,
    CapabilityStatus,
    PolicyEvaluationResult,
    TrustState,
)
from app.db.models.capability import CapabilityApprovalRecord
from app.db.session import SessionLocal
from app.safety.audit import audit_service

DEFAULT_APPROVAL_TTL_SECONDS = 600


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def compute_action_hash(
    *,
    capability_id: str,
    account_id: str,
    arguments: dict[str, Any],
) -> str:
    """Deterministic SHA-256 hash binding approval to exact capability, account, and arguments/content."""
    canonical = json.dumps(
        {
            "capability_id": capability_id.strip().lower(),
            "account_id": account_id.strip(),
            "arguments": arguments or {},
        },
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _tier_to_audit_risk(tier: CapabilityRiskTier) -> str:
    return {
        CapabilityRiskTier.T0: "R0",
        CapabilityRiskTier.T1: "R1",
        CapabilityRiskTier.T2: "R2",
        CapabilityRiskTier.T3: "R3",
        CapabilityRiskTier.T4: "R3",
    }[tier]


class CapabilityPolicyGateway:
    """Backend-enforced authorization & exact-content human approval gateway."""

    def create_approval_request(
        self,
        *,
        capability_id: str,
        arguments: dict[str, Any],
        target_summary: str = "",
        actor: str = "user",
        account_id: str = "default",
        risk_tier: CapabilityRiskTier = CapabilityRiskTier.T2,
        ttl_seconds: int = DEFAULT_APPROVAL_TTL_SECONDS,
    ) -> dict[str, Any]:
        action_hash = compute_action_hash(
            capability_id=capability_id,
            account_id=account_id,
            arguments=arguments,
        )
        approval_id = f"cap_apr_{uuid.uuid4().hex[:12]}"
        expires_at = _utcnow() + timedelta(seconds=max(30, min(ttl_seconds, 3600)))

        with SessionLocal() as db:
            rec = CapabilityApprovalRecord(
                id=approval_id,
                capability_id=capability_id.strip().lower(),
                actor=actor,
                account_id=account_id,
                action_hash=action_hash,
                target_summary=(target_summary or capability_id)[:300],
                risk_tier=risk_tier.value,
                status="pending",
                expires_at=expires_at,
            )
            db.add(rec)
            db.commit()

        audit_service.record_event(
            tool_name=capability_id,
            risk_tier=_tier_to_audit_risk(risk_tier),
            scope="capabilities:approve",
            decision="approval_requested",
            caller_id=actor,
            summary=f"Created exact-content approval {approval_id} (hash={action_hash[:12]}) for {capability_id}.",
        )
        return {
            "approval_id": approval_id,
            "capability_id": capability_id.strip().lower(),
            "account_id": account_id,
            "action_hash": action_hash,
            "target_summary": (target_summary or capability_id)[:300],
            "risk_tier": risk_tier.value,
            "status": "pending",
            "expires_at": expires_at.isoformat(),
        }

    def decide_approval(
        self,
        approval_id: str,
        *,
        approve: bool,
        actor: str = "user",
    ) -> dict[str, Any]:
        with SessionLocal() as db:
            rec = db.get(CapabilityApprovalRecord, approval_id)
            if rec is None:
                raise KeyError(f"Approval '{approval_id}' not found.")
            if rec.status != "pending":
                raise ValueError(f"Approval '{approval_id}' is already '{rec.status}'.")
            if rec.expires_at < _utcnow():
                rec.status = "expired"
                db.commit()
                raise ValueError(f"Approval '{approval_id}' has expired.")
            rec.status = "approved" if approve else "rejected"
            decided_ts = _utcnow()
            rec.decided_at = decided_ts
            db.commit()
            out = {
                "approval_id": rec.id,
                "capability_id": rec.capability_id,
                "account_id": rec.account_id,
                "action_hash": rec.action_hash,
                "risk_tier": rec.risk_tier,
                "status": rec.status,
                "expires_at": rec.expires_at.isoformat(),
                "decided_at": decided_ts.isoformat(),
            }

        audit_service.record_event(
            tool_name=out["capability_id"],
            risk_tier="R2",
            scope="capabilities:approve",
            decision=out["status"],
            caller_id=actor,
            summary=f"User {out['status']} approval {approval_id} (hash={out['action_hash'][:12]}).",
        )
        return out

    def list_approvals(self, *, status: str | None = None, limit: int = 30) -> list[dict[str, Any]]:
        now = _utcnow()
        with SessionLocal() as db:
            q = db.query(CapabilityApprovalRecord)
            if status:
                q = q.filter(CapabilityApprovalRecord.status == status)
            rows = q.order_by(CapabilityApprovalRecord.created_at.desc()).limit(max(1, min(limit, 100))).all()
            out: list[dict[str, Any]] = []
            for r in rows:
                effective_status = "expired" if (r.status == "pending" and r.expires_at < now) else r.status
                out.append(
                    {
                        "approval_id": r.id,
                        "capability_id": r.capability_id,
                        "account_id": r.account_id,
                        "action_hash": r.action_hash,
                        "target_summary": r.target_summary,
                        "risk_tier": r.risk_tier,
                        "status": effective_status,
                        "expires_at": r.expires_at.isoformat(),
                        "created_at": r.created_at.isoformat(),
                    }
                )
            return out

    def evaluate(
        self,
        *,
        capability_id: str,
        arguments: dict[str, Any] | None = None,
        actor: str = "api",
        account_id: str = "default",
        granted_scopes: list[str] | None = None,
        approval_id: str | None = None,
        consume_approval: bool = False,
        manifest_override: CapabilityManifest | None = None,
    ) -> PolicyEvaluationResult:
        """Deny-by-default authorization check enforced before every capability invocation."""
        args = arguments or {}
        action_hash = compute_action_hash(
            capability_id=capability_id,
            account_id=account_id,
            arguments=args,
        )

        mf = manifest_override or capability_catalog.get(capability_id)
        if mf is None:
            res = PolicyEvaluationResult(
                allowed=False,
                reason_code="CAPABILITY_NOT_FOUND",
                reason=f"Capability '{capability_id}' is not registered (deny-by-default).",
                risk_tier=CapabilityRiskTier.T4,
                action_hash=action_hash,
            )
            audit_service.record_event(
                tool_name=capability_id,
                risk_tier="R3",
                scope="capabilities:unknown",
                decision="denied",
                caller_id=actor,
                summary=res.reason,
            )
            return res

        if mf.risk_tier == CapabilityRiskTier.T4:
            res = PolicyEvaluationResult(
                allowed=False,
                reason_code="PROHIBITED_TIER_T4",
                reason=f"Capability '{mf.id}' is classified T4 (prohibited by default).",
                risk_tier=mf.risk_tier,
                action_hash=action_hash,
            )
            audit_service.record_event(
                tool_name=mf.id,
                risk_tier="R3",
                scope=",".join(mf.required_scopes) or "capabilities:t4",
                decision="denied",
                caller_id=actor,
                summary=res.reason,
            )
            return res

        if mf.status != CapabilityStatus.ENABLED:
            res = PolicyEvaluationResult(
                allowed=False,
                reason_code="CAPABILITY_NOT_ENABLED",
                reason=f"Capability '{mf.id}' is currently '{mf.status.value}' and cannot execute.",
                risk_tier=mf.risk_tier,
                action_hash=action_hash,
            )
            audit_service.record_event(
                tool_name=mf.id,
                risk_tier=_tier_to_audit_risk(mf.risk_tier),
                scope=",".join(mf.required_scopes) or "capabilities:invoke",
                decision="denied",
                caller_id=actor,
                summary=res.reason,
            )
            return res

        if mf.trust_state not in (TrustState.REVIEWED, TrustState.APPROVED):
            res = PolicyEvaluationResult(
                allowed=False,
                reason_code="CAPABILITY_UNTRUSTED",
                reason=f"Capability '{mf.id}' trust_state is '{mf.trust_state.value}'.",
                risk_tier=mf.risk_tier,
                action_hash=action_hash,
            )
            audit_service.record_event(
                tool_name=mf.id,
                risk_tier=_tier_to_audit_risk(mf.risk_tier),
                scope=",".join(mf.required_scopes) or "capabilities:invoke",
                decision="denied",
                caller_id=actor,
                summary=res.reason,
            )
            return res

        # Scope verification (when capability declares required_scopes)
        if mf.required_scopes and granted_scopes is not None:
            missing = sorted(set(mf.required_scopes) - set(granted_scopes))
            if missing:
                res = PolicyEvaluationResult(
                    allowed=False,
                    reason_code="MISSING_SCOPES",
                    reason=f"Missing required scopes for '{mf.id}': {missing}",
                    risk_tier=mf.risk_tier,
                    action_hash=action_hash,
                )
                audit_service.record_event(
                    tool_name=mf.id,
                    risk_tier=_tier_to_audit_risk(mf.risk_tier),
                    scope=",".join(mf.required_scopes),
                    decision="denied",
                    caller_id=actor,
                    summary=res.reason,
                )
                return res

        # Exact-content approval enforcement for T2 & T3 capabilities
        if mf.risk_tier in (CapabilityRiskTier.T2, CapabilityRiskTier.T3):
            if not approval_id:
                res = PolicyEvaluationResult(
                    allowed=False,
                    reason_code="APPROVAL_REQUIRED",
                    reason=f"Capability '{mf.id}' ({mf.risk_tier.value}) requires exact-content human approval.",
                    risk_tier=mf.risk_tier,
                    requires_approval=True,
                    action_hash=action_hash,
                )
                audit_service.record_event(
                    tool_name=mf.id,
                    risk_tier=_tier_to_audit_risk(mf.risk_tier),
                    scope=",".join(mf.required_scopes) or "capabilities:write",
                    decision="approval_required",
                    caller_id=actor,
                    summary=res.reason,
                )
                return res

            with SessionLocal() as db:
                rec = db.get(CapabilityApprovalRecord, approval_id)
                if rec is None:
                    return PolicyEvaluationResult(
                        allowed=False,
                        reason_code="APPROVAL_NOT_FOUND",
                        reason=f"Approval '{approval_id}' does not exist.",
                        risk_tier=mf.risk_tier,
                        requires_approval=True,
                        action_hash=action_hash,
                    )
                if rec.status != "approved":
                    return PolicyEvaluationResult(
                        allowed=False,
                        reason_code="APPROVAL_NOT_APPROVED",
                        reason=f"Approval '{approval_id}' status is '{rec.status}', not 'approved'.",
                        risk_tier=mf.risk_tier,
                        requires_approval=True,
                        action_hash=action_hash,
                    )
                if rec.expires_at < _utcnow():
                    rec.status = "expired"
                    db.commit()
                    return PolicyEvaluationResult(
                        allowed=False,
                        reason_code="APPROVAL_EXPIRED",
                        reason=f"Approval '{approval_id}' has expired.",
                        risk_tier=mf.risk_tier,
                        requires_approval=True,
                        action_hash=action_hash,
                    )
                if rec.capability_id != mf.id or rec.account_id != account_id or rec.action_hash != action_hash:
                    return PolicyEvaluationResult(
                        allowed=False,
                        reason_code="APPROVAL_HASH_MISMATCH",
                        reason=(
                            f"Approval '{approval_id}' does not match exact capability/account/content hash "
                            "(material edit invalidates prior approval)."
                        ),
                        risk_tier=mf.risk_tier,
                        requires_approval=True,
                        action_hash=action_hash,
                    )
                if consume_approval:
                    rec.status = "consumed"
                    db.commit()

        audit_service.record_event(
            tool_name=mf.id,
            risk_tier=_tier_to_audit_risk(mf.risk_tier),
            scope=",".join(mf.required_scopes) or "capabilities:invoke",
            decision="allowed",
            caller_id=actor,
            summary=f"Authorized capability '{mf.id}' ({mf.risk_tier.value}, hash={action_hash[:12]}).",
        )
        return PolicyEvaluationResult(
            allowed=True,
            reason_code="ALLOWED",
            reason="Authorized by CapabilityPolicyGateway.",
            risk_tier=mf.risk_tier,
            requires_approval=False,
            action_hash=action_hash,
            approval_id=approval_id,
        )


capability_policy_gateway = CapabilityPolicyGateway()
