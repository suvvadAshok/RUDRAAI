from fastapi import APIRouter
from app.schemas.voice import (
    VoiceListenResponse,
    VoiceSpeakRequest,
    VoiceSpeakResponse,
    VoiceStatusResponse,
)
from app.services.voice_service import voice_service

router = APIRouter(prefix="/voice", tags=["Voice Engine"])


@router.post("/speak", response_model=VoiceSpeakResponse)
def speak_text(request: VoiceSpeakRequest):
    """
    Synthesizes and speaks text aloud using the persona-appropriate local voice.
    """
    return voice_service.speak(
        text=request.text,
        persona=request.persona,
        rate=request.rate,
        volume=request.volume,
    )


@router.post("/listen", response_model=VoiceListenResponse)
def listen_microphone():
    """
    Listens to the user's microphone in real time and transcribes speech to text.
    """
    return voice_service.listen_and_transcribe()


@router.get("/status", response_model=VoiceStatusResponse)
def get_voice_status():
    """
    Returns the status of TTS and STT engines, including available system voices.
    """
    return voice_service.get_status()
