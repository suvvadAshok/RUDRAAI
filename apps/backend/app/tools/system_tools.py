import os
import platform
import re
import shutil
import subprocess

import psutil

from app.observability.redaction import redact_secrets
from app.tools.registry import tool_registry


@tool_registry.register(
    name="get_system_status",
    description="Gets the current status of the laptop including CPU usage, RAM memory usage, Disk space, Battery level, and OS info.",
)
def get_system_status() -> dict:
    cpu_percent = psutil.cpu_percent(interval=0.5)
    memory = psutil.virtual_memory()
    disk = psutil.disk_usage("/")

    battery_info = {}
    battery = psutil.sensors_battery()
    if battery:
        battery_info = {
            "percent": battery.percent,
            "power_plugged": battery.power_plugged,
            "time_left_minutes": round(battery.secsleft / 60, 1) if battery.secsleft > 0 else "Charging/Full",
        }
    else:
        battery_info = {"status": "Desktop / No battery detected"}

    return {
        "os": platform.system() + " " + platform.release(),
        "cpu_usage_percent": cpu_percent,
        "ram_used_gb": round((memory.total - memory.available) / (1024 ** 3), 2),
        "ram_total_gb": round(memory.total / (1024 ** 3), 2),
        "ram_percent": memory.percent,
        "disk_free_gb": round(disk.free / (1024 ** 3), 2),
        "disk_total_gb": round(disk.total / (1024 ** 3), 2),
        "disk_percent": disk.percent,
        "battery": battery_info,
    }


@tool_registry.register(
    name="diagnose_laptop_performance",
    description="Diagnoses why the laptop is slow by inspecting CPU, RAM, disk usage, and the top memory- and CPU-consuming applications.",
)
def diagnose_laptop_performance(top_n: int = 6) -> dict:
    limit = max(3, min(15, int(top_n)))
    cpu_percent = psutil.cpu_percent(interval=0.5)
    memory = psutil.virtual_memory()
    disk = psutil.disk_usage("/")

    ram_by_app: dict[str, dict] = {}
    cpu_by_app: dict[str, float] = {}

    for proc in psutil.process_iter(["name", "memory_info", "cpu_times"]):
        try:
            raw_name = (proc.info.get("name") or "").strip()
            if not raw_name or raw_name.lower() in ("system idle process", "idle"):
                continue
            app_name = raw_name[:-4] if raw_name.lower().endswith(".exe") else raw_name
            mem_info = proc.info.get("memory_info")
            rss_mb = (mem_info.rss / (1024 * 1024)) if mem_info else 0.0
            entry = ram_by_app.setdefault(app_name, {"name": app_name, "ram_mb": 0.0, "processes": 0})
            entry["ram_mb"] += rss_mb
            entry["processes"] += 1

            ct = proc.info.get("cpu_times")
            if ct:
                cpu_by_app[app_name] = cpu_by_app.get(app_name, 0.0) + float(ct.user + ct.system)
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            pass

    top_ram = sorted(ram_by_app.values(), key=lambda x: x["ram_mb"], reverse=True)[:limit]
    for item in top_ram:
        item["ram_mb"] = round(item["ram_mb"], 1)

    top_cpu = [
        {"name": name, "cpu_seconds": round(sec, 1)}
        for name, sec in sorted(cpu_by_app.items(), key=lambda kv: kv[1], reverse=True)[:limit]
    ]

    findings: list[str] = []
    if memory.percent >= 80.0:
        findings.append(
            f"High RAM pressure ({memory.percent:.1f}% used, only {round(memory.available / (1024 ** 3), 2)} GB free) — Windows is likely swapping to disk, which causes noticeable slowdowns."
        )
    if cpu_percent >= 75.0:
        findings.append(f"High CPU load ({cpu_percent:.1f}%) is actively saturating the processor.")
    if disk.percent >= 90.0 or (disk.free / (1024 ** 3)) < 10.0:
        findings.append(f"Low free disk space ({round(disk.free / (1024 ** 3), 2)} GB free, {disk.percent:.1f}% full).")
    if not findings:
        findings.append("CPU, RAM, and disk levels look moderate right now; any brief lag may be from background updates, disk I/O, or a cold local AI model load.")

    return {
        "status": "success",
        "os": platform.system() + " " + platform.release(),
        "cpu_usage_percent": cpu_percent,
        "ram_percent": memory.percent,
        "ram_used_gb": round((memory.total - memory.available) / (1024 ** 3), 2),
        "ram_available_gb": round(memory.available / (1024 ** 3), 2),
        "ram_total_gb": round(memory.total / (1024 ** 3), 2),
        "disk_free_gb": round(disk.free / (1024 ** 3), 2),
        "disk_percent": disk.percent,
        "top_ram_apps": top_ram,
        "top_cpu_apps": top_cpu,
        "findings": findings,
    }


@tool_registry.register(
    name="get_health_status",
    description="Gets user health, screen session time, eye break timer, hydration status, active window, and posture stats.",
)
def get_health_status() -> dict:
    from app.services.health_monitor_service import health_monitor_service
    status = health_monitor_service.get_status()
    return {
        "current_session_minutes": status.current_session_minutes,
        "total_daily_screen_minutes": status.total_daily_minutes,
        "is_user_idle": status.is_user_idle,
        "active_window": status.active_window,
        "minutes_since_last_eye_break": status.last_eye_break_minutes_ago,
        "minutes_since_last_water": status.last_hydration_minutes_ago,
        "minutes_since_last_posture_check": status.last_posture_minutes_ago,
        "active_alerts_count": len(status.active_alerts),
    }


@tool_registry.register(
    name="open_application",
    description="Opens or launches an application on the laptop (e.g., 'notepad', 'calculator', 'chrome', 'spotify', 'code', 'explorer', 'edge', 'cmd').",
)
def open_application(app_name: str) -> dict:
    app_mapping = {
        "notepad": "notepad.exe",
        "calc": "calc.exe",
        "calculator": "calc.exe",
        "chrome": "chrome",
        "google chrome": "chrome",
        "edge": "msedge",
        "microsoft edge": "msedge",
        "firefox": "firefox",
        "spotify": "spotify",
        "code": "code",
        "vscode": "code",
        "vs code": "code",
        "visual studio code": "code",
        "explorer": "explorer.exe",
        "file explorer": "explorer.exe",
        "cmd": "cmd.exe",
        "command prompt": "cmd.exe",
        "powershell": "powershell.exe",
        "terminal": "wt.exe",
        "windows terminal": "wt.exe",
        "task manager": "taskmgr.exe",
        "settings": "ms-settings:",
        "paint": "mspaint.exe",
        "word": "winword",
        "excel": "excel",
        "powerpoint": "powerpnt",
        "vlc": "vlc",
        "whatsapp": "whatsapp:",
        "telegram": "tg:",
    }

    clean = app_name.lower().strip()
    target = app_mapping.get(clean, app_name.strip())

    try:
        if platform.system().lower() == "windows":
            # Use Windows shell start / os.startfile so App Paths (chrome, msedge, winword, etc.) and URI schemes resolve properly
            try:
                os.startfile(target)
            except OSError:
                res = subprocess.run(
                    ["cmd", "/c", "start", "", target],
                    check=False,
                    capture_output=True,
                    text=True,
                    timeout=8,
                )
                if res.returncode != 0:
                    err = (res.stderr or res.stdout or "").strip()
                    return {"status": "error", "message": f"Could not launch '{app_name}': {err or 'Application not found'}"}
        else:
            subprocess.Popen(target, shell=True)
        return {"status": "success", "message": f"Successfully launched '{app_name}' on your laptop."}
    except Exception as e:
        return {"status": "error", "message": f"Failed to launch '{app_name}': {e!s}"}


@tool_registry.register(
    name="close_application",
    description="Closes or terminates a running application by name (e.g., 'notepad', 'chrome', 'spotify', 'calc').",
)
def close_application(app_name: str) -> dict:
    name_clean = app_name.lower().replace(".exe", "").strip()
    terminated_count = 0

    for proc in psutil.process_iter(["pid", "name"]):
        try:
            p_name = proc.info["name"].lower()
            if name_clean in p_name:
                proc.terminate()
                terminated_count += 1
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            pass

    if terminated_count > 0:
        return {"status": "success", "message": f"Terminated {terminated_count} process(es) matching '{app_name}'."}
    return {"status": "not_found", "message": f"No running application found matching '{app_name}'."}


@tool_registry.register(
    name="list_running_applications",
    description="Lists the names of notable applications and processes currently running on the laptop.",
)
def list_running_applications() -> dict:
    apps = set()
    for proc in psutil.process_iter(["name"]):
        try:
            name = proc.info["name"]
            if name.endswith(".exe") and not name.lower().startswith(("svchost", "system", "registry", "smss", "csrss", "wininit", "services", "lsass", "fontdrvhost", "dwm")):
                apps.add(name.replace(".exe", ""))
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass

    return {
        "running_apps_count": len(apps),
        "apps": sorted(list(apps))[:40],
    }


@tool_registry.register(
    name="set_system_volume",
    description="Sets the master sound volume level of the laptop from 0 to 100 percent or mutes.",
)
def set_system_volume(level: int) -> dict:
    # Bound between 0 and 100
    level = max(0, min(100, int(level)))

    try:
        ps_script = f"""
$code = @'
using System;
using System.Runtime.InteropServices;

[Guid("5CDF2C82-841E-4546-9722-0CF74078229A"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
public interface IAudioEndpointVolume {{
    int RegisterControlChangeNotify(IntPtr pNotify);
    int UnregisterControlChangeNotify(IntPtr pNotify);
    int GetChannelCount(out uint pnChannelCount);
    int SetMasterVolumeLevel(float fLevelDB, ref Guid pguidEventContext);
    int SetMasterVolumeLevelScalar(float fLevel, ref Guid pguidEventContext);
    int GetMasterVolumeLevel(out float pfLevelDB);
    int GetMasterVolumeLevelScalar(out float pfLevel);
    int SetChannelVolumeLevel(uint nChannel, float fLevelDB, ref Guid pguidEventContext);
    int SetChannelVolumeLevelScalar(uint nChannel, float fLevel, ref Guid pguidEventContext);
    int GetChannelVolumeLevel(uint nChannel, out float pfLevelDB);
    int GetChannelVolumeLevelScalar(uint nChannel, out float pfLevel);
    int SetMute([MarshalAs(UnmanagedType.Bool)] bool bMute, ref Guid pguidEventContext);
    int GetMute(out bool pbMute);
}}

[Guid("D666063F-1587-4E43-81F1-B948E807363F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
public interface IMMDevice {{
    int Activate(ref Guid iid, uint dwClsCtx, IntPtr pActivationParams, [MarshalAs(UnmanagedType.IUnknown)] out object ppInterface);
}}

[Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
public interface IMMDeviceEnumerator {{
    int EnumAudioEndpoints(int dataFlow, int dwStateMask, out IntPtr ppDevices);
    int GetDefaultAudioEndpoint(int dataFlow, int role, out IMMDevice ppEndpoint);
}}

[ComImport, Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")]
public class MMDeviceEnumeratorComObject {{}}

public class RudraAudioControl {{
    public static void SetVolume(float level) {{
        var enumerator = (IMMDeviceEnumerator)(new MMDeviceEnumeratorComObject());
        IMMDevice dev;
        Marshal.ThrowExceptionForHR(enumerator.GetDefaultAudioEndpoint(0, 1, out dev));
        Guid iid = typeof(IAudioEndpointVolume).GUID;
        object obj;
        Marshal.ThrowExceptionForHR(dev.Activate(ref iid, 23, IntPtr.Zero, out obj));
        var epv = (IAudioEndpointVolume)obj;
        Guid ctx = Guid.Empty;
        Marshal.ThrowExceptionForHR(epv.SetMute(level <= 0.0f, ref ctx));
        Marshal.ThrowExceptionForHR(epv.SetMasterVolumeLevelScalar(level, ref ctx));
    }}
}}
'@
Add-Type -TypeDefinition $code
[RudraAudioControl]::SetVolume([float]{level / 100.0})
"""
        res = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_script],
            check=False,
            capture_output=True,
            text=True,
            timeout=10,
        )
        if res.returncode != 0:
            err = (res.stderr or res.stdout or "").strip()
            return {"status": "error", "message": f"Failed to set volume: {err}"}
        return {"status": "success", "message": f"Laptop volume set to {level}%."}
    except Exception as e:
        return {"status": "error", "message": f"Failed to set volume: {e!s}"}


@tool_registry.register(
    name="media_control",
    description="Controls media playback on the laptop: 'play_pause', 'next', 'previous', 'stop', 'mute', 'volume_up', 'volume_down'.",
)
def media_control(action: str) -> dict:
    # Win32 Virtual-Key Codes
    key_codes = {
        "play_pause": 0xB3,  # VK_MEDIA_PLAY_PAUSE
        "play": 0xB3,
        "pause": 0xB3,
        "next": 0xB0,        # VK_MEDIA_NEXT_TRACK
        "previous": 0xB1,    # VK_MEDIA_PREV_TRACK
        "prev": 0xB1,
        "stop": 0xB2,        # VK_MEDIA_STOP
        "volume_up": 0xAF,   # VK_VOLUME_UP
        "volume_down": 0xAE, # VK_VOLUME_DOWN
        "mute": 0xAD,        # VK_VOLUME_MUTE
        "unmute": 0xAD,
    }

    act = action.lower().strip()
    vk_code = key_codes.get(act)
    if not vk_code:
        return {"status": "error", "message": f"Unknown media action '{action}'. Supported: {list(key_codes.keys())}"}

    try:
        if platform.system().lower() == "windows":
            import ctypes
            KEYEVENTF_KEYUP = 0x0002
            repeats = 5 if act in ("volume_up", "volume_down") else 1
            for _ in range(repeats):
                ctypes.windll.user32.keybd_event(vk_code, 0, 0, 0)
                ctypes.windll.user32.keybd_event(vk_code, 0, KEYEVENTF_KEYUP, 0)
            return {"status": "success", "message": f"Triggered laptop media action '{act}'."}
        return {"status": "error", "message": "Media key simulation is only supported on Windows."}
    except Exception as e:
        return {"status": "error", "message": f"Failed to perform media action: {e!s}"}


@tool_registry.register(
    name="set_screen_brightness",
    description="Sets the laptop screen brightness percentage (0-100).",
)
def set_screen_brightness(level: int) -> dict:
    level = max(0, min(100, int(level)))
    try:
        ps_cmd = f"(Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightnessMethods).WmiSetBrightness(1, {level})"
        res = subprocess.run(["powershell", "-NoProfile", "-Command", ps_cmd], check=False, capture_output=True, text=True, timeout=8)
        if res.returncode != 0:
            err = (res.stderr or res.stdout or "").strip()
            return {"status": "error", "message": f"Failed to set brightness: {err}"}
        return {"status": "success", "message": f"Laptop screen brightness set to {level}%."}
    except Exception as e:
        return {"status": "error", "message": f"Failed to set brightness: {e!s}"}


@tool_registry.register(
    name="lock_laptop",
    description="Locks the Windows laptop screen immediately.",
)
def lock_laptop() -> dict:
    try:
        if platform.system().lower() == "windows":
            import ctypes
            ctypes.windll.user32.LockWorkStation()
            return {"status": "success", "message": "Locked your laptop screen."}
        return {"status": "error", "message": "Lock workstation is only supported on Windows."}
    except Exception as e:
        return {"status": "error", "message": f"Failed to lock laptop: {e!s}"}


@tool_registry.register(
    name="press_hotkey",
    description="Presses a keyboard shortcut on the laptop such as 'ctrl+t' (new tab), 'ctrl+w' (close tab), 'win+d' (show desktop), 'alt+tab' (switch window), 'f5' (refresh).",
)
def press_hotkey(keys: str) -> dict:
    vk_map = {
        "ctrl": 0x11, "control": 0x11, "alt": 0x12, "shift": 0x10, "win": 0x5B,
        "tab": 0x09, "enter": 0x0D, "esc": 0x1B, "escape": 0x1B, "space": 0x20,
        "f4": 0x73, "f5": 0x74, "f11": 0x7A,
    }
    for ch in "abcdefghijklmnopqrstuvwxyz0123456789":
        vk_map[ch] = ord(ch.upper())

    parts = [p.strip().lower() for p in keys.replace("-", "+").split("+") if p.strip()]
    vks = [vk_map[p] for p in parts if p in vk_map]
    if not vks:
        return {"status": "error", "message": f"Unsupported shortcut '{keys}'."}
    try:
        if platform.system().lower() == "windows":
            import ctypes
            KEYEVENTF_KEYUP = 0x0002
            for vk in vks:
                ctypes.windll.user32.keybd_event(vk, 0, 0, 0)
            for vk in reversed(vks):
                ctypes.windll.user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)
            return {"status": "success", "message": f"Pressed shortcut '{keys}' on your laptop."}
        return {"status": "error", "message": "Keyboard shortcuts are only supported on Windows."}
    except Exception as e:
        return {"status": "error", "message": f"Failed to press shortcut '{keys}': {e!s}"}


_SENSITIVE_WINDOW_RE = re.compile(
    r"(1password|bitwarden|keepass|lastpass|keychain|incognito|inprivate|\.env\b|password|bank|credential|secret)",
    re.IGNORECASE,
)


def _sanitize_window_title(raw: str) -> tuple[str, bool]:
    title = (raw or "").strip() or "Desktop"
    if _SENSITIVE_WINDOW_RE.search(title):
        return "<REDACTED_SENSITIVE_WINDOW>", True
    return title[:160], False


@tool_registry.register(
    name="list_open_windows",
    description="Lists currently visible top-level windows on the laptop with sensitive/incognito titles automatically redacted.",
)
def list_open_windows() -> dict:
    if os.name != "nt":
        return {"status": "success", "count": 0, "windows": []}
    import ctypes

    user32 = ctypes.windll.user32
    windows: list[dict] = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def _enum_cb(hwnd, _lparam):
        if user32.IsWindowVisible(hwnd):
            length = user32.GetWindowTextLengthW(hwnd)
            if length > 0:
                buf = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buf, length + 1)
                raw = (buf.value or "").strip()
                if raw and raw != "Program Manager":
                    safe, is_redacted = _sanitize_window_title(raw)
                    pid = ctypes.c_ulong(0)
                    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                    windows.append({"hwnd": int(hwnd), "pid": int(pid.value), "title": safe, "redacted": is_redacted})
        return True

    user32.EnumWindows(_enum_cb, 0)
    return {"status": "success", "count": len(windows), "windows": windows[:40]}


@tool_registry.register(
    name="switch_to_window",
    description="Restores and brings an open desktop window matching a title query to the foreground.",
)
def switch_to_window(title_query: str) -> dict:
    q = (title_query or "").strip().lower()
    if not q:
        return {"status": "error", "message": "title_query is required."}
    if os.name != "nt":
        return {"status": "success", "message": f"Simulated switch_to_window('{title_query}') on non-Windows."}
    import ctypes

    listed = list_open_windows()
    for w in listed.get("windows") or []:
        if not w.get("redacted") and q in str(w.get("title", "")).lower():
            hwnd = int(w["hwnd"])
            user32 = ctypes.windll.user32
            user32.ShowWindow(hwnd, 9)
            user32.SetForegroundWindow(hwnd)
            return {"status": "success", "window": w["title"], "pid": w["pid"], "message": f"Switched to '{w['title']}'."}
    return {"status": "error", "message": f"No visible window found matching '{title_query}'."}


@tool_registry.register(
    name="manage_window",
    description="Manages a window's state on the laptop: 'minimize', 'maximize', 'restore', 'snap_left', or 'snap_right'.",
)
def manage_window(action: str = "minimize", title_query: str = "") -> dict:
    act = (action or "").strip().lower()
    if act not in ("minimize", "maximize", "restore", "snap_left", "snap_right"):
        return {"status": "blocked", "message": f"Unsupported window action '{action}'."}
    if os.name != "nt":
        return {"status": "success", "action": act, "message": f"Simulated manage_window('{act}') on non-Windows."}
    import ctypes

    user32 = ctypes.windll.user32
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
        user32.ShowWindow(hwnd, 6)
    elif act == "maximize":
        user32.ShowWindow(hwnd, 3)
    elif act == "restore":
        user32.ShowWindow(hwnd, 9)
    elif act in ("snap_left", "snap_right"):
        vk_arrow = 0x25 if act == "snap_left" else 0x27
        user32.keybd_event(0x5B, 0, 0, 0)
        user32.keybd_event(vk_arrow, 0, 0, 0)
        user32.keybd_event(vk_arrow, 0, 2, 0)
        user32.keybd_event(0x5B, 0, 2, 0)
    return {"status": "success", "action": act, "window": title, "message": f"Applied '{act}' to {title}."}


@tool_registry.register(
    name="set_clipboard_text",
    description="Copies bounded UTF-8 text (up to 8 KB) to the Windows clipboard.",
)
def set_clipboard_text(text: str) -> dict:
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


@tool_registry.register(
    name="get_clipboard_text",
    description="Reads text from the Windows clipboard with automatic secret redaction.",
)
def get_clipboard_text() -> dict:
    if os.name != "nt":
        return {"status": "success", "content": "", "redacted": False}
    try:
        import win32clipboard  # type: ignore[import-untyped]

        win32clipboard.OpenClipboard()
        try:
            raw = (
                win32clipboard.GetClipboardData(win32clipboard.CF_UNICODETEXT)
                if win32clipboard.IsClipboardFormatAvailable(win32clipboard.CF_UNICODETEXT)
                else ""
            )
        finally:
            win32clipboard.CloseClipboard()
        text_val = str(raw or "")[:4000]
        redacted_val = redact_secrets(text_val)
        return {"status": "success", "content": redacted_val, "redacted": redacted_val != text_val}
    except Exception as exc:
        return {"status": "error", "message": f"Failed to read clipboard: {exc}"}


@tool_registry.register(
    name="adjust_volume",
    description="Adjusts the laptop volume relatively by a positive or negative delta percentage (e.g. -20 or +15).",
)
def adjust_volume(delta: int = -15) -> dict:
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


@tool_registry.register(
    name="get_network_status",
    description="Gets the laptop's active network interfaces, local IPv4 addresses, Wi-Fi SSID, and Tailscale status.",
)
def get_network_status() -> dict:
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


@tool_registry.register(
    name="sleep_laptop",
    description="Puts the Windows laptop into sleep mode when explicitly confirmed (never forces power-off).",
)
def sleep_laptop(confirmed: bool = False) -> dict:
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
