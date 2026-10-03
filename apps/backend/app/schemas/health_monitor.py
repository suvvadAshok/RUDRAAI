from typing import Literal
from pydantic import BaseModel, Field


class HealthMonitorConfig(BaseModel):
    enabled: bool = Field(True, description="Whether proactive monitoring is active.")
    eye_break_interval_minutes: int = Field(20, description="20-20-20 rule interval in minutes.")
    hydration_interval_minutes: int = Field(45, description="Water drinking interval in minutes.")
    posture_interval_minutes: int = Field(60, description="Posture check & stretch interval in minutes.")
    idle_threshold_seconds: int = Field(120, description="Seconds without keyboard/mouse to consider idle.")
    persona: Literal["jarvis", "companion"] = Field("jarvis", description="Tone of proactive alerts.")


class HealthAlertItem(BaseModel):
    id: str
    type: Literal["eye_break", "hydration", "posture", "screen_fatigue", "general"]
    title: str
    message: str
    timestamp: float
    persona: str
    dismissed: bool = False


class HealthMonitorStatus(BaseModel):
    is_running: bool
    is_user_idle: bool
    idle_seconds: float
    current_session_seconds: float
    current_session_minutes: float
    total_daily_minutes: float
    active_window: str
    last_eye_break_minutes_ago: float
    last_hydration_minutes_ago: float
    last_posture_minutes_ago: float
    active_alerts: list[HealthAlertItem]
    config: HealthMonitorConfig
