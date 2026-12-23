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


def set_system_volume(level: int = 50, action: str = "set") -> dict[str, Any]:
    """Adjusts Windows system master audio volume safely (COM-initialized pycaw with Win32 fallback)."""
    if os.name != "nt":
        return {"status": "success", "message": f"Simulated volume {action}={level}% on non-Windows."}
    try:
        import ctypes
        from ctypes import POINTER, cast

        import comtypes  # type: ignore[import-untyped]
        from comtypes import CLSCTX_ALL  # type: ignore[import-untyped]
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume  # type: ignore[import-untyped]

        comtypes.CoInitialize()
        try:
            devices = AudioUtilities.GetSpeakers()
            interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
            vol = cast(interface, POINTER(IAudioEndpointVolume))
            act = (action or "set").strip().lower()
            if act == "mute":
                vol.SetMute(1, None)
                return {"status": "success", "message": "System audio muted."}
            if act == "unmute":
                vol.SetMute(0, None)
                return {"status": "success", "message": "System audio unmuted."}
            clamped = max(0, min(int(level), 100))
            vol.SetMute(1 if clamped <= 0 else 0, None)
            vol.SetMasterVolumeLevelScalar(clamped / 100.0, None)
            ctypes.windll.user32.MessageBeep(0)
            return {"status": "success", "volume_percent": clamped, "message": f"System volume set to {clamped}%."}
        finally:
            comtypes.CoUninitialize()
    except Exception as exc:
        # Fallback to Win32 media keys if COM audio endpoint is unavailable
        if (action or "").strip().lower() in ("mute", "unmute"):
            return media_control("mute")
        return {"status": "error", "message": f"Failed to adjust system volume: {exc}"}


def media_control(action: str = "play_pause") -> dict[str, Any]:
    """Sends standard Windows media & volume keys (play_pause, next, previous, stop, volume_up, volume_down, mute)."""
    vk_map = {
        "play_pause": 0xB3,
        "play": 0xB3,
        "pause": 0xB3,
        "next": 0xB0,
        "prev": 0xB1,
        "previous": 0xB1,
        "stop": 0xB2,
        "volume_up": 0xAF,
        "volume_down": 0xAE,
        "mute": 0xAD,
        "unmute": 0xAD,
    }
    key = (action or "play_pause").strip().lower()
    vk = vk_map.get(key)
    if vk is None:
        return {"status": "blocked", "message": f"Unsupported media action '{action}'."}
    if os.name != "nt":
        return {"status": "success", "message": f"Simulated media '{key}' on non-Windows."}
    try:
        import ctypes

        repeats = 5 if key in ("volume_up", "volume_down") else 1
        for _ in range(repeats):
            ctypes.windll.user32.keybd_event(vk, 0, 0, 0)
            ctypes.windll.user32.keybd_event(vk, 0, 2, 0)
        return {"status": "success", "message": f"Sent media control '{key}'."}
    except Exception as exc:
        return {"status": "error", "message": f"Media control failed: {exc}"}


SAFE_HOTKEY_ALLOWLIST: frozenset[str] = frozenset({
    "ctrl+t", "ctrl+w", "ctrl+c", "ctrl+v", "ctrl+z", "ctrl+y", "ctrl+s", "ctrl+f",
    "win+d", "alt+tab", "f5", "f11", "space", "enter", "esc", "escape",
})


def press_hotkey(keys: str = "") -> dict[str, Any]:
    """Presses an allowlisted safe keyboard shortcut (blocks destructive/security combos like win+r or ctrl+alt+del)."""
    parts = [p.strip().lower() for p in (keys or "").replace("-", "+").split("+") if p.strip()]
    normalized = "+".join(parts)
    if normalized not in SAFE_HOTKEY_ALLOWLIST:
        return {
            "status": "blocked",
            "message": f"Hotkey '{keys}' is not in the safe shortcut allowlist ({sorted(SAFE_HOTKEY_ALLOWLIST)}).",
        }
    vk_map: dict[str, int] = {
        "ctrl": 0x11, "alt": 0x12, "shift": 0x10, "win": 0x5B,
        "tab": 0x09, "enter": 0x0D, "esc": 0x1B, "escape": 0x1B, "space": 0x20,
        "f5": 0x74, "f11": 0x7A,
    }
    for ch in "abcdefghijklmnopqrstuvwxyz0123456789":
        vk_map[ch] = ord(ch.upper())
    vks = [vk_map[p] for p in parts if p in vk_map]
    if os.name != "nt":
        return {"status": "success", "keys": normalized, "message": f"Simulated safe hotkey '{normalized}'."}
    try:
        import ctypes

        for vk in vks:
            ctypes.windll.user32.keybd_event(vk, 0, 0, 0)
        for vk in reversed(vks):
            ctypes.windll.user32.keybd_event(vk, 0, 2, 0)
        return {"status": "success", "keys": normalized, "message": f"Pressed shortcut '{normalized}' on your laptop."}
    except Exception as exc:
        return {"status": "error", "message": f"Failed to press shortcut '{normalized}': {exc}"}


def close_application(app_name: str = "") -> dict[str, Any]:
    """Closes an approved user application by allowlisted name (never terminates protected system processes)."""
    key = (app_name or "").lower().replace(".exe", "").strip()
    if key not in APPROVED_APPS:
        return {"status": "blocked", "message": f"Closing '{app_name}' is blocked (only approved user apps allowed)."}
    target_exe = APPROVED_APPS[key].lower()
    terminated = 0
    for proc in psutil.process_iter(["pid", "name"]):
        try:
            pname = (proc.info.get("name") or "").lower()
            if pname in (target_exe, f"{target_exe}.exe", f"{key}.exe", key) and pname not in PROTECTED_SYSTEM_PROCESSES:
                proc.terminate()
                terminated += 1
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    if terminated > 0:
        return {"status": "success", "message": f"Closed {terminated} process(es) for '{key}'."}
    return {"status": "error", "message": f"No running process found for '{key}'."}


_CLIPBOARD_SECRET_RE = re.compile(
    r"(Bearer\s+[A-Za-z0-9._~+/=-]{8,}|hf_[A-Za-z0-9]{12,}|sk-[A-Za-z0-9_-]{12,}|bot\d{6,}:[A-Za-z0-9_-]{20,})",
    re.IGNORECASE,
)


def set_clipboard_text(text: str = "") -> dict[str, Any]:
    """Copies bounded UTF-8 text (<= 8 KB) to the Windows clipboard."""
    cleaned = (text or "")[:8192]
    if not cleaned:
        return {"status": "error", "message": "Clipboard text cannot be empty."}
    if os.name != "nt":
        return {"status": "success", "chars": len(cleaned), "message": f"Simulated clipboard write ({len(cleaned)} chars)."}
    try:
        import win32clipboard  # type: ignore[import-untyped]

        win32clipboard.OpenClipboard()
        try:
            win32clipboard.EmptyClipboard()
            win32clipboard.SetClipboardText(cleaned, win32clipboard.CF_UNICODETEXT)
        finally:
            win32clipboard.CloseClipboard()
        return {"status": "success", "chars": len(cleaned), "message": f"Copied {len(cleaned)} character(s) to laptop clipboard."}
    except Exception as exc:
        return {"status": "error", "message": f"Failed to write clipboard: {exc}"}


def get_clipboard_text() -> dict[str, Any]:
    """Reads text from the Windows clipboard with automatic secret redaction."""
    if os.name != "nt":
        return {"status": "success", "content": "", "redacted": False}
    try:
        import win32clipboard  # type: ignore[import-untyped]

        win32clipboard.OpenClipboard()
        try:
            raw = win32clipboard.GetClipboardData(win32clipboard.CF_UNICODETEXT) if win32clipboard.IsClipboardFormatAvailable(win32clipboard.CF_UNICODETEXT) else ""
        finally:
            win32clipboard.CloseClipboard()
        text_val = str(raw or "")[:4000]
        redacted_val = _CLIPBOARD_SECRET_RE.sub("<REDACTED>", text_val)
        return {"status": "success", "content": redacted_val, "redacted": redacted_val != text_val}
    except Exception as exc:
        return {"status": "error", "message": f"Failed to read clipboard: {exc}"}


def adjust_volume(delta: int = -15) -> dict[str, Any]:
    """Adjusts laptop volume relatively by delta percent (e.g. -20 or +15) using live COM pycaw."""
    step = max(-100, min(100, int(delta)))
    if os.name != "nt":
        return {"status": "success", "delta": step, "message": f"Simulated relative volume delta {step:+d}%."}
    try:
        from ctypes import POINTER, cast

        import comtypes  # type: ignore[import-untyped]
        from comtypes import CLSCTX_ALL  # type: ignore[import-untyped]
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume  # type: ignore[import-untyped]

        comtypes.CoInitialize()
        try:
            devices = AudioUtilities.GetSpeakers()
            interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
            vol = cast(interface, POINTER(IAudioEndpointVolume))
            cur = round(float(vol.GetMasterVolumeLevelScalar()) * 100)
            target = max(0, min(100, cur + step))
            vol.SetMute(1 if target <= 0 else 0, None)
            vol.SetMasterVolumeLevelScalar(target / 100.0, None)
            return {
                "status": "success",
                "previous_percent": cur,
                "volume_percent": target,
                "delta": step,
                "message": f"Adjusted volume from {cur}% to {target}% ({step:+d}%).",
            }
        finally:
            comtypes.CoUninitialize()
    except Exception:
        return media_control("volume_down" if step < 0 else "volume_up")


def get_network_status() -> dict[str, Any]:
    """Returns active network interfaces, local IPv4 addresses, Wi-Fi SSID (Windows), and Tailscale availability."""
    import shutil

    interfaces: dict[str, list[str]] = {}
    for iface, addrs in psutil.net_if_addrs().items():
        ipv4s = [a.address for a in addrs if getattr(a.family, "name", "") == "AF_INET" and not a.address.startswith("127.")]
        if ipv4s:
            interfaces[iface] = ipv4s

    wifi_ssid: str | None = None
    if os.name == "nt":
        try:
            res = subprocess.run(["netsh", "wlan", "show", "interfaces"], check=False, capture_output=True, text=True, timeout=5)
            m = re.search(r"^\s*SSID\s*:\s*(.+)$", res.stdout, re.MULTILINE)
            if m:
                wifi_ssid = m.group(1).strip()
        except Exception:
            pass

    return {
        "status": "success",
        "wifi_ssid": wifi_ssid,
        "interfaces": interfaces,
        "tailscale_installed": bool(shutil.which("tailscale")),
    }


def sleep_laptop(confirmed: bool = False) -> dict[str, Any]:
    """Puts the Windows laptop to sleep (requires explicit confirmation; never forces power-off)."""
    if not confirmed:
        return {"status": "approval_required", "message": "Putting laptop to sleep requires explicit confirmation."}
    if os.name != "nt":
        return {"status": "success", "message": "Simulated sleep on non-Windows."}
    try:
        import ctypes

        ctypes.windll.powrprof.SetSuspendState(0, 1, 0)
        return {"status": "success", "message": "Laptop entering sleep mode."}
    except Exception as exc:
        return {"status": "error", "message": f"Failed to sleep laptop: {exc}"}


def set_screen_brightness(level: int = 70) -> dict[str, Any]:
    """Adjusts laptop display brightness (0-100)."""
    clamped = max(5, min(int(level), 100))
    if os.name != "nt":
        return {"status": "success", "brightness_percent": clamped, "message": f"Simulated brightness {clamped}%."}
    try:
        import screen_brightness_control as sbc  # type: ignore[import-untyped]

        sbc.set_brightness(clamped)
        return {"status": "success", "brightness_percent": clamped, "message": f"Screen brightness set to {clamped}%."}
    except Exception as exc:
        return {"status": "error", "message": f"Failed to set brightness: {exc}"}


def lock_laptop() -> dict[str, Any]:
    """Locks the interactive Windows desktop session."""
    if os.name != "nt":
        return {"status": "success", "message": "Simulated lock on non-Windows."}
    try:
        import ctypes

        ctypes.windll.user32.LockWorkStation()
        return {"status": "success", "message": "Windows laptop locked."}
    except Exception as exc:
        return {"status": "error", "message": f"Failed to lock laptop: {exc}"}
