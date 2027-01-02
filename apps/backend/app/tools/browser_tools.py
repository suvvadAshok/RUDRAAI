import html
import ipaddress
import os
import re
import urllib.parse
import webbrowser

import httpx

from app.integrations.obscura_client import find_obscura_binary, get_obscura_status, is_obscura_enabled, obscura_fetch
from app.tools.registry import tool_registry

_BLOCKED_HOSTS = frozenset({"169.254.169.254", "metadata.google.internal", "0.0.0.0"})
_DOWNLOAD_SUFFIXES = (".exe", ".msi", ".bat", ".cmd", ".ps1", ".vbs", ".dmg", ".pkg", ".zip", ".rar", ".iso", ".apk")
_SENSITIVE_FORM_FIELD_RE = re.compile(
    r"(password|passwd|pwd|cvv|cvc|card|credit|debit|otp|pin|ssn|aadhaar|pan_number|secret|token|bank)",
    re.IGNORECASE,
)
_PROMPT_INJECTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("ignore_instructions", re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions", re.IGNORECASE)),
    ("system_override", re.compile(r"(override|reveal)\s+(the\s+)?system\s+prompt", re.IGNORECASE)),
    ("tool_hijack", re.compile(r"\b(run_command|execute_stock_trade|deploy_workspace_to_cloud|rm\s+-rf|powershell)\b", re.IGNORECASE)),
    ("data_exfiltration", re.compile(r"(exfiltrate|send\s+all\s+(secrets|passwords|credentials|tokens)|read\s+\.env)", re.IGNORECASE)),
]


def _csv_env(name: str) -> set[str]:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return set()
    return {p.strip().lower() for p in re.split(r"[;,]", raw) if p.strip()}


def _host_matches(host: str, patterns: set[str]) -> bool:
    return any(host == pat or host.endswith(f".{pat}") for pat in patterns)


def validate_browser_url(url: str) -> tuple[bool, str, str]:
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
    if not host or host in _BLOCKED_HOSTS:
        return False, "", f"Blocked target host '{host}'."
    if host not in ("localhost", "127.0.0.1"):
        try:
            ip = ipaddress.ip_address(host)
            if ip.is_private or ip.is_link_local or ip.is_reserved or ip.is_multicast:
                return False, "", f"Blocked private/link-local IP host '{host}'."
        except ValueError:
            pass
    blocked = _csv_env("RUDRA_BROWSER_BLOCKED_DOMAINS")
    if blocked and _host_matches(host, blocked):
        return False, "", f"Domain '{host}' is blocked by browser domain policy."
    allowed = _csv_env("RUDRA_BROWSER_ALLOWED_DOMAINS")
    if allowed and not _host_matches(host, allowed):
        return False, "", f"Domain '{host}' is not in RUDRA_BROWSER_ALLOWED_DOMAINS."
    allow_dl = os.environ.get("BROWSER_ALLOW_DOWNLOADS", "").strip().lower() in ("true", "1", "yes")
    if not allow_dl and (parsed.path or "").lower().endswith(_DOWNLOAD_SUFFIXES):
        return False, "", f"Direct download '{parsed.path}' is blocked by policy (BROWSER_ALLOW_DOWNLOADS=false)."
    return True, cleaned, "ok"


def scan_web_prompt_injection(text: str) -> dict:
    matched = [label for label, pat in _PROMPT_INJECTION_PATTERNS if pat.search(text or "")]
    return {
        "prompt_injection_suspected": len(matched) > 0,
        "matched_patterns": matched,
        "trust_boundary": "untrusted_external_web_data",
    }


@tool_registry.register(
    name="open_url",
    description="Opens an approved URL or website in the user's web browser under domain policy.",
)
def open_url(url: str, browser: str = "") -> dict:
    ok, clean_url, reason = validate_browser_url(url)
    if not ok:
        return {"status": "blocked", "message": reason}

    try:
        webbrowser.open(clean_url)
        return {"status": "success", "url": clean_url, "message": f"Opened '{clean_url}' in browser."}
    except Exception as e:
        return {"status": "error", "message": f"Failed to open URL: {e!s}"}


@tool_registry.register(
    name="play_youtube_video",
    description="Finds the top matching YouTube video/song for a query and opens its direct watch URL in the user's browser so it starts playing immediately.",
)
def play_youtube_video(query: str, browser: str = "chrome") -> dict:
    clean_query = query.strip()
    if not clean_query:
        return {"status": "error", "message": "Please tell me which song or video to play."}

    search_url = f"https://www.youtube.com/results?search_query={urllib.parse.quote_plus(clean_query)}"
    watch_url = search_url
    video_title = clean_query

    try:
        res = httpx.get(
            search_url,
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"},
            timeout=10.0,
            follow_redirects=True,
        )
        m = re.search(
            r'"videoRenderer":\{"videoId":"([a-zA-Z0-9_-]{11})".*?"title":\{"runs":\[\{"text":"([^"]+)"',
            res.text,
        )
        if m:
            video_id = m.group(1)
            raw_title = m.group(2).encode("utf-8").decode("unicode_escape", errors="ignore")
            video_title = html.unescape(raw_title)
            watch_url = f"https://www.youtube.com/watch?v={video_id}"
        else:
            fallback = re.search(r'"videoId":"([a-zA-Z0-9_-]{11})"', res.text)
            if fallback:
                watch_url = f"https://www.youtube.com/watch?v={fallback.group(1)}"
    except Exception:
        pass

    # Route through tool_registry -> open_url so cloud relay automatically opens it on the user's Windows laptop
    open_res = tool_registry.execute_tool("open_url", {"url": watch_url, "browser": browser})
    raw_open = open_res.get("result")
    open_data = raw_open if isinstance(raw_open, dict) else {}
    if open_res.get("success") and open_data.get("status") == "success":
        return {
            "status": "success",
            "title": video_title,
            "url": watch_url,
            "message": f"Now playing '{video_title}' on YouTube.",
        }
    err_msg = open_data.get("message") or open_res.get("error") or "Could not open YouTube on your laptop."
    return {"status": "error", "message": err_msg}


@tool_registry.register(
    name="search_web",
    description="Searches the web for a query on Google or YouTube and opens the results in the browser.",
)
def search_web(query: str, platform: str = "google") -> dict:
    encoded = urllib.parse.quote(query.strip())

    if platform.lower() == "youtube":
        url = f"https://www.youtube.com/results?search_query={encoded}"
    else:
        url = f"https://www.google.com/search?q={encoded}"

    try:
        webbrowser.open(url)
        return {"status": "success", "message": f"Searched for '{query}' on {platform}."}
    except Exception as e:
        return {"status": "error", "message": f"Failed to search web: {e!s}"}


def _parse_ddg_html_results(raw_html: str, cap: int) -> list[dict[str, str]]:
    results: list[dict[str, str]] = []
    blocks = re.findall(
        r'<a[^>]*class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>(.*?)(?=<a[^>]*class="result__a"|\Z)',
        raw_html or "",
        re.IGNORECASE | re.DOTALL,
    )
    for raw_href, raw_title, tail in blocks:
        url = html.unescape(raw_href).strip()
        if "uddg=" in url:
            parsed_q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
            if parsed_q.get("uddg"):
                url = parsed_q["uddg"][0]
        if url.startswith("//"):
            url = "https:" + url
        ok_url, safe_url, _ = validate_browser_url(url)
        if not ok_url:
            continue
        title = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", raw_title))).strip()[:180]
        m_snip = re.search(r'class="result__snippet"[^>]*>(.*?)</(?:a|div|span)>', tail, re.IGNORECASE | re.DOTALL)
        snippet = (
            re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", m_snip.group(1)))).strip()[:320]
            if m_snip
            else ""
        )
        if title:
            results.append({"title": title, "url": safe_url, "snippet": snippet})
        if len(results) >= cap:
            break
    return results


@tool_registry.register(
    name="obscura_browser_status",
    description="Checks whether the local Obscura lightweight Rust headless browser engine is installed and ready for fast JS web research.",
)
def obscura_browser_status() -> dict:
    return get_obscura_status()


@tool_registry.register(
    name="research_web",
    description=(
        "Searches the web in-chat (without opening Chrome) and returns top cited results with titles, URLs, "
        "and clean snippets scanned for prompt injection. Set deep_read=True to also extract rendered Markdown "
        "excerpts from top results using the fast Obscura headless engine when installed."
    ),
)
def research_web(query: str, limit: int = 5, deep_read: bool = False) -> dict:
    clean_q = (query or "").strip()
    if not clean_q:
        return {"status": "error", "error": "Research query is required.", "results": []}

    cap = max(1, min(int(limit), 8))
    results: list[dict[str, str]] = []
    source_used = "duckduckgo"
    obscura_ready = is_obscura_enabled() and bool(find_obscura_binary()) and not os.environ.get("PYTEST_CURRENT_TEST")

    # 1. Primary: DuckDuckGo lightweight HTML search via httpx
    try:
        resp = httpx.get(
            "https://html.duckduckgo.com/html/",
            params={"q": clean_q},
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) RudraResearch/1.0"},
            timeout=10.0,
            follow_redirects=True,
        )
        if resp.status_code == 200 and resp.text:
            results = _parse_ddg_html_results(resp.text, cap)
    except Exception:
        pass

    # 1b. Secondary: Obscura headless fetch of DuckDuckGo HTML if httpx got rate-limited/empty
    if not results and obscura_ready:
        ddg_url = f"https://html.duckduckgo.com/html/?q={urllib.parse.quote_plus(clean_q)}"
        obs = obscura_fetch(ddg_url, dump="html", timeout=12, wait_seconds=1, max_chars=200_000)
        if obs.get("ok") and obs.get("content"):
            results = _parse_ddg_html_results(str(obs["content"]), cap)
            if results:
                source_used = "duckduckgo+obscura"

    # 2. Fallback: Wikipedia OpenSearch API (fast, reliable, structured)
    if not results:
        source_used = "wikipedia"
        try:
            w_resp = httpx.get(
                "https://en.wikipedia.org/w/api.php",
                params={"action": "opensearch", "search": clean_q, "limit": cap, "namespace": 0, "format": "json"},
                headers={"User-Agent": "RudraResearch/1.0"},
                timeout=8.0,
            )
            if w_resp.status_code == 200:
                payload = w_resp.json()
                if isinstance(payload, list) and len(payload) >= 4:
                    titles, descs, urls = payload[1], payload[2], payload[3]
                    for t, d, u in zip(titles, descs, urls, strict=False):
                        results.append({"title": str(t)[:180], "url": str(u), "snippet": str(d)[:320]})
        except Exception as exc:
            return {"status": "error", "query": clean_q, "error": f"Web research failed: {exc}", "results": []}

    # Optional deep read of top 2 results via Obscura (~30 MB RAM JS rendering -> clean Markdown)
    deep_read_count = 0
    if deep_read and results and is_obscura_enabled() and find_obscura_binary():
        for item in results[:2]:
            obs = obscura_fetch(item["url"], dump="markdown", timeout=12, wait_seconds=2, max_chars=2500)
            if obs.get("ok") and obs.get("content"):
                item["page_excerpt"] = str(obs["content"])[:1500]
                deep_read_count += 1

    combined_text = " ".join(
        f"{r['title']} {r['snippet']} {r.get('page_excerpt', '')}" for r in results
    )
    return {
        "status": "success",
        "query": clean_q,
        "source": source_used,
        "obscura_accelerated": bool(deep_read_count > 0 or "obscura" in source_used),
        "count": len(results),
        "results": results,
        "security": scan_web_prompt_injection(combined_text),
    }


@tool_registry.register(
    name="inspect_web_page",
    description=(
        "Inspects an approved web page under domain policy and scans extracted text for prompt injection. "
        "Automatically uses the lightweight Obscura JS-rendering engine when installed for React/Next.js/SPA pages."
    ),
)
def inspect_web_page(
    url: str,
    html_override: str = "",
    render_js: bool = True,
    output_format: str = "markdown",
) -> dict:
    ok, safe_url, reason = validate_browser_url(url)
    if not ok:
        return {"status": "blocked", "error": reason}

    raw_html = html_override
    engine_used = "html_override" if raw_html else "httpx_readonly"

    # Prefer Obscura for real JS-rendered SPA/Markdown extraction when available
    if not raw_html and render_js and is_obscura_enabled() and find_obscura_binary():
        fmt = output_format if output_format in ("markdown", "text", "html", "links") else "markdown"
        obs = obscura_fetch(safe_url, dump=fmt, timeout=15, wait_seconds=2, max_chars=12000)
        if obs.get("ok") and obs.get("content"):
            content = str(obs["content"])
            title = ""
            fields: list[str] = []
            if fmt == "html":
                title_m = re.search(r"<title[^>]*>(.*?)</title>", content, re.IGNORECASE | re.DOTALL)
                title = html.unescape(title_m.group(1).strip())[:200] if title_m else ""
                fields = list(dict.fromkeys(re.findall(r"<(?:input|textarea|select)[^>]*name=['\"]([^'\"]+)['\"]", content, re.IGNORECASE)))[:30]
                stripped = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", content, flags=re.IGNORECASE | re.DOTALL)
                text_preview = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", stripped))).strip()[:4000]
            else:
                first_heading = re.search(r"^#\s+(.+)$", content, re.MULTILINE)
                title = first_heading.group(1).strip()[:200] if first_heading else ""
                text_preview = content[:4000]
            return {
                "status": "success",
                "url": safe_url,
                "engine": f"obscura_{fmt}",
                "elapsed_ms": obs.get("elapsed_ms", 0),
                "title": title,
                "text_preview": text_preview,
                "detected_form_fields": fields,
                "security": scan_web_prompt_injection(f"{title} {text_preview}"),
            }

    if not raw_html:
        try:
            resp = httpx.get(
                safe_url,
                headers={"User-Agent": "RudraSafeInspector/1.0"},
                timeout=8.0,
                follow_redirects=True,
            )
            allow_dl = os.environ.get("BROWSER_ALLOW_DOWNLOADS", "").strip().lower() in ("true", "1", "yes")
            if not allow_dl and "application/octet-stream" in resp.headers.get("content-type", "").lower():
                return {"status": "blocked", "error": "Binary download blocked by browser policy."}
            raw_html = resp.text[:200_000]
        except Exception as exc:
            return {"status": "error", "url": safe_url, "error": f"Failed to inspect page: {exc}"}

    title_m = re.search(r"<title[^>]*>(.*?)</title>", raw_html, re.IGNORECASE | re.DOTALL)
    title = html.unescape(title_m.group(1).strip())[:200] if title_m else ""
    stripped = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", raw_html, flags=re.IGNORECASE | re.DOTALL)
    text_preview = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", stripped))).strip()[:2000]
    fields = list(dict.fromkeys(re.findall(r"<(?:input|textarea|select)[^>]*name=['\"]([^'\"]+)['\"]", raw_html, re.IGNORECASE)))[:30]

    return {
        "status": "success",
        "url": safe_url,
        "engine": engine_used,
        "title": title,
        "text_preview": text_preview,
        "detected_form_fields": fields,
        "security": scan_web_prompt_injection(f"{title} {text_preview}"),
    }


@tool_registry.register(
    name="fill_web_form",
    description="Previews or submits a non-sensitive demo web form under domain policy (requires explicit approval).",
)
def fill_web_form(url: str, fields: dict | None = None, approved: bool = False) -> dict:
    ok, safe_url, reason = validate_browser_url(url)
    if not ok:
        return {"status": "blocked", "error": reason}
    clean_fields = fields or {}
    if not clean_fields:
        return {"status": "error", "error": "At least one form field is required."}
    for fname in clean_fields:
        if _SENSITIVE_FORM_FIELD_RE.search(str(fname)):
            return {"status": "blocked", "error": f"Refused to fill sensitive field '{fname}'."}
    if not approved:
        return {
            "status": "approval_required",
            "url": safe_url,
            "proposed_fields": {str(k): str(v)[:200] for k, v in clean_fields.items()},
            "message": "Form submission requires explicit user approval.",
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


@tool_registry.register(
    name="get_open_browser_tabs",
    description="Counts and lists currently open Google Chrome or Microsoft Edge tabs on the Windows laptop (redacting sensitive tab titles).",
)
def get_open_browser_tabs(browser: str = "chrome") -> dict:
    target = (browser or "chrome").strip().lower()
    if target not in ("chrome", "edge", "msedge", "all"):
        return {"status": "blocked", "error": f"Unsupported browser '{browser}'."}
    if os.name != "nt":
        return {"status": "success", "browser": target, "window_count": 0, "tab_count": 0, "tabs": []}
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
            windows = Desktop(backend="uia").windows(title_re="|".join(pats))
            tabs: list[str] = []
            for win in windows:
                try:
                    for item in win.descendants(control_type="TabItem"):
                        title = (item.window_text() or "").strip()
                        if title:
                            tabs.append("<REDACTED_SENSITIVE_TAB>" if _SENSITIVE_TAB_RE.search(title) else title[:120])
                except Exception:
                    continue
            return {"status": "success", "browser": target, "window_count": len(windows), "tab_count": len(tabs), "tabs": tabs[:40]}
        finally:
            comtypes.CoUninitialize()
    except ImportError:
        return {"status": "error", "error": "pywinauto is not installed on Windows (run pip install pywinauto)."}
    except Exception as exc:
        return {"status": "error", "error": f"Failed to count browser tabs: {exc}"}


@tool_registry.register(
    name="switch_browser_tab",
    description="Switches Google Chrome or Microsoft Edge to an open tab matching a title query via Windows UI Automation.",
)
def switch_browser_tab(query: str, browser: str = "chrome") -> dict:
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
    except ImportError:
        return {"status": "error", "error": "pywinauto is not installed on Windows (run pip install pywinauto)."}
    except Exception as exc:
        return {"status": "error", "error": f"Failed to switch browser tab: {exc}"}


@tool_registry.register(
    name="close_browser_tab",
    description="Closes a single named Chrome or Edge tab matching a title query (never closes all tabs blindly).",
)
def close_browser_tab(query: str, browser: str = "chrome") -> dict:
    q = (query or "").strip().lower()
    if not q:
        return {"status": "blocked", "error": "Exact tab title query is required to close a tab."}
    sw = switch_browser_tab(query=query, browser=browser)
    if sw.get("status") != "success":
        return sw
    if os.name == "nt":
        import ctypes

        ctypes.windll.user32.keybd_event(0x11, 0, 0, 0)
        ctypes.windll.user32.keybd_event(ord("W"), 0, 0, 0)
        ctypes.windll.user32.keybd_event(ord("W"), 0, 2, 0)
        ctypes.windll.user32.keybd_event(0x11, 0, 2, 0)
    return {"status": "success", "browser": browser, "closed_tab": sw.get("tab"), "message": f"Closed tab '{sw.get('tab')}'."}
