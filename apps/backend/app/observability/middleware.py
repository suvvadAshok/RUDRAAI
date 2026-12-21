"""Correlation ID & structured request observability middleware (Phase 0 / Ticket 07)."""
from __future__ import annotations

from contextvars import ContextVar
import time
import uuid

from fastapi import Request

from app.core.logger import logger
from app.observability.redaction import redact_secrets

correlation_id_var: ContextVar[str] = ContextVar("rudra_correlation_id", default="-")


def get_correlation_id() -> str:
    return correlation_id_var.get()


async def observability_middleware(request: Request, call_next):
    incoming_cid = (request.headers.get("X-Correlation-ID") or "").strip()
    cid = incoming_cid[:64] if incoming_cid else uuid.uuid4().hex[:16]
    token = correlation_id_var.set(cid)
    request.state.correlation_id = cid

    start_time = time.perf_counter()
    safe_path = redact_secrets(request.url.path)
    logger.info(f"[cid={cid}] {request.method} {safe_path} started")

    try:
        response = await call_next(request)
    except Exception:
        duration = (time.perf_counter() - start_time) * 1000
        logger.exception(f"[cid={cid}] {request.method} {safe_path} failed after {duration:.2f} ms")
        correlation_id_var.reset(token)
        raise

    duration = (time.perf_counter() - start_time) * 1000
    caller = getattr(request.state, "caller_id", "public")
    response.headers["X-Correlation-ID"] = cid
    logger.info(
        f"[cid={cid}] caller={caller} {request.method} {safe_path} "
        f"completed {response.status_code} in {duration:.2f} ms"
    )
    correlation_id_var.reset(token)
    return response
