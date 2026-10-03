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
        "chrome": "chrome.exe",
        "google chrome": "chrome.exe",
        "edge": "msedge.exe",
        "microsoft edge": "msedge.exe",
        "spotify": "spotify.exe",
        "code": "code.cmd",
        "vscode": "code.cmd",
        "vs code": "code.cmd",
        "visual studio code": "code.cmd",
        "explorer": "explorer.exe",
        "file explorer": "explorer.exe",
        "cmd": "cmd.exe",
        "terminal": "wt.exe",
        "windows terminal": "wt.exe",
        "task manager": "taskmgr.exe",
        "settings": "ms-settings:",
    }

    target = app_mapping.get(app_name.lower().strip(), app_name.strip())

    try:
        if target.startswith("ms-settings:"):
            os.system(f"start {target}")
        else:
            subprocess.Popen(target, shell=True)
        return {"status": "success", "message": f"Successfully launched '{app_name}'."}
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
    level = max(0, min(100, level))
    
    # PowerShell command using AudioDeviceCmdlets or SendKeys / NirCmd fallback
    # In Windows PowerShell, we can adjust volume using Audio Endpoint or PowerShell script
    ps_cmd = f"""
    $obj = New-Object -ComObject WScript.Shell
    # Send Mute/Unmute or keys if needed
    """
    # Alternative using PowerShell sound keys
    try:
        # Calculate steps: 50 steps of 2%
        subprocess.run(
            ["powershell", "-NoProfile", "-Command", f"""
            Add-Type -TypeDefinition @"
            using System.Runtime.InteropServices;
            [Guid("5CDF2C82-841E-4546-9722-0CF74078229A"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
            public interface IAudioEndpointVolume {{
                int SetMasterVolumeLevelScalar(float fLevel, System.Guid pguidEventContext);
                int GetMasterVolumeLevelScalar(out float pfLevel);
            }}
            [Guid("D666063F-1587-4E43-81F1-B948E807363F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
            public interface IMMDevice {{
                int Activate(ref System.Guid id, int clsCtx, int activationParams, out IAudioEndpointVolume aev);
            }}
            [Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
            public interface IMMDeviceEnumerator {{
                int GetDefaultAudioEndpoint(int dataFlow, int role, out IMMDevice endpoint);
            }}
            [ComImport, Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")] public class MMDeviceEnumeratorComObject {{ }}
            public class AudioControl {{
                public static void SetVolume(float level) {{
                    var enumerator = new MMDeviceEnumeratorComObject() as IMMDeviceEnumerator;
                    IMMDevice dev = null;
                    enumerator.GetDefaultAudioEndpoint(0, 1, out dev);
                    Guid IID_IAudioEndpointVolume = typeof(IAudioEndpointVolume).GUID;
                    IAudioEndpointVolume epv = null;
                    dev.Activate(ref IID_IAudioEndpointVolume, 23, 0, out epv);
                    epv.SetMasterVolumeLevelScalar(level, System.Guid.Empty);
                }}
            }}
"@
            [AudioControl]::SetVolume({level / 100.0})
            """],
            capture_output=True,
            timeout=5
        )
        return {"status": "success", "message": f"Volume set to {level}%."}
    except Exception as e:
        return {"status": "error", "message": f"Failed to set volume: {str(e)}"}


@tool_registry.register(
    name="media_control",
    description="Controls media playback on the laptop: 'play_pause', 'next', 'previous', 'stop', 'mute', 'volume_up', 'volume_down'.",
)
def media_control(action: str) -> dict:
    key_codes = {
        "play_pause": "0xCD",
        "play": "0xCD",
        "pause": "0xCD",
        "next": "0xB0",
        "previous": "0xB1",
        "prev": "0xB1",
        "stop": "0xB2",
        "volume_up": "0xAF",
        "volume_down": "0xAE",
        "mute": "0xAD",
    }
    
    code = key_codes.get(action.lower().strip())
    if not code:
        return {"status": "error", "message": f"Unknown media action '{action}'. Supported: {list(key_codes.keys())}"}

    try:
        ps_cmd = f"""
        $wscript = New-Object -ComObject WScript.Shell
        $wscript.SendKeys([char]{int(code, 16)})
        """
        subprocess.run(["powershell", "-NoProfile", "-Command", ps_cmd], capture_output=True, timeout=5)
        return {"status": "success", "message": f"Triggered media action '{action}'."}
    except Exception as e:
        return {"status": "error", "message": f"Failed to perform media action: {str(e)}"}


@tool_registry.register(
    name="set_screen_brightness",
    description="Sets the laptop screen brightness percentage (0-100).",
)
def set_screen_brightness(level: int) -> dict:
    level = max(0, min(100, level))
    try:
        ps_cmd = f"(Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightnessMethods).WmiSetBrightness(1, {level})"
        subprocess.run(["powershell", "-NoProfile", "-Command", ps_cmd], capture_output=True, timeout=5)
        return {"status": "success", "message": f"Screen brightness set to {level}%."}
    except Exception as e:
        return {"status": "error", "message": f"Failed to set brightness: {str(e)}"}
