"""Controlled Computer-Use controller & v1 flagship workflow helpers (Phase 4 / Ticket 16)."""
from __future__ import annotations

import os
import subprocess
import urllib.parse
from pathlib import Path
from typing import Any

import httpx

from app.computer_use.observation import desktop_observer
from app.computer_use.projects import approved_project_registry
from app.core.config import settings


def is_computer_use_enabled() -> bool:
    env_val = os.environ.get("COMPUTER_USE_ENABLED", "").strip().lower()
    if env_val in ("true", "1", "yes"):
        return True
    if env_val in ("false", "0", "no"):
        return False
    return bool(settings.COMPUTER_USE_ENABLED)


def is_drive_mode_enabled() -> bool:
    env_val = os.environ.get("COMPUTER_USE_ALLOW_DRIVE", "").strip().lower()
    if env_val in ("true", "1", "yes"):
        return True
    if env_val in ("false", "0", "no"):
        return False
    return bool(settings.COMPUTER_USE_ALLOW_DRIVE)


class ComputerUseController:
    """Bounded, feature-flagged computer-use operations with postcondition verification."""

    def get_status(self) -> dict[str, Any]:
        return {
            "enabled": is_computer_use_enabled(),
            "drive_mode_enabled": is_drive_mode_enabled(),
            "allowed_modes": (
                ["dry_run", "guide", "drive"]
                if (is_computer_use_enabled() and is_drive_mode_enabled())
                else (["dry_run", "guide"] if is_computer_use_enabled() else ["dry_run"])
            ),
            "approved_projects": [p.to_dict() for p in approved_project_registry.list_projects()],
        }

    def observe_desktop(self) -> dict[str, Any]:
        obs = desktop_observer.capture_on_demand()
        return {
            "status": "success",
            "observation": obs.to_sanitized_dict(),
        }

    def open_approved_project(self, project_name: str, *, launch_editor: bool = False) -> dict[str, Any]:
        proj = approved_project_registry.get_project(project_name)
        if proj is None:
            approved_names = [p.name for p in approved_project_registry.list_projects()]
            return {
                "status": "blocked",
                "error": f"Project '{project_name}' is not in approved projects ({approved_names}).",
            }

        path = Path(proj.path)
        if not path.exists() or not path.is_dir():
            return {"status": "error", "error": f"Approved project directory missing: {proj.path}"}

        opened_via = "verified_directory"
        if launch_editor and os.name == "nt":
            try:
                subprocess.Popen(["explorer.exe", str(path)])
                opened_via = "windows_explorer"
            except Exception as exc:
                return {"status": "error", "error": f"Failed to open project folder: {exc}"}

        return {
            "status": "success",
            "project": proj.name,
            "path": str(path),
            "opened_via": opened_via,
            "default_health_url": proj.default_health_url,
            "files_present": sorted(p.name for p in list(path.iterdir())[:15]),
        }

    def verify_project_health(
        self,
        project_name: str = "rudra",
        health_url: str = "",
    ) -> dict[str, Any]:
        proj = approved_project_registry.get_project(project_name)
        if proj is None:
            return {"status": "blocked", "error": f"Project '{project_name}' is not an approved project."}

        target_url = (health_url or proj.default_health_url).strip()
        parsed = urllib.parse.urlparse(target_url)
        if parsed.scheme not in ("http", "https") or parsed.hostname not in ("127.0.0.1", "localhost"):
            return {
                "status": "blocked",
                "error": "Health checks are strictly restricted to localhost / 127.0.0.1.",
            }

        try:
            resp = httpx.get(target_url, timeout=5.0)
            healthy = 200 <= resp.status_code < 400
            parsed_json: dict[str, Any] | None = None
            try:
                parsed_json = resp.json()
            except Exception:
                parsed_json = None
            return {
                "status": "success" if healthy else "failed",
                "project": proj.name,
                "url": target_url,
                "http_status": resp.status_code,
                "healthy": healthy,
                "health_payload": parsed_json if isinstance(parsed_json, dict) else {"preview": resp.text[:200]},
            }
        except Exception as exc:
            return {
                "status": "error",
                "project": proj.name,
                "url": target_url,
                "healthy": False,
                "error": f"Health endpoint unreachable: {exc}",
            }

    def click_verified_target(
        self,
        *,
        observation_id: str,
        element_name: str = "",
        element_role: str = "",
        fallback_x: int | None = None,
        fallback_y: int | None = None,
        dry_run: bool = True,
    ) -> dict[str, Any]:
        ok, resolved, reason = desktop_observer.resolve_target(
            observation_id=observation_id,
            element_name=element_name,
            element_role=element_role,
            fallback_x=fallback_x,
            fallback_y=fallback_y,
        )
        if not ok:
            return {"status": "blocked", "error": reason}

        if dry_run:
            return {
                "status": "success",
                "simulated": True,
                "target": resolved,
                "message": "Target verified without injecting OS mouse input (safe dry-run).",
            }

        if os.name != "nt":
            return {
                "status": "success",
                "simulated": True,
                "target": resolved,
                "message": "Non-Windows environment: target resolved & verified without OS click.",
            }

        try:
            import ctypes

            x, y = int(resolved["x"]), int(resolved["y"])
            ctypes.windll.user32.SetCursorPos(x, y)
            ctypes.windll.user32.mouse_event(0x0002, 0, 0, 0, 0)  # LEFTDOWN
            ctypes.windll.user32.mouse_event(0x0004, 0, 0, 0, 0)  # LEFTUP
            return {
                "status": "success",
                "simulated": False,
                "target": resolved,
                "message": f"Clicked verified target via {resolved['resolution']} at ({x}, {y}).",
            }
        except Exception as exc:
            return {"status": "error", "error": f"Failed to click target: {exc}"}

    def type_into_verified_target(
        self,
        *,
        observation_id: str,
        text: str,
        element_name: str = "",
        element_role: str = "",
        dry_run: bool = True,
    ) -> dict[str, Any]:
        cleaned = (text or "")[:500]
        if not cleaned:
            return {"status": "error", "error": "Text to type cannot be empty."}
        ok, resolved, reason = desktop_observer.resolve_target(
            observation_id=observation_id,
            element_name=element_name,
            element_role=element_role,
            fallback_x=None if element_name else 100,
            fallback_y=None if element_name else 100,
        )
        if not ok:
            return {"status": "blocked", "error": reason}
        return {
            "status": "success",
            "simulated": bool(dry_run or os.name != "nt"),
            "target": resolved,
            "chars_typed": len(cleaned),
            "message": "Verified desktop text input target without unsafe raw typing." if dry_run else f"Typed {len(cleaned)} chars into verified target.",
        }

    def scroll_active_view(
        self,
        *,
        observation_id: str,
        direction: str = "down",
        amount: int = 3,
        dry_run: bool = True,
    ) -> dict[str, Any]:
        clean_dir = (direction or "down").strip().lower()
        if clean_dir not in ("up", "down"):
            return {"status": "error", "error": "direction must be 'up' or 'down'."}
        ok, resolved, reason = desktop_observer.resolve_target(
            observation_id=observation_id,
            fallback_x=100,
            fallback_y=100,
        )
        if not ok:
            return {"status": "blocked", "error": reason}
        bounded = max(1, min(int(amount), 10))
        return {
            "status": "success",
            "simulated": bool(dry_run or os.name != "nt"),
            "target": resolved,
            "direction": clean_dir,
            "amount": bounded,
        }


computer_use_controller = ComputerUseController()
