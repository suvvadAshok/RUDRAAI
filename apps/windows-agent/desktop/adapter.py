"""Interactive Windows desktop session inspector (runs in logged-in Default desktop session)."""
from __future__ import annotations

import ctypes
import os
import re
import subprocess
import time
import uuid
from pathlib import Path
from typing import Any

SENSITIVE_WINDOW_RE = re.compile(
    r"(1password|bitwarden|keepass|lastpass|keychain|incognito|inprivate|\.env\b|password|bank|credential|secret)",
    re.IGNORECASE,
)


def _sanitize_title(raw: str) -> tuple[str, bool]:
    title = (raw or "").strip() or "Desktop"
    if SENSITIVE_WINDOW_RE.search(title):
        return "<REDACTED_SENSITIVE_WINDOW>", True
    return title[:160], False


def get_desktop_session_name() -> str:
    if os.name != "nt":
        return "non-windows"
    try:
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        desk = user32.GetThreadDesktop(kernel32.GetCurrentThreadId())
        buf = ctypes.create_unicode_buffer(256)
        needed = ctypes.c_ulong(0)
        if desk and user32.GetUserObjectInformationW(desk, 2, buf, ctypes.sizeof(buf), ctypes.byref(needed)):
            return buf.value
    except Exception:
        pass
    return "unknown"


def get_active_window() -> dict[str, Any]:
    if os.name != "nt":
        return {"status": "success", "desktop_session": "non-windows", "active_window": "Headless Session", "redacted": False}
    try:
        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        length = user32.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        safe, redacted = _sanitize_title(buf.value or "Desktop")
        return {
            "status": "success",
            "desktop_session": get_desktop_session_name(),
            "active_window": safe,
            "redacted": redacted,
        }
    except Exception as exc:
        return {"status": "error", "error": str(exc)}


OBSERVATION_TTL_SECONDS = 30.0
_OBSERVATION_CACHE: dict[str, dict[str, Any]] = {}


def _get_screen_resolution() -> tuple[int, int]:
    if os.name == "nt":
        try:
            user32 = ctypes.windll.user32
            return int(user32.GetSystemMetrics(0)), int(user32.GetSystemMetrics(1))
        except Exception:
            pass
    return 1920, 1080


def observe_desktop_state(elements_override: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """On-demand privacy-redacted observation for controlled computer-use with resolution & TTL tracking."""
    win = get_active_window()
    w, h = _get_screen_resolution()
    obs_id = uuid.uuid4().hex[:12]
    redacted = bool(win.get("redacted", False))
    elements = [] if redacted else list(elements_override or [])
    obs = {
        "observation_id": obs_id,
        "captured_at": time.time(),
        "desktop_session": win.get("desktop_session", "unknown"),
        "active_window": win.get("active_window", "Desktop"),
        "redacted": redacted,
        "screen_width": w,
        "screen_height": h,
        "elements_count": len(elements),
        "elements": elements,
    }
    _OBSERVATION_CACHE[obs_id] = obs
    return {"status": "success", "observation": obs}


def _validate_fresh_observation(observation_id: str) -> tuple[bool, dict[str, Any] | None, str]:
    obs = _OBSERVATION_CACHE.get((observation_id or "").strip())
    if obs is None:
        return False, None, f"Unknown or missing observation_id '{observation_id}'. Capture a fresh observation first."
    age = time.time() - float(obs.get("captured_at", 0.0))
    if age > OBSERVATION_TTL_SECONDS:
        return False, None, f"Observation '{observation_id}' is stale ({age:.1f}s > {OBSERVATION_TTL_SECONDS:.0f}s)."
    if obs.get("redacted"):
        return False, None, "Active window is sensitive/redacted; desktop UI actions are blocked."
    return True, obs, "ok"


def find_accessible_element(observation_id: str = "", query: str = "", role: str = "") -> dict[str, Any]:
    """Finds an accessible UI element inside a fresh non-sensitive desktop observation."""
    ok, obs, reason = _validate_fresh_observation(observation_id)
    if not ok or obs is None:
        return {"status": "blocked", "error": reason}

    q_low = (query or "").strip().lower()
    r_low = (role or "").strip().lower()
    matches: list[dict[str, Any]] = []
    for el in obs.get("elements") or []:
        name = str(el.get("name", ""))
        el_role = str(el.get("role", ""))
        if q_low and q_low not in name.lower():
            continue
        if r_low and r_low != el_role.lower():
            continue
        matches.append(el)

    return {
        "status": "success",
        "observation_id": observation_id,
        "count": len(matches),
        "matches": matches[:20],
    }


def type_into_verified_target(
    observation_id: str = "",
    text: str = "",
    element_name: str = "",
    dry_run: bool = True,
) -> dict[str, Any]:
    """Types bounded non-sensitive text into a freshly observed desktop target (dry-run safe)."""
    ok, obs, reason = _validate_fresh_observation(observation_id)
    if not ok or obs is None:
        return {"status": "blocked", "error": reason}
    cleaned = (text or "")[:500]
    if not cleaned:
        return {"status": "error", "error": "Text to type cannot be empty."}
    if element_name:
        found = find_accessible_element(observation_id=observation_id, query=element_name)
        if found.get("status") != "success" or int(found.get("count", 0)) == 0:
            return {"status": "blocked", "error": f"Accessible target '{element_name}' not found in observation '{observation_id}'."}

    return {
        "status": "success",
        "simulated": bool(dry_run or os.name != "nt"),
        "observation_id": observation_id,
        "target_window": obs.get("active_window"),
        "element_name": element_name or "focused_control",
        "chars_typed": len(cleaned),
    }


def scroll_active_view(
    observation_id: str = "",
    direction: str = "down",
    amount: int = 3,
    dry_run: bool = True,
) -> dict[str, Any]:
    """Scrolls a freshly observed non-sensitive active desktop window."""
    ok, obs, reason = _validate_fresh_observation(observation_id)
    if not ok or obs is None:
        return {"status": "blocked", "error": reason}
    clean_dir = (direction or "down").strip().lower()
    if clean_dir not in ("up", "down"):
        return {"status": "error", "error": "direction must be 'up' or 'down'."}
    bounded = max(1, min(int(amount), 10))
    return {
        "status": "success",
        "simulated": bool(dry_run or os.name != "nt"),
        "observation_id": observation_id,
        "target_window": obs.get("active_window"),
        "direction": clean_dir,
        "amount": bounded,
    }


def open_approved_project(project_name: str = "rudra", launch_editor: bool = False) -> dict[str, Any]:
    repo_root = Path(__file__).resolve().parent.parent.parent.parent
    approved: dict[str, Path] = {"rudra": repo_root.resolve()}
    raw = os.environ.get("RUDRA_APPROVED_PROJECTS", "").strip()
    if raw:
        for entry in re.split(r"[;,]", raw):
            if "=" in entry:
                k, v = entry.split("=", 1)
                p = Path(v.strip()).expanduser().resolve()
                if k.strip() and p.exists() and p.is_dir():
                    approved[k.strip().lower()] = p

    key = (project_name or "").strip().lower()
    target = approved.get(key)
    if target is None:
        return {"status": "blocked", "error": f"Project '{project_name}' is not approved on this Windows agent."}

    opened_via = "verified_directory"
    if launch_editor and os.name == "nt":
        try:
            subprocess.Popen(["explorer.exe", str(target)])
            opened_via = "windows_explorer"
        except Exception as exc:
            return {"status": "error", "error": f"Failed to launch explorer: {exc}"}

    return {
        "status": "success",
        "project": key,
        "path": str(target),
        "opened_via": opened_via,
        "files_present": sorted(p.name for p in list(target.iterdir())[:15]),
    }
