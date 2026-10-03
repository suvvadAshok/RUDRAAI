from typing import Literal
from pydantic import BaseModel, Field


class VoiceSpeakRequest(BaseModel):
    text: str = Field(..., description="Text to synthesize and speak aloud.")
    persona: Literal["jarvis", "companion"] = Field("jarvis", description="Voice persona tone.")
    rate: int = Field(175, description="Speech rate (words per minute).")
    volume: float = Field(1.0, description="Volume level from 0.0 to 1.0.")


class VoiceSpeakResponse(BaseModel):
    success: bool
    message: str
    persona: str


class VoiceListenResponse(BaseModel):
    success: bool
    transcription: str
    confidence: float = 1.0
    error: str | None = None


class VoiceStatusResponse(BaseModel):
    tts_engine: str
    voices_available: list[str]
    default_jarvis_voice: str
    default_companion_voice: str
    stt_available: bool
