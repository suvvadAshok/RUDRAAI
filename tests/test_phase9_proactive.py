"""Phase 9 tests: Opt-in proactive intelligence, quiet hours, grounded explainability, cooldowns, caps, and user controls."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.db.models.planner import ScheduleItem
from app.db.models.proactive import ProactivePreferenceRecord, ProactiveSuggestionRecord
from app.db.session import SessionLocal
from app.execution.executor import emergency_stop
from app.factory import create_app
from app.memory.service import memory_v2_service
from app.proactive.engine import is_within_quiet_hours


@pytest.fixture(autouse=True)
def clean_proactive_state():
    emergency_stop.reset()
    with SessionLocal() as db:
        db.query(ProactiveSuggestionRecord).delete()
        db.query(ProactivePreferenceRecord).delete()
        db.commit()
    yield
    emergency_stop.reset()


@pytest.fixture
def proactive_client(auth_headers):
    app = create_app(enable_lifespan=False)
    return TestClient(app, headers=auth_headers)


def test_quiet_hours_overnight_and_daytime_windows():
    assert is_within_quiet_hours("23:30", "22:00", "07:00") is True
    assert is_within_quiet_hours("06:59", "22:00", "07:00") is True
    assert is_within_quiet_hours("07:00", "22:00", "07:00") is False
    assert is_within_quiet_hours("14:00", "22:00", "07:00") is False
    assert is_within_quiet_hours("13:30", "13:00", "15:00") is True
    assert is_within_quiet_hours("15:00", "13:00", "15:00") is False


def test_proactive_disabled_by_default_and_respects_quiet_hours(proactive_client):
    r_pref = proactive_client.get("/api/v2/proactive/preferences")
    assert r_pref.status_code == 200
    assert r_pref.json()["enabled"] is False

    # Disabled by default -> suppressed with opt_in_disabled
    r_eval = proactive_client.post("/api/v2/proactive/evaluate", json={"now_hhmm": "10:00"})
    assert r_eval.status_code == 200
    assert r_eval.json()["suppressed_reason"] == "opt_in_disabled"
    assert r_eval.json()["generated_count"] == 0

    # Opt in, with default 22:00-07:00 quiet hours
    r_opt = proactive_client.put(
        "/api/v2/proactive/preferences",
        json={"enabled": True, "quiet_hours_enabled": True, "quiet_start": "22:00", "quiet_end": "07:00"},
    )
    assert r_opt.status_code == 200
    assert r_opt.json()["enabled"] is True

    # During quiet hours (23:15) -> suppressed
    r_quiet = proactive_client.post("/api/v2/proactive/evaluate", json={"now_hhmm": "23:15"})
    assert r_quiet.status_code == 200
    assert r_quiet.json()["suppressed_reason"] == "quiet_hours"
    assert r_quiet.json()["generated_count"] == 0


def test_grounded_explainable_suggestions_cooldown_daily_cap_and_controls(proactive_client):
    # Seed grounded sources: 1 verified goal, 1 pending schedule item, 1 memory conflict
    goal = memory_v2_service.create_memory(
        memory_type="goal",
        key="ship_rudra_v2",
        value="Finish RUDRA Phase 9 proactive intelligence safely",
        origin_type="user_stated",
        source="user:direct",
        verified_by_user=True,
    )
    # Conflicting inferred memory on same key -> stored as uncertain conflict
    conflict = memory_v2_service.create_memory(
        memory_type="goal",
        key="ship_rudra_v2",
        value="Abandon RUDRA and rewrite from scratch",
        origin_type="model_inferred",
        source="inference:test",
        verified_by_user=False,
    )
    assert conflict["status"] == "uncertain"

    with SessionLocal() as db:
        sched = ScheduleItem(
            title="Review RUDRA PR #9",
            scheduled_time="11:00",
            date_str="2026-12-23",
            category="work",
            priority="high",
            status="pending",
        )
        db.add(sched)
        db.commit()
        db.refresh(sched)
        sched_id = str(sched.id)

    # Enable proactive intelligence with cap=5, cooldown=120m
    proactive_client.put(
        "/api/v2/proactive/preferences",
        json={"enabled": True, "cooldown_minutes": 120, "max_daily_nudges": 5},
    )

    # Evaluate outside quiet hours (10:00)
    r1 = proactive_client.post(
        "/api/v2/proactive/evaluate",
        json={"now_hhmm": "10:00", "date_str": "2026-12-23"},
    )
    assert r1.status_code == 200
    b1 = r1.json()
    assert b1["suppressed_reason"] is None
    assert b1["generated_count"] >= 3

    by_source = {(s["source_type"], s["source_id"]): s for s in b1["generated"]}
    assert ("schedule_item", sched_id) in by_source
    assert ("memory_v2_goal", goal["id"]) in by_source
    assert ("memory_v2_conflict", conflict["id"]) in by_source
    for item in b1["generated"]:
        assert "Grounded in" in item["explanation"]
        assert item["status"] == "pending"

    # Immediate re-evaluation hits anti-spam cooldown -> 0 duplicates generated
    r2 = proactive_client.post(
        "/api/v2/proactive/evaluate",
        json={"now_hhmm": "10:05", "date_str": "2026-12-23"},
    )
    assert r2.status_code == 200
    assert r2.json()["generated_count"] == 0

    # Test user response controls: snooze, acknowledge, dismiss
    s_sched = by_source[("schedule_item", sched_id)]
    s_goal = by_source[("memory_v2_goal", goal["id"])]
    s_conf = by_source[("memory_v2_conflict", conflict["id"])]

    r_snz = proactive_client.post(
        f"/api/v2/proactive/suggestions/{s_sched['id']}/respond",
        json={"action": "snooze", "snooze_minutes": 45},
    )
    assert r_snz.status_code == 200
    assert r_snz.json()["status"] == "snoozed"
    assert r_snz.json()["snooze_until"] is not None

    r_ack = proactive_client.post(
        f"/api/v2/proactive/suggestions/{s_goal['id']}/respond",
        json={"action": "acknowledge"},
    )
    assert r_ack.status_code == 200
    assert r_ack.json()["status"] == "acknowledged"

    r_dis = proactive_client.post(
        f"/api/v2/proactive/suggestions/{s_conf['id']}/respond",
        json={"action": "dismiss"},
    )
    assert r_dis.status_code == 200
    assert r_dis.json()["status"] == "dismissed"

    # Filter list by status works cleanly
    r_list = proactive_client.get("/api/v2/proactive/suggestions?status=dismissed")
    assert r_list.status_code == 200
    assert any(item["id"] == s_conf["id"] for item in r_list.json()["suggestions"])


def test_proactive_respects_emergency_stop_and_daily_cap(proactive_client):
    proactive_client.put(
        "/api/v2/proactive/preferences",
        json={"enabled": True, "max_daily_nudges": 1},
    )

    # Emergency stop immediately suppresses proactive evaluation
    proactive_client.post("/api/v2/emergency-stop")
    r_stop = proactive_client.post("/api/v2/proactive/evaluate", json={"now_hhmm": "10:00"})
    assert r_stop.status_code == 200
    assert r_stop.json()["suppressed_reason"] == "emergency_stop"
    assert r_stop.json()["generated_count"] == 0
    proactive_client.post("/api/v2/emergency-stop/reset")

    # Seed 2 goals, cap=1 -> only 1 generated, next eval hits daily_cap_reached
    memory_v2_service.create_memory(
        memory_type="goal",
        key="cap_goal_1",
        value="First daily goal",
        origin_type="user_stated",
        source="user:direct",
        verified_by_user=True,
    )
    memory_v2_service.create_memory(
        memory_type="goal",
        key="cap_goal_2",
        value="Second daily goal",
        origin_type="user_stated",
        source="user:direct",
        verified_by_user=True,
    )

    r_one = proactive_client.post("/api/v2/proactive/evaluate", json={"now_hhmm": "11:00"})
    assert r_one.status_code == 200
    assert r_one.json()["generated_count"] == 1

    r_cap = proactive_client.post("/api/v2/proactive/evaluate", json={"now_hhmm": "11:05"})
    assert r_cap.status_code == 200
    assert r_cap.json()["suppressed_reason"] == "daily_cap_reached"
    assert r_cap.json()["generated_count"] == 0
