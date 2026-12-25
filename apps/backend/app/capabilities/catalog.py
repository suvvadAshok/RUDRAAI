"""SQLite-persisted Capability Catalog with version uniqueness and lifecycle transitions (Sprint 1 / C1.2-C1.3)."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from app.capabilities.schemas import (
    CapabilityEffect,
    CapabilityExecutionMode,
    CapabilityKind,
    CapabilityManifest,
    CapabilityRiskTier,
    CapabilitySource,
    CapabilityStatus,
    TrustState,
)
from app.db.models.capability import CapabilityRecord
from app.db.session import SessionLocal
from app.safety.audit import audit_service


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _pk(cap_id: str, version: str) -> str:
    return f"{cap_id.strip().lower()}@{version.strip()}"


def _record_to_manifest(rec: CapabilityRecord) -> CapabilityManifest:
    return CapabilityManifest(
        id=rec.capability_id,
        kind=CapabilityKind(rec.kind),
        name=rec.name,
        description=rec.description,
        version=rec.version,
        source=CapabilitySource(**json.loads(rec.source_json or "{}")),
        input_schema=json.loads(rec.input_schema_json or "{}"),
        output_schema=json.loads(rec.output_schema_json or "{}"),
        effects=[CapabilityEffect(e) for e in json.loads(rec.effects_json or "[]")],
        required_scopes=json.loads(rec.required_scopes_json or "[]"),
        risk_tier=CapabilityRiskTier(rec.risk_tier),
        execution_mode=CapabilityExecutionMode(rec.execution_mode),
        status=CapabilityStatus(rec.status),
        trust_state=TrustState(rec.trust_state),
        triggers=json.loads(rec.triggers_json or "[]"),
        metadata=json.loads(rec.metadata_json or "{}"),
    )


class CapabilityCatalog:
    """Durable CRUD registry for all five capability types."""

    def register(
        self,
        manifest: CapabilityManifest,
        *,
        overwrite: bool = False,
        caller_id: str = "api",
    ) -> CapabilityManifest:
        key = _pk(manifest.id, manifest.version)
        with SessionLocal() as db:
            existing = db.get(CapabilityRecord, key)
            if existing is not None and not overwrite:
                raise ValueError(f"Capability '{manifest.id}' version '{manifest.version}' is already registered.")
            if existing is None:
                rec = CapabilityRecord(
                    pk=key,
                    capability_id=manifest.id,
                    version=manifest.version,
                    kind=manifest.kind.value,
                    name=manifest.name,
                    description=manifest.description,
                    source_json=manifest.source.model_dump_json(),
                    input_schema_json=json.dumps(manifest.input_schema),
                    output_schema_json=json.dumps(manifest.output_schema),
                    effects_json=json.dumps([e.value for e in manifest.effects]),
                    required_scopes_json=json.dumps(manifest.required_scopes),
                    risk_tier=manifest.risk_tier.value,
                    execution_mode=manifest.execution_mode.value,
                    status=manifest.status.value,
                    trust_state=manifest.trust_state.value,
                    triggers_json=json.dumps(manifest.triggers),
                    metadata_json=json.dumps(manifest.metadata),
                )
                db.add(rec)
            else:
                existing.kind = manifest.kind.value
                existing.name = manifest.name
                existing.description = manifest.description
                existing.source_json = manifest.source.model_dump_json()
                existing.input_schema_json = json.dumps(manifest.input_schema)
                existing.output_schema_json = json.dumps(manifest.output_schema)
                existing.effects_json = json.dumps([e.value for e in manifest.effects])
                existing.required_scopes_json = json.dumps(manifest.required_scopes)
                existing.risk_tier = manifest.risk_tier.value
                existing.execution_mode = manifest.execution_mode.value
                existing.status = manifest.status.value
                existing.trust_state = manifest.trust_state.value
                existing.triggers_json = json.dumps(manifest.triggers)
                existing.metadata_json = json.dumps(manifest.metadata)
                existing.updated_at = _utcnow()
            db.commit()

        audit_service.record_event(
            tool_name=f"capability.register:{manifest.id}",
            risk_tier="R1",
            scope="capabilities:admin",
            decision="registered",
            caller_id=caller_id,
            summary=f"Registered {manifest.kind.value} '{manifest.id}@{manifest.version}' (status={manifest.status.value}, trust={manifest.trust_state.value}).",
        )
        return manifest

    def get(self, capability_id: str, version: str | None = None) -> CapabilityManifest | None:
        clean_id = capability_id.strip().lower()
        with SessionLocal() as db:
            if version:
                rec = db.get(CapabilityRecord, _pk(clean_id, version))
                return _record_to_manifest(rec) if rec else None
            rows = (
                db.query(CapabilityRecord)
                .filter(CapabilityRecord.capability_id == clean_id)
                .order_by(CapabilityRecord.updated_at.desc())
                .all()
            )
            if not rows:
                return None
            # Prefer an enabled version if multiple versions exist
            for r in rows:
                if r.status == CapabilityStatus.ENABLED.value:
                    return _record_to_manifest(r)
            return _record_to_manifest(rows[0])

    def list_capabilities(
        self,
        *,
        kind: CapabilityKind | None = None,
        status: CapabilityStatus | None = None,
    ) -> list[CapabilityManifest]:
        with SessionLocal() as db:
            q = db.query(CapabilityRecord)
            if kind is not None:
                q = q.filter(CapabilityRecord.kind == kind.value)
            if status is not None:
                q = q.filter(CapabilityRecord.status == status.value)
            rows = q.order_by(CapabilityRecord.capability_id.asc(), CapabilityRecord.version.desc()).all()
            return [_record_to_manifest(r) for r in rows]

    def set_status(
        self,
        capability_id: str,
        *,
        status: CapabilityStatus,
        trust_state: TrustState | None = None,
        version: str | None = None,
        caller_id: str = "api",
    ) -> CapabilityManifest:
        target = self.get(capability_id, version=version)
        if target is None:
            raise KeyError(f"Capability '{capability_id}' not found.")

        if status == CapabilityStatus.ENABLED:
            effective_trust = trust_state or target.trust_state
            if effective_trust not in (TrustState.REVIEWED, TrustState.APPROVED):
                raise PermissionError(
                    f"Cannot enable unreviewed/revoked capability '{target.id}' (trust_state={effective_trust.value})."
                )

        key = _pk(target.id, target.version)
        with SessionLocal() as db:
            rec = db.get(CapabilityRecord, key)
            if rec is None:
                raise KeyError(f"Capability '{capability_id}' not found.")
            rec.status = status.value
            if trust_state is not None:
                rec.trust_state = trust_state.value
            rec.updated_at = _utcnow()
            db.commit()
            updated = _record_to_manifest(rec)

        audit_service.record_event(
            tool_name=f"capability.status:{updated.id}",
            risk_tier="R2",
            scope="capabilities:admin",
            decision=status.value,
            caller_id=caller_id,
            summary=f"Capability '{updated.id}@{updated.version}' status -> {updated.status.value}, trust -> {updated.trust_state.value}.",
        )
        return updated

    def enable(self, capability_id: str, *, version: str | None = None, caller_id: str = "api") -> CapabilityManifest:
        return self.set_status(
            capability_id,
            status=CapabilityStatus.ENABLED,
            version=version,
            caller_id=caller_id,
        )

    def disable(self, capability_id: str, *, version: str | None = None, caller_id: str = "api") -> CapabilityManifest:
        return self.set_status(
            capability_id,
            status=CapabilityStatus.DISABLED,
            version=version,
            caller_id=caller_id,
        )

    def revoke(self, capability_id: str, *, version: str | None = None, caller_id: str = "api") -> CapabilityManifest:
        return self.set_status(
            capability_id,
            status=CapabilityStatus.DISABLED,
            trust_state=TrustState.REVOKED,
            version=version,
            caller_id=caller_id,
        )

    def uninstall(self, capability_id: str, *, version: str | None = None, caller_id: str = "api") -> int:
        clean_id = capability_id.strip().lower()
        with SessionLocal() as db:
            q = db.query(CapabilityRecord).filter(CapabilityRecord.capability_id == clean_id)
            if version:
                q = q.filter(CapabilityRecord.version == version.strip())
            count = q.delete()
            db.commit()
        if count > 0:
            audit_service.record_event(
                tool_name=f"capability.uninstall:{clean_id}",
                risk_tier="R2",
                scope="capabilities:admin",
                decision="uninstalled",
                caller_id=caller_id,
                summary=f"Uninstalled {count} version(s) of capability '{clean_id}'.",
            )
        return int(count)

    def ensure_builtin_mocks(self) -> list[CapabilityManifest]:
        """Seeds the built-in mock read-only (T0) and mock external-write (T2) capabilities idempotently."""
        from app.capabilities.mock_tools import BUILTIN_MOCK_MANIFESTS

        seeded: list[CapabilityManifest] = []
        for mf in BUILTIN_MOCK_MANIFESTS:
            existing = self.get(mf.id, version=mf.version)
            if existing is None:
                seeded.append(self.register(mf, caller_id="system"))
            else:
                seeded.append(existing)
        return seeded


def manifest_to_dict(mf: CapabilityManifest) -> dict[str, Any]:
    return mf.model_dump(mode="json")


capability_catalog = CapabilityCatalog()
