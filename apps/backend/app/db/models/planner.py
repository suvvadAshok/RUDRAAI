import uuid
from datetime import datetime
from sqlalchemy import Boolean, Column, DateTime, Integer, String, Text
from app.db.base import Base


class Alarm(Base):
    __tablename__ = "alarms"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    time_str = Column(String, nullable=False, index=True)  # "HH:MM" in 24-hour format e.g. "06:30"
    label = Column(String, nullable=False, default="Morning Wake Up")
    recurrence = Column(String, nullable=False, default="daily")  # "daily" or "once"
    wake_up_briefing = Column(Boolean, default=True)
    enabled = Column(Boolean, default=True)
    last_triggered_date = Column(String, nullable=True)  # "YYYY-MM-DD"
    created_at = Column(DateTime, default=datetime.utcnow)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "time_str": self.time_str,
            "label": self.label,
            "recurrence": self.recurrence,
            "wake_up_briefing": self.wake_up_briefing,
            "enabled": self.enabled,
            "last_triggered_date": self.last_triggered_date,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class ScheduleItem(Base):
    __tablename__ = "schedule_items"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    title = Column(String, nullable=False)
    scheduled_time = Column(String, nullable=True)  # e.g., "09:00 AM", "14:30"
    date_str = Column(String, nullable=False, index=True)  # "YYYY-MM-DD"
    category = Column(String, nullable=False, default="work")  # work, study, personal, health
    priority = Column(String, nullable=False, default="medium")  # high, medium, low
    status = Column(String, nullable=False, default="pending")  # pending, in_progress, completed
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "title": self.title,
            "scheduled_time": self.scheduled_time,
            "date_str": self.date_str,
            "category": self.category,
            "priority": self.priority,
            "status": self.status,
            "notes": self.notes,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class IdeaNote(Base):
    __tablename__ = "idea_notes"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    title = Column(String, nullable=False)
    raw_thought = Column(Text, nullable=False)
    category = Column(String, nullable=False, default="general")
    structured_plan = Column(Text, nullable=True)
    status = Column(String, nullable=False, default="active")  # active, executing, archived
    created_at = Column(DateTime, default=datetime.utcnow)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "title": self.title,
            "raw_thought": self.raw_thought,
            "category": self.category,
            "structured_plan": self.structured_plan,
            "status": self.status,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class LearningTopic(Base):
    __tablename__ = "learning_topics"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    topic = Column(String, nullable=False, index=True)
    level = Column(String, nullable=False, default="beginner")
    roadmap_text = Column(Text, nullable=False)
    current_module = Column(Integer, default=1)
    total_modules = Column(Integer, default=5)
    last_lesson_summary = Column(Text, nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "topic": self.topic,
            "level": self.level,
            "roadmap_text": self.roadmap_text,
            "current_module": self.current_module,
            "total_modules": self.total_modules,
            "last_lesson_summary": self.last_lesson_summary,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class NightTask(Base):
    __tablename__ = "night_tasks"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    title = Column(String, nullable=False)
    prompt = Column(Text, nullable=False)
    task_type = Column(String, nullable=False, default="research")  # research, learning_prep, idea_expansion, day_plan
    status = Column(String, nullable=False, default="queued")  # queued, running, completed, failed
    result_summary = Column(Text, nullable=True)
    report_path = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    completed_at = Column(DateTime, nullable=True)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "title": self.title,
            "prompt": self.prompt,
            "task_type": self.task_type,
            "status": self.status,
            "result_summary": self.result_summary,
            "report_path": self.report_path,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "completed_at": self.completed_at.isoformat() if self.completed_at else None,
        }

