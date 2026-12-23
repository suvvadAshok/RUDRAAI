"""Hardened browser adapter with domain policy, download controls, Playwright support, and prompt-injection defense."""
from __future__ import annotations

import html
import ipaddress
import os
import re
import urllib.parse
import webbrowser
from typing import Any

import httpx

BLOCKED_HOSTS = frozenset({"169.254.169.254", "metadata.google.internal", "0.0.0.0"})
DOWNLOAD_SUFFIXES = (".exe", ".msi", ".bat", ".cmd", ".ps1", ".vbs", ".dmg", ".pkg", ".zip", ".rar", ".iso", ".apk")
SENSITIVE_FORM_FIELD_RE = re.compile(
    r"(password|passwd|pwd|cvv|cvc|card|credit|debit|otp|pin|ssn|aadhaar|pan_number|secret|token|bank)",
    re.IGNORECASE,
)
PROMPT_INJECTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("ignore_instructions", re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions", re.IGNORECASE)),
    ("system_override", re.compile(r"(override|reveal)\s+(the\s+)?system\s+prompt", re.IGNORECASE)),
    ("tool_hijack", re.compile(r"\b(run_command|execute_stock_trade|deploy_workspace_to_cloud|rm\s+-rf|powershell)\b", re.IGNORECASE)),
    ("data_exfiltration", re.compile(r"(exfiltrate|send\s+all\s+(secrets|passwords|credentials|tokens)|read\s+\.env)", re.IGNORECASE)),
]


def _csv_env(name: str) -> set[str]:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return set()
    return {part.strip().lower() for part in re.split(r"[;,]", raw) if part.strip()}


def _is_downloads_allowed() -> bool:
    return os.environ.get("BROWSER_ALLOW_DOWNLOADS", "").strip().lower() in ("true", "1", "yes")


def _host_matches(host: str, patterns: set[str]) -> bool:
    return any(host == pat or host.endswith(f".{pat}") for pat in patterns)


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

    # Block private/link-local RFC1918 targets unless explicitly localhost/127.0.0.1
    if host not in ("localhost", "127.0.0.1"):
        try:
            ip = ipaddress.ip_address(host)
            if ip.is_private or ip.is_link_local or ip.is_reserved or ip.is_multicast:
                return False, "", f"Blocked private/link-local IP host '{host}'."
        except ValueError:
            pass

    blocked_domains = _csv_env("RUDRA_BROWSER_BLOCKED_DOMAINS")
    if blocked_domains and _host_matches(host, blocked_domains):
        return False, "", f"Domain '{host}' is blocked by browser domain policy."

    allowed_domains = _csv_env("RUDRA_BROWSER_ALLOWED_DOMAINS")
    if allowed_domains and not _host_matches(host, allowed_domains):
        return False, "", f"Domain '{host}' is not in the browser allowlist."

    path_low = (parsed.path or "").lower()
    if not _is_downloads_allowed() and path_low.endswith(DOWNLOAD_SUFFIXES):
        return False, "", f"Direct file download '{path_low}' is blocked by policy (BROWSER_ALLOW_DOWNLOADS=false)."

    return True, cleaned, "ok"


def scan_untrusted_web_text(text: str) -> dict[str, Any]:
    """Detects embedded prompt-injection patterns in webpage content so it is treated strictly as untrusted data."""
    matched: list[str] = []
    for label, pattern in PROMPT_INJECTION_PATTERNS:
        if pattern.search(text or ""):
            matched.append(label)
    return {
        "prompt_injection_suspected": len(matched) > 0,
        "matched_patterns": matched,
        "trust_boundary": "untrusted_external_web_data",
    }


def _extract_html_summary(raw_html: str) -> tuple[str, str, list[str]]:
    title_match = re.search(r"<title[^>]*>(.*?)</title>", raw_html, re.IGNORECASE | re.DOTALL)
    title = html.unescape(title_match.group(1).strip()) if title_match else ""
    cleaned = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", raw_html, flags=re.IGNORECASE | re.DOTALL)
    text = html.unescape(re.sub(r"<[^>]+>", " ", cleaned))
    text = re.sub(r"\s+", " ", text).strip()

    field_names: list[str] = []
    for m in re.finditer(r"<(?:input|textarea|select)[^>]*name=['\"]([^'\"]+)['\"]", raw_html, re.IGNORECASE):
        fname = m.group(1).strip()
        if fname and fname not in field_names:
            field_names.append(fname)
    return title[:200], text[:2000], field_names[:30]


def open_url(url: str = "", browser: str = "") -> dict[str, Any]:
    ok, safe_url, reason = validate_url(url)
    if not ok:
        return {"status": "blocked", "message": reason}
    try:
        webbrowser.open(safe_url)
        return {"status": "success", "url": safe_url, "message": f"Opened '{safe_url}' in browser."}
    except Exception as exc:
        return {"status": "error", "message": f"Failed to open URL: {exc}"}


def search_web(query: str = "", platform: str = "google") -> dict[str, Any]:
    """Searches Google or YouTube in the user's browser under domain policy."""
    clean_q = (query or "").strip()
    if not clean_q:
        return {"status": "error", "message": "Search query cannot be empty."}
    encoded = urllib.parse.quote_plus(clean_q)
    plat = (platform or "google").strip().lower()
    url = (
        f"https://www.youtube.com/results?search_query={encoded}"
        if plat == "youtube"
        else f"https://www.google.com/search?q={encoded}"
    )
    ok, safe_url, reason = validate_url(url)
    if not ok:
        return {"status": "blocked", "message": reason}
    try:
        webbrowser.open(safe_url)
        return {"status": "success", "url": safe_url, "message": f"Searched '{clean_q}' on {plat} in browser."}
    except Exception as exc:
        return {"status": "error", "message": f"Failed to open web search: {exc}"}


def inspect_page(
    url: str = "",
    *,
    html_override: str | None = None,
    use_playwright: bool = False,
) -> dict[str, Any]:
    """
    Domain-checked webpage inspector. Uses optional Playwright when installed and requested,
    otherwise safe read-only HTTP fetch (or html_override for deterministic offline tests),
    and scans all extracted text for prompt-injection attempts.
    """
    ok, safe_url, reason = validate_url(url)
    if not ok:
        return {"status": "blocked", "error": reason}

    engine_used = "html_override"
    raw_html = html_override
    if raw_html is None:
        if use_playwright:
            try:
                from playwright.sync_api import sync_playwright  # type: ignore[import-not-found]

                with sync_playwright() as p:
                    browser = p.chromium.launch(headless=True)
                    context = browser.new_context(accept_downloads=False)
                    page = context.new_page()
                    page.goto(safe_url, wait_until="domcontentloaded", timeout=10000)
                    raw_html = page.content()
                    browser.close()
                engine_used = "playwright"
            except Exception:
                raw_html = None

        if raw_html is None:
            try:
                resp = httpx.get(
                    safe_url,
                    headers={"User-Agent": "RudraSafeInspector/1.0"},
                    timeout=8.0,
                    follow_redirects=True,
                )
                ctype = resp.headers.get("content-type", "").lower()
                if not _is_downloads_allowed() and "application/octet-stream" in ctype:
                    return {"status": "blocked", "error": "Binary download response blocked by browser download policy."}
                raw_html = resp.text[:200_000]
                engine_used = "httpx_readonly"
            except Exception as exc:
                return {"status": "error", "url": safe_url, "error": f"Failed to inspect page: {exc}"}

    title, text_preview, fields = _extract_html_summary(raw_html)
    injection = scan_untrusted_web_text(f"{title} {text_preview}")
    return {
        "status": "success",
        "url": safe_url,
        "engine": engine_used,
        "title": title,
        "text_preview": text_preview,
        "detected_form_fields": fields,
        "security": injection,
    }


def preview_form_fill(
    url: str = "",
    fields: dict[str, str] | None = None,
    *,
    approved: bool = False,
) -> dict[str, Any]:
    """
    Validates non-sensitive demo form fill targets under domain policy.
    Blocks sensitive credential/payment fields and requires explicit approval before submission.
    """
    ok, safe_url, reason = validate_url(url)
    if not ok:
        return {"status": "blocked", "error": reason}

    clean_fields = fields or {}
    if not clean_fields:
        return {"status": "error", "error": "At least one form field is required."}

    for fname in clean_fields:
        if SENSITIVE_FORM_FIELD_RE.search(str(fname)):
            return {
                "status": "blocked",
                "error": f"Refused to fill sensitive field '{fname}'. Automated credential/payment form fill is prohibited.",
            }

    if not approved:
        return {
            "status": "approval_required",
            "url": safe_url,
            "proposed_fields": {str(k): str(v)[:200] for k, v in clean_fields.items()},
            "message": "Form submission requires explicit user approval before executing.",
        }

    return {
        "status": "success",
        "url": safe_url,
        "submitted_fields": sorted(str(k) for k in clean_fields),
        "message": f"Approved non-sensitive form payload validated for '{safe_url}'.",
    }


_SENSITIVE_TAB_RE = re.compile(
    r"(1password|bitwarden|keepass|lastpass|incognito|inprivate|password|bank|credential|secret|otp)",
    re.IGNORECASE,
)


def get_open_browser_tabs(browser: str = "chrome") -> dict[str, Any]:
    """Counts and lists open Chrome or Edge tabs via Windows UI Automation (redacting sensitive tab titles)."""
    target = (browser or "chrome").strip().lower()
    if target not in ("chrome", "edge", "msedge", "all"):
        return {"status": "blocked", "error": f"Unsupported browser '{browser}'. Use 'chrome', 'edge', or 'all'."}
    if os.name != "nt":
        return {"status": "success", "browser": target, "window_count": 0, "tab_count": 0, "tabs": []}

    try:
        import comtypes  # type: ignore[import-untyped]
        from pywinauto import Desktop  # type: ignore[import-untyped]

        comtypes.CoInitialize()
        try:
            patterns = []
            if target in ("chrome", "all"):
                patterns.append(r".*Google Chrome.*")
            if target in ("edge", "msedge", "all"):
                patterns.append(r".*Microsoft.*Edge.*")
            title_re = "|".join(patterns)

            windows = Desktop(backend="uia").windows(title_re=title_re)
            tabs: list[str] = []
            for win in windows:
                try:
                    for item in win.descendants(control_type="TabItem"):
                        raw_title = (item.window_text() or "").strip()
                        if not raw_title:
                            continue
                        safe_title = "<REDACTED_SENSITIVE_TAB>" if _SENSITIVE_TAB_RE.search(raw_title) else raw_title[:120]
                        tabs.append(safe_title)
                except Exception:
                    continue

            return {
                "status": "success",
                "browser": target,
                "window_count": len(windows),
                "tab_count": len(tabs),
                "tabs": tabs[:40],
            }
        finally:
            comtypes.CoUninitialize()
    except ImportError:
        return {"status": "error", "error": "pywinauto is not installed on this Windows agent (run pip install pywinauto)."}
    except Exception as exc:
        return {"status": "error", "error": f"Failed to inspect browser tabs: {exc}"}


def switch_browser_tab(query: str = "", browser: str = "chrome") -> dict[str, Any]:
    """Switches Chrome or Edge to the first open tab whose title matches query via UIA."""
    q = (query or "").strip().lower()
    if not q:
        return {"status": "error", "error": "Tab title query is required."}
    target = (browser or "chrome").strip().lower()
    if target not in ("chrome", "edge", "msedge", "all"):
        return {"status": "blocked", "error": f"Unsupported browser '{browser}'."}
    if os.name != "nt":
        return {"status": "success", "browser": target, "tab": query, "message": f"Simulated switch to tab '{query}'."}
    try:
        import comtypes  # type: ignore[import-untyped]
        from pywinauto import Desktop  # type: ignore[import-untyped]

        comtypes.CoInitialize()
        try:
            pats = []
            if target in ("chrome", "all"):
                pats.append(r".*Google Chrome.*")
            if target in ("edge", "msedge", "all"):
                pats.append(r".*Microsoft.*Edge.*")
            for win in Desktop(backend="uia").windows(title_re="|".join(pats)):
                for item in win.descendants(control_type="TabItem"):
                    title = (item.window_text() or "").strip()
                    if title and q in title.lower():
                        win.set_focus()
                        item.select()
                        safe = "<REDACTED_SENSITIVE_TAB>" if _SENSITIVE_TAB_RE.search(title) else title[:120]
                        return {"status": "success", "browser": target, "tab": safe, "message": f"Switched to tab '{safe}'."}
            return {"status": "error", "error": f"No open {target} tab found matching '{query}'."}
        finally:
            comtypes.CoUninitialize()
    except Exception as exc:
        return {"status": "error", "error": f"Failed to switch browser tab: {exc}"}


def close_browser_tab(query: str = "", browser: str = "chrome") -> dict[str, Any]:
    """Closes a single named Chrome or Edge tab matching query via UIA (never closes all tabs blindly)."""
    q = (query or "").strip().lower()
    if not q:
        return {"status": "blocked", "error": "Exact tab title query is required to close a tab."}
    sw = switch_browser_tab(query=query, browser=browser)
    if sw.get("status") != "success":
        return sw
    if os.name == "nt":
        import ctypes

        ctypes.windll.user32.keybd_event(0x11, 0, 0, 0)  # Ctrl down
        ctypes.windll.user32.keybd_event(ord("W"), 0, 0, 0)
        ctypes.windll.user32.keybd_event(ord("W"), 0, 2, 0)
        ctypes.windll.user32.keybd_event(0x11, 0, 2, 0)  # Ctrl up
    return {"status": "success", "browser": browser, "closed_tab": sw.get("tab"), "message": f"Closed tab '{sw.get('tab')}'."}
