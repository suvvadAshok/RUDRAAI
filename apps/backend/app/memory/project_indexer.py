"""Scoped Approved-Project Indexer for Memory v2 (Phone-to-Windows Blueprint Phase 5)."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from app.computer_use.projects import approved_project_registry
from app.db.models.memory_v2 import MemoryRecord
from app.db.session import SessionLocal
from app.memory.service import memory_v2_service
from app.observability.redaction import redact_secrets
from app.safety.audit import audit_service
from app.safety.policy import is_sensitive_path

MAX_INDEX_FILE_BYTES = 128 * 1024
ALLOWED_INDEX_NAMES = frozenset({"readme.md", "pyproject.toml", "package.json", "requirements.txt"})
SKIP_DIRS = frozenset({".git", ".venv", "venv", "node_modules", "__pycache__", ".mypy_cache", ".ruff_cache", "dist", "build"})


class ProjectMemoryIndexer:
    """Indexes safe documentation & metadata from explicitly approved projects into Memory v2."""

    def _collect_safe_files(self, root: Path, max_files: int) -> list[Path]:
        candidates: list[Path] = []
        # Top-level key files first
        for child in sorted(root.iterdir(), key=lambda p: p.name.lower()):
            if (
                child.is_file()
                and child.name.lower() in ALLOWED_INDEX_NAMES
                and not is_sensitive_path(child)
                and child.stat().st_size <= MAX_INDEX_FILE_BYTES
            ):
                candidates.append(child)

        # Markdown files inside docs/
        docs_dir = root / "docs"
        if docs_dir.exists() and docs_dir.is_dir():
            for md in sorted(docs_dir.rglob("*.md"), key=lambda p: p.as_posix().lower()):
                if any(part.lower() in SKIP_DIRS for part in md.parts):
                    continue
                if is_sensitive_path(md):
                    continue
                if md.is_file() and md.stat().st_size <= MAX_INDEX_FILE_BYTES:
                    candidates.append(md)

        deduped: list[Path] = []
        seen: set[str] = set()
        for p in candidates:
            key = str(p.resolve())
            if key not in seen:
                seen.add(key)
                deduped.append(p)
            if len(deduped) >= max(1, min(int(max_files), 30)):
                break
        return deduped

    def index_approved_project(
        self,
        *,
        project_name: str = "rudra",
        max_files: int = 12,
        caller_id: str = "api",
    ) -> dict[str, Any]:
        proj = approved_project_registry.get_project(project_name)
        if proj is None:
            raise PermissionError(f"Project '{project_name}' is not in the approved projects registry.")

        root = Path(proj.path)
        if not root.exists() or not root.is_dir():
            raise FileNotFoundError(f"Approved project directory does not exist: {proj.path}")

        files = self._collect_safe_files(root, max_files=max_files)
        indexed_records: list[dict[str, Any]] = []

        for fpath in files:
            rel = fpath.relative_to(root).as_posix()
            raw_text = fpath.read_text(encoding="utf-8", errors="ignore")
            snippet = redact_secrets(" ".join(raw_text.split()))[:600]
            if not snippet:
                continue

            mem_key = f"project:{proj.name}:{rel}"
            with SessionLocal() as db:
                existing = (
                    db.query(MemoryRecord)
                    .filter(
                        MemoryRecord.memory_type == "semantic",
                        MemoryRecord.key == mem_key,
                        MemoryRecord.status == "active",
                    )
                    .first()
                )
                existing_id = existing.id if existing else None

            if existing_id:
                rec = memory_v2_service.update_memory(
                    existing_id,
                    value=snippet,
                    source=f"project_index:{proj.name}:{rel}",
                    verified_by_user=True,
                    tags=[f"project:{proj.name}", "project_index"],
                    caller_id=caller_id,
                )
            else:
                rec = memory_v2_service.create_memory(
                    memory_type="semantic",
                    key=mem_key,
                    value=snippet,
                    origin_type="device_observation",
                    source=f"project_index:{proj.name}:{rel}",
                    confidence=0.95,
                    retention_policy="90d",
                    verified_by_user=True,
                    tags=[f"project:{proj.name}", "project_index"],
                    caller_id=caller_id,
                )
            if rec is not None:
                indexed_records.append(rec)

        audit_service.record_event(
            tool_name="memory_index_project",
            risk_tier="R1",
            scope="memory:write",
            decision="executed",
            caller_id=caller_id,
            summary=f"Indexed {len(indexed_records)} safe file(s) from approved project '{proj.name}' into Memory v2.",
        )
        return {
            "project": proj.name,
            "path": str(root),
            "indexed_count": len(indexed_records),
            "files": [r["key"] for r in indexed_records],
        }

    def get_project_context(self, project_name: str, limit: int = 5) -> list[dict[str, Any]]:
        prefix = f"project:{project_name.strip().lower()}:"
        items = memory_v2_service.list_memories(memory_type="semantic", include_uncertain=False)
        matched = [m for m in items if str(m.get("key", "")).lower().startswith(prefix)]
        return matched[: max(1, min(int(limit), 20))]


project_memory_indexer = ProjectMemoryIndexer()
