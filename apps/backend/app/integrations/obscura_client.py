"""Obscura Lightweight Rust Headless Browser Client (h4ckf0r0day/obscura).

Provides fast (~30 MB RAM), V8 JS-capable page rendering, Markdown/HTML/link extraction,
and optional screenshot capture for RUDRA's web research & inspection tools without the
heavy memory overhead of launching full Chromium.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

_ALLOWED_DUMPS = frozenset({"markdown", "text", "html", "links"})
_CACHED_VERSION: dict[str, str] = {}


def is_obscura_enabled() -> bool:
    raw = (os.environ.get("OBSCURA_ENABLED") or "true").strip().lower()
    return raw not in ("0", "false", "no", "off")


def find_obscura_binary() -> str | None:
    """Locates the local obscura executable via OBSCURA_BIN, PATH, or default user install directories."""
    env_bin = (os.environ.get("OBSCURA_BIN") or "").strip()
    if env_bin:
        p = Path(env_bin).expanduser()
        if p.is_file():
            return str(p)

    on_path = shutil.which("obscura")
    if on_path:
        return on_path

    candidates: list[Path] = []
    if os.name == "nt":
        local_app = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        candidates.extend([
            Path(local_app) / "Programs" / "Obscura" / "obscura.exe",
            Path.home() / "scoop" / "shims" / "obscura.exe",
        ])
    else:
        candidates.extend([
            Path.home() / ".local" / "bin" / "obscura",
            Path("/usr/local/bin/obscura"),
        ])

    for cand in candidates:
        if cand.is_file():
            return str(cand)
    return None


def get_obscura_version(binary_path: str) -> str:
    if binary_path in _CACHED_VERSION:
        return _CACHED_VERSION[binary_path]
    try:
        proc = subprocess.run(
            [binary_path, "--version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
            check=False,
        )
        ver = (proc.stdout or proc.stderr or "").strip().splitlines()[0] if (proc.stdout or proc.stderr) else ""
        if ver:
            _CACHED_VERSION[binary_path] = ver
        return ver
    except Exception:
        return ""


def get_obscura_status() -> dict[str, Any]:
    """Reports whether Obscura is installed, enabled, and ready for fast headless JS browsing."""
    enabled = is_obscura_enabled()
    exe = find_obscura_binary()
    if not exe:
        return {
            "status": "not_installed",
            "installed": False,
            "enabled": enabled,
            "binary_path": None,
            "version": None,
            "install_hint": "Run `python scripts/install_obscura.py` to install Obscura (~30 MB RAM Rust headless browser).",
        }
    version = get_obscura_version(exe)
    return {
        "status": "ready" if enabled else "disabled",
        "installed": True,
        "enabled": enabled,
        "binary_path": exe,
        "version": version or "unknown",
        "mcp_command": f'"{exe}" mcp --slim --http --host 127.0.0.1 --port 3000',
        "capabilities": ["js_render", "markdown", "text", "html", "links", "screenshot", "mcp", "cdp"],
    }


def obscura_fetch(
    url: str,
    *,
    dump: str = "markdown",
    timeout: int = 15,
    wait_seconds: int = 2,
    selector: str = "",
    screenshot_path: str | None = None,
    obey_robots: bool = False,
    max_chars: int = 24000,
) -> dict[str, Any]:
    """Renders a validated public HTTP(S) URL with Obscura and returns clean extracted content."""
    if not is_obscura_enabled():
        return {"ok": False, "error": "Obscura is disabled via OBSCURA_ENABLED=false."}

    exe = find_obscura_binary()
    if not exe:
        return {"ok": False, "error": "Obscura binary not installed (run `python scripts/install_obscura.py`)."}

    mode = (dump or "markdown").strip().lower()
    if mode not in _ALLOWED_DUMPS:
        return {"ok": False, "error": f"Unsupported Obscura dump format '{dump}'."}

    bounded_timeout = max(5, min(int(timeout), 45))
    bounded_wait = max(0, min(int(wait_seconds), 10))

    cmd = [
        exe,
        "fetch",
        "--dump",
        mode,
        "-q",
        "--timeout",
        str(bounded_timeout),
        "--wait",
        str(bounded_wait),
    ]
    if selector.strip():
        cmd.extend(["--selector", selector.strip()[:200]])
    if obey_robots:
        cmd.append("--obey-robots")
    if screenshot_path:
        cmd.extend(["--screenshot", str(screenshot_path)])
    cmd.append(url)

    started = time.perf_counter()
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=bounded_timeout + 8,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return {"ok": False, "engine": "obscura", "url": url, "error": f"Obscura fetch timed out after {bounded_timeout}s."}
    except Exception as exc:
        return {"ok": False, "engine": "obscura", "url": url, "error": f"Obscura execution failed: {exc}"}

    elapsed_ms = int((time.perf_counter() - started) * 1000)
    stdout = (proc.stdout or "").strip()
    stderr = (proc.stderr or "").strip()

    if proc.returncode != 0 and not stdout:
        return {
            "ok": False,
            "engine": "obscura",
            "url": url,
            "elapsed_ms": elapsed_ms,
            "error": (stderr or f"Obscura exited with status {proc.returncode}")[:400],
        }

    return {
        "ok": True,
        "engine": "obscura",
        "url": url,
        "dump": mode,
        "content": stdout[:max_chars],
        "truncated": len(stdout) > max_chars,
        "elapsed_ms": elapsed_ms,
        "screenshot_path": str(screenshot_path) if screenshot_path and Path(screenshot_path).exists() else None,
    }
