"""Typed, allowlisted Windows system adapter (no unrestricted PowerShell)."""
from __future__ import annotations

import os
import platform
import re
import shlex
import socket
import subprocess
import urllib.parse
from typing import Any

import httpx
import psutil

AGENT_VERSION = "0.2.0"

SAFE_SHELL_ALLOWLIST: frozenset[str] = frozenset({
    "get-date",
    "hostname",
    "whoami",
    "get-location",
    "pwd",
    "python --version",
    "git status",
    "git branch",
    "git rev-parse --short head",
})

SHELL_METACHAR_RE = re.compile(r"[;&|`$><\r\n]")

APPROVED_APPS: dict[str, str] = {
    "notepad": "notepad.exe",
    "calc": "calc.exe",
    "calculator": "calc.exe",
    "explorer": "explorer.exe",
    "code": "code",
    "vscode": "code",
    "chrome": "chrome",
    "edge": "msedge",
}


def get_system_status() -> dict[str, Any]:
    cpu = psutil.cpu_percent(interval=0.2)
    mem = psutil.virtual_memory()
    disk = psutil.disk_usage("/")
    batt = psutil.sensors_battery()
    battery_info: dict[str, Any]
    if batt:
        battery_info = {
            "percent": round(batt.percent, 1),
            "power_plugged": bool(batt.power_plugged),
        }
    else:
        battery_info = {"status": "no_battery"}

    return {
        "status": "success",
        "agent_version": AGENT_VERSION,
        "os": f"{platform.system()} {platform.release()}",
        "hostname": socket.gethostname(),
        "cpu_usage_percent": cpu,
        "ram_percent": mem.percent,
        "ram_used_gb": round((mem.total - mem.available) / (1024 ** 3), 2),
        "ram_total_gb": round(mem.total / (1024 ** 3), 2),
        "disk_free_gb": round(disk.free / (1024 ** 3), 2),
        "disk_percent": disk.percent,
        "battery": battery_info,
    }


def list_running_applications() -> dict[str, Any]:
    ignore = (
        "svchost", "system", "registry", "smss", "csrss", "wininit",
        "services", "lsass", "fontdrvhost", "dwm", "conhost", "runtimebroker",
    )
    apps: set[str] = set()
    for proc in psutil.process_iter(["name"]):
        try:
            name = proc.info["name"] or ""
            if name.lower().endswith(".exe") and not name.lower().startswith(ignore):
                apps.add(name[:-4])
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    return {"status": "success", "running_apps_count": len(apps), "apps": sorted(apps)[:40]}


def open_application(app_name: str = "") -> dict[str, Any]:
    key = (app_name or "").strip().lower()
    if key not in APPROVED_APPS:
        return {
            "status": "blocked",
            "message": f"Application '{app_name}' is not in the Windows agent allowlist.",
        }
    target = APPROVED_APPS[key]
    try:
        if os.name == "nt":
            os.startfile(target)  # type: ignore[attr-defined]
        else:
            subprocess.Popen([target], close_fds=True)
        return {"status": "success", "message": f"Launched approved application '{key}'."}
    except Exception as exc:
        return {"status": "error", "message": f"Failed to launch '{key}': {exc}"}


def run_allowlisted_command(command: str = "") -> dict[str, Any]:
    cleaned = (command or "").strip()
    if not cleaned or SHELL_METACHAR_RE.search(cleaned):
        return {"status": "blocked", "error": "Shell metacharacters or empty command blocked."}
    normalized = " ".join(cleaned.lower().split())
    if normalized not in SAFE_SHELL_ALLOWLIST:
        return {"status": "blocked", "error": f"Command '{cleaned}' is not in the read-only allowlist."}
    posix_map = {"get-date": ["date"], "get-location": ["pwd"]}
    argv = (
        ["powershell", "-NoProfile", "-Command", cleaned]
        if os.name == "nt"
        else posix_map.get(normalized, shlex.split(cleaned))
    )
    try:
        res = subprocess.run(
            argv,
            check=False,
            capture_output=True,
            text=True,
            timeout=15,
        )
        return {
            "status": "success" if res.returncode == 0 else "failed",
            "returncode": res.returncode,
            "stdout": (res.stdout or "").strip(),
            "stderr": (res.stderr or "").strip(),
        }
    except subprocess.TimeoutExpired:
        return {"status": "timeout", "error": "Command timed out."}
    except Exception as exc:
        return {"status": "error", "error": str(exc)}


def check_local_http_health(url: str = "http://127.0.0.1:8000/api/v1/health") -> dict[str, Any]:
    """Safe localhost-only HTTP health probe for project health verification workflows."""
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("http", "https") or parsed.hostname not in ("127.0.0.1", "localhost"):
        return {"status": "blocked", "error": "Health checks are restricted to localhost/127.0.0.1 only."}
    try:
        resp = httpx.get(url, timeout=5.0)
        return {
            "status": "success" if 200 <= resp.status_code < 400 else "failed",
            "http_status": resp.status_code,
            "url": url,
            "body_preview": resp.text[:300],
        }
    except Exception as exc:
        return {"status": "error", "url": url, "error": str(exc)}
