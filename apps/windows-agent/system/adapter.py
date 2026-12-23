"""Typed, allowlisted Windows system adapter (no unrestricted PowerShell)."""
from __future__ import annotations

import os
import platform
import re
import shlex
import socket
import subprocess
import time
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


def get_system_status(redact_identifiers: bool = False) -> dict[str, Any]:
    cpu = psutil.cpu_percent(interval=0.2)
    mem = psutil.virtual_memory()
    disk = psutil.disk_usage("/")
    batt = psutil.sensors_battery()
    uptime_seconds = max(0, round(time.time() - psutil.boot_time()))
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
        "hostname": "<REDACTED_HOST>" if redact_identifiers else socket.gethostname(),
        "uptime_seconds": uptime_seconds,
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


PROTECTED_SYSTEM_PROCESSES: frozenset[str] = frozenset({
    "system", "smss.exe", "csrss.exe", "wininit.exe", "services.exe",
    "lsass.exe", "svchost.exe", "explorer.exe", "dwm.exe", "winlogon.exe",
    "systemd", "init", "sshd",
})


def focus_application(app_name: str = "") -> dict[str, Any]:
    """Focuses an approved running application (restricted to APPROVED_APPS)."""
    key = (app_name or "").strip().lower()
    if key not in APPROVED_APPS:
        return {"status": "blocked", "error": f"Application '{app_name}' is not in the approved focus allowlist."}

    target_exe = APPROVED_APPS[key].lower()
    matched_pids: list[int] = []
    for proc in psutil.process_iter(["pid", "name"]):
        try:
            pname = (proc.info.get("name") or "").lower()
            if pname in (target_exe, f"{target_exe}.exe", key):
                matched_pids.append(int(proc.info["pid"]))
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue

    if not matched_pids:
        return {"status": "error", "error": f"Approved application '{key}' is not currently running."}

    return {
        "status": "success",
        "app": key,
        "matched_pids": matched_pids[:5],
        "message": f"Verified running approved application '{key}' (pid={matched_pids[0]}).",
    }


def close_application_verified(
    pid: int = 0,
    expected_process_name: str = "",
    confirmed: bool = False,
) -> dict[str, Any]:
    """Closes a single running process ONLY with exact PID + process name verification, allowlist match, and explicit confirmation."""
    if not confirmed:
        return {
            "status": "approval_required",
            "error": "Closing a running process requires explicit confirmation with exact PID and process name.",
        }
    if int(pid) <= 4:
        return {"status": "blocked", "error": "Refused to terminate system/kernel PID."}

    clean_expected = (expected_process_name or "").strip().lower()
    if not clean_expected:
        return {"status": "blocked", "error": "expected_process_name is required for exact process identity verification."}
    if clean_expected in PROTECTED_SYSTEM_PROCESSES or f"{clean_expected}.exe" in PROTECTED_SYSTEM_PROCESSES:
        return {"status": "blocked", "error": f"Refused to terminate protected system process '{expected_process_name}'."}

    allowed_names = {v.lower() for v in APPROVED_APPS.values()} | {f"{v.lower()}.exe" for v in APPROVED_APPS.values()} | set(APPROVED_APPS.keys())
    if clean_expected not in allowed_names:
        return {"status": "blocked", "error": f"Process '{expected_process_name}' is not in the approved user-app allowlist."}

    try:
        proc = psutil.Process(int(pid))
        actual_name = (proc.name() or "").lower()
        if actual_name != clean_expected and actual_name != f"{clean_expected}.exe":
            return {
                "status": "blocked",
                "error": f"Exact process identity mismatch for PID {pid}: expected '{clean_expected}', found '{actual_name}'.",
            }
        proc.terminate()
        return {
            "status": "success",
            "pid": int(pid),
            "process_name": actual_name,
            "message": f"Terminated verified process '{actual_name}' (pid={pid}).",
        }
    except psutil.NoSuchProcess:
        return {"status": "error", "error": f"Process PID {pid} no longer exists."}
    except psutil.AccessDenied:
        return {"status": "error", "error": f"Access denied terminating PID {pid}."}
