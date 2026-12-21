"""Baseline critical API regression tests with mocked external services (Phase 0 / Ticket 03)."""
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.factory import create_app
from app.schemas.email import EmailSummaryResponse


@pytest.fixture
def api_client(auth_headers):
    app = create_app(enable_lifespan=False)
    return TestClient(app, headers=auth_headers)


def test_root_and_health_endpoints(api_client):
    r_root = api_client.get("/")
    assert r_root.status_code == 200
    assert r_root.json()["status"] == "online"

    with patch("app.api.v1.health.ollama_service.is_connected", return_value=True):
        r_health = api_client.get("/api/v1/health")
    assert r_health.status_code == 200
    body = r_health.json()
    assert body["status"] == "healthy"
    assert body["ollama"]["connected"] is True


def test_models_list_and_select_mocked(api_client):
    fake_models = [{"name": "qwen2.5:3b", "size": 1900000000}]
    with patch("app.api.v1.models.ollama_service.list_models", return_value=fake_models), \
         patch("app.api.v1.models.ollama_service.get_active_model", return_value="qwen2.5:3b"), \
         patch("app.api.v1.models.ollama_service.set_active_model", return_value="qwen2.5:3b"):
        r_list = api_client.get("/api/v1/models/")
        assert r_list.status_code == 200
        assert r_list.json()["active_model"] == "qwen2.5:3b"

        r_sel = api_client.post("/api/v1/models/select", json={"model": "qwen2.5:3b"})
        assert r_sel.status_code == 200
        assert r_sel.json()["active_model"] == "qwen2.5:3b"


def test_chat_endpoint_passes_message_list_to_ollama(api_client):
    captured = {}

    def _fake_chat(messages, num_predict=512):
        captured["messages"] = messages
        return {"model": "qwen2.5:3b", "response": "Mocked reply"}

    with patch("app.api.v1.chat.ollama_service.chat", side_effect=_fake_chat):
        res = api_client.post("/api/v1/chat/", json={"message": "Hello Rudra"})

    assert res.status_code == 200
    assert res.json() == {"model": "qwen2.5:3b", "response": "Mocked reply"}
    assert captured["messages"] == [{"role": "user", "content": "Hello Rudra"}]


def test_agent_fast_path_and_tools_list(api_client):
    r_tools = api_client.get("/api/v1/agent/tools")
    assert r_tools.status_code == 200
    assert r_tools.json()["count"] >= 50

    r_time = api_client.post("/api/v1/agent/chat", json={"message": "what time is it", "persona": "jarvis"})
    assert r_time.status_code == 200
    assert "IST" in r_time.json()["response"]

    r_greet = api_client.post("/api/v1/agent/chat", json={"message": "hi rudra", "persona": "companion"})
    assert r_greet.status_code == 200
    assert r_greet.json()["response"]


def test_memory_crud_api_lifecycle(api_client):
    created = api_client.post(
        "/api/v1/memory/",
        json={"category": "preference", "key": "ci_test_pref", "value": "Dark mode", "confidence": 1.0},
    )
    assert created.status_code == 200
    mem_id = created.json()["id"]

    try:
        listed = api_client.get("/api/v1/memory/")
        assert listed.status_code == 200
        assert any(m["id"] == mem_id for m in listed.json())

        searched = api_client.post("/api/v1/memory/search", json={"query": "Dark mode", "limit": 5})
        assert searched.status_code == 200
        assert len(searched.json()) >= 1
    finally:
        deleted = api_client.delete(f"/api/v1/memory/{mem_id}")
        assert deleted.status_code == 200


def test_organizer_alarms_and_schedule_crud(api_client):
    alarm = api_client.post(
        "/api/v1/organizer/alarms",
        json={"time_str": "07:15", "label": "CI Alarm", "recurrence": "once", "wake_up_briefing": False},
    )
    assert alarm.status_code == 200
    alarm_id = alarm.json()["id"]

    alarms = api_client.get("/api/v1/organizer/alarms")
    assert alarms.status_code == 200
    assert any(a["id"] == alarm_id for a in alarms.json()["alarms"])

    del_res = api_client.delete(f"/api/v1/organizer/alarms/{alarm_id}")
    assert del_res.status_code == 200
    assert del_res.json()["deleted"] is True

    sched = api_client.post(
        "/api/v1/organizer/schedule",
        json={"title": "CI Sprint Review", "scheduled_time": "14:00", "category": "work", "priority": "high"},
    )
    assert sched.status_code == 200

    today = api_client.get("/api/v1/organizer/schedule")
    assert today.status_code == 200
    assert today.json()["count"] >= 1

    done = api_client.post("/api/v1/organizer/schedule/complete/CI Sprint Review")
    assert done.status_code == 200
    assert done.json()["success"] is True


def test_briefing_endpoint_with_mocked_externals(api_client):
    fake_weather = {
        "city": "Hyderabad",
        "temp_c": "27",
        "condition": "Clear",
        "feels_like_c": "27",
        "humidity": "50%",
        "wind_kmph": "10 km/h",
        "high_c": "31",
        "low_c": "20",
        "sunrise": "06:30 AM",
        "sunset": "06:00 PM",
    }
    fake_email = EmailSummaryResponse(
        status="unconfigured",
        configured=False,
        unread_count=0,
        emails=[],
        executive_summary="Gmail not configured.",
        spoken_summary="Gmail not configured.",
    )
    with patch("app.services.briefing_service.briefing_service.fetch_weather", return_value=fake_weather), \
         patch("app.services.briefing_service.news_service.fetch_news", return_value={"headlines": []}), \
         patch("app.services.briefing_service.gmail_service.summarize_inbox", return_value=fake_email), \
         patch("app.services.briefing_service.ollama_service.is_connected", return_value=False):
        res = api_client.get("/api/v1/briefing", params={"persona": "jarvis", "speak": False})

    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "success"
    assert body["weather"]["city"] == "Hyderabad"
