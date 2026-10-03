from app.tools.registry import tool_registry
from app.services.voice_service import voice_service


@tool_registry.register(
    name="speak_aloud",
    description="Speaks a message or announcement aloud using the local text-to-speech voice.",
)
def speak_aloud(text: str, persona: str = "jarvis") -> dict:
    res = voice_service.speak(text=text, persona=persona)
    return {
        "status": "success" if res.success else "failed",
        "message": f"Spoken aloud: '{text}'",
    }
