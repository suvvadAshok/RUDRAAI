"""Domain-checked browser URL opener (blocks dangerous schemes and metadata IPs)."""
from __future__ import annotations

import urllib.parse
import webbrowser
from typing import Any

BLOCKED_HOSTS = frozenset({"169.254.169.254", "metadata.google.internal"})


def validate_url(url: str) -> tuple[bool, str, str]:
    cleaned = (url or "").strip()
    if not cleaned:
        return False, "", "Empty URL is not allowed."
    parsed = urllib.parse.urlparse(cleaned)
    if not parsed.scheme:
        cleaned = f"https://{cleaned}"
        parsed = urllib.parse.urlparse(cleaned)
    if parsed.scheme not in ("http", "https"):
        return False, "", f"Disallowed URL scheme '{parsed.scheme}'. Only http/https are permitted."
    host = (parsed.hostname or "").lower()
    if not host or host in BLOCKED_HOSTS:
        return False, "", f"Blocked target host '{host}'."
    return True, cleaned, "ok"


def open_url(url: str = "") -> dict[str, Any]:
    ok, safe_url, reason = validate_url(url)
    if not ok:
        return {"status": "blocked", "message": reason}
    try:
        webbrowser.open(safe_url)
        return {"status": "success", "url": safe_url, "message": f"Opened '{safe_url}' in browser."}
    except Exception as exc:
        return {"status": "error", "message": f"Failed to open URL: {exc}"}
