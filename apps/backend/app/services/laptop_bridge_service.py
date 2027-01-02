import base64
import hmac
import os
import platform
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from app.core.config import settings
from app.core.logger import logger
from app.core.timezone import now_ist

LAPTOP_REMOTE_TOOLS = frozenset({
    "get_system_status",
    "diagnose_laptop_performance",
    "get_network_status",
    "open_application",
    "close_application",
    "list_running_applications",
    "list_open_windows",
    "switch_to_window",
    "manage_window",
    "set_system_volume",
    "adjust_volume",
    "media_control",
    "set_screen_brightness",
    "set_clipboard_text",
    "get_clipboard_text",
    "lock_laptop",
    "sleep_laptop",
    "press_hotkey",
    "capture_screen",
    "open_folder",
    "list_directory",
    "search_files",
    "find_large_files",
    "read_file_content",
    "download_file",
    "upload_file",
    "open_url",
    "search_web",
    "whatsapp_personal_compose",
    "linkedin_personal_compose",
    "get_open_browser_tabs",
    "switch_browser_tab",
    "close_browser_tab",
    "run_command",
})


class LaptopBridgeService:
    """
    Secure Cloud-to-Laptop Command Relay for Hybrid Mode (Hugging Face 24/7 Bot + Lightweight Windows Agent).
    - When RUDRA runs on Hugging Face (Linux cloud), laptop tools are forwarded over HTTPS long-polling
      to the lightweight Windows Laptop Agent (`scripts/laptop_agent.py`) running on the user's laptop.
    - When RUDRA runs directly on Windows locally, tools execute directly on the local OS.
    """

    ONLINE_TTL_SECONDS = 45.0

    def __init__(self):
        self._cond = threading.Condition()
        self._queue: list[dict[str, Any]] = []
        self._events: dict[str, threading.Event] = {}
        self._results: dict[str, dict[str, Any]] = {}
        self.last_seen: float = 0.0
        self.telemetry: dict[str, Any] = {
            "hostname": None,
            "os": None,
            "battery_percent": None,
            "power_plugged": None,
            "last_seen_str": None,
        }

    def is_cloud_relay_mode(self) -> bool:
        """Returns True when running in the cloud (Linux/HF Space) so laptop commands forward to the Windows agent."""
        override = os.environ.get("RUDRA_LAPTOP_RELAY_MODE", "").strip().lower()
        if override in ("true", "1", "yes"):
            return True
        if override in ("false", "0", "no"):
            return False
        return platform.system().lower() != "windows"

    def get_bridge_secret(self) -> str:
        """
        Returns the explicitly configured bridge/API secret.
        Security rule (Ticket 06): NEVER derives a secret from TELEGRAM_BOT_TOKEN.
        """
        for candidate in (
            settings.LAPTOP_BRIDGE_SECRET,
            os.environ.get("LAPTOP_BRIDGE_SECRET"),
            settings.RUDRA_API_TOKEN,
            os.environ.get("RUDRA_API_TOKEN"),
        ):
            if candidate and candidate.strip():
                return candidate.strip()
        return ""

    def verify_secret(self, provided_secret: str | None) -> bool:
        expected = self.get_bridge_secret()
        if not expected or not provided_secret:
            return False
        return hmac.compare_digest(expected, provided_secret.strip())

    def is_laptop_online(self) -> bool:
        return self.last_seen > 0 and (time.time() - self.last_seen) < self.ONLINE_TTL_SECONDS

    def get_status(self) -> dict[str, Any]:
        online = self.is_laptop_online()
        age = round(time.time() - self.last_seen, 1) if self.last_seen > 0 else None
        return {
            "online": online,
            "relay_mode": self.is_cloud_relay_mode(),
            "last_seen_seconds_ago": age,
            "telemetry": dict(self.telemetry),
        }

    def poll_next_command(
        self,
        hostname: str | None = None,
        os_info: str | None = None,
        battery_percent: float | None = None,
        power_plugged: bool | None = None,
        wait_seconds: float = 18.0,
    ) -> dict[str, Any] | None:
        """Called by the lightweight Windows laptop agent to heartbeat and long-poll for commands."""
        self.last_seen = time.time()
        self.telemetry["last_seen_str"] = now_ist().strftime("%Y-%m-%d %H:%M:%S IST")
        if hostname:
            self.telemetry["hostname"] = hostname
        if os_info:
            self.telemetry["os"] = os_info
        if battery_percent is not None:
            self.telemetry["battery_percent"] = battery_percent
        if power_plugged is not None:
            self.telemetry["power_plugged"] = power_plugged

        deadline = time.time() + max(1.0, min(25.0, wait_seconds))
        with self._cond:
            while not self._queue:
                remaining = deadline - time.time()
                if remaining <= 0:
                    return None
                self._cond.wait(timeout=remaining)
            cmd = self._queue.pop(0)
            self.last_seen = time.time()
            return cmd

    def submit_result(self, cmd_id: str, result: dict[str, Any]) -> bool:
        """Called by the Windows laptop agent after executing a command."""
        self.last_seen = time.time()
        self.telemetry["last_seen_str"] = now_ist().strftime("%Y-%m-%d %H:%M:%S IST")

        # If the result carries a base64-encoded screenshot, decode and save locally on the Space
        if isinstance(result, dict) and result.get("image_base64"):
            try:
                raw_bytes = base64.b64decode(result["image_base64"])
                save_dir = Path("data/screenshots")
                save_dir.mkdir(parents=True, exist_ok=True)
                ext = result.get("image_ext", ".jpg")
                if not ext.startswith("."):
                    ext = f".{ext}"
                out_path = save_dir / f"laptop_{cmd_id}{ext}"
                out_path.write_bytes(raw_bytes)
                result = dict(result)
                result.pop("image_base64", None)
                result["file_path"] = str(out_path.resolve())
            except Exception as e:
                logger.warning(f"Failed to decode laptop screenshot for {cmd_id}: {e}")
                result = {"status": "error", "message": f"Failed to decode screenshot from laptop: {e}"}

        with self._cond:
            self._results[cmd_id] = result
            ev = self._events.get(cmd_id)
            if ev:
                ev.set()
            return True

    def dispatch_command(
        self,
        tool_name: str,
        arguments: dict[str, Any] | None = None,
        timeout: float = 25.0,
    ) -> dict[str, Any]:
        """Queues a command for the Windows laptop agent and waits for its execution result."""
        if not self.is_laptop_online():
            return {
                "status": "error",
                "message": (
                    "Your Windows laptop is currently offline. "
                    "Make sure your laptop is powered on and Rudra Laptop Agent (`start_laptop_agent.bat`) is running."
                ),
            }

        cmd_id = uuid.uuid4().hex[:10]
        ev = threading.Event()
        cmd = {
            "id": cmd_id,
            "tool": tool_name,
            "arguments": arguments or {},
            "created_at": time.time(),
        }

        with self._cond:
            self._events[cmd_id] = ev
            self._queue.append(cmd)
            self._cond.notify_all()

        logger.info(f"LaptopBridge dispatched '{tool_name}' (cmd_id={cmd_id}) to Windows laptop agent.")
        completed = ev.wait(timeout=timeout)

        with self._cond:
            self._events.pop(cmd_id, None)
            result = self._results.pop(cmd_id, None)

        if not completed or result is None:
            return {
                "status": "error",
                "message": f"Timed out waiting for your laptop to execute '{tool_name}'. Please check if the laptop went to sleep.",
            }
        return result


laptop_bridge_service = LaptopBridgeService()
