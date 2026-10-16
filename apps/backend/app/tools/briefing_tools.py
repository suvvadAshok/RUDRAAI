from app.services.briefing_service import briefing_service
from app.tools.registry import tool_registry


@tool_registry.register(
    name="get_daily_briefing",
    description="Generates an executive morning or daily briefing including live local weather, laptop battery and system vitals, ergonomics health recommendation, and daily focus.",
)
def get_daily_briefing(city: str | None = None, persona: str = "jarvis") -> dict:
    briefing = briefing_service.generate_briefing(persona=persona, city=city, speak=False)
    return {
        "title": briefing.title,
        "greeting": briefing.greeting,
        "display_text": briefing.display_text,
        "speech_text": briefing.speech_text,
        "weather": briefing.weather,
        "battery": briefing.system.get("battery_percent"),
        "power_plugged": briefing.system.get("power_plugged"),
        "time_left": briefing.system.get("time_left"),
        "recommendation": briefing.health.get("recommendation"),
    }
