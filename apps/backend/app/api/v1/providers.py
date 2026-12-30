"""Unified AI Provider Architecture API routes:
- GET  /api/v1/capabilities       (backend-driven AI capability & settings metadata)
- GET  /api/v1/providers          (live provider availability & models — zero secrets)
- POST /api/v1/jobs               (submit sync/async execution job with idempotency_key)
- GET  /api/v1/jobs               (list recent execution jobs)
- GET  /api/v1/jobs/{job_id}      (poll normalized job status & result)
- POST /api/v1/jobs/{job_id}/cancel (request cancellation; respects immutable terminal states)
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query

from app.core.config import settings
from app.models.contracts import CapabilityRequest, ProviderError, ai_capability_registry
from app.models.job_engine import execution_job_engine
from app.models.router import model_router

router = APIRouter(tags=["AI Providers & Jobs"])


@router.get("/capabilities")
def list_ai_capabilities() -> dict[str, Any]:
    """Lists user-available AI capabilities, supported providers, live models, and UI-renderable settings."""
    providers = model_router.list_provider_status()
    providers_by_id = {p["provider_id"]: p for p in providers}

    caps_out: list[dict[str, Any]] = []
    for cap in ai_capability_registry.list_all():
        cap_dict = cap.model_dump()
        cap_dict["provider_options"] = [
            {
                "provider_id": pid,
                "available": bool((providers_by_id.get(pid) or {}).get("available", False)),
                "is_local": bool((providers_by_id.get(pid) or {}).get("is_local", True)),
                "models": list((providers_by_id.get(pid) or {}).get("models") or []),
            }
            for pid in cap.providers
        ]
        caps_out.append(cap_dict)

    return {
        "count": len(caps_out),
        "default_provider": "ollama",
        "default_model": settings.OLLAMA_TEXT_MODEL,
        "capabilities": caps_out,
    }


@router.get("/providers")
def list_ai_providers() -> dict[str, Any]:
    """Lists configured AI providers and live health/models (strictly zero secrets or credentials)."""
    providers = model_router.list_provider_status()
    return {
        "count": len(providers),
        "default_provider": "ollama",
        "default_model": settings.OLLAMA_TEXT_MODEL,
        "providers": providers,
    }


@router.post("/jobs")
def submit_execution_job(request: CapabilityRequest) -> dict[str, Any]:
    """Submits a validated AI capability execution job (async by default, or sync=true for immediate completion)."""
    try:
        return execution_job_engine.submit_job(request)
    except ProviderError as pe:
        status = pe.provider_status if pe.provider_status in (400, 401, 403, 422, 429, 502, 503, 504) else 400
        raise HTTPException(status_code=status, detail=pe.to_dict()) from pe
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/jobs")
def list_execution_jobs(limit: int = Query(default=25, ge=1, le=100)) -> dict[str, Any]:
    """Lists recent durable AI execution jobs ordered newest-first."""
    jobs = execution_job_engine.list_jobs(limit=limit)
    return {"count": len(jobs), "jobs": jobs}


@router.get("/jobs/{job_id}")
def get_execution_job(job_id: str) -> dict[str, Any]:
    """Reads normalized execution job status, timestamps, trace ID, result, or normalized error."""
    job = execution_job_engine.get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail=f"Execution job '{job_id}' not found.")
    return job


@router.post("/jobs/{job_id}/cancel")
def cancel_execution_job(job_id: str) -> dict[str, Any]:
    """Requests best-effort cancellation of a non-terminal execution job."""
    job = execution_job_engine.cancel_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail=f"Execution job '{job_id}' not found.")
    return job
