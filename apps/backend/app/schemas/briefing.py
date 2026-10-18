from typing import Any
from pydantic import BaseModel, Field


class BriefingRequest(BaseModel):
    persona: str = Field("jarvis", description="Persona mode: 'jarvis' or 'companion'.")
    city: str | None = Field(None, description="Optional city for weather. If omitted, auto-detects by IP.")
    speak: bool = Field(False, description="Whether to speak aloud immediately on backend.")


class BriefingWeather(BaseModel):
    city: str
    temp_c: str
    condition: str
    feels_like_c: str
    humidity: str
    wind_kmph: str
    high_c: str
    low_c: str
    sunrise: str
    sunset: str


class BriefingSystem(BaseModel):
    battery_percent: int | str
    power_plugged: bool | str
    time_left: str
    cpu_percent: float
    ram_percent: float
    ram_used_gb: float
    ram_total_gb: float
    disk_free_gb: float


class BriefingHealth(BaseModel):
    session_minutes: int
    daily_screen_minutes: int
    minutes_since_eye_break: int
    minutes_since_water: int
    minutes_since_posture: int
    recommendation: str


class BriefingResponse(BaseModel):
    status: str = "success"
    title: str
    greeting: str
    display_text: str
    speech_text: str
    timestamp: str
    weather: dict[str, Any]
    system: dict[str, Any]
    health: dict[str, Any]
    unread_emails_count: int = 0
    inbox_summary: str = ""
    persona: str
