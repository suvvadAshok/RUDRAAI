import pytest
from app.services.memory_service import memory_service
from app.tools.registry import tool_registry


def test_save_and_retrieve_memory():
    # Save a test user preference
    item = memory_service.save_memory(
        category="preference",
        key="favorite_drink",
        value="Iced Caramel Macchiato",
        confidence=1.0,
    )
    assert item.id is not None
    assert item.key == "favorite_drink"
    assert item.value == "Iced Caramel Macchiato"

    # Search for it
    results = memory_service.search_memories(query="Caramel Macchiato")
    assert len(results) > 0
    assert any(m.key == "favorite_drink" for m in results)


def test_user_profile_summary():
    # Save a profile fact
    memory_service.save_memory(
        category="profile",
        key="user_name",
        value="Ashok",
    )
    memory_service.save_memory(
        category="goal",
        key="fitness_goal",
        value="Drink 3 liters of water daily and walk 10k steps",
    )

    summary = memory_service.get_profile_summary()
    assert summary.total_memories >= 2
    assert any(p.key == "user_name" for p in summary.profile_facts)


def test_agent_memory_tools():
    # Tool: remember_fact
    rem_res = tool_registry.execute_tool("remember_fact", {
        "category": "habit",
        "key": "sleep_schedule",
        "value": "Sleeps at 11 PM and wakes up at 6:30 AM",
    })
    assert rem_res["success"] is True

    # Tool: recall_memory
    recall_res = tool_registry.execute_tool("recall_memory", {
        "query": "sleep",
    })
    assert recall_res["success"] is True
    assert recall_res["result"]["results_count"] > 0

    # Tool: get_user_profile
    prof_res = tool_registry.execute_tool("get_user_profile", {})
    assert prof_res["success"] is True
    assert prof_res["result"]["total_memories"] > 0


def test_context_injection():
    context_str = memory_service.get_context_injection_string()
    assert "User Profile & Long-Term Memories" in context_str
    assert "user_name" in context_str or "favorite_drink" in context_str
