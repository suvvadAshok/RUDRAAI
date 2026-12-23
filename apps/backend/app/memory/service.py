"""Governed Personal Memory v2 Service (Phase 5 / Ticket 17 — Blueprint Section 7)."""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from typing import Any

from app.db.models.memory_v2 import MemoryRecord
from app.db.session import SessionLocal
from app.observability.redaction import redact_secrets
from app.safety.audit import audit_service

TOKEN_RE = re.compile(r"[a-zA-Z0-9_\u0C00-\u0C7F]+")

RETENTION_DAYS: dict[str, int | None] = {
    "permanent": None,
    "90d": 90,
    "30d": 30,
    "session": 1,
}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _compute_expiry(retention_policy: str) -> datetime | None:
    days = RETENTION_DAYS.get(retention_policy)
    if days is None:
        return None
    return _utcnow() + timedelta(days=days)


def _tokenize(text: str) -> set[str]:
    return {tok.lower() for tok in TOKEN_RE.findall(text or "") if len(tok) >= 2}


class MemoryV2Service:
    """
    Typed durable memory store backed by SQLite (with optional ChromaDB sync).
    Enforces:
    - Separation of user_stated facts vs model_inferred / device_observation / task_outcome
    - Provenance metadata (source, confidence, retention_policy, version, timestamps)
    - Conflict protection (model inference never silently overwrites user-stated facts)
    - Explicit user controls: inspect, correct, resolve conflicts, export, delete
    """

    def create_memory(
        self,
        *,
        memory_type: str,
        key: str,
        value: str,
        origin_type: str = "user_stated",
        source: str = "user:direct",
        confidence: float = 1.0,
        retention_policy: str = "permanent",
        verified_by_user: bool | None = None,
        task_id: str | None = None,
        tags: list[str] | None = None,
        caller_id: str = "api",
    ) -> dict[str, Any]:
        clean_key = key.strip()
        clean_val = redact_secrets(value.strip())
        clean_source = redact_secrets(source.strip()) or "user:direct"
        verified = (origin_type == "user_stated") if verified_by_user is None else bool(verified_by_user)
        expires_at = _compute_expiry(retention_policy)
        clean_tags = [t.strip().lower() for t in (tags or []) if t and t.strip()]

        with SessionLocal() as db:
            existing = (
                db.query(MemoryRecord)
                .filter(
                    MemoryRecord.memory_type == memory_type,
                    MemoryRecord.key == clean_key,
                    MemoryRecord.status == "active",
                )
                .order_by(MemoryRecord.version.desc())
                .first()
            )

            status = "active"
            version = 1
            conflict_with_id: str | None = None

            if existing is not None:
                if existing.value.strip().lower() == clean_val.lower():
                    # Idempotent refresh
                    existing.confidence = max(existing.confidence, float(confidence))
                    existing.updated_at = _utcnow()
                    if verified:
                        existing.verified_by_user = True
                    db.commit()
                    db.refresh(existing)
                    return self._serialize(existing)

                # Value differs -> enforce fact-vs-inference protection
                if (existing.verified_by_user or existing.origin_type == "user_stated") and origin_type != "user_stated":
                    status = "uncertain"
                    conflict_with_id = existing.id
                    verified = False
                else:
                    existing.status = "superseded"
                    version = existing.version + 1

            rec = MemoryRecord(
                memory_type=memory_type,
                key=clean_key,
                value=clean_val,
                origin_type=origin_type,
                source=clean_source,
                confidence=float(confidence),
                retention_policy=retention_policy,
                expires_at=expires_at,
                verified_by_user=verified,
                version=version,
                status=status,
                conflict_with_id=conflict_with_id,
                task_id=task_id,
                tags_json=json.dumps(clean_tags),
            )
            db.add(rec)
            db.commit()
            db.refresh(rec)
            serialized = self._serialize(rec)

        audit_service.record_event(
            task_id=task_id,
            tool_name="memory_v2_create",
            risk_tier="R1",
            scope="memory:write",
            decision="executed",
            caller_id=caller_id,
            summary=(
                f"Stored {memory_type}/{clean_key} (origin={origin_type}, status={status}, "
                f"v={version}, source={clean_source})"
            ),
        )
        return serialized

    def list_memories(
        self,
        *,
        memory_type: str | None = None,
        origin_type: str | None = None,
        status: str | None = None,
        include_uncertain: bool = True,
        include_expired: bool = False,
    ) -> list[dict[str, Any]]:
        now = _utcnow()
        with SessionLocal() as db:
            q = db.query(MemoryRecord)
            if memory_type:
                q = q.filter(MemoryRecord.memory_type == memory_type)
            if origin_type:
                q = q.filter(MemoryRecord.origin_type == origin_type)
            if status:
                q = q.filter(MemoryRecord.status == status)
            else:
                allowed_statuses = ["active", "uncertain"] if include_uncertain else ["active"]
                q = q.filter(MemoryRecord.status.in_(allowed_statuses))
            rows = q.order_by(MemoryRecord.updated_at.desc()).all()
            out = []
            for r in rows:
                if not include_expired and r.expires_at is not None and r.expires_at <= now:
                    continue
                out.append(self._serialize(r))
            return out

    def list_conflicts(self) -> list[dict[str, Any]]:
        with SessionLocal() as db:
            rows = (
                db.query(MemoryRecord)
                .filter(MemoryRecord.status == "uncertain")
                .order_by(MemoryRecord.created_at.desc())
                .all()
            )
            return [self._serialize(r) for r in rows]

    def get_memory(self, memory_id: str) -> dict[str, Any] | None:
        with SessionLocal() as db:
            rec = db.query(MemoryRecord).filter(MemoryRecord.id == memory_id).first()
            return self._serialize(rec) if rec is not None else None

    def update_memory(
        self,
        memory_id: str,
        *,
        value: str | None = None,
        confidence: float | None = None,
        retention_policy: str | None = None,
        verified_by_user: bool | None = None,
        status: str | None = None,
        source: str | None = None,
        tags: list[str] | None = None,
        resolve_conflict: bool = False,
        caller_id: str = "api",
    ) -> dict[str, Any] | None:
        with SessionLocal() as db:
            rec = db.query(MemoryRecord).filter(MemoryRecord.id == memory_id).first()
            if rec is None:
                return None

            if value is not None:
                rec.value = redact_secrets(value.strip())
            if confidence is not None:
                rec.confidence = float(confidence)
            if retention_policy is not None:
                rec.retention_policy = retention_policy
                rec.expires_at = _compute_expiry(retention_policy)
            if verified_by_user is not None:
                rec.verified_by_user = bool(verified_by_user)
            if source is not None:
                rec.source = redact_secrets(source.strip())
            if tags is not None:
                rec.tags_json = json.dumps([t.strip().lower() for t in tags if t and t.strip()])
            if status is not None:
                rec.status = status

            if resolve_conflict:
                if rec.conflict_with_id:
                    other = db.query(MemoryRecord).filter(MemoryRecord.id == rec.conflict_with_id).first()
                    if other is not None:
                        other.status = "superseded"
                rec.conflict_with_id = None
                rec.status = "active"
                rec.verified_by_user = True

            rec.version = rec.version + 1
            rec.updated_at = _utcnow()
            db.commit()
            db.refresh(rec)
            serialized = self._serialize(rec)

        audit_service.record_event(
            tool_name="memory_v2_update",
            risk_tier="R1",
            scope="memory:write",
            decision="executed",
            caller_id=caller_id,
            summary=f"Updated memory {memory_id[:8]} to v{serialized['version']} (status={serialized['status']})",
        )
        return serialized

    def delete_memory(self, memory_id: str, *, caller_id: str = "api") -> bool:
        with SessionLocal() as db:
            rec = db.query(MemoryRecord).filter(MemoryRecord.id == memory_id).first()
            if rec is None:
                return False
            summary = f"Deleted memory {memory_id[:8]} ({rec.memory_type}/{rec.key})"
            db.delete(rec)
            db.commit()

        audit_service.record_event(
            tool_name="memory_v2_delete",
            risk_tier="R2",
            scope="memory:delete",
            decision="executed",
            caller_id=caller_id,
            summary=summary,
        )
        return True

    def export_memories(self, *, caller_id: str = "api") -> dict[str, Any]:
        items = self.list_memories(include_uncertain=True, include_expired=False)
        audit_service.record_event(
            tool_name="memory_v2_export",
            risk_tier="R0",
            scope="memory:read",
            decision="executed",
            caller_id=caller_id,
            summary=f"Exported {len(items)} durable memory record(s)",
        )
        return {
            "exported_at": _utcnow().isoformat(),
            "count": len(items),
            "items": items,
        }

    def search_memories(
        self,
        *,
        query: str,
        memory_types: list[str] | None = None,
        limit: int = 5,
        include_uncertain: bool = False,
        require_verified_procedural: bool = True,
    ) -> dict[str, Any]:
        now = _utcnow()
        q_clean = query.strip().lower()
        q_tokens = _tokenize(q_clean)

        with SessionLocal() as db:
            q = db.query(MemoryRecord)
            allowed_statuses = ["active", "uncertain"] if include_uncertain else ["active"]
            q = q.filter(MemoryRecord.status.in_(allowed_statuses))
            if memory_types:
                q = q.filter(MemoryRecord.memory_type.in_(memory_types))
            candidates = q.all()

        scored: list[tuple[float, str, dict[str, Any]]] = []
        for rec in candidates:
            if rec.expires_at is not None and rec.expires_at <= now:
                continue
            if require_verified_procedural and rec.memory_type == "procedural" and not rec.verified_by_user:
                continue

            tags = json.loads(rec.tags_json or "[]")
            key_text = rec.key.replace("_", " ").lower()
            val_text = rec.value.lower()
            tags_text = " ".join(tags)
            doc_tokens = _tokenize(f"{rec.memory_type} {key_text} {val_text} {tags_text}")

            overlap = q_tokens & doc_tokens
            if not overlap and q_clean not in key_text and q_clean not in val_text:
                continue

            reasons: list[str] = []
            score = 0.0

            if q_tokens:
                lexical = len(overlap) / len(q_tokens)
                score += lexical * 0.65
                reasons.append(f"token_overlap={sorted(overlap)[:5]}")

            if q_clean in key_text:
                score += 0.25
                reasons.append("key_match")
            elif q_clean in val_text:
                score += 0.15
                reasons.append("phrase_match")

            # Provenance & trust weighting (user-stated verified facts rank above unverified inference)
            if rec.verified_by_user:
                score += 0.12
                reasons.append("verified_by_user")
            if rec.origin_type == "user_stated":
                score += 0.08
                reasons.append("user_stated")
            if rec.status == "uncertain":
                score *= 0.6
                reasons.append("uncertain_conflict")

            score *= max(0.2, min(1.0, float(rec.confidence)))
            scored.append((round(min(score, 1.0), 4), ", ".join(reasons), self._serialize(rec)))

        scored.sort(key=lambda item: (item[0], item[2]["verified_by_user"], item[2]["version"]), reverse=True)
        top_hits = [
            {"record": rec_dict, "score": sc, "match_reason": reason}
            for sc, reason, rec_dict in scored[:limit]
        ]
        return {
            "query": query,
            "count": len(top_hits),
            "hits": top_hits,
        }

    @staticmethod
    def _serialize(r: MemoryRecord) -> dict[str, Any]:
        return {
            "id": r.id,
            "memory_type": r.memory_type,
            "key": r.key,
            "value": r.value,
            "origin_type": r.origin_type,
            "source": r.source,
            "confidence": float(r.confidence),
            "retention_policy": r.retention_policy,
            "expires_at": r.expires_at.isoformat() if r.expires_at is not None else None,
            "verified_by_user": bool(r.verified_by_user),
            "version": int(r.version),
            "status": r.status,
            "conflict_with_id": r.conflict_with_id,
            "task_id": r.task_id,
            "tags": json.loads(r.tags_json or "[]"),
            "created_at": r.created_at.isoformat(),
            "updated_at": r.updated_at.isoformat(),
        }


memory_v2_service = MemoryV2Service()
