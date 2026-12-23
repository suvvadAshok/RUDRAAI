"""Push-to-talk voice session manager, visible mic indicator, barge-in interruption, and text-only fallback."""
from __future__ import annotations

import threading
import time
from typing import Any

from app.safety.audit import audit_service


class VoiceSessionManager:
    """
    Governs microphone consent, visible indicator state, push-to-talk vs text-only fallback,
    and instant barge-in interruption of active TTS playback (Blueprint Section 9).
    Never permits hidden continuous recording.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._mode: str = "text_only"  # push_to_talk | wake_word | text_only
        self._mic_active: bool = False
        self._indicator_visible: bool = False
        self._consent_granted: bool = False
        self._tts_speaking: bool = False
        self._interruption_count: int = 0
        self._last_interrupt_latency_ms: float | None = None
        self._stt_latencies_ms: list[float] = []
        self._tts_latencies_ms: list[float] = []

    def configure_session(
        self,
        *,
        mode: str,
        mic_active: bool,
        consent_granted: bool,
        caller_id: str = "api",
    ) -> tuple[bool, dict[str, Any], str]:
        if mic_active and not consent_granted:
            audit_service.record_event(
                tool_name="voice_session",
                risk_tier="R2",
                scope="voice:listen",
                decision="blocked",
                caller_id=caller_id,
                summary="Blocked microphone activation without explicit consent.",
            )
            return False, {}, "Explicit user consent (consent_granted=true) is required to activate the microphone."

        if mode == "text_only":
            mic_active = False

        with self._lock:
            self._mode = mode
            self._consent_granted = bool(consent_granted)
            self._mic_active = bool(mic_active)
            # Visible indicator is ALWAYS forced on whenever mic is active
            self._indicator_visible = bool(mic_active)

        audit_service.record_event(
            tool_name="voice_session",
            risk_tier="R1" if not mic_active else "R2",
            scope="voice:session",
            decision="executed",
            caller_id=caller_id,
            summary=f"Voice session configured (mode={mode}, mic_active={mic_active}, indicator_visible={mic_active})",
        )
        return True, self.get_status(), "ok"

    def record_stt_latency(self, latency_ms: float) -> None:
        with self._lock:
            self._stt_latencies_ms.append(round(max(0.0, latency_ms), 2))
            if len(self._stt_latencies_ms) > 100:
                self._stt_latencies_ms.pop(0)

    def record_tts_latency(self, latency_ms: float) -> None:
        with self._lock:
            self._tts_latencies_ms.append(round(max(0.0, latency_ms), 2))
            if len(self._tts_latencies_ms) > 100:
                self._tts_latencies_ms.pop(0)

    def set_tts_speaking(self, speaking: bool) -> None:
        with self._lock:
            self._tts_speaking = bool(speaking)

    def interrupt(self, *, reason: str = "User barge-in", caller_id: str = "api") -> dict[str, Any]:
        """Interrupts queued/active TTS playback immediately and measures interruption latency."""
        t0 = time.perf_counter()
        cleared_items = 0
        try:
            from app.services.voice_service import voice_service

            q = getattr(voice_service, "_tts_queue", None)
            if q is not None:
                while not q.empty():
                    try:
                        q.get_nowait()
                        q.task_done()
                        cleared_items += 1
                    except Exception:
                        break
        except Exception:
            pass

        latency_ms = round((time.perf_counter() - t0) * 1000, 3)
        with self._lock:
            self._tts_speaking = False
            self._interruption_count += 1
            self._last_interrupt_latency_ms = latency_ms
            count = self._interruption_count

        audit_service.record_event(
            tool_name="voice_interrupt",
            risk_tier="R0",
            scope="voice:control",
            decision="cancelled",
            caller_id=caller_id,
            duration_ms=round(latency_ms),
            summary=f"Barge-in interrupt ({reason}); cleared {cleared_items} queued TTS item(s) in {latency_ms}ms",
        )
        return {
            "interrupted": True,
            "cleared_queue_items": cleared_items,
            "interruption_latency_ms": latency_ms,
            "interruption_count": count,
            "reason": reason,
        }

    def get_status(self) -> dict[str, Any]:
        with self._lock:
            stt_samples = list(self._stt_latencies_ms)
            tts_samples = list(self._tts_latencies_ms)
            return {
                "mode": self._mode,
                "mic_active": self._mic_active,
                "indicator_visible": self._indicator_visible,
                "consent_granted": self._consent_granted,
                "tts_speaking": self._tts_speaking,
                "text_only_fallback_available": True,
                "interruption_count": self._interruption_count,
                "last_interrupt_latency_ms": self._last_interrupt_latency_ms,
                "stt_median_ms": _median(stt_samples),
                "tts_median_ms": _median(tts_samples),
            }


def _median(vals: list[float]) -> float | None:
    if not vals:
        return None
    ordered = sorted(vals)
    mid = len(ordered) // 2
    if len(ordered) % 2 == 1:
        return ordered[mid]
    return round((ordered[mid - 1] + ordered[mid]) / 2.0, 2)


voice_session_manager = VoiceSessionManager()
