"""Interactive Windows desktop session inspector (runs in logged-in Default desktop session)."""
from __future__ import annotations

import ctypes
import os
from typing import Any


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
        return {"status": "success", "desktop_session": "non-windows", "active_window": "unsupported"}
    try:
        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        length = user32.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        return {
            "status": "success",
            "desktop_session": get_desktop_session_name(),
            "active_window": buf.value or "Desktop",
        }
    except Exception as exc:
        return {"status": "error", "error": str(exc)}
