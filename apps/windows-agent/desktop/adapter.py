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


def observe_desktop_state() -> dict[str, Any]:
    """On-demand privacy-redacted observation for Phase 4 controlled computer-use."""
    win = get_active_window()
    return {
        "status": "success",
        "observation": {
            "observation_id": uuid.uuid4().hex[:12],
            "captured_at": time.time(),
            "desktop_session": win.get("desktop_session", "unknown"),
            "active_window": win.get("active_window", "Desktop"),
            "redacted": bool(win.get("redacted", False)),
            "elements_count": 0,
            "elements": [],
        },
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
