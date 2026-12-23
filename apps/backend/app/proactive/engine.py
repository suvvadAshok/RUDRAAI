"""Grounded, explainable, opt-in, quiet-hours-aware Proactive Intelligence Engine (Phase 9)."""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from typing import Any

from app.core.config import settings
from app.db.models.memory_v2 import MemoryRecord
from app.db.models.planner import ScheduleItem
from app.db.models.proactive import ProactivePreferenceRecord, ProactiveSuggestionRecord
from app.db.session import SessionLocal
from app.execution.executor import emergency_stop
from app.observability.redaction import redact_secrets
from app.safety.audit import audit_service

_HHMM_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
VALID_CATEGORIES = ("schedule", "goal", "memory_conflict")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _parse_hhmm(value: str) -> int:
    m = _HHMM_RE.match((value or "").strip())
    if not m:
        raise ValueError(f"Invalid HH:MM time '{value}'. Expected 24-hour format like '22:00' or '07:30'.")
    return int(m.group(1)) * 60 + int(m.group(2))


def is_within_quiet_hours(now_hhmm: str, quiet_start: str, quiet_end: str) -> bool:
    """Returns True if now_hhmm falls inside [quiet_start, quiet_end), handling overnight wrap-around."""
    now_m = _parse_hhmm(now_hhmm)
    start_m = _parse_hhmm(quiet_start)
    end_m = _parse_hhmm(quiet_end)
    if start_m == end_m:
        return False
    if start_m < end_m:
        return start_m <= now_m < end_m
    # Overnight window (e.g., 22:00 -> 07:00)
    return now_m >= start_m or now_m < end_m


class ProactiveIntelligenceEngine:
    """
    Produces strictly grounded, explainable, opt-in proactive suggestions with:
    - Default-off opt-in gate
    - Quiet-hours suppression
    - Per-dedupe-key cooldown and daily nudge cap (anti-spam)
    - User acknowledge / snooze / dismiss controls
    - Zero autonomous state mutations or side-effect execution
    """

    def _get_or_create_pref(self, db: Any) -> ProactivePreferenceRecord:
        pref = db.query(ProactivePreferenceRecord).filter(ProactivePreferenceRecord.id == "default").first()
        if pref is None:
            pref = ProactivePreferenceRecord(
                id="default",
                enabled=bool(settings.PROACTIVE_ENABLED),
                quiet_hours_enabled=True,
                quiet_start=settings.PROACTIVE_QUIET_START,
                quiet_end=settings.PROACTIVE_QUIET_END,
                cooldown_minutes=int(settings.PROACTIVE_COOLDOWN_MINUTES),
                max_daily_nudges=int(settings.PROACTIVE_MAX_DAILY_NUDGES),
                allowed_categories_json=json.dumps(list(VALID_CATEGORIES)),
            )
            db.add(pref)
            db.commit()
            db.refresh(pref)
        return pref

    @staticmethod
    def _serialize_pref(pref: ProactivePreferenceRecord) -> dict[str, Any]:
        try:
            cats = json.loads(pref.allowed_categories_json or "[]")
        except Exception:
            cats = list(VALID_CATEGORIES)
        return {
            "enabled": bool(pref.enabled),
            "quiet_hours_enabled": bool(pref.quiet_hours_enabled),
            "quiet_start": pref.quiet_start,
            "quiet_end": pref.quiet_end,
            "cooldown_minutes": int(pref.cooldown_minutes),
            "max_daily_nudges": int(pref.max_daily_nudges),
            "allowed_categories": [str(c) for c in cats],
            "updated_at": pref.updated_at.isoformat() if pref.updated_at else "",
        }

    @staticmethod
    def _serialize_suggestion(rec: ProactiveSuggestionRecord) -> dict[str, Any]:
        return {
            "id": rec.id,
            "dedupe_key": rec.dedupe_key,
            "category": rec.category,
            "title": rec.title,
            "message": rec.message,
            "explanation": rec.explanation,
            "source_type": rec.source_type,
            "source_id": rec.source_id,
            "confidence": float(rec.confidence),
            "suggested_action": rec.suggested_action,
            "status": rec.status,
            "snooze_until": rec.snooze_until.isoformat() if rec.snooze_until else None,
            "created_at": rec.created_at.isoformat() if rec.created_at else "",
            "updated_at": rec.updated_at.isoformat() if rec.updated_at else "",
        }

    def get_preferences(self) -> dict[str, Any]:
        with SessionLocal() as db:
            pref = self._get_or_create_pref(db)
            return self._serialize_pref(pref)

    def update_preferences(
        self,
        *,
        enabled: bool | None = None,
        quiet_hours_enabled: bool | None = None,
        quiet_start: str | None = None,
        quiet_end: str | None = None,
        cooldown_minutes: int | None = None,
        max_daily_nudges: int | None = None,
        allowed_categories: list[str] | None = None,
        caller_id: str = "api",
    ) -> dict[str, Any]:
        if quiet_start is not None:
            _parse_hhmm(quiet_start)
        if quiet_end is not None:
            _parse_hhmm(quiet_end)
        if allowed_categories is not None:
            invalid = [c for c in allowed_categories if c not in VALID_CATEGORIES]
            if invalid:
                raise ValueError(f"Unsupported proactive categories: {invalid}. Allowed: {list(VALID_CATEGORIES)}")

        with SessionLocal() as db:
            pref = self._get_or_create_pref(db)
            if enabled is not None:
                pref.enabled = bool(enabled)
            if quiet_hours_enabled is not None:
                pref.quiet_hours_enabled = bool(quiet_hours_enabled)
            if quiet_start is not None:
                pref.quiet_start = quiet_start.strip()
            if quiet_end is not None:
                pref.quiet_end = quiet_end.strip()
            if cooldown_minutes is not None:
                pref.cooldown_minutes = max(1, min(int(cooldown_minutes), 1440))
            if max_daily_nudges is not None:
                pref.max_daily_nudges = max(1, min(int(max_daily_nudges), 50))
            if allowed_categories is not None:
                pref.allowed_categories_json = json.dumps(sorted(set(allowed_categories)))
            pref.updated_at = _utcnow()
            db.commit()
            db.refresh(pref)
            serialized = self._serialize_pref(pref)

        audit_service.record_event(
            tool_name="proactive:preferences_update",
            risk_tier="R1",
            scope="proactive:write",
            decision="updated",
            caller_id=caller_id,
            summary=(
                f"Proactive preferences updated: enabled={serialized['enabled']}, "
                f"quiet={serialized['quiet_start']}-{serialized['quiet_end']}, "
                f"cooldown={serialized['cooldown_minutes']}m, cap={serialized['max_daily_nudges']}/day."
            ),
        )
        return serialized

    def evaluate_suggestions(
        self,
        *,
        now_hhmm: str | None = None,
        date_str: str | None = None,
        caller_id: str = "api",
    ) -> dict[str, Any]:
        now = _utcnow()
        eval_hhmm = now_hhmm.strip() if now_hhmm else now.strftime("%H:%M")
        _parse_hhmm(eval_hhmm)
        target_date = date_str.strip() if date_str else now.strftime("%Y-%m-%d")

        if emergency_stop.is_active:
            return {
                "evaluated_at": now.isoformat(),
                "eval_time": eval_hhmm,
                "suppressed_reason": "emergency_stop",
                "generated_count": 0,
                "generated": [],
            }

        with SessionLocal() as db:
            pref = self._get_or_create_pref(db)
            pref_data = self._serialize_pref(pref)

            if not pref.enabled:
                return {
                    "evaluated_at": now.isoformat(),
                    "eval_time": eval_hhmm,
                    "suppressed_reason": "opt_in_disabled",
                    "generated_count": 0,
                    "generated": [],
                }

            if pref.quiet_hours_enabled and is_within_quiet_hours(eval_hhmm, pref.quiet_start, pref.quiet_end):
                return {
                    "evaluated_at": now.isoformat(),
                    "eval_time": eval_hhmm,
                    "suppressed_reason": "quiet_hours",
                    "generated_count": 0,
                    "generated": [],
                }

            day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
            today_count = (
                db.query(ProactiveSuggestionRecord)
                .filter(ProactiveSuggestionRecord.created_at >= day_start)
                .count()
            )
            remaining_cap = max(0, int(pref.max_daily_nudges) - int(today_count))
            if remaining_cap <= 0:
                return {
                    "evaluated_at": now.isoformat(),
                    "eval_time": eval_hhmm,
                    "suppressed_reason": "daily_cap_reached",
                    "generated_count": 0,
                    "generated": [],
                }

            allowed_cats = set(pref_data["allowed_categories"])
            candidates: list[dict[str, Any]] = []

            # Source 1: Pending schedule items for target_date
            if "schedule" in allowed_cats:
                schedule_rows = (
                    db.query(ScheduleItem)
                    .filter(ScheduleItem.date_str == target_date, ScheduleItem.status == "pending")
                    .all()
                )
                for item in schedule_rows:
                    item_id = str(item.id)
                    title = redact_secrets(str(item.title))
                    sched_time = str(item.scheduled_time or "today")
                    prio = str(item.priority or "medium")
                    candidates.append(
                        {
                            "dedupe_key": f"schedule:{item_id}",
                            "category": "schedule",
                            "title": f"Upcoming task: {title}",
                            "message": f"You have a pending {prio}-priority task '{title}' scheduled for {sched_time}.",
                            "explanation": (
                                f"Grounded in pending Organizer schedule item '{title}' "
                                f"(id={item_id}, date={target_date}, priority={prio})."
                            ),
                            "source_type": "schedule_item",
                            "source_id": item_id,
                            "confidence": 1.0,
                            "suggested_action": f"Review or mark schedule item '{title}' as completed when done.",
                        }
                    )

            # Source 2: Verified active Memory v2 goals
            if "goal" in allowed_cats:
                goal_rows = (
                    db.query(MemoryRecord)
                    .filter(
                        MemoryRecord.memory_type == "goal",
                        MemoryRecord.status == "active",
                        MemoryRecord.verified_by_user.is_(True),
                    )
                    .order_by(MemoryRecord.updated_at.desc())
                    .all()
                )
                for goal in goal_rows:
                    safe_val = redact_secrets(goal.value)
                    candidates.append(
                        {
                            "dedupe_key": f"memory_goal:{goal.id}",
                            "category": "goal",
                            "title": f"Goal check-in: {goal.key}",
                            "message": f"Checking in on your active goal ({goal.key}): {safe_val}",
                            "explanation": (
                                f"Grounded in user-verified Memory v2 goal '{goal.key}' "
                                f"(id={goal.id}, source={goal.source}, confidence={goal.confidence:.2f})."
                            ),
                            "source_type": "memory_v2_goal",
                            "source_id": goal.id,
                            "confidence": float(goal.confidence),
                            "suggested_action": "Open a guided task or update progress on this goal.",
                        }
                    )

            # Source 3: Unresolved Memory v2 conflicts awaiting user review
            if "memory_conflict" in allowed_cats:
                conflict_rows = (
                    db.query(MemoryRecord)
                    .filter(MemoryRecord.status == "uncertain")
                    .order_by(MemoryRecord.created_at.desc())
                    .all()
                )
                for rec in conflict_rows:
                    candidates.append(
                        {
                            "dedupe_key": f"memory_conflict:{rec.id}",
                            "category": "memory_conflict",
                            "title": f"Memory conflict needs review: {rec.key}",
                            "message": f"An inferred memory for '{rec.key}' conflicted with an existing record and is paused.",
                            "explanation": (
                                f"Grounded in uncertain Memory v2 record id={rec.id} "
                                f"(origin={rec.origin_type}, source={rec.source}) awaiting user verification."
                            ),
                            "source_type": "memory_v2_conflict",
                            "source_id": rec.id,
                            "confidence": float(rec.confidence),
                            "suggested_action": "Inspect /api/v2/memory/conflicts to verify or delete.",
                        }
                    )

            cooldown_cutoff = now - timedelta(minutes=int(pref.cooldown_minutes))
            created_views: list[dict[str, Any]] = []

            for cand in candidates:
                if len(created_views) >= remaining_cap:
                    break
                existing = (
                    db.query(ProactiveSuggestionRecord)
                    .filter(ProactiveSuggestionRecord.dedupe_key == cand["dedupe_key"])
                    .order_by(ProactiveSuggestionRecord.created_at.desc())
                    .first()
                )
                if existing is not None:
                    # Permanently muted if dismissed
                    if existing.status == "dismissed":
                        continue
                    # Active snooze window
                    if existing.status == "snoozed" and existing.snooze_until and existing.snooze_until > now:
                        continue
                    # Anti-spam cooldown window
                    if existing.created_at and existing.created_at >= cooldown_cutoff:
                        continue

                row = ProactiveSuggestionRecord(
                    dedupe_key=cand["dedupe_key"],
                    category=cand["category"],
                    title=cand["title"],
                    message=cand["message"],
                    explanation=cand["explanation"],
                    source_type=cand["source_type"],
                    source_id=cand["source_id"],
                    confidence=cand["confidence"],
                    suggested_action=cand["suggested_action"],
                    status="pending",
                )
                db.add(row)
                db.commit()
                db.refresh(row)
                created_views.append(self._serialize_suggestion(row))

        if created_views:
            audit_service.record_event(
                tool_name="proactive:evaluate",
                risk_tier="R0",
                scope="proactive:evaluate",
                decision="generated",
                caller_id=caller_id,
                summary=f"Generated {len(created_views)} grounded proactive suggestion(s) at {eval_hhmm}.",
            )

        return {
            "evaluated_at": now.isoformat(),
            "eval_time": eval_hhmm,
            "suppressed_reason": None,
            "generated_count": len(created_views),
            "generated": created_views,
        }

    def list_suggestions(self, *, status: str | None = None, limit: int = 25) -> list[dict[str, Any]]:
        with SessionLocal() as db:
            q = db.query(ProactiveSuggestionRecord)
            if status:
                q = q.filter(ProactiveSuggestionRecord.status == status)
            rows = (
                q.order_by(ProactiveSuggestionRecord.created_at.desc())
                .limit(max(1, min(limit, 100)))
                .all()
            )
            return [self._serialize_suggestion(r) for r in rows]

    def respond_to_suggestion(
        self,
        suggestion_id: str,
        *,
        action: str,
        snooze_minutes: int = 60,
        caller_id: str = "api",
    ) -> dict[str, Any]:
        if action not in ("acknowledge", "snooze", "dismiss"):
            raise ValueError("action must be one of: acknowledge, snooze, dismiss")

        now = _utcnow()
        with SessionLocal() as db:
            rec = db.query(ProactiveSuggestionRecord).filter(ProactiveSuggestionRecord.id == suggestion_id).first()
            if rec is None:
                raise KeyError(f"Proactive suggestion '{suggestion_id}' not found.")

            if action == "acknowledge":
                rec.status = "acknowledged"
                rec.snooze_until = None
            elif action == "snooze":
                rec.status = "snoozed"
                rec.snooze_until = now + timedelta(minutes=max(5, min(int(snooze_minutes), 1440)))
            else:
                rec.status = "dismissed"
                rec.snooze_until = None

            rec.updated_at = now
            db.commit()
            db.refresh(rec)
            serialized = self._serialize_suggestion(rec)

        audit_service.record_event(
            tool_name=f"proactive:{action}",
            risk_tier="R1",
            scope="proactive:write",
            decision=rec.status,
            caller_id=caller_id,
            summary=f"User set proactive suggestion '{suggestion_id}' ({rec.dedupe_key}) to '{rec.status}'.",
        )
        return serialized


proactive_engine = ProactiveIntelligenceEngine()
