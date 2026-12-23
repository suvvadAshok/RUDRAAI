"""Isolated AI Movie Reel & Content Studio Specialist (Phase 10 — strict copyright, consent & provenance guardrails)."""
from __future__ import annotations

import json
import os
import re
from typing import Any

from app.core.config import settings
from app.db.models.specialists import ContentProjectRecord
from app.db.session import SessionLocal
from app.execution.executor import emergency_stop
from app.observability.redaction import redact_secrets
from app.safety.audit import audit_service

PROVENANCE_LABEL = "AI-assisted original draft — human review & manual publishing required"

# Patterns blocked to uphold copyright, consent, and non-impersonation guardrails
_BLOCKED_CONTENT_RE = re.compile(
    r"\b("
    r"deepfake|clone\s+voice|voice\s+clone|face\s+swap|impersonate|"
    r"steal\s+footage|pirated|copyrighted\s+movie|without\s+permission|"
    r"fake\s+celebrity|unauthorized\s+likeness"
    r")\b",
    re.IGNORECASE,
)


def is_content_studio_enabled() -> bool:
    raw = os.environ.get("SPECIALIST_CONTENT_STUDIO_ENABLED", "").strip().lower()
    if raw in ("true", "1", "yes"):
        return True
    if raw in ("false", "0", "no"):
        return False
    return bool(settings.SPECIALIST_CONTENT_STUDIO_ENABLED)


class ContentStudioService:
    """
    Proposal-only storyboard & reel script generator enforcing:
    - Default-off feature flag
    - Explicit consent, original-assets-only, and no-cloning attestations
    - Blocked copyright/deepfake/impersonation screening
    - Mandatory provenance labeling and zero autonomous social publishing
    """

    @staticmethod
    def _serialize(rec: ContentProjectRecord) -> dict[str, Any]:
        try:
            storyboard = json.loads(rec.storyboard_json or "[]")
        except Exception:
            storyboard = []
        return {
            "id": rec.id,
            "title": rec.title,
            "content_format": rec.content_format,
            "language": rec.language,
            "prompt": rec.prompt,
            "consent_confirmed": bool(rec.consent_confirmed),
            "original_assets_only": bool(rec.original_assets_only),
            "no_voice_or_face_cloning": bool(rec.no_voice_or_face_cloning),
            "guardrail_status": rec.guardrail_status,
            "guardrail_notes": rec.guardrail_notes,
            "storyboard": storyboard,
            "provenance_label": rec.provenance_label,
            "auto_publish_supported": False,
            "status": rec.status,
            "created_at": rec.created_at.isoformat() if rec.created_at else "",
        }

    def create_draft(
        self,
        *,
        title: str,
        prompt: str,
        content_format: str = "reel_short",
        language: str = "en",
        consent_confirmed: bool = False,
        original_assets_only: bool = False,
        no_voice_or_face_cloning: bool = False,
        caller_id: str = "api",
    ) -> dict[str, Any]:
        if emergency_stop.is_active:
            raise PermissionError("Global emergency stop is active.")

        if not is_content_studio_enabled():
            raise PermissionError(
                "AI Content Studio specialist is disabled by default "
                "(set SPECIALIST_CONTENT_STUDIO_ENABLED=true)."
            )

        clean_title = redact_secrets(title.strip())[:160]
        clean_prompt = redact_secrets(prompt.strip())[:2000]

        missing_attestations: list[str] = []
        if not consent_confirmed:
            missing_attestations.append("consent_confirmed")
        if not original_assets_only:
            missing_attestations.append("original_assets_only")
        if not no_voice_or_face_cloning:
            missing_attestations.append("no_voice_or_face_cloning")

        if missing_attestations:
            msg = f"Content Studio requires explicit safety attestations: {', '.join(missing_attestations)}."
            audit_service.record_event(
                tool_name="specialist:content_studio:create_draft",
                risk_tier="R2",
                scope="specialists:content",
                decision="blocked",
                caller_id=caller_id,
                summary=msg,
            )
            raise PermissionError(msg)

        violation = _BLOCKED_CONTENT_RE.search(f"{clean_title} {clean_prompt}")
        if violation:
            matched = violation.group(0)
            msg = (
                f"Blocked by Content Studio copyright/consent guardrail: "
                f"disallowed term '{matched}' detected (no deepfakes, cloning, or pirated media)."
            )
            audit_service.record_event(
                tool_name="specialist:content_studio:create_draft",
                risk_tier="R2",
                scope="specialists:content",
                decision="blocked",
                caller_id=caller_id,
                summary=msg,
            )
            raise PermissionError(msg)

        lang_label = {"en": "English", "te": "Telugu", "te-en": "Telugu-English"}.get(language, "English")
        storyboard = [
            {
                "scene": 1,
                "duration_sec": 5,
                "segment": "hook",
                "visual": f"Original title card & clean kinetic typography for '{clean_title}'",
                "narration": f"[{lang_label}] Opening hook introducing: {clean_prompt[:120]}",
                "asset_source": "user_original_or_licensed_only",
            },
            {
                "scene": 2,
                "duration_sec": 15,
                "segment": "core_message",
                "visual": "Original screen recording / B-roll / licensed stock visuals (no third-party movie clips)",
                "narration": f"[{lang_label}] Core walkthrough grounded in user brief.",
                "asset_source": "user_original_or_licensed_only",
            },
            {
                "scene": 3,
                "duration_sec": 7,
                "segment": "closing_cta",
                "visual": "Summary card with clear AI-assisted provenance disclosure",
                "narration": f"[{lang_label}] Closing takeaway and human-reviewed call to action.",
                "asset_source": "user_original_or_licensed_only",
            },
        ]

        with SessionLocal() as db:
            rec = ContentProjectRecord(
                title=clean_title,
                content_format=content_format,
                language=language,
                prompt=clean_prompt,
                consent_confirmed=True,
                original_assets_only=True,
                no_voice_or_face_cloning=True,
                guardrail_status="approved_draft",
                guardrail_notes="Passed consent, original-assets, non-cloning, and copyright screening.",
                storyboard_json=json.dumps(storyboard),
                provenance_label=PROVENANCE_LABEL,
                status="draft",
            )
            db.add(rec)
            db.commit()
            db.refresh(rec)
            serialized = self._serialize(rec)

        audit_service.record_event(
            tool_name="specialist:content_studio:create_draft",
            risk_tier="R1",
            scope="specialists:content",
            decision="created_draft",
            caller_id=caller_id,
            summary=f"Created guarded Content Studio draft '{clean_title}' ({content_format}, {language}).",
        )
        return serialized

    def list_drafts(self, limit: int = 25) -> list[dict[str, Any]]:
        with SessionLocal() as db:
            rows = (
                db.query(ContentProjectRecord)
                .order_by(ContentProjectRecord.created_at.desc())
                .limit(max(1, min(limit, 100)))
                .all()
            )
            return [self._serialize(r) for r in rows]


content_studio_service = ContentStudioService()
