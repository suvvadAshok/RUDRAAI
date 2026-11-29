import os
import platform
import subprocess
import psutil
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
        return {"status": "error", "message": f"Failed to launch '{app_name}': {str(e)}"}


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
            capture_output=True,
            text=True,
            timeout=10,
        )
        if res.returncode != 0:
            err = (res.stderr or res.stdout or "").strip()
            return {"status": "error", "message": f"Failed to set volume: {err}"}
        return {"status": "success", "message": f"Laptop volume set to {level}%."}
    except Exception as e:
        return {"status": "error", "message": f"Failed to set volume: {str(e)}"}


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
        return {"status": "error", "message": f"Failed to perform media action: {str(e)}"}


@tool_registry.register(
    name="set_screen_brightness",
    description="Sets the laptop screen brightness percentage (0-100).",
)
def set_screen_brightness(level: int) -> dict:
    level = max(0, min(100, int(level)))
    try:
        ps_cmd = f"(Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightnessMethods).WmiSetBrightness(1, {level})"
        res = subprocess.run(["powershell", "-NoProfile", "-Command", ps_cmd], capture_output=True, text=True, timeout=8)
        if res.returncode != 0:
            err = (res.stderr or res.stdout or "").strip()
            return {"status": "error", "message": f"Failed to set brightness: {err}"}
        return {"status": "success", "message": f"Laptop screen brightness set to {level}%."}
    except Exception as e:
        return {"status": "error", "message": f"Failed to set brightness: {str(e)}"}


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
        return {"status": "error", "message": f"Failed to lock laptop: {str(e)}"}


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
        return {"status": "error", "message": f"Failed to press shortcut '{keys}': {str(e)}"}
