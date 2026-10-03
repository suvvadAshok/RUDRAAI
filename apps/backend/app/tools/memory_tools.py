from app.tools.registry import tool_registry
from app.services.memory_service import memory_service


@tool_registry.register(
    name="remember_fact",
    description="Saves a personal fact, habit, goal, or preference about the user into long-term memory (e.g. category='preference', key='favorite_music', value='Synthwave/EDM').",
)
def remember_fact(category: str, key: str, value: str) -> dict:
    item = memory_service.save_memory(category=category, key=key, value=value)
    return {
        "status": "success",
        "message": f"Saved to memory: [{item.category}] {item.key} = {item.value}",
        "memory_id": item.id,
    }


@tool_registry.register(
    name="recall_memory",
    description="Searches user's long-term memory and past knowledge using semantic search for a given topic or question.",
)
def recall_memory(query: str, limit: int = 5) -> dict:
    results = memory_service.search_memories(query=query, limit=limit)
    return {
        "query": query,
        "results_count": len(results),
        "memories": [
            {
                "category": m.category,
                "key": m.key,
                "value": m.value,
            }
            for m in results
        ],
    }


@tool_registry.register(
    name="get_user_profile",
    description="Retrieves the consolidated user profile summary, habits, goals, and saved preferences.",
)
def get_user_profile() -> dict:
    summary = memory_service.get_profile_summary()
    return {
        "total_memories": summary.total_memories,
        "profile_facts": [{m.key: m.value} for m in summary.profile_facts],
        "preferences": [{m.key: m.value} for m in summary.preferences],
        "habits_and_goals": [{m.key: m.value} for m in summary.habits_and_goals],
    }
