"""Policy-gated Execution Broker with subprocess isolation, timeouts, output caps, and cancellation (Sprint 2 / E2.1-E2.5)."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from app.capabilities.catalog import capability_catalog
from app.capabilities.mock_tools import handle_mock_external_write
from app.capabilities.policy import capability_policy_gateway
from app.capabilities.schemas import (
    CapabilityExecutionMode,
    CapabilityManifest,
    ToolResult,
)
from app.core.config import BACKEND_DIR
from app.observability.redaction import redact_secrets
from app.safety.audit import audit_service

SANDBOX_SCRIPT = Path(__file__).resolve().parent / "sandbox_runner.py"
DEFAULT_TIMEOUT_SECONDS = 15.0
DEFAULT_MAX_OUTPUT_BYTES = 64 * 1024  # 64 KB cap per invocation


class WorkerJobEnvelope(BaseModel):
    job_id: str = Field(default_factory=lambda: f"job_{uuid.uuid4().hex[:12]}")
    correlation_id: str = Field(default_factory=lambda: f"corr_{uuid.uuid4().hex[:12]}")
    capability_id: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    actor: str = "api"
    account_id: str = "default"
    granted_scopes: list[str] | None = None
    approval_id: str | None = None
    credential_handle: str | None = None
    timeout_seconds: float = Field(default=DEFAULT_TIMEOUT_SECONDS, ge=0.2, le=60.0)
    max_output_bytes: int = Field(default=DEFAULT_MAX_OUTPUT_BYTES, ge=256, le=262144)


def _validate_input_schema(manifest: CapabilityManifest, arguments: dict[str, Any]) -> tuple[bool, str]:
    schema = manifest.input_schema or {}
    required = schema.get("required") or []
    for key in required:
        if key not in arguments or arguments[key] is None or (isinstance(arguments[key], str) and not arguments[key].strip()):
            return False, f"Missing required argument '{key}' for capability '{manifest.id}'."
    props = schema.get("properties") or {}
    for key, val in arguments.items():
        if key in props:
            max_len = props[key].get("maxLength")
            if isinstance(max_len, int) and isinstance(val, str) and len(val) > max_len:
                return False, f"Argument '{key}' exceeds maxLength ({max_len})."
    return True, "ok"


def _build_stripped_sandbox_env() -> dict[str, str]:
    """Minimal child-process environment containing ZERO .env secrets or ambient tokens."""
    safe: dict[str, str] = {
        "PYTHONNOUSERSITE": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONIOENCODING": "utf-8",
        "PYTHONPATH": str(BACKEND_DIR),
    }
    for key in ("SYSTEMROOT", "WINDIR", "COMSPEC", "PATH"):
        val = os.environ.get(key)
        if val:
            safe[key] = val
    return safe


def _cap_and_sanitize_output(raw_output: dict[str, Any], max_bytes: int) -> tuple[dict[str, Any], bool]:
    serialized = redact_secrets(json.dumps(raw_output, default=str))
    encoded = serialized.encode("utf-8")
    if len(encoded) <= max_bytes:
        try:
            return dict(json.loads(serialized)), False
        except Exception:
            return {"preview": serialized[:max_bytes]}, False
    preview = encoded[: max(128, max_bytes - 128)].decode("utf-8", errors="ignore")
    return {
        "truncated": True,
        "original_bytes": len(encoded),
        "max_output_bytes": max_bytes,
        "preview": preview,
    }, True


class ExecutionBroker:
    """Central capability execution broker enforcing policy, isolation, caps, cancellation, and audit."""

    def __init__(self) -> None:
        self._in_process_handlers: dict[str, Callable[[dict[str, Any], WorkerJobEnvelope], dict[str, Any]]] = {}
        self._cancelled_jobs: set[str] = set()
        self._lock = threading.Lock()

    def register_handler(
        self,
        capability_id: str,
        handler: Callable[[dict[str, Any], WorkerJobEnvelope], dict[str, Any]],
    ) -> None:
        self._in_process_handlers[capability_id.strip().lower()] = handler

    def cancel_job(self, job_id: str) -> None:
        with self._lock:
            self._cancelled_jobs.add(job_id)

    def _is_cancelled(self, job_id: str) -> bool:
        with self._lock:
            return job_id in self._cancelled_jobs

    def _run_subprocess_sandbox(
        self,
        envelope: WorkerJobEnvelope,
    ) -> tuple[bool, str, dict[str, Any], str | None]:
        sandbox_dir = Path(tempfile.mkdtemp(prefix="rudra_sandbox_"))
        try:
            payload = json.dumps(
                {
                    "job_id": envelope.job_id,
                    "correlation_id": envelope.correlation_id,
                    "capability_id": envelope.capability_id,
                    "arguments": envelope.arguments,
                }
            )
            proc = subprocess.Popen(
                [sys.executable, str(SANDBOX_SCRIPT)],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                cwd=str(sandbox_dir),
                env=_build_stripped_sandbox_env(),
                text=True,
            )
            try:
                stdout, stderr = proc.communicate(input=payload, timeout=envelope.timeout_seconds)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.communicate()
                return False, "timeout", {}, f"Sandboxed execution timed out after {envelope.timeout_seconds:.1f}s."

            if self._is_cancelled(envelope.job_id):
                return False, "cancelled", {}, "Job was cancelled during execution."

            try:
                parsed = json.loads((stdout or "").strip() or "{}")
            except json.JSONDecodeError:
                err_txt = redact_secrets((stderr or stdout or "Malformed sandbox output")[:400])
                return False, "error", {}, f"Worker returned invalid JSON: {err_txt}"

            if proc.returncode != 0 or not parsed.get("ok"):
                err_msg = redact_secrets(str(parsed.get("error") or stderr or f"Worker exited with code {proc.returncode}"))
                return False, "error", {}, err_msg[:500]

            out_dict = parsed.get("output") if isinstance(parsed.get("output"), dict) else {"value": parsed.get("output")}
            return True, "success", out_dict, None
        finally:
            shutil.rmtree(sandbox_dir, ignore_errors=True)

    def invoke(
        self,
        envelope: WorkerJobEnvelope,
        *,
        manifest_override: CapabilityManifest | None = None,
    ) -> ToolResult:
        t0 = time.perf_counter()

        if self._is_cancelled(envelope.job_id):
            return ToolResult(
                capability_id=envelope.capability_id,
                correlation_id=envelope.correlation_id,
                success=False,
                status="cancelled",
                error="Job cancelled before execution.",
            )

        manifest = manifest_override or capability_catalog.get(envelope.capability_id)
        decision = capability_policy_gateway.evaluate(
            capability_id=envelope.capability_id,
            arguments=envelope.arguments,
            actor=envelope.actor,
            account_id=envelope.account_id,
            granted_scopes=envelope.granted_scopes,
            approval_id=envelope.approval_id,
            consume_approval=True,
            manifest_override=manifest,
        )

        if not decision.allowed:
            approval_id: str | None = None
            if decision.requires_approval and decision.reason_code == "APPROVAL_REQUIRED":
                req = capability_policy_gateway.create_approval_request(
                    capability_id=envelope.capability_id,
                    arguments=envelope.arguments,
                    target_summary=f"{envelope.capability_id} (account={envelope.account_id})",
                    actor=envelope.actor,
                    account_id=envelope.account_id,
                    risk_tier=decision.risk_tier,
                )
                approval_id = str(req["approval_id"])

            return ToolResult(
                capability_id=envelope.capability_id,
                correlation_id=envelope.correlation_id,
                success=False,
                status="approval_required" if decision.requires_approval else "denied",
                error=decision.reason,
                duration_ms=round((time.perf_counter() - t0) * 1000, 2),
                approval_id=approval_id,
            )

        assert manifest is not None
        ok_schema, schema_err = _validate_input_schema(manifest, envelope.arguments)
        if not ok_schema:
            return ToolResult(
                capability_id=manifest.id,
                correlation_id=envelope.correlation_id,
                success=False,
                status="error",
                error=schema_err,
                duration_ms=round((time.perf_counter() - t0) * 1000, 2),
            )

        # Dispatch by execution_mode
        handler = self._in_process_handlers.get(manifest.id)
        raw_out: dict[str, Any] = {}
        err: str | None = None
        status = "success"
        ok = True

        if manifest.id == "mock.external_write":
            # Use idempotent mock ledger + also validate sandbox isolation
            ok, status, _, err = self._run_subprocess_sandbox(envelope)
            if ok:
                raw_out = handle_mock_external_write(envelope.arguments)
        elif manifest.execution_mode == CapabilityExecutionMode.ISOLATED_PROCESS and handler is None:
            ok, status, raw_out, err = self._run_subprocess_sandbox(envelope)
        elif handler is not None:
            try:
                raw_out = handler(envelope.arguments, envelope)
            except Exception as exc:
                ok = False
                status = "error"
                err = redact_secrets(f"{type(exc).__name__}: {exc}")[:500]
        else:
            ok = False
            status = "error"
            err = f"No execution handler registered for '{manifest.id}' ({manifest.execution_mode.value})."

        capped_out, truncated = _cap_and_sanitize_output(raw_out, envelope.max_output_bytes) if ok else ({}, False)
        duration_ms = round((time.perf_counter() - t0) * 1000, 2)

        audit_service.record_event(
            tool_name=manifest.id,
            risk_tier="R2" if manifest.risk_tier.value in ("T2", "T3") else "R0",
            scope=",".join(manifest.required_scopes) or "capabilities:invoke",
            decision="succeeded" if ok else status,
            caller_id=envelope.actor,
            summary=(
                f"Broker corr={envelope.correlation_id} job={envelope.job_id} "
                f"status={status} truncated={truncated} duration_ms={duration_ms}"
            ),
        )
        return ToolResult(
            capability_id=manifest.id,
            correlation_id=envelope.correlation_id,
            success=ok,
            status="truncated" if (ok and truncated) else status,
            output=capped_out,
            error=err,
            truncated=truncated,
            untrusted_data=True,
            duration_ms=duration_ms,
            provider_request_id=str(capped_out.get("provider_request_id")) if capped_out.get("provider_request_id") else None,
            provider_object_id=str(capped_out.get("provider_object_id")) if capped_out.get("provider_object_id") else None,
            approval_id=envelope.approval_id,
        )


execution_broker = ExecutionBroker()
