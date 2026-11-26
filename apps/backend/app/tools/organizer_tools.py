from app.services.news_service import news_service
from app.services.organizer_service import organizer_service
from app.tools.registry import tool_registry


@tool_registry.register(
    name="get_latest_news",
    description="Fetches live latest news and current affairs headlines. Categories: 'top', 'india', 'world', 'technology', 'business', 'science', or pass a specific search query.",
)
def get_latest_news(category: str = "top", query: str | None = None, max_items: int = 5) -> dict:
    return news_service.fetch_news(category=category, query=query, max_items=max_items)


@tool_registry.register(
    name="analyze_news_and_market_impact",
    description="Analyzes live news headlines for market sentiment (Bullish/Bearish/Neutral), sector impact, and strategic takeaways.",
)
def analyze_news_and_market_impact(category: str = "business", query: str | None = None) -> dict:
    return news_service.analyze_news_deep(category=category, query=query)


@tool_registry.register(
    name="set_alarm",
    description="Sets an alarm or timer for the user (e.g., time_str='06:30', '6:30 AM', or 'after 5 minutes', label='Reminder'). Rings with a chime and speaks the briefing when due.",
)
def set_alarm(
    time_str: str,
    label: str = "Reminder Alarm",
    recurrence: str = "daily",
    wake_up_briefing: bool = True,
) -> dict:
    alarm = organizer_service.create_alarm(
        time_str=time_str,
        label=label,
        recurrence=recurrence,
        wake_up_briefing=wake_up_briefing,
    )
    return {
        "message": f"Alarm '{alarm['label']}' set for {alarm['time_str']} ({alarm['recurrence']}).",
        "alarm": alarm,
    }


@tool_registry.register(
    name="list_alarms",
    description="Lists all active and scheduled alarms.",
)
def list_alarms() -> dict:
    alarms = organizer_service.list_alarms()
    return {"count": len(alarms), "alarms": alarms}


@tool_registry.register(
    name="delete_alarm",
    description="Deletes or cancels an alarm by its ID or time string (e.g. '06:30').",
)
def delete_alarm(alarm_id_or_time: str) -> dict:
    removed = organizer_service.delete_alarm(alarm_id_or_time)
    return {"deleted": removed, "target": alarm_id_or_time}


@tool_registry.register(
    name="add_schedule_item",
    description="Adds a task, work block, or appointment to today's daily schedule.",
)
def add_schedule_item(
    title: str,
    scheduled_time: str = "Flexible",
    category: str = "work",
    priority: str = "medium",
    notes: str = "",
) -> dict:
    item = organizer_service.add_schedule_item(
        title=title,
        scheduled_time=scheduled_time,
        category=category,
        priority=priority,
        notes=notes,
    )
    return {"message": f"Added '{item['title']}' at {item['scheduled_time']} to your schedule.", "item": item}


@tool_registry.register(
    name="get_today_schedule",
    description="Retrieves all tasks and events on the user's schedule for today.",
)
def get_today_schedule() -> dict:
    return organizer_service.get_today_schedule()


@tool_registry.register(
    name="complete_schedule_item",
    description="Marks a schedule item or task as completed by matching its title or ID.",
)
def complete_schedule_item(title_or_id: str) -> dict:
    return organizer_service.complete_schedule_item(title_or_id)


@tool_registry.register(
    name="save_and_organize_idea",
    description="Saves a raw idea or brainstorm thought from the user into the Idea Vault and automatically structures it into an actionable mini-plan.",
)
def save_and_organize_idea(title: str, raw_thought: str, category: str = "project") -> dict:
    idea = organizer_service.save_and_structure_idea(title=title, raw_thought=raw_thought, category=category)
    return {
        "message": f"Idea '{idea['title']}' saved and structured into your Idea Vault.",
        "idea": idea,
    }


@tool_registry.register(
    name="list_ideas",
    description="Lists all captured and organized ideas from the user's Idea Vault.",
)
def list_ideas() -> dict:
    return organizer_service.list_ideas()


@tool_registry.register(
    name="learn_topic_with_buddy",
    description="Starts or continues an interactive Learning Buddy session on any topic the user is curious to learn about, generating a 5-step roadmap and a friendly lesson.",
)
def learn_topic_with_buddy(
    topic: str,
    level: str = "beginner",
    specific_question: str | None = None,
    advance_module: bool = False,
) -> dict:
    return organizer_service.learn_topic(
        topic=topic,
        level=level,
        specific_question=specific_question,
        advance_module=advance_module,
    )


@tool_registry.register(
    name="queue_night_shift_task",
    description="Queues an autonomous Night-Shift task for Rudra to research, prepare notes, or organize while the user sleeps or works in the background.",
)
def queue_night_shift_task(
    title: str,
    prompt: str,
    task_type: str = "research",
    run_now: bool = True,
) -> dict:
    task = organizer_service.queue_night_task(
        title=title,
        prompt=prompt,
        task_type=task_type,
        run_now=run_now,
    )
    return {
        "message": f"Night-Shift task '{task['title']}' queued and running in background.",
        "task": task,
    }


@tool_registry.register(
    name="get_night_shift_reports",
    description="Retrieves completed and queued Night-Shift autonomous tasks and their research summaries.",
)
def get_night_shift_reports() -> dict:
    tasks = organizer_service.get_night_tasks(limit=8)
    return {"count": len(tasks), "tasks": tasks}

