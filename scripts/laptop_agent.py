#!/usr/bin/env python3
"""
RUDRA // Lightweight Windows Laptop Agent (Hybrid Cloud Mode)
-------------------------------------------------------------
Connects your Windows laptop securely to your 24/7 Hugging Face Space (`suvvada1403/rudra-ai`)
so you can control your laptop from your phone via Telegram without running Ollama/Whisper locally.

Memory footprint: ~25 MB RAM (no heavy AI models loaded locally).
"""
import base64
import ctypes
import hashlib
import hmac
import io
import json
import logging
import os
from pathlib import Path
import platform
import re
import secrets
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
import webbrowser
from typing import Any

import httpx
import psutil


ROOT_DIR = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT_DIR / ".env"
LOG_FILE = ROOT_DIR / "apps" / "backend" / "data" / "laptop_agent.log"
LOG_FILE.parent.mkdir(parents=True, exist_ok=True)

_handlers: list[logging.Handler] = [logging.FileHandler(str(LOG_FILE), encoding="utf-8")]
if sys.stdout is not None:
    _handlers.append(logging.StreamHandler(sys.stdout))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-7s | %(message)s",
    handlers=_handlers,
)
log = logging.getLogger("rudra-laptop-agent")


SAFE_SHELL_ALLOWLIST = frozenset({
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
SENSITIVE_PATH_PARTS = frozenset({".env", ".git", ".ssh", "appdata", "credentials", "secrets", "id_rsa", "id_ed25519"})


def _is_sensitive_path(path: Path) -> bool:
    for part in path.parts:
        low = part.lower()
        if low in SENSITIVE_PATH_PARTS or low.startswith(".env"):
            return True
    name_low = path.name.lower()
    return name_low.endswith((".pem", ".key", ".p12", ".pfx", ".kdbx")) or any(
        w in name_low for w in ("secret", "credential", "password")
    )


def _validate_local_path(raw_path: str) -> tuple[bool, Path | None, str]:
    if not raw_path or not raw_path.strip():
        return False, None, "Empty path is not allowed."
    resolved = Path(raw_path).expanduser().resolve()
    if _is_sensitive_path(resolved):
        return False, None, f"Access denied to sensitive path '{resolved.name}'."
    approved = [
        ROOT_DIR.resolve(),
        (Path.home() / "Desktop").resolve(),
        (Path.home() / "Documents").resolve(),
        (Path.home() / "Downloads").resolve(),
    ]
    for root in approved:
        try:
            resolved.relative_to(root)
            return True, resolved, "ok"
        except ValueError:
            continue
    return False, None, f"Path '{resolved}' is outside approved roots."


def _sign_request_headers(
    *,
    device_id: str,
    device_secret: str,
    method: str,
    path: str,
    body: bytes = b"",
) -> dict[str, str]:
    ts = str(int(time.time()))
    nonce = secrets.token_hex(12)
    body_hash = hashlib.sha256(body or b"").hexdigest()
    canonical = f"{ts}.{nonce}.{method.upper()}.{path}.{body_hash}".encode("utf-8")
    sig = hmac.new(device_secret.encode("utf-8"), canonical, hashlib.sha256).hexdigest()
    return {
        "X-Device-Id": device_id,
        "X-Timestamp": ts,
        "X-Nonce": nonce,
        "X-Signature": sig,
    }


def load_env_file(path: Path) -> dict[str, str]:
    vals: dict[str, str] = {}
    if not path.exists():
        return vals
    for raw in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        vals[k.strip()] = v.strip().strip('"').strip("'")
    return vals


def get_config() -> tuple[str, str, str, str, str]:
    env_map = load_env_file(ENV_FILE)

    def _get(key: str, default: str = "") -> str:
        return (os.environ.get(key) or env_map.get(key) or default).strip()

    space_url = _get("HF_SPACE_URL", "https://suvvada1403-rudra-ai.hf.space").rstrip("/")
    hf_token = _get("HF_TOKEN")
    device_id = _get("RUDRA_DEVICE_ID")
    device_secret = _get("RUDRA_DEVICE_SECRET")
    bridge_secret = _get("LAPTOP_BRIDGE_SECRET") or _get("RUDRA_API_TOKEN")

    return space_url, hf_token, bridge_secret, device_id, device_secret


# ---------------------------------------------------------------------------
# Windows Laptop Tool Implementations (Lightweight, Zero AI Dependencies)
# ---------------------------------------------------------------------------

def tool_get_system_status() -> dict[str, Any]:
    cpu_percent = psutil.cpu_percent(interval=0.4)
    memory = psutil.virtual_memory()
    disk = psutil.disk_usage("/")

    battery = psutil.sensors_battery()
    if battery:
        battery_info: dict[str, Any] = {
            "percent": round(battery.percent, 1),
            "power_plugged": bool(battery.power_plugged),
            "time_left_minutes": round(battery.secsleft / 60, 1) if battery.secsleft > 0 else "Charging/Full",
        }
    else:
        battery_info = {"status": "Desktop / No battery detected"}

    return {
        "status": "success",
        "os": f"{platform.system()} {platform.release()}",
        "hostname": socket.gethostname(),
        "cpu_usage_percent": cpu_percent,
        "ram_used_gb": round((memory.total - memory.available) / (1024 ** 3), 2),
        "ram_total_gb": round(memory.total / (1024 ** 3), 2),
        "ram_percent": memory.percent,
        "disk_free_gb": round(disk.free / (1024 ** 3), 2),
        "disk_total_gb": round(disk.total / (1024 ** 3), 2),
        "disk_percent": disk.percent,
        "battery": battery_info,
    }


def _resolve_windows_exe(name: str) -> str | None:
    """Resolves common Windows application executable paths directly (Program Files, LocalAppData, Registry App Paths)."""
    pf = os.environ.get("ProgramFiles", r"C:\Program Files")
    pf86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    local = os.environ.get("LOCALAPPDATA", "")
    roaming = os.environ.get("APPDATA", "")

    candidates_map = {
        "chrome": [
            os.path.join(pf, "Google", "Chrome", "Application", "chrome.exe"),
            os.path.join(pf86, "Google", "Chrome", "Application", "chrome.exe"),
            os.path.join(local, "Google", "Chrome", "Application", "chrome.exe"),
        ],
        "msedge": [
            os.path.join(pf86, "Microsoft", "Edge", "Application", "msedge.exe"),
            os.path.join(pf, "Microsoft", "Edge", "Application", "msedge.exe"),
        ],
        "code": [
            os.path.join(local, "Programs", "Microsoft VS Code", "Code.exe"),
            os.path.join(pf, "Microsoft VS Code", "Code.exe"),
        ],
        "spotify": [
            os.path.join(roaming, "Spotify", "Spotify.exe"),
            os.path.join(local, "Microsoft", "WindowsApps", "Spotify.exe"),
        ],
        "firefox": [
            os.path.join(pf, "Mozilla Firefox", "firefox.exe"),
            os.path.join(pf86, "Mozilla Firefox", "firefox.exe"),
        ],
        "vlc": [
            os.path.join(pf, "VideoLAN", "VLC", "vlc.exe"),
            os.path.join(pf86, "VideoLAN", "VLC", "vlc.exe"),
        ],
    }

    for path in candidates_map.get(name.lower(), []):
        if path and os.path.isfile(path):
            return path

    # Try Windows Registry App Paths
    try:
        import winreg
        exe_key = name if name.lower().endswith(".exe") else f"{name}.exe"
        for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            try:
                with winreg.OpenKey(hive, rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe_key}") as k:
                    val, _ = winreg.QueryValueEx(k, None)
                    val = str(val).strip('"')
                    if val and os.path.isfile(val):
                        return val
            except OSError:
                continue
    except Exception:
        pass
    return None


def tool_open_application(app_name: str = "") -> dict[str, Any]:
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

    target = app_mapping.get(app_name.lower().strip(), app_name.strip())
    if not target:
        return {"status": "error", "message": "No application name specified."}

    try:
        resolved = _resolve_windows_exe(target)
        if resolved:
            subprocess.Popen([resolved], close_fds=True)
            return {"status": "success", "message": f"Successfully launched '{app_name}' on your laptop."}
        try:
            os.startfile(target)
        except OSError:
            res = subprocess.run(["cmd", "/c", "start", "", target], capture_output=True, text=True, timeout=8)
            if res.returncode != 0:
                err = (res.stderr or res.stdout or "").strip()
                return {"status": "error", "message": f"Could not launch '{app_name}': {err or 'Not found'}"}
        return {"status": "success", "message": f"Successfully launched '{app_name}' on your laptop."}
    except Exception as e:
        return {"status": "error", "message": f"Failed to launch '{app_name}': {e}"}


def tool_close_application(app_name: str = "") -> dict[str, Any]:
    name_clean = app_name.lower().replace(".exe", "").strip()
    if not name_clean:
        return {"status": "error", "message": "No application name specified."}

    terminated = 0
    for proc in psutil.process_iter(["pid", "name"]):
        try:
            p_name = (proc.info["name"] or "").lower()
            if name_clean in p_name:
                proc.terminate()
                terminated += 1
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            pass

    if terminated > 0:
        return {"status": "success", "message": f"Closed {terminated} process(es) matching '{app_name}' on your laptop."}
    return {"status": "not_found", "message": f"No running application found matching '{app_name}'."}


def tool_list_running_applications() -> dict[str, Any]:
    ignore_prefixes = (
        "svchost", "system", "registry", "smss", "csrss", "wininit",
        "services", "lsass", "fontdrvhost", "dwm", "conhost", "runtimebroker",
    )
    apps: set[str] = set()
    for proc in psutil.process_iter(["name"]):
        try:
            name = proc.info["name"] or ""
            if name.lower().endswith(".exe") and not name.lower().startswith(ignore_prefixes):
                apps.add(name[:-4])
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    return {"status": "success", "running_apps_count": len(apps), "apps": sorted(apps)[:40]}


def tool_set_system_volume(level: int = 50) -> dict[str, Any]:
    level = max(0, min(100, int(level)))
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
    try:
        res = subprocess.run(["powershell", "-NoProfile", "-Command", ps_script], capture_output=True, text=True, timeout=10)
        if res.returncode != 0:
            err = (res.stderr or res.stdout or "").strip()
            return {"status": "error", "message": f"Failed to set volume: {err}"}
        return {"status": "success", "message": f"Laptop volume set to {level}%."}
    except Exception as e:
        return {"status": "error", "message": f"Failed to set volume: {e}"}


def tool_media_control(action: str = "play_pause") -> dict[str, Any]:
    key_codes = {
        "play_pause": 0xB3,
        "play": 0xB3,
        "pause": 0xB3,
        "next": 0xB0,
        "previous": 0xB1,
        "prev": 0xB1,
        "stop": 0xB2,
        "volume_up": 0xAF,
        "volume_down": 0xAE,
        "mute": 0xAD,
        "unmute": 0xAD,
    }
    act = action.lower().strip()
    vk_code = key_codes.get(act)
    if not vk_code:
        return {"status": "error", "message": f"Unknown media action '{action}'."}
    try:
        KEYEVENTF_KEYUP = 0x0002
        repeats = 5 if act in ("volume_up", "volume_down") else 1
        for _ in range(repeats):
            ctypes.windll.user32.keybd_event(vk_code, 0, 0, 0)
            ctypes.windll.user32.keybd_event(vk_code, 0, KEYEVENTF_KEYUP, 0)
        return {"status": "success", "message": f"Triggered laptop media action '{act}'."}
    except Exception as e:
        return {"status": "error", "message": f"Failed to trigger media action: {e}"}


def tool_set_screen_brightness(level: int = 70) -> dict[str, Any]:
    level = max(0, min(100, int(level)))
    try:
        ps_cmd = f"(Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightnessMethods).WmiSetBrightness(1, {level})"
        res = subprocess.run(["powershell", "-NoProfile", "-Command", ps_cmd], capture_output=True, text=True, timeout=8)
        if res.returncode != 0:
            err = (res.stderr or res.stdout or "").strip()
            return {"status": "error", "message": f"Failed to set brightness: {err}"}
        return {"status": "success", "message": f"Laptop screen brightness set to {level}%."}
    except Exception as e:
        return {"status": "error", "message": f"Failed to set brightness: {e}"}


def tool_lock_laptop() -> dict[str, Any]:
    try:
        ctypes.windll.user32.LockWorkStation()
        return {"status": "success", "message": "Locked your laptop screen."}
    except Exception as e:
        return {"status": "error", "message": f"Failed to lock laptop: {e}"}


def _get_current_desktop_name() -> str:
    try:
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        desk = user32.GetThreadDesktop(kernel32.GetCurrentThreadId())
        buf = ctypes.create_unicode_buffer(256)
        needed = ctypes.c_ulong(0)
        if desk and user32.GetUserObjectInformationW(desk, 2, buf, ctypes.sizeof(buf), ctypes.byref(needed)):
            return buf.value
    except Exception:
        pass
    return "unknown"


def _encode_pil_image(img) -> dict[str, Any]:
    w, h = img.size
    rgb = img.convert("RGB")
    buf = io.BytesIO()
    rgb.save(buf, format="JPEG", quality=82, optimize=True)
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return {
        "status": "success",
        "message": "Screenshot captured successfully.",
        "width": w,
        "height": h,
        "image_ext": ".jpg",
        "image_base64": b64,
    }


def tool_capture_screen(filename: str = "") -> dict[str, Any]:
    from PIL import Image, ImageGrab

    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

    errors: list[str] = []

    # Method 1: Direct PIL ImageGrab (fast, full-screen, no clipboard changes)
    try:
        img = ImageGrab.grab()
        return _encode_pil_image(img)
    except Exception as e:
        errors.append(f"ImageGrab: {e}")

    # Method 2: Keyboard PrintScreen (VK_SNAPSHOT) + clipboard read
    try:
        VK_SNAPSHOT = 0x2C
        KEYEVENTF_KEYUP = 0x0002
        ctypes.windll.user32.keybd_event(VK_SNAPSHOT, 0, 0, 0)
        ctypes.windll.user32.keybd_event(VK_SNAPSHOT, 0, KEYEVENTF_KEYUP, 0)
        time.sleep(0.5)
        clip = ImageGrab.grabclipboard()
        if isinstance(clip, Image.Image):
            return _encode_pil_image(clip)
        errors.append("PrintScreen clipboard did not contain an image")
    except Exception as e:
        errors.append(f"PrintScreen: {e}")

    # Method 3: Keyboard Win + PrintScreen -> read newest PNG from Screenshots folder
    try:
        shot_dirs = [
            Path.home() / "OneDrive" / "Pictures" / "Screenshots",
            Path.home() / "Pictures" / "Screenshots",
        ]
        before_ts = time.time() - 1.0
        VK_LWIN = 0x5B
        VK_SNAPSHOT = 0x2C
        KEYEVENTF_KEYUP = 0x0002
        ctypes.windll.user32.keybd_event(VK_LWIN, 0, 0, 0)
        ctypes.windll.user32.keybd_event(VK_SNAPSHOT, 0, 0, 0)
        ctypes.windll.user32.keybd_event(VK_SNAPSHOT, 0, KEYEVENTF_KEYUP, 0)
        ctypes.windll.user32.keybd_event(VK_LWIN, 0, KEYEVENTF_KEYUP, 0)
        time.sleep(1.2)
        newest: Path | None = None
        for d in shot_dirs:
            if d.exists():
                for p in d.glob("*.png"):
                    if p.stat().st_mtime >= before_ts:
                        if newest is None or p.stat().st_mtime > newest.stat().st_mtime:
                            newest = p
        if newest:
            with Image.open(newest) as img:
                return _encode_pil_image(img)
        errors.append("Win+PrintScreen did not create a new screenshot file")
    except Exception as e:
        errors.append(f"Win+PrintScreen: {e}")

    desk_name = _get_current_desktop_name()
    hint = ""
    if desk_name.lower() != "default":
        hint = (
            f" (Agent is running on non-interactive desktop '{desk_name}' instead of 'Default'. "
            "Close it and double-click scripts/start_laptop_agent.bat directly in Windows Explorer.)"
        )
    return {
        "status": "error",
        "message": f"Failed to capture screenshot ({'; '.join(errors)}){hint}",
    }


def tool_open_folder(folder_name: str = "Desktop") -> dict[str, Any]:
    folder_mapping = {
        "desktop": str(Path.home() / "Desktop"),
        "downloads": str(Path.home() / "Downloads"),
        "documents": str(Path.home() / "Documents"),
        "pictures": str(Path.home() / "Pictures"),
        "music": str(Path.home() / "Music"),
        "videos": str(Path.home() / "Videos"),
        "home": str(Path.home()),
    }
    target = folder_mapping.get(folder_name.lower().strip(), folder_name.strip())
    path = Path(target)
    if not path.exists():
        return {"status": "error", "message": f"Folder not found: {target}"}
    try:
        subprocess.Popen(f'explorer.exe "{path}"', shell=True)
        return {"status": "success", "message": f"Opened folder '{path}' in Explorer."}
    except Exception as e:
        return {"status": "error", "message": f"Failed to open folder: {e}"}


def tool_search_files(query: str = "", root_dir: str = "") -> dict[str, Any]:
    search_roots = (
        [Path(root_dir)]
        if root_dir
        else [Path.home() / "Desktop", Path.home() / "Documents", Path.home() / "Downloads"]
    )
    matches: list[str] = []
    q_low = query.lower()
    for root in search_roots:
        if not root.exists():
            continue
        for dirpath, _, filenames in os.walk(root):
            if any(x in dirpath for x in (".git", "node_modules", ".venv", "__pycache__", "AppData")):
                continue
            for fn in filenames:
                if q_low in fn.lower():
                    matches.append(os.path.join(dirpath, fn))
                    if len(matches) >= 25:
                        break
            if len(matches) >= 25:
                break
    return {"status": "success", "query": query, "count": len(matches), "results": matches}


def tool_read_file_content(file_path: str = "", max_lines: int = 150) -> dict[str, Any]:
    ok, path, reason = _validate_local_path(file_path)
    if not ok or path is None:
        return {"status": "blocked", "message": reason}
    if not path.exists() or not path.is_file():
        return {"status": "error", "message": f"File not found: {file_path}"}
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            lines = [f.readline() for _ in range(min(int(max_lines), 500))]
        return {"status": "success", "file_path": str(path), "total_lines_read": len(lines), "content": "".join(lines)}
    except Exception as e:
        return {"status": "error", "message": f"Failed to read file: {e}"}


def tool_press_hotkey(keys: str = "") -> dict[str, Any]:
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
        KEYEVENTF_KEYUP = 0x0002
        for vk in vks:
            ctypes.windll.user32.keybd_event(vk, 0, 0, 0)
        for vk in reversed(vks):
            ctypes.windll.user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)
        return {"status": "success", "message": f"Pressed shortcut '{keys}' on your laptop."}
    except Exception as e:
        return {"status": "error", "message": f"Failed to press shortcut '{keys}': {e}"}


def tool_open_url(url: str = "", browser: str = "") -> dict[str, Any]:
    clean_url = url.strip()
    if not clean_url:
        return {"status": "error", "message": "No URL specified."}
    if not clean_url.startswith(("http://", "https://", "chrome://", "edge://")):
        clean_url = f"https://{clean_url}"
    try:
        b = browser.lower().strip()
        if b in ("chrome", "google chrome"):
            exe = _resolve_windows_exe("chrome")
            if exe:
                subprocess.Popen([exe, "--new-tab", clean_url], close_fds=True)
                return {"status": "success", "message": f"Opened '{clean_url}' in a new Chrome tab on your laptop."}
        elif b in ("edge", "microsoft edge", "msedge"):
            exe = _resolve_windows_exe("msedge")
            if exe:
                subprocess.Popen([exe, "--new-tab", clean_url], close_fds=True)
                return {"status": "success", "message": f"Opened '{clean_url}' in a new Edge tab on your laptop."}
        webbrowser.open(clean_url)
        return {"status": "success", "message": f"Opened '{clean_url}' in your laptop browser."}
    except Exception as e:
        return {"status": "error", "message": f"Failed to open URL: {e}"}


def tool_search_web(query: str = "", platform: str = "google") -> dict[str, Any]:
    encoded = urllib.parse.quote(query.strip())
    url = (
        f"https://www.youtube.com/results?search_query={encoded}"
        if platform.lower() == "youtube"
        else f"https://www.google.com/search?q={encoded}"
    )
    try:
        webbrowser.open(url)
        return {"status": "success", "message": f"Searched for '{query}' on {platform} on your laptop."}
    except Exception as e:
        return {"status": "error", "message": f"Failed to search web: {e}"}


def tool_run_command(command: str = "") -> dict[str, Any]:
    cleaned = (command or "").strip()
    if not cleaned or SHELL_METACHAR_RE.search(cleaned):
        return {"status": "blocked", "message": "Shell metacharacters or empty commands are blocked by policy."}
    normalized = " ".join(cleaned.lower().split())
    if normalized not in SAFE_SHELL_ALLOWLIST:
        return {"status": "blocked", "message": f"Command '{cleaned}' is not in the allowlist."}
    try:
        res = subprocess.run(["powershell", "-NoProfile", "-Command", cleaned], capture_output=True, text=True, timeout=15)
        return {
            "status": "success" if res.returncode == 0 else "failed",
            "returncode": res.returncode,
            "stdout": (res.stdout or "").strip(),
            "stderr": (res.stderr or "").strip(),
        }
    except subprocess.TimeoutExpired:
        return {"status": "timeout", "message": "Command timed out after 15 seconds."}
    except Exception as e:
        return {"status": "error", "message": str(e)}


TOOL_DISPATCH: dict[str, Any] = {
    "get_system_status": tool_get_system_status,
    "open_application": tool_open_application,
    "close_application": tool_close_application,
    "list_running_applications": tool_list_running_applications,
    "set_system_volume": tool_set_system_volume,
    "media_control": tool_media_control,
    "set_screen_brightness": tool_set_screen_brightness,
    "lock_laptop": tool_lock_laptop,
    "press_hotkey": tool_press_hotkey,
    "capture_screen": tool_capture_screen,
    "open_folder": tool_open_folder,
    "search_files": tool_search_files,
    "read_file_content": tool_read_file_content,
    "open_url": tool_open_url,
    "search_web": tool_search_web,
    "run_command": tool_run_command,
}


def execute_local_tool(tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    fn = TOOL_DISPATCH.get(tool_name)
    if not fn:
        return {"status": "error", "message": f"Unsupported laptop tool: '{tool_name}'"}
    try:
        return fn(**(arguments or {}))
    except Exception as e:
        return {"status": "error", "message": f"Error executing '{tool_name}': {e}"}


def run_agent_loop():
    space_url, hf_token, bridge_secret, device_id, device_secret = get_config()
    use_device_hmac = bool(device_id and device_secret)
    if not use_device_hmac and not bridge_secret:
        log.error("Missing RUDRA_DEVICE_ID/RUDRA_DEVICE_SECRET or LAPTOP_BRIDGE_SECRET in .env — cannot authenticate.")
        sys.exit(1)

    base_headers: dict[str, str] = {}
    if not use_device_hmac and bridge_secret:
        base_headers["X-Bridge-Secret"] = bridge_secret
    if hf_token:
        base_headers["Authorization"] = f"Bearer {hf_token}"

    def _build_headers(method: str, path: str, body: bytes = b"") -> dict[str, str]:
        hdrs = dict(base_headers)
        if use_device_hmac:
            hdrs.update(_sign_request_headers(device_id=device_id, device_secret=device_secret, method=method, path=path, body=body))
        return hdrs

    hostname = socket.gethostname()
    os_info = f"{platform.system()} {platform.release()}"
    desktop_name = _get_current_desktop_name()

    log.info("=" * 60)
    log.info("  RUDRA // Lightweight Windows Laptop Agent ONLINE")
    log.info(f"  Laptop  : {hostname} ({os_info})")
    log.info(f"  Desktop : {desktop_name}")
    log.info(f"  Cloud   : {space_url}")
    log.info("  Waiting for commands from your phone via Telegram...")
    log.info("=" * 60)
    if desktop_name.lower() != "default":
        log.warning(
            f"Running on desktop '{desktop_name}' instead of 'Default'. "
            "Screenshots and GUI launches require launching directly from Windows Explorer or Windows Startup."
        )

    connected_once = False

    def _run_and_reply(cmd_obj: dict[str, Any]):
        cmd_id = cmd_obj.get("id", "")
        tool_name = cmd_obj.get("tool", "")
        arguments = cmd_obj.get("arguments") or {}
        log.info(f"Executing remote command [{cmd_id}]: {tool_name}({arguments})")
        result = execute_local_tool(tool_name, arguments)
        try:
            body_bytes = json.dumps({"id": cmd_id, "result": result}).encode("utf-8")
            post_headers = _build_headers("POST", "/api/laptop/result", body_bytes)
            post_headers["Content-Type"] = "application/json"
            with httpx.Client(timeout=25.0) as post_client:
                r = post_client.post(
                    f"{space_url}/api/laptop/result",
                    headers=post_headers,
                    content=body_bytes,
                )
                if r.status_code != 200:
                    log.warning(f"Result upload failed for [{cmd_id}]: HTTP {r.status_code} {r.text[:160]}")
                else:
                    log.info(f"Completed [{cmd_id}]: {tool_name} -> {result.get('status', 'ok')}")
        except Exception as e:
            log.warning(f"Result upload error for [{cmd_id}]: {e}")

    with httpx.Client(timeout=30.0, follow_redirects=True) as client:
        while True:
            try:
                batt = psutil.sensors_battery()
                params: dict[str, Any] = {
                    "hostname": hostname,
                    "os_info": os_info,
                    "wait": 18,
                }
                if batt:
                    params["battery_percent"] = round(batt.percent, 1)
                    params["power_plugged"] = bool(batt.power_plugged)

                poll_headers = _build_headers("GET", "/api/laptop/poll")
                res = client.get(f"{space_url}/api/laptop/poll", headers=poll_headers, params=params)
                if res.status_code == 200:
                    if not connected_once:
                        connected_once = True
                        log.info("Connected to RUDRA Hugging Face Cloud Bridge!")
                    data = res.json()
                    cmd = data.get("command")
                    if cmd and isinstance(cmd, dict):
                        threading.Thread(target=_run_and_reply, args=(cmd,), daemon=True).start()
                elif res.status_code in (401, 403):
                    log.warning(f"Auth error (HTTP {res.status_code}). Check HF_TOKEN / TELEGRAM_BOT_TOKEN in .env & Space Secrets.")
                    time.sleep(8)
                elif res.status_code == 404:
                    log.warning("HTTP 404 on /api/laptop/poll — Space may still be rebuilding with the new hf_space.py.")
                    time.sleep(8)
                else:
                    log.warning(f"Poll returned HTTP {res.status_code}: {res.text[:160]}")
                    time.sleep(5)
            except KeyboardInterrupt:
                log.info("Rudra Laptop Agent stopped by user.")
                break
            except Exception as e:
                log.warning(f"Connection note ({type(e).__name__}): {e} — retrying in 4s...")
                time.sleep(4)


if __name__ == "__main__":
    run_agent_loop()
