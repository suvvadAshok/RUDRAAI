"""Sanitized Crash Reporting & Production Diagnostics Bundle Service (Phase 11)."""
from __future__ import annotations

import os
import platform
import shutil
import sys
from datetime import datetime, timezone
from typing import Any

import psutil
from sqlalchemy import text

from app.computer_use.controller import is_computer_use_enabled, is_drive_mode_enabled
from app.core.config import ROOT_DIR, settings
from app.db.models.diagnostics import CrashReportRecord
from app.db.session import SessionLocal
from app.execution.executor import emergency_stop
from app.integrations.registry import integration_registry
from app.models.registry import is_cloud_llm_enabled
from app.observability.middleware import get_correlation_id
from app.observability.redaction import redact_secrets
from app.specialists.content_studio import is_content_studio_enabled
from app.specialists.india_paper_trader import is_india_paper_trading_enabled
from app.tools.registry import tool_registry


class DiagnosticsService:
    """Persists secret-redacted crash reports and builds zero-secret ops diagnostics bundles."""

    @staticmethod
    def _serialize_crash(rec: CrashReportRecord) -> dict[str, Any]:
        return {
            "id": rec.id,
            "component": rec.component,
            "error_type": rec.error_type,
            "sanitized_message": rec.sanitized_message,
            "sanitized_traceback": rec.sanitized_traceback,
            "correlation_id": rec.correlation_id,
            "severity": rec.severity,
            "resolved": bool(rec.resolved),
            "created_at": rec.created_at.isoformat() if rec.created_at else "",
        }

    def record_crash(
        self,
        *,
        component: str,
        error_type: str,
        message: str,
        traceback_text: str = "",
        severity: str = "error",
        correlation_id: str | None = None,
    ) -> dict[str, Any]:
        cid = correlation_id or get_correlation_id()
        safe_msg = redact_secrets(message or "")[:2000]
        safe_tb = redact_secrets(traceback_text or "")[:6000]
        sev = severity if severity in ("warning", "error", "critical") else "error"

        with SessionLocal() as db:
            rec = CrashReportRecord(
                component=component.strip()[:60] or "backend",
                error_type=error_type.strip()[:120] or "RuntimeError",
                sanitized_message=safe_msg,
                sanitized_traceback=safe_tb,
                correlation_id=cid,
                severity=sev,
                resolved=False,
            )
            db.add(rec)
            db.commit()
            db.refresh(rec)
            return self._serialize_crash(rec)

    def list_crashes(self, *, limit: int = 25, unresolved_only: bool = False) -> list[dict[str, Any]]:
        with SessionLocal() as db:
            q = db.query(CrashReportRecord)
            if unresolved_only:
                q = q.filter(CrashReportRecord.resolved.is_(False))
            rows = (
                q.order_by(CrashReportRecord.created_at.desc())
                .limit(max(1, min(limit, 100)))
                .all()
            )
            return [self._serialize_crash(r) for r in rows]

    def build_diagnostics_bundle(self) -> dict[str, Any]:
        db_ok = False
        unresolved_crashes = 0
        try:
            with SessionLocal() as db:
                db.execute(text("SELECT 1"))
                db_ok = True
                unresolved_crashes = (
                    db.query(CrashReportRecord)
                    .filter(CrashReportRecord.resolved.is_(False))
                    .count()
                )
        except Exception:
            db_ok = False

        vm = psutil.virtual_memory()
        proc_rss_mb = round(psutil.Process(os.getpid()).memory_info().rss / (1024 * 1024), 2)
        disk_usage = shutil.disk_usage(str(ROOT_DIR))
        mcp_spec = integration_registry.get_integration("mcp_server")

        return {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "app": {
                "name": settings.APP_NAME,
                "version": settings.APP_VERSION,
                "python_version": sys.version.split()[0],
                "platform": platform.platform(),
                "registered_tools_count": len(tool_registry.get_all_tools()),
            },
            "hardware": {
                "cpu_logical_cores": os.cpu_count() or 1,
                "ram_total_gb": round(vm.total / (1024**3), 2),
                "ram_available_gb": round(vm.available / (1024**3), 2),
                "ram_percent_used": float(vm.percent),
                "disk_free_gb": round(disk_usage.free / (1024**3), 2),
                "process_rss_mb": proc_rss_mb,
            },
            "security_posture": {
                "require_auth": bool(settings.RUDRA_REQUIRE_AUTH),
                "emergency_stop_active": bool(emergency_stop.is_active),
                "arbitrary_shell_enabled": bool(settings.RUDRA_ALLOW_ARBITRARY_SHELL),
                "live_trading_enabled": bool(settings.RUDRA_ALLOW_LIVE_TRADING),
                "computer_use_enabled": is_computer_use_enabled(),
                "computer_use_drive_enabled": is_drive_mode_enabled(),
                "cloud_llm_enabled": is_cloud_llm_enabled(),
                "mcp_server_enabled": bool(mcp_spec and mcp_spec.enabled),
                "specialist_india_paper_enabled": is_india_paper_trading_enabled(),
                "specialist_content_studio_enabled": is_content_studio_enabled(),
            },
            "health": {
                "database_reachable": db_ok,
                "unresolved_crash_reports": int(unresolved_crashes),
            },
        }


diagnostics_service = DiagnosticsService()
