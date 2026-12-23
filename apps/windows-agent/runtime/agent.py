"""Modular Windows Agent Runtime with authenticated WebSocket transport, heartbeat, and cancellation (Ticket 13)."""
from __future__ import annotations

import asyncio
import json
import logging
import platform
import socket
import sys
import urllib.parse
from pathlib import Path
from typing import Any

import psutil

AGENT_ROOT = Path(__file__).resolve().parent.parent
if str(AGENT_ROOT) not in sys.path:
    sys.path.insert(0, str(AGENT_ROOT))

from browser.adapter import inspect_page, open_url, preview_form_fill, search_web  # noqa: E402
from communication.signing import build_signed_headers  # noqa: E402
from desktop.adapter import (  # noqa: E402
    find_accessible_element,
    get_active_window,
    get_desktop_session_name,
    observe_desktop_state,
    open_approved_project,
    scroll_active_view,
    type_into_verified_target,
)
from filesystem.adapter import (  # noqa: E402
    download_file,
    list_directory,
    open_folder,
    read_file_content,
    search_files,
    upload_file,
)
from system.adapter import (  # noqa: E402
    AGENT_VERSION,
    check_local_http_health,
    close_application_verified,
    focus_application,
    get_system_status,
    list_running_applications,
    lock_laptop,
    media_control,
    open_application,
    run_allowlisted_command,
    set_screen_brightness,
    set_system_volume,
)

log = logging.getLogger("rudra-windows-agent")

def _verify_project_health_wrapper(project_name: str = "rudra", health_url: str = "") -> dict[str, Any]:
    url = (health_url or "http://127.0.0.1:8000/api/v1/health").strip()
    res = check_local_http_health(url)
    res["project"] = project_name
    return res


ALLOWLISTED_TOOL_DISPATCH: dict[str, Any] = {
    "get_system_status": get_system_status,
    "list_running_applications": list_running_applications,
    "open_application": open_application,
    "focus_application": focus_application,
    "close_application_verified": close_application_verified,
    "set_system_volume": set_system_volume,
    "media_control": media_control,
    "set_screen_brightness": set_screen_brightness,
    "lock_laptop": lock_laptop,
    "run_command": run_allowlisted_command,
    "check_local_http_health": check_local_http_health,
    "search_files": search_files,
    "list_directory": list_directory,
    "read_file_content": read_file_content,
    "download_file": download_file,
    "upload_file": upload_file,
    "open_folder": open_folder,
    "open_url": open_url,
    "search_web": search_web,
    "inspect_web_page": inspect_page,
    "fill_web_form": preview_form_fill,
    "get_active_window": get_active_window,
    "observe_desktop_state": observe_desktop_state,
    "find_accessible_element": find_accessible_element,
    "open_approved_project": open_approved_project,
    "verify_project_health": _verify_project_health_wrapper,
    "computer_use_type_text": type_into_verified_target,
    "computer_use_scroll": scroll_active_view,
}


class WindowsAgentRuntime:
    """Interactive-session Windows agent communicating over authenticated WebSocket."""

    def __init__(
        self,
        *,
        ws_url: str,
        device_id: str,
        device_secret: str,
        heartbeat_interval: float = 15.0,
        hf_space_token: str = "",
    ) -> None:
        self.ws_url = ws_url
        self.device_id = device_id
        self.device_secret = device_secret
        self.heartbeat_interval = heartbeat_interval
        self.hf_space_token = hf_space_token.strip()
        self._cancelled_cmds: set[str] = set()

    def build_telemetry(self) -> dict[str, Any]:
        batt = psutil.sensors_battery()
        return {
            "hostname": socket.gethostname(),
            "os": f"{platform.system()} {platform.release()}",
            "desktop_session": get_desktop_session_name(),
            "battery_percent": round(batt.percent, 1) if batt else None,
            "power_plugged": bool(batt.power_plugged) if batt else None,
            "agent_version": AGENT_VERSION,
        }

    def execute_command(self, cmd_id: str, tool_name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        if cmd_id in self._cancelled_cmds:
            return {"success": False, "error": "Command was cancelled before execution."}

        fn = ALLOWLISTED_TOOL_DISPATCH.get(tool_name)
        if fn is None:
            return {
                "success": False,
                "error": f"Tool '{tool_name}' is not allowlisted on WindowsAgentRuntime.",
            }

        try:
            res = fn(**(arguments or {}))
            if cmd_id in self._cancelled_cmds:
                return {"success": False, "error": "Command cancelled during execution."}
            status = str(res.get("status", "success")).lower() if isinstance(res, dict) else "success"
            return {
                "success": status == "success",
                "result": res,
                "error": None if status == "success" else (res.get("error") or res.get("message") or status),
            }
        except Exception as exc:
            return {"success": False, "error": f"Windows agent error executing '{tool_name}': {exc}"}

    def mark_cancelled(self, cmd_id: str) -> None:
        self._cancelled_cmds.add(cmd_id)

    async def run_forever(self) -> None:
        import websockets

        parsed = urllib.parse.urlparse(self.ws_url)
        ws_path = parsed.path or "/api/v2/ws/agent"
        backoff = 2.0

        while True:
            headers = build_signed_headers(
                device_id=self.device_id,
                device_secret=self.device_secret,
                method="GET",
                path=ws_path,
            )
            if self.hf_space_token and ".hf.space" in self.ws_url.lower():
                headers["Authorization"] = f"Bearer {self.hf_space_token}"
            try:
                log.info(f"Connecting Windows agent (device={self.device_id[:8]}) to {self.ws_url}...")
                async with websockets.connect(self.ws_url, additional_headers=headers) as ws:
                    backoff = 2.0
                    log.info("Authenticated WebSocket connection established.")

                    async def _heartbeat_loop():
                        while True:
                            await ws.send(json.dumps({"type": "heartbeat", "telemetry": self.build_telemetry()}))
                            await asyncio.sleep(self.heartbeat_interval)

                    hb_task = asyncio.create_task(_heartbeat_loop())
                    try:
                        async for raw in ws:
                            msg = json.loads(raw)
                            mtype = msg.get("type")
                            if mtype == "command":
                                cmd_id = str(msg.get("id") or "")
                                tool_name = str(msg.get("tool") or "")
                                args = msg.get("arguments") or {}
                                outcome = await asyncio.to_thread(self.execute_command, cmd_id, tool_name, args)
                                await ws.send(
                                    json.dumps({
                                        "type": "result",
                                        "id": cmd_id,
                                        "success": outcome["success"],
                                        "result": outcome.get("result"),
                                        "error": outcome.get("error"),
                                    })
                                )
                            elif mtype == "cancel":
                                cid = str(msg.get("id") or "")
                                if cid:
                                    self.mark_cancelled(cid)
                    finally:
                        hb_task.cancel()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                log.warning(f"WebSocket connection lost ({type(exc).__name__}: {exc}); retrying in {backoff:.0f}s...")
                await asyncio.sleep(backoff)
                backoff = min(30.0, backoff * 2.0)
