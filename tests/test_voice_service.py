import pytest
from app.services.voice_service import voice_service
from app.tools.registry import tool_registry


def test_voice_status():
    status = voice_service.get_status()
    assert status.tts_engine is not None
    assert len(status.voices_available) >= 0


def test_voice_speak():
    res = voice_service.speak(text="Voice engine initialized.", persona="jarvis")
    assert res.success is True
    assert res.persona == "jarvis"

    comp_res = voice_service.speak(text="Hello sweetie!", persona="companion")
    assert comp_res.success is True
    assert comp_res.persona == "companion"


def test_agent_speak_tool():
    tool_res = tool_registry.execute_tool("speak_aloud", {
        "text": "Rudra voice testing complete.",
        "persona": "jarvis",
    })
    assert tool_res["success"] is True
