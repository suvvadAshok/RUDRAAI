"""Approved project registry with strict filesystem root validation (Phase 4 / Ticket 16)."""
from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import re

from app.core.config import ROOT_DIR, settings
from app.safety.policy import validate_filesystem_path


@dataclass(frozen=True)
class ApprovedProject:
    name: str
    path: str
    default_health_url: str = "http://127.0.0.1:8000/api/v1/health"
    description: str = ""

    def to_dict(self) -> dict[str, str]:
        return {
            "name": self.name,
            "path": self.path,
            "default_health_url": self.default_health_url,
            "description": self.description,
        }


class ApprovedProjectRegistry:
    """Resolves only explicitly approved project directories inside approved filesystem roots."""

    def list_projects(self) -> list[ApprovedProject]:
        projects: dict[str, ApprovedProject] = {
            "rudra": ApprovedProject(
                name="rudra",
                path=str(ROOT_DIR.resolve()),
                default_health_url="http://127.0.0.1:8000/api/v1/health",
                description="RUDRA AI monorepo (default approved project)",
            )
        }
        raw = (os.environ.get("RUDRA_APPROVED_PROJECTS") or settings.RUDRA_APPROVED_PROJECTS or "").strip()
        if raw:
            for entry in re.split(r"[;,]", raw):
                entry = entry.strip()
                if "=" not in entry:
                    continue
                k, v = entry.split("=", 1)
                name = k.strip().lower()
                ok, resolved, _ = validate_filesystem_path(v.strip())
                if name and ok and resolved is not None and resolved.exists():
                    projects[name] = ApprovedProject(
                        name=name,
                        path=str(resolved),
                        default_health_url="http://127.0.0.1:8000/api/v1/health",
                        description=f"User-approved project '{name}'",
                    )
        return list(projects.values())

    def get_project(self, project_name: str) -> ApprovedProject | None:
        key = (project_name or "").strip().lower()
        if not key:
            return None
        for proj in self.list_projects():
            if proj.name == key:
                return proj
        return None


approved_project_registry = ApprovedProjectRegistry()
