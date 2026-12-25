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

import httpx
import psutil

AGENT_ROOT = Path(__file__).resolve().parent.parent
if str(AGENT_ROOT) not in sys.path:
    sys.path.insert(0, str(AGENT_ROOT))

from browser.adapter import (  # noqa: E402
    close_browser_tab,
    get_open_browser_tabs,
    inspect_page,
    open_url,
    preview_form_fill,
    search_web,
    switch_browser_tab,
)
from communication.signing import build_signed_headers  # noqa: E402
from desktop.adapter import (  # noqa: E402
    click_element_by_index,
    find_accessible_element,
    get_active_window,
    get_desktop_session_name,
    list_open_windows,
    manage_window,
    observe_desktop_state,
    open_approved_project,
    scroll_active_view,
    switch_to_window,
    type_into_verified_target,
)
from filesystem.adapter import (  # noqa: E402
    download_file,
    find_large_files,
    list_directory,
    open_folder,
    read_file_content,
    search_files,
    upload_file,
)
from system.adapter import (  # noqa: E402
    AGENT_VERSION,
    adjust_volume,
    check_local_http_health,
    close_application,
    close_application_verified,
    focus_application,
    get_clipboard_text,
    get_network_status,
    get_system_status,
    list_running_applications,
    lock_laptop,
    media_control,
    open_application,
    press_hotkey,
    run_allowlisted_command,
    set_clipboard_text,
    set_screen_brightness,
    set_system_volume,
    sleep_laptop,
)

log = logging.getLogger("rudra-windows-agent")

def _verify_project_health_wrapper(project_name: str = "rudra", health_url: str = "") -> dict[str, Any]:
    url = (health_url or "http://127.0.0.1:8000/api/v1/health").strip()
    res = check_local_http_health(url)
    res["project"] = project_name
    return res


ALLOWLISTED_TOOL_DISPATCH: dict[str, Any] = {
    "get_system_status": get_system_status,
    "get_network_status": get_network_status,
    "list_running_applications": list_running_applications,
    "list_open_windows": list_open_windows,
    "switch_to_window": switch_to_window,
    "manage_window": manage_window,
    "open_application": open_application,
    "close_application": close_application,
    "focus_application": focus_application,
    "close_application_verified": close_application_verified,
    "set_system_volume": set_system_volume,
    "adjust_volume": adjust_volume,
    "media_control": media_control,
    "set_screen_brightness": set_screen_brightness,
    "set_clipboard_text": set_clipboard_text,
    "get_clipboard_text": get_clipboard_text,
    "lock_laptop": lock_laptop,
    "sleep_laptop": sleep_laptop,
    "press_hotkey": press_hotkey,
    "run_command": run_allowlisted_command,
    "check_local_http_health": check_local_http_health,
    "search_files": search_files,
    "find_large_files": find_large_files,
    "list_directory": list_directory,
    "read_file_content": read_file_content,
    "download_file": download_file,
    "upload_file": upload_file,
    "open_folder": open_folder,
    "open_url": open_url,
    "search_web": search_web,
    "get_open_browser_tabs": get_open_browser_tabs,
    "switch_browser_tab": switch_browser_tab,
    "close_browser_tab": close_browser_tab,
    "inspect_web_page": inspect_page,
    "fill_web_form": preview_form_fill,
    "get_active_window": get_active_window,
    "observe_desktop_state": observe_desktop_state,
    "find_accessible_element": find_accessible_element,
    "click_element_by_index": click_element_by_index,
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
        rudra_api_token: str = "",
        env_file_path: Path | None = None,
        device_label: str = "My Windows Laptop",
    ) -> None:
        self.ws_url = ws_url
        self.device_id = device_id
        self.device_secret = device_secret
        self.heartbeat_interval = heartbeat_interval
        self.hf_space_token = hf_space_token.strip()
        self.rudra_api_token = rudra_api_token.strip()
        self.env_file_path = env_file_path
        self.device_label = device_label.strip() or "My Windows Laptop"
        self._cancelled_cmds: set[str] = set()

    def _persist_env_updates(self, updates: dict[str, str]) -> None:
        if not self.env_file_path:
            return
        try:
            lines = self.env_file_path.read_text(encoding="utf-8", errors="ignore").splitlines() if self.env_file_path.exists() else []
            remaining = dict(updates)
            out: list[str] = []
            for line in lines:
                s = line.strip()
                if s and not s.startswith("#") and "=" in s:
                    k = s.split("=", 1)[0].strip()
                    if k in remaining:
                        out.append(f"{k}={remaining.pop(k)}")
                        continue
                out.append(line)
            for k, v in remaining.items():
                out.append(f"{k}={v}")
            self.env_file_path.write_text("\n".join(out) + "\n", encoding="utf-8")
        except Exception as exc:
            log.warning(f"Could not update local .env after auto-re-pair: {exc}")

    def _try_auto_repair(self) -> bool:
        """Auto-re-pairs this Windows laptop if the cloud HF Space restarted with a fresh ephemeral DB."""
        if not self.rudra_api_token:
            return False
        parsed = urllib.parse.urlparse(self.ws_url)
        http_scheme = "https" if parsed.scheme == "wss" else "http"
        pair_url = f"{http_scheme}://{parsed.netloc}/api/v2/devices/pair"
        headers = {"X-Rudra-Token": self.rudra_api_token}
        if self.hf_space_token and ".hf.space" in parsed.netloc.lower():
            headers["Authorization"] = f"Bearer {self.hf_space_token}"
        else:
            headers["Authorization"] = f"Bearer {self.rudra_api_token}"
        try:
            resp = httpx.post(
                pair_url,
                headers=headers,
                json={"label": self.device_label, "device_type": "windows_agent"},
                timeout=15.0,
            )
            if resp.status_code != 200:
                log.warning(f"Auto-re-pair returned HTTP {resp.status_code}.")
                return False
            data = resp.json()
            new_id = str(data["device"]["id"])
            new_secret = str(data["device_secret"])
            self.device_id = new_id
            self.device_secret = new_secret
            self._persist_env_updates({"RUDRA_DEVICE_ID": new_id, "RUDRA_DEVICE_SECRET": new_secret})
            log.info(f"Auto-re-paired Windows agent after server restart (new device={new_id[:8]}).")
            return True
        except Exception as exc:
            log.warning(f"Auto-re-pair attempt failed: {exc}")
            return False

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
                err_txt = str(exc)
                if ("403" in err_txt or "4403" in err_txt or "4401" in err_txt) and self.rudra_api_token:
                    log.warning("WebSocket auth rejected (server may have restarted with a fresh DB); attempting automatic re-pair...")
                    repaired = await asyncio.to_thread(self._try_auto_repair)
                    if repaired:
                        backoff = 1.0
                        await asyncio.sleep(1.0)
                        continue
                log.warning(f"WebSocket connection lost ({type(exc).__name__}: {exc}); retrying in {backoff:.0f}s...")
                await asyncio.sleep(backoff)
                backoff = min(30.0, backoff * 2.0)
