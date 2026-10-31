from pydantic import BaseModel
from fastapi import APIRouter

from app.services.news_service import news_service
from app.services.organizer_service import organizer_service

router = APIRouter(prefix="/organizer", tags=["Organizer, News, Alarms, Ideas, Learning & Night Shift"])


class AlarmCreateRequest(BaseModel):
    time_str: str
    label: str = "Morning Wake Up"
    recurrence: str = "daily"
    wake_up_briefing: bool = True


class ScheduleCreateRequest(BaseModel):
    title: str
    scheduled_time: str = "Flexible"
    category: str = "work"
    priority: str = "medium"
    notes: str = ""


class IdeaCreateRequest(BaseModel):
    title: str
    raw_thought: str
    category: str = "project"


class LearnTopicRequest(BaseModel):
    topic: str
    level: str = "beginner"
    specific_question: str | None = None
    advance_module: bool = False


class NightTaskCreateRequest(BaseModel):
    title: str
    prompt: str
    task_type: str = "research"
    run_now: bool = True


@router.get("/news")
def get_news(category: str = "top", query: str | None = None, max_items: int = 5):
    return news_service.fetch_news(category=category, query=query, max_items=max_items)


@router.post("/alarms")
def create_alarm(payload: AlarmCreateRequest):
    return organizer_service.create_alarm(
        time_str=payload.time_str,
        label=payload.label,
        recurrence=payload.recurrence,
        wake_up_briefing=payload.wake_up_briefing,
    )


@router.get("/alarms")
def list_alarms():
    return {"alarms": organizer_service.list_alarms()}


@router.delete("/alarms/{alarm_id}")
def delete_alarm(alarm_id: str):
    return {"deleted": organizer_service.delete_alarm(alarm_id)}


@router.post("/schedule")
def add_schedule_item(payload: ScheduleCreateRequest):
    return organizer_service.add_schedule_item(
        title=payload.title,
        scheduled_time=payload.scheduled_time,
        category=payload.category,
        priority=payload.priority,
        notes=payload.notes,
    )


@router.get("/schedule")
def get_today_schedule(date_str: str | None = None):
    return organizer_service.get_today_schedule(date_str=date_str)


@router.post("/schedule/complete/{query_or_id}")
def complete_schedule_item(query_or_id: str):
    return organizer_service.complete_schedule_item(query_or_id)


@router.post("/ideas")
def save_idea(payload: IdeaCreateRequest):
    return organizer_service.save_and_structure_idea(
        title=payload.title,
        raw_thought=payload.raw_thought,
        category=payload.category,
    )


@router.get("/ideas")
def list_ideas(limit: int = 10):
    return organizer_service.list_ideas(limit=limit)


@router.post("/learn")
def learn_topic(payload: LearnTopicRequest):
    return organizer_service.learn_topic(
        topic=payload.topic,
        level=payload.level,
        specific_question=payload.specific_question,
        advance_module=payload.advance_module,
    )


@router.get("/learn")
def list_learning_topics():
    return {"topics": organizer_service.list_learning_topics()}


@router.post("/night-tasks")
def queue_night_task(payload: NightTaskCreateRequest):
    return organizer_service.queue_night_task(
        title=payload.title,
        prompt=payload.prompt,
        task_type=payload.task_type,
        run_now=payload.run_now,
    )


@router.get("/night-tasks")
def list_night_tasks(status: str | None = None, limit: int = 10):
    return {"tasks": organizer_service.get_night_tasks(status=status, limit=limit)}


@router.post("/night-tasks/run-all")
def run_all_night_tasks():
    count = organizer_service.run_all_queued_night_tasks()
    return {"started": count}


@router.get("/notifications")
def get_organizer_notifications():
    """Returns and clears pending alarm wake-ups and completed night-shift notifications."""
    return organizer_service.pop_notifications()

