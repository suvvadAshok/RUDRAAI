"""Lightweight, idempotent, versioned SQLite schema migration runner (Phone-to-Windows Blueprint Section 11)."""
from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import Engine, text

from app.db.base import Base
from app.db.database import engine as default_engine


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).replace(tzinfo=None).isoformat()


def _m0001_initial_schema(bind: Engine) -> None:
    import app.db.models  # noqa: F401

    Base.metadata.create_all(bind=bind)


def _m0002_pairing_challenges_and_device_rotation(bind: Engine) -> None:
    import app.db.models  # noqa: F401

    Base.metadata.create_all(bind=bind)
    with bind.begin() as conn:
        cols = {row[1] for row in conn.execute(text("PRAGMA table_info(devices)")).fetchall()}
        if "rotated_at" not in cols:
            conn.execute(text("ALTER TABLE devices ADD COLUMN rotated_at DATETIME"))


def _m0003_capability_platform_tables(bind: Engine) -> None:
    import app.db.models  # noqa: F401

    Base.metadata.create_all(bind=bind)


def _m0004_phase7_career_and_jobs_tables(bind: Engine) -> None:
    import app.db.models  # noqa: F401

    Base.metadata.create_all(bind=bind)


def _m0005_execution_jobs_table(bind: Engine) -> None:
    import app.db.models  # noqa: F401

    Base.metadata.create_all(bind=bind)


def _m0006_conversation_pinning(bind: Engine) -> None:
    import app.db.models  # noqa: F401

    Base.metadata.create_all(bind=bind)
    with bind.begin() as conn:
        cols = {row[1] for row in conn.execute(text("PRAGMA table_info(conversations)")).fetchall()}
        if "is_pinned" not in cols:
            conn.execute(text("ALTER TABLE conversations ADD COLUMN is_pinned BOOLEAN NOT NULL DEFAULT 0"))


MIGRATIONS: list[tuple[str, str, Callable[[Engine], None]]] = [
    ("0001_initial_schema", "Create core RUDRA v1 and v2 SQLite tables", _m0001_initial_schema),
    (
        "0002_pairing_challenges_and_device_rotation",
        "Add pairing_challenges table and devices.rotated_at column",
        _m0002_pairing_challenges_and_device_rotation,
    ),
    (
        "0003_capability_platform_tables",
        "Add capabilities, credential_references, capability_approvals, and workflow_runs tables",
        _m0003_capability_platform_tables,
    ),
    (
        "0004_phase7_career_and_jobs_tables",
        "Add career_profiles and job_applications tables for Phase 7 Job Search Agent",
        _m0004_phase7_career_and_jobs_tables,
    ),
    (
        "0005_execution_jobs_table",
        "Add durable execution_jobs table for Unified AI Provider Architecture",
        _m0005_execution_jobs_table,
    ),
    (
        "0006_conversation_pinning",
        "Add conversations.is_pinned column for pinned thread continuation",
        _m0006_conversation_pinning,
    ),
]


def _ensure_migrations_table(bind: Engine) -> None:
    with bind.begin() as conn:
        conn.execute(
            text(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version TEXT PRIMARY KEY,
                    description TEXT NOT NULL,
                    applied_at TEXT NOT NULL
                )
                """
            )
        )


def list_applied_migrations(bind: Engine | None = None) -> list[dict[str, Any]]:
    target = bind or default_engine
    _ensure_migrations_table(target)
    with target.connect() as conn:
        rows = conn.execute(
            text("SELECT version, description, applied_at FROM schema_migrations ORDER BY version ASC")
        ).fetchall()
    return [{"version": str(r[0]), "description": str(r[1]), "applied_at": str(r[2])} for r in rows]


def run_migrations(bind: Engine | None = None) -> list[dict[str, Any]]:
    """Idempotently applies all pending versioned schema migrations in order."""
    target = bind or default_engine
    _ensure_migrations_table(target)

    applied = {m["version"] for m in list_applied_migrations(target)}
    for version, description, fn in MIGRATIONS:
        if version in applied:
            continue
        fn(target)
        with target.begin() as conn:
            conn.execute(
                text(
                    "INSERT OR IGNORE INTO schema_migrations (version, description, applied_at) "
                    "VALUES (:version, :description, :applied_at)"
                ),
                {"version": version, "description": description, "applied_at": _utcnow_iso()},
            )

    return list_applied_migrations(target)
