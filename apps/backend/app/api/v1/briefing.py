from fastapi import APIRouter, Query
from app.schemas.briefing import BriefingRequest, BriefingResponse
from app.services.briefing_service import briefing_service

router = APIRouter(prefix="/briefing", tags=["Morning Briefing"])


@router.post("", response_model=BriefingResponse)
def get_briefing(request: BriefingRequest):
    """
    Generates an executive morning or daily briefing including live local weather,
    hardware & battery telemetry, screen time health status, and focus goals.
    """
    return briefing_service.generate_briefing(
        persona=request.persona,
        city=request.city,
        speak=request.speak,
    )


@router.get("", response_model=BriefingResponse)
def get_briefing_get(
    persona: str = Query("jarvis", description="Persona mode: 'jarvis' or 'companion'"),
    city: str | None = Query(None, description="Optional city for weather"),
    speak: bool = Query(False, description="Whether to speak aloud immediately on backend"),
):
    """
    Fast GET endpoint for immediate briefing fetch.
    """
    return briefing_service.generate_briefing(
        persona=persona,
        city=city,
        speak=speak,
    )
