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

from desktop.win_input import is_escape_pressed, send_click, send_scroll, send_unicode_text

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


def _extract_uia_elements(max_elements: int = 40) -> list[dict[str, Any]]:
    """Extracts a numbered UIA accessibility table (#1..#N) for the foreground window, masking password fields."""
    if os.name != "nt":
        return []
    try:
        import comtypes  # type: ignore[import-untyped]
        from pywinauto import Desktop  # type: ignore[import-untyped]

        comtypes.CoInitialize()
        try:
            win = Desktop(backend="uia").active()
            if win is None:
                return []
            interactive_roles = {"Button", "Edit", "TabItem", "MenuItem", "Hyperlink", "CheckBox", "ComboBox", "ListItem"}
            items: list[dict[str, Any]] = []
            idx = 1
            for ctrl in win.descendants():
                try:
                    info = ctrl.element_info
                    role = str(getattr(info, "control_type", "") or "")
                    if role not in interactive_roles:
                        continue
                    raw_name = str(getattr(info, "name", "") or "").strip()
                    if not raw_name:
                        continue
                    is_pwd = bool(getattr(info, "is_password", False)) or bool(SENSITIVE_WINDOW_RE.search(raw_name))
                    if is_pwd:
                        continue
                    rect = ctrl.rectangle()
                    cx = int((rect.left + rect.right) / 2)
                    cy = int((rect.top + rect.bottom) / 2)
                    if cx <= 0 and cy <= 0:
                        continue
                    items.append(
                        {
                            "index": idx,
                            "name": raw_name[:100],
                            "role": role,
                            "x": cx,
                            "y": cy,
                        }
                    )
                    idx += 1
                    if len(items) >= max_elements:
                        break
                except Exception:
                    continue
            return items
        finally:
            comtypes.CoUninitialize()
    except Exception:
        return []


def observe_desktop_state(
    elements_override: list[dict[str, Any]] | None = None,
    max_elements: int = 40,
) -> dict[str, Any]:
    """On-demand privacy-redacted observation with numbered UIA accessibility table, resolution & TTL tracking."""
    win = get_active_window()
    w, h = _get_screen_resolution()
    obs_id = uuid.uuid4().hex[:12]
    redacted = bool(win.get("redacted", False))
    if redacted:
        elements: list[dict[str, Any]] = []
    elif elements_override is not None:
        elements = []
        for idx, raw_el in enumerate(elements_override[:max_elements], start=1):
            name = str(raw_el.get("name", ""))
            if SENSITIVE_WINDOW_RE.search(name):
                continue
            item = dict(raw_el)
            item.setdefault("index", idx)
            elements.append(item)
    else:
        elements = _extract_uia_elements(max_elements=max_elements)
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
    """Types bounded non-sensitive Unicode text into a freshly observed desktop target (Esc-interruptible)."""
    ok, obs, reason = _validate_fresh_observation(observation_id)
    if not ok or obs is None:
        return {"status": "blocked", "error": reason}
    if is_escape_pressed():
        return {"status": "interrupted", "error": "Human pressed Esc; typing aborted."}
    cleaned = (text or "")[:500]
    if not cleaned:
        return {"status": "error", "error": "Text to type cannot be empty."}
    if element_name:
        found = find_accessible_element(observation_id=observation_id, query=element_name)
        if found.get("status") != "success" or int(found.get("count", 0)) == 0:
            return {"status": "blocked", "error": f"Accessible target '{element_name}' not found in observation '{observation_id}'."}

    res = send_unicode_text(cleaned, dry_run=dry_run)
    res.update({
        "observation_id": observation_id,
        "target_window": obs.get("active_window"),
        "element_name": element_name or "focused_control",
    })
    return res


def scroll_active_view(
    observation_id: str = "",
    direction: str = "down",
    amount: int = 3,
    dry_run: bool = True,
) -> dict[str, Any]:
    """Scrolls a freshly observed non-sensitive active desktop window via tagged SendInput."""
    ok, obs, reason = _validate_fresh_observation(observation_id)
    if not ok or obs is None:
        return {"status": "blocked", "error": reason}
    res = send_scroll(direction=direction, amount=amount, dry_run=dry_run)
    res.update({"observation_id": observation_id, "target_window": obs.get("active_window")})
    return res


def click_element_by_index(
    observation_id: str = "",
    element_index: int = 1,
    button: str = "left",
    clicks: int = 1,
    dry_run: bool = True,
) -> dict[str, Any]:
    """Freefall-style `click #N`: clicks numbered accessibility element #N from a fresh non-redacted observation."""
    ok, obs, reason = _validate_fresh_observation(observation_id)
    if not ok or obs is None:
        return {"status": "blocked", "error": reason}
    target_el = None
    for el in obs.get("elements") or []:
        if int(el.get("index", -1)) == int(element_index):
            target_el = el
            break
    if target_el is None:
        return {"status": "blocked", "error": f"Element #{element_index} not found in observation '{observation_id}'."}
    res = send_click(int(target_el["x"]), int(target_el["y"]), button=button, clicks=clicks, dry_run=dry_run)
    res.update({"element": target_el, "observation_id": observation_id})
    return res


def list_open_windows() -> dict[str, Any]:
    """Lists visible top-level windows with sensitive/incognito/password titles automatically redacted."""
    if os.name != "nt":
        return {"status": "success", "count": 0, "windows": []}

    user32 = ctypes.windll.user32
    windows: list[dict[str, Any]] = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def _enum_cb(hwnd, _lparam):
        if user32.IsWindowVisible(hwnd):
            length = user32.GetWindowTextLengthW(hwnd)
            if length > 0:
                buf = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buf, length + 1)
                raw = (buf.value or "").strip()
                if raw and raw != "Program Manager":
                    safe, is_redacted = _sanitize_title(raw)
                    pid = ctypes.c_ulong(0)
                    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                    windows.append({"hwnd": int(hwnd), "pid": int(pid.value), "title": safe, "redacted": is_redacted})
        return True

    user32.EnumWindows(_enum_cb, 0)
    return {"status": "success", "count": len(windows), "windows": windows[:40]}


def switch_to_window(title_query: str = "") -> dict[str, Any]:
    """Restores and focuses an open non-redacted desktop window matching title_query."""
    q = (title_query or "").strip().lower()
    if not q:
        return {"status": "error", "message": "title_query is required."}
    if os.name != "nt":
        return {"status": "success", "message": f"Simulated switch_to_window('{title_query}') on non-Windows."}

    listed = list_open_windows()
    for w in listed.get("windows") or []:
        if not w.get("redacted") and q in str(w.get("title", "")).lower():
            hwnd = int(w["hwnd"])
            user32 = ctypes.windll.user32
            user32.ShowWindow(hwnd, 9)  # SW_RESTORE
            user32.SetForegroundWindow(hwnd)
            return {"status": "success", "window": w["title"], "pid": w["pid"], "message": f"Switched to '{w['title']}'."}
    return {"status": "error", "message": f"No visible window found matching '{title_query}'."}


def manage_window(action: str = "minimize", title_query: str = "") -> dict[str, Any]:
    """Controls a window: minimize, maximize, restore, snap_left, or snap_right."""
    act = (action or "").strip().lower()
    if act not in ("minimize", "maximize", "restore", "snap_left", "snap_right"):
        return {"status": "blocked", "message": f"Unsupported window action '{action}'."}
    if os.name != "nt":
        return {"status": "success", "action": act, "message": f"Simulated manage_window('{act}') on non-Windows."}

    user32 = ctypes.windll.user32
    hwnd = 0
    title = "active window"
    if title_query.strip():
        sw = switch_to_window(title_query)
        if sw.get("status") != "success":
            return sw
        title = str(sw.get("window", title_query))
    hwnd = int(user32.GetForegroundWindow())
    if not hwnd:
        return {"status": "error", "message": "No foreground window available."}

    if act == "minimize":
        user32.ShowWindow(hwnd, 6)  # SW_MINIMIZE
    elif act == "maximize":
        user32.ShowWindow(hwnd, 3)  # SW_MAXIMIZE
    elif act == "restore":
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE
    elif act in ("snap_left", "snap_right"):
        vk_arrow = 0x25 if act == "snap_left" else 0x27  # VK_LEFT / VK_RIGHT
        user32.keybd_event(0x5B, 0, 0, 0)  # VK_LWIN down
        user32.keybd_event(vk_arrow, 0, 0, 0)
        user32.keybd_event(vk_arrow, 0, 2, 0)
        user32.keybd_event(0x5B, 0, 2, 0)  # VK_LWIN up

    return {"status": "success", "action": act, "window": title, "message": f"Applied '{act}' to {title}."}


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
