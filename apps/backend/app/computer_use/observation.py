"""On-demand desktop observation with accessibility-first targeting, privacy redaction, and staleness checks."""
from __future__ import annotations

import ctypes
import os
import re
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

SENSITIVE_WINDOW_RE = re.compile(
    r"(1password|bitwarden|keepass|lastpass|keychain|incognito|inprivate|\.env\b|password|bank|credential|secret)",
    re.IGNORECASE,
)

OBSERVATION_MAX_AGE_SECONDS = 10.0


@dataclass(frozen=True)
class AccessibilityElement:
    element_id: str
    name: str
    role: str
    bounds: tuple[int, int, int, int]  # (x, y, width, height)
    enabled: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "element_id": self.element_id,
            "name": self.name,
            "role": self.role,
            "bounds": list(self.bounds),
            "enabled": self.enabled,
        }


@dataclass
class DesktopObservation:
    observation_id: str
    captured_at: float
    desktop_session: str
    active_window: str
    redacted: bool
    elements: list[AccessibilityElement] = field(default_factory=list)

    def is_fresh(self, max_age_seconds: float = OBSERVATION_MAX_AGE_SECONDS) -> bool:
        return (time.time() - self.captured_at) <= max_age_seconds

    def to_sanitized_dict(self) -> dict[str, Any]:
        return {
            "observation_id": self.observation_id,
            "captured_at": self.captured_at,
            "age_seconds": round(max(0.0, time.time() - self.captured_at), 2),
            "desktop_session": self.desktop_session,
            "active_window": self.active_window,
            "redacted": self.redacted,
            "elements_count": len(self.elements),
            "elements": [e.to_dict() for e in self.elements[:25]],
        }


def sanitize_window_title(raw_title: str) -> tuple[str, bool]:
    """Redacts window titles that may expose passwords, banking, private browsing, or .env files."""
    title = (raw_title or "").strip() or "Desktop"
    if SENSITIVE_WINDOW_RE.search(title):
        return "<REDACTED_SENSITIVE_WINDOW>", True
    return title[:160], False


def _read_active_window_os() -> tuple[str, str]:
    if os.name != "nt":
        return "headless-posix", "Headless Session"
    try:
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        desk = user32.GetThreadDesktop(kernel32.GetCurrentThreadId())
        desk_buf = ctypes.create_unicode_buffer(256)
        needed = ctypes.c_ulong(0)
        desktop_name = "unknown"
        if desk and user32.GetUserObjectInformationW(desk, 2, desk_buf, ctypes.sizeof(desk_buf), ctypes.byref(needed)):
            desktop_name = desk_buf.value or "unknown"

        hwnd = user32.GetForegroundWindow()
        length = user32.GetWindowTextLengthW(hwnd)
        title_buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, title_buf, length + 1)
        return desktop_name, title_buf.value or "Desktop"
    except Exception:
        return "unknown", "Desktop"


class DesktopObserver:
    """Provides on-demand, privacy-redacted accessibility observations with staleness tracking."""

    def __init__(self) -> None:
        self._last_observations: dict[str, DesktopObservation] = {}

    def capture_on_demand(
        self,
        *,
        elements: list[AccessibilityElement] | None = None,
        override_window_title: str | None = None,
    ) -> DesktopObservation:
        if override_window_title is not None:
            desktop_session, raw_title = "interactive", override_window_title
        else:
            desktop_session, raw_title = _read_active_window_os()

        safe_title, redacted = sanitize_window_title(raw_title)
        obs = DesktopObservation(
            observation_id=uuid.uuid4().hex[:12],
            captured_at=time.time(),
            desktop_session=desktop_session,
            active_window=safe_title,
            redacted=redacted,
            elements=[] if redacted else list(elements or []),
        )
        self._last_observations[obs.observation_id] = obs
        # Bound cache size
        if len(self._last_observations) > 50:
            oldest_key = next(iter(self._last_observations))
            self._last_observations.pop(oldest_key, None)
        return obs

    def get_observation(self, observation_id: str) -> DesktopObservation | None:
        return self._last_observations.get(observation_id)

    def resolve_target(
        self,
        *,
        observation_id: str,
        element_name: str = "",
        element_role: str = "",
        fallback_x: int | None = None,
        fallback_y: int | None = None,
        max_age_seconds: float = OBSERVATION_MAX_AGE_SECONDS,
    ) -> tuple[bool, dict[str, Any], str]:
        """
        Resolves an interactive UI target using accessibility labels/roles FIRST.
        Falls back to coordinates ONLY when validated against a fresh, non-redacted observation.
        """
        obs = self.get_observation(observation_id)
        if obs is None:
            return False, {}, f"Observation '{observation_id}' not found. Capture a fresh observation first."
        if not obs.is_fresh(max_age_seconds=max_age_seconds):
            return False, {}, f"Observation '{observation_id}' is stale (>{max_age_seconds}s old). Re-observe before acting."
        if obs.redacted:
            return False, {}, "Target window is marked sensitive/redacted; automated UI input is blocked."

        # 1. Accessibility-first match
        if element_name or element_role:
            name_q = element_name.strip().lower()
            role_q = element_role.strip().lower()
            for el in obs.elements:
                if not el.enabled:
                    continue
                name_ok = not name_q or name_q in el.name.lower()
                role_ok = not role_q or role_q == el.role.lower()
                if name_ok and role_ok:
                    cx = el.bounds[0] + el.bounds[2] // 2
                    cy = el.bounds[1] + el.bounds[3] // 2
                    return (
                        True,
                        {
                            "resolution": "accessibility",
                            "element_id": el.element_id,
                            "name": el.name,
                            "role": el.role,
                            "x": cx,
                            "y": cy,
                            "active_window": obs.active_window,
                        },
                        "ok",
                    )

        # 2. Validated visual/coordinate fallback
        if fallback_x is not None and fallback_y is not None:
            if fallback_x < 0 or fallback_y < 0 or fallback_x > 7680 or fallback_y > 4320:
                return False, {}, f"Fallback coordinates ({fallback_x}, {fallback_y}) are out of valid screen bounds."
            return (
                True,
                {
                    "resolution": "validated_coordinate_fallback",
                    "x": int(fallback_x),
                    "y": int(fallback_y),
                    "active_window": obs.active_window,
                },
                "ok",
            )

        return False, {}, "No matching accessible UI element found and no valid coordinate fallback provided."


desktop_observer = DesktopObserver()
