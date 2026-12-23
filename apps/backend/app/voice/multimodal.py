"""Consented multimodal screen-understanding pipeline (Phase 6 / Blueprint Section 9)."""
from __future__ import annotations

from typing import Any

from app.computer_use.observation import desktop_observer
from app.db.models.task import ObservationSessionRecord
from app.db.session import SessionLocal
from app.orchestration.task_orchestrator import task_orchestrator
from app.safety.audit import audit_service
from app.voice.telugu_english import normalize_telugu_english


class MultimodalScreenPipeline:
    """
    Implements Blueprint Section 9 screen-understanding contract:
    consented session check -> on-demand capture -> redact sensitive areas ->
    describe state -> propose bounded action (dry_run or guide only) -> audit.
    """

    def propose_from_screen(
        self,
        *,
        observation_session_id: str,
        user_prompt: str,
        mode: str = "guide",
        target_device_id: str | None = None,
        override_window_title: str | None = None,
        caller_id: str = "api",
    ) -> tuple[bool, dict[str, Any], str]:
        if mode not in ("dry_run", "guide"):
            return False, {}, "Multimodal screen proposals only allow 'dry_run' or 'guide' modes (never autonomous drive)."

        with SessionLocal() as db:
            sess = (
                db.query(ObservationSessionRecord)
                .filter(ObservationSessionRecord.id == observation_session_id)
                .first()
            )
            if sess is None or sess.status != "active" or not sess.consent_granted:
                audit_service.record_event(
                    tool_name="multimodal_screen_propose",
                    risk_tier="R2",
                    scope="screen:observe",
                    decision="blocked",
                    caller_id=caller_id,
                    summary="Blocked screen-understanding request without an active consented ObservationSession.",
                )
                return False, {}, "An active, explicitly consented ObservationSession is required before screen understanding."

        obs = desktop_observer.capture_on_demand(override_window_title=override_window_title)
        if obs.redacted:
            audit_service.record_event(
                tool_name="multimodal_screen_propose",
                risk_tier="R2",
                scope="screen:observe",
                decision="blocked",
                caller_id=caller_id,
                summary="Screen understanding paused because active window was redacted as sensitive.",
            )
            return False, {}, "Active window was redacted as sensitive (password/banking/private). No action proposed."

        norm = normalize_telugu_english(user_prompt)
        task = task_orchestrator.create_and_advance_task(
            goal=norm["normalized_text"] or user_prompt,
            mode=mode,
            target_device_id=target_device_id,
            caller_id=caller_id,
        )
        return (
            True,
            {
                "observation": obs.to_sanitized_dict(),
                "normalized_prompt": norm,
                "task": task,
            },
            "ok",
        )


multimodal_screen_pipeline = MultimodalScreenPipeline()
