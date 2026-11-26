import datetime
import os
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from app.core.logger import logger
from app.db.models.planner import Alarm, ScheduleItem, IdeaNote, LearningTopic, NightTask
from app.db.session import SessionLocal
from app.services.news_service import news_service
from app.services.ollama_service import ollama_service
from app.services.voice_service import voice_service


NIGHT_REPORTS_DIR = Path(__file__).resolve().parents[2] / "data" / "night_reports"
NIGHT_REPORTS_DIR.mkdir(parents=True, exist_ok=True)


def normalize_time_24h(raw_time: str) -> str:
    """Converts strings like '6:30 AM', '07:15', 'after 10min', 'in 5 minutes', '1 hour' into 'HH:MM' 24h format."""
    s = raw_time.strip().lower()
    now = datetime.datetime.now()

    # 1. Check relative duration first (e.g., "after 10min", "in 5 minutes", "10 mins", "2 hours", "1h 30m")
    rel_hours = 0
    rel_mins = 0
    m_hr = re.search(r"(\d+)\s*(?:hour|hr|hrs|h)\b", s)
    m_min = re.search(r"(\d+)\s*(?:minute|minutes|min|mins|m)\b", s)
    if m_hr or m_min or any(w in s for w in ["after", "in ", "from now", "later"]):
        if m_hr:
            rel_hours = int(m_hr.group(1))
        if m_min:
            rel_mins = int(m_min.group(1))
        if not m_hr and not m_min:
            m_any = re.search(r"(\d+)", s)
            if m_any:
                rel_mins = int(m_any.group(1))
        if rel_hours > 0 or rel_mins > 0:
            target = now + datetime.timedelta(hours=rel_hours, minutes=rel_mins)
            return target.strftime("%H:%M")

    # 2. Absolute time (e.g., "6:30 AM", "07:15", "9pm", "18:45")
    s_up = raw_time.strip().upper()
    is_pm = "PM" in s_up
    is_am = "AM" in s_up
    clean = re.sub(r"[^0-9:]", "", s_up)
    if not clean:
        return (now + datetime.timedelta(minutes=5)).strftime("%H:%M")

    if ":" in clean:
        parts = clean.split(":")
        hour = int(parts[0]) if parts[0] else 7
        minute = int(parts[1][:2]) if len(parts) > 1 and parts[1] else 0
    else:
        hour = int(clean)
        minute = 0

    if is_pm and hour < 12:
        hour += 12
    elif is_am and hour == 12:
        hour = 0

    hour = max(0, min(23, hour))
    minute = max(0, min(59, minute))
    return f"{hour:02d}:{minute:02d}"


class OrganizerService:
    """Manages Alarms, Wake-Up Routines, Daily Schedule, Idea Vault, Learning Buddy, and Night-Shift Worker."""

    def __init__(self):
        self._running = False
        self._daemon_thread: threading.Thread | None = None
        self._notifications: list[dict[str, Any]] = []
        self._persona: str = "jarvis"

    # ------------------------------------------------------------------
    # Background Daemon (Alarms + Night-Shift Autonomous Queue)
    # ------------------------------------------------------------------
    def start_daemon(self):
        if self._running:
            return
        self._running = True
        self._daemon_thread = threading.Thread(target=self._daemon_loop, daemon=True)
        self._daemon_thread.start()
        logger.info("Organizer & Alarm & Night-Shift Daemon started.")

    def stop_daemon(self):
        self._running = False

    def pop_notifications(self) -> list[dict[str, Any]]:
        """Returns and clears pending notifications for the desktop HUD."""
        items = list(self._notifications)
        self._notifications.clear()
        return items

    def _push_notification(self, title: str, message: str, category: str = "alarm"):
        self._notifications.append({
            "id": str(uuid.uuid4()),
            "title": title,
            "message": message,
            "category": category,
            "timestamp": datetime.datetime.now().isoformat(),
        })
        try:
            from app.services.telegram_service import telegram_service
            telegram_service.send_push_notification(title=title, message=message)
        except Exception:
            pass

    def _play_alarm_chime(self):
        """Plays an energetic multi-tone wake-up chime on Windows."""
        def _chime():
            try:
                import winsound
                notes = [
                    (523, 180), (659, 180), (784, 220), (1046, 350),
                    (784, 180), (1046, 450),
                ]
                for _ in range(2):
                    for freq, dur in notes:
                        winsound.Beep(freq, dur)
                    time.sleep(0.25)
            except Exception as e:
                logger.warning(f"Alarm chime fallback: {e}")

        threading.Thread(target=_chime, daemon=True).start()

    def _daemon_loop(self):
        while self._running:
            try:
                self._check_due_alarms()
                self._check_night_shift_queue()
            except Exception as e:
                logger.warning(f"Organizer daemon tick error: {e}")
            time.sleep(15)

    def _check_due_alarms(self):
        now = datetime.datetime.now()
        current_hm = now.strftime("%H:%M")
        today_str = now.strftime("%Y-%m-%d")

        with SessionLocal() as db:
            due_alarms = (
                db.query(Alarm)
                .filter(Alarm.enabled == True, Alarm.time_str == current_hm)
                .all()
            )
            for alarm in due_alarms:
                if alarm.recurrence == "daily" and alarm.last_triggered_date == today_str:
                    continue

                # Mark triggered today
                alarm.last_triggered_date = today_str
                if alarm.recurrence == "once":
                    alarm.enabled = False
                db.commit()

                logger.info(f"Triggering Alarm '{alarm.label}' at {current_hm}!")
                self._trigger_wake_up_routine(alarm.label, alarm.wake_up_briefing)

    def _trigger_wake_up_routine(self, label: str, include_briefing: bool = True):
        self._play_alarm_chime()
        now_dt = datetime.datetime.now()
        now_str = now_dt.strftime("%I:%M %p")
        hour = now_dt.hour
        if 5 <= hour < 12:
            period_greeting = "Good morning"
            period_label = "Morning"
        elif 12 <= hour < 17:
            period_greeting = "Good afternoon"
            period_label = "Afternoon"
        else:
            period_greeting = "Good evening"
            period_label = "Evening"

        # Gather today's schedule, night tasks, and top headline
        schedule_data = self.get_today_schedule()
        pending_tasks = [item for item in schedule_data["items"] if item["status"] != "completed"]
        completed_night = self.get_night_tasks(status="completed", limit=2)

        schedule_line = (
            f"You have {len(pending_tasks)} items on your schedule today, starting with {pending_tasks[0]['title']}."
            if pending_tasks
            else "Your schedule is currently open today."
        )
        night_line = (
            f"Overnight, I completed {len(completed_night)} night-shift tasks for you, including '{completed_night[0]['title']}'."
            if completed_night
            else ""
        )

        news_snippet = ""
        if include_briefing:
            news = news_service.fetch_news(category="top", max_items=2)
            if news.get("headlines"):
                top_title = news["headlines"][0]["title"]
                news_snippet = f"Top headline right now: {top_title}."

        speech = (
            f"{period_greeting} Sir! It is {now_str}. Your alarm '{label}' is ringing. "
            f"{schedule_line} {night_line} {news_snippet}"
        )
        display_msg = (
            f"⏰ **ALARM TRIGGERED: {label.upper()} ({now_str})**\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"• **Greeting:** {period_greeting}, Sir!\n"
            f"• **Schedule Today:** {schedule_line}\n"
            + (f"• **Night Shift Ready:** {night_line}\n" if night_line else "")
            + (f"• **{period_label} Headline:** {news_snippet}\n" if news_snippet else "")
        )

        self._push_notification(title=f"⏰ Alarm ({now_str}): {label}", message=display_msg, category="alarm")
        voice_service.speak(speech, persona=self._persona)

    # ------------------------------------------------------------------
    # 1. Alarms Management
    # ------------------------------------------------------------------
    def create_alarm(
        self,
        time_str: str,
        label: str = "Reminder Alarm",
        recurrence: str = "daily",
        wake_up_briefing: bool = True,
    ) -> dict[str, Any]:
        normalized = normalize_time_24h(time_str)
        with SessionLocal() as db:
            alarm = Alarm(
                time_str=normalized,
                label=label.strip() or "Alarm",
                recurrence=recurrence.lower() if recurrence.lower() in ("daily", "once") else "daily",
                wake_up_briefing=wake_up_briefing,
                enabled=True,
            )
            db.add(alarm)
            db.commit()
            db.refresh(alarm)
            return alarm.to_dict()

    def list_alarms(self) -> list[dict[str, Any]]:
        with SessionLocal() as db:
            alarms = db.query(Alarm).order_by(Alarm.time_str.asc()).all()
            return [a.to_dict() for a in alarms]

    def delete_alarm(self, alarm_id: str) -> bool:
        with SessionLocal() as db:
            alarm = db.query(Alarm).filter(Alarm.id == alarm_id).first()
            if not alarm:
                # Try matching by time_str or partial id
                alarm = db.query(Alarm).filter(
                    (Alarm.time_str == alarm_id) | (Alarm.id.like(f"{alarm_id}%"))
                ).first()
            if not alarm:
                return False
            db.delete(alarm)
            db.commit()
            return True

    # ------------------------------------------------------------------
    # 2. Daily Schedule & Work Planner
    # ------------------------------------------------------------------
    def add_schedule_item(
        self,
        title: str,
        scheduled_time: str = "Flexible",
        category: str = "work",
        priority: str = "medium",
        notes: str = "",
        date_str: str | None = None,
    ) -> dict[str, Any]:
        target_date = date_str or datetime.datetime.now().strftime("%Y-%m-%d")
        with SessionLocal() as db:
            item = ScheduleItem(
                title=title.strip(),
                scheduled_time=scheduled_time.strip() if scheduled_time else "Flexible",
                date_str=target_date,
                category=category.lower().strip(),
                priority=priority.lower().strip(),
                status="pending",
                notes=notes.strip() if notes else "",
            )
            db.add(item)
            db.commit()
            db.refresh(item)
            return item.to_dict()

    def get_today_schedule(self, date_str: str | None = None) -> dict[str, Any]:
        target_date = date_str or datetime.datetime.now().strftime("%Y-%m-%d")
        with SessionLocal() as db:
            items = (
                db.query(ScheduleItem)
                .filter(ScheduleItem.date_str == target_date)
                .order_by(ScheduleItem.scheduled_time.asc())
                .all()
            )
            serialized = [i.to_dict() for i in items]

        if not serialized:
            display = f"📅 **Schedule for {target_date}:**\nNo tasks scheduled yet. Tell me what you want to accomplish today and I'll organize your day!"
        else:
            lines = [f"📅 **TODAY'S SCHEDULE ({target_date})**\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"]
            for idx, it in enumerate(serialized, 1):
                icon = "✅" if it["status"] == "completed" else ("🔥" if it["priority"] == "high" else "🔹")
                time_badge = f"[{it['scheduled_time']}] " if it.get("scheduled_time") else ""
                lines.append(f"{idx}. {icon} **{time_badge}{it['title']}** *({it['category'].title()} • {it['status']})*")
                if it.get("notes"):
                    lines.append(f"   ↳ _{it['notes']}_")
            display = "\n".join(lines)

        return {
            "date": target_date,
            "count": len(serialized),
            "items": serialized,
            "display_text": display,
        }

    def complete_schedule_item(self, query_or_id: str) -> dict[str, Any]:
        q = query_or_id.strip().lower()
        today_str = datetime.datetime.now().strftime("%Y-%m-%d")
        with SessionLocal() as db:
            items = db.query(ScheduleItem).filter(ScheduleItem.date_str == today_str).all()
            matched = None
            for it in items:
                if it.id == query_or_id or it.id.startswith(q) or q in it.title.lower():
                    matched = it
                    break
            if not matched:
                return {"success": False, "message": f"Could not find a schedule item matching '{query_or_id}'."}
            matched.status = "completed"
            db.commit()
            db.refresh(matched)
            return {"success": True, "item": matched.to_dict()}

    # ------------------------------------------------------------------
    # 3. Idea Vault & Brainstorming Organizer
    # ------------------------------------------------------------------
    def save_and_structure_idea(
        self,
        title: str,
        raw_thought: str,
        category: str = "project",
    ) -> dict[str, Any]:
        """Saves a raw idea and automatically organizes it into actionable steps using local AI."""
        structured = self._generate_idea_breakdown(title, raw_thought)
        with SessionLocal() as db:
            idea = IdeaNote(
                title=title.strip() or raw_thought[:40].strip(),
                raw_thought=raw_thought.strip(),
                category=category.lower().strip(),
                structured_plan=structured,
                status="active",
            )
            db.add(idea)
            db.commit()
            db.refresh(idea)
            return idea.to_dict()

    def _generate_idea_breakdown(self, title: str, raw_thought: str) -> str:
        prompt = (
            f"You are RUDRA, an executive productivity & brainstorming partner.\n"
            f"Organize the user's raw idea below into a crisp, structured mini-plan with:\n"
            f"1. Core Objective (1 sentence)\n"
            f"2. Top 3 Immediate Action Steps\n"
            f"3. Potential High-Impact Feature or Tip\n\n"
            f"Idea Title: {title}\n"
            f"Raw Idea: {raw_thought}"
        )
        try:
            active_model = ollama_service.get_active_model()
            res = ollama_service.client.chat(
                model=active_model,
                messages=[{"role": "user", "content": prompt}],
                options={"num_ctx": 2048, "num_predict": 350},
                keep_alive="3m",
            )
            reply = res.get("message", {}).get("content", "").strip()
            if reply:
                return reply
        except Exception as e:
            logger.warning(f"Idea AI structuring fallback: {e}")

        return (
            f"🎯 **Core Objective:** Turn '{title}' into a working prototype.\n"
            f"🚀 **Action Steps:**\n"
            f"  1. Define the core problem and target outcome for: {raw_thought[:80]}\n"
            f"  2. Break into a 1-hour MVP task on your daily schedule.\n"
            f"  3. Review and iterate with Rudra during evening check-in."
        )

    def list_ideas(self, limit: int = 10) -> dict[str, Any]:
        with SessionLocal() as db:
            ideas = (
                db.query(IdeaNote)
                .order_by(IdeaNote.created_at.desc())
                .limit(limit)
                .all()
            )
            serialized = [i.to_dict() for i in ideas]

        if not serialized:
            display = "💡 **Idea Vault is Empty:**\nWhenever an idea strikes you, just say *\"Rudra, save this idea: ...\"* and I will structure and manage it for you!"
        else:
            blocks = ["💡 **YOUR ORGANIZED IDEA VAULT**\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"]
            for idx, idea in enumerate(serialized, 1):
                blocks.append(
                    f"**{idx}. {idea['title']}** *[{idea['category'].upper()}]*\n"
                    f"💭 *Raw Note:* {idea['raw_thought']}\n"
                    f"{idea.get('structured_plan', '')}\n"
                )
            display = "\n".join(blocks)

        return {
            "count": len(serialized),
            "ideas": serialized,
            "display_text": display,
        }

    # ------------------------------------------------------------------
    # 4. Interactive Learning Buddy Mode
    # ------------------------------------------------------------------
    def learn_topic(
        self,
        topic: str,
        level: str = "beginner",
        specific_question: str | None = None,
        advance_module: bool = False,
    ) -> dict[str, Any]:
        """Creates or continues an interactive learning path on any topic."""
        clean_topic = topic.strip()
        with SessionLocal() as db:
            existing = (
                db.query(LearningTopic)
                .filter(LearningTopic.topic.ilike(f"%{clean_topic}%"))
                .first()
            )

            if not existing:
                roadmap = self._build_learning_roadmap(clean_topic, level)
                existing = LearningTopic(
                    topic=clean_topic,
                    level=level,
                    roadmap_text=roadmap,
                    current_module=1,
                    total_modules=5,
                )
                db.add(existing)
                db.commit()
                db.refresh(existing)
            elif advance_module and existing.current_module < existing.total_modules:
                existing.current_module += 1
                db.commit()
                db.refresh(existing)

            lesson = self._generate_buddy_lesson(
                topic=existing.topic,
                level=existing.level,
                roadmap=existing.roadmap_text,
                module_num=existing.current_module,
                specific_question=specific_question,
            )
            existing.last_lesson_summary = lesson[:600]
            db.commit()
            record = existing.to_dict()

        display_text = (
            f"🎓 **RUDRA LEARNING BUDDY: {record['topic'].upper()}** "
            f"*(Module {record['current_module']}/{record['total_modules']} • {record['level'].title()})*\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"**🗺️ Roadmap:**\n{record['roadmap_text']}\n\n"
            f"**📖 Today's Buddy Lesson:**\n{lesson}"
        )

        return {
            "topic_record": record,
            "lesson": lesson,
            "display_text": display_text,
        }

    def list_learning_topics(self) -> list[dict[str, Any]]:
        with SessionLocal() as db:
            topics = db.query(LearningTopic).order_by(LearningTopic.updated_at.desc()).all()
            return [t.to_dict() for t in topics]

    def _build_learning_roadmap(self, topic: str, level: str) -> str:
        prompt = (
            f"Create a concise 5-Module Learning Roadmap for '{topic}' ({level} level). "
            f"Format strictly as 5 bullet points: Module 1 to Module 5, 1 line each."
        )
        try:
            active_model = ollama_service.get_active_model()
            res = ollama_service.client.chat(
                model=active_model,
                messages=[{"role": "user", "content": prompt}],
                options={"num_ctx": 2048, "num_predict": 300},
                keep_alive="3m",
            )
            text = res.get("message", {}).get("content", "").strip()
            if text:
                return text
        except Exception:
            pass

        return (
            f"• Module 1: Core Fundamentals & Mental Model of {topic}\n"
            f"• Module 2: Essential Building Blocks & Real-World Architecture\n"
            f"• Module 3: Hands-On Practice & Common Patterns in {topic}\n"
            f"• Module 4: Advanced Optimization & Troubleshooting\n"
            f"• Module 5: Capstone Project & Mastery Review"
        )

    def _generate_buddy_lesson(
        self,
        topic: str,
        level: str,
        roadmap: str,
        module_num: int,
        specific_question: str | None = None,
    ) -> str:
        q_part = f"\nSpecifically answer their question: '{specific_question}'" if specific_question else ""
        prompt = (
            f"You are RUDRA acting as an enthusiastic, super-clear Learning Buddy.\n"
            f"Topic: {topic} ({level})\n"
            f"Roadmap:\n{roadmap}\n"
            f"Teach Module {module_num} clearly using a real-world analogy, key takeaways, and 1 quick reflection question at the end.{q_part}"
        )
        try:
            active_model = ollama_service.get_active_model()
            res = ollama_service.client.chat(
                model=active_model,
                messages=[{"role": "user", "content": prompt}],
                options={"num_ctx": 2048, "num_predict": 300},
                keep_alive="3m",
            )
            text = res.get("message", {}).get("content", "").strip()
            if text:
                return text
        except Exception:
            pass

        return (
            f"Let's dive into **Module {module_num}** of **{topic}**!\n\n"
            f"• **Core Intuition:** Think of {topic} from first principles — start with what problem it solves and how data or decisions flow through it.\n"
            f"• **Actionable Step:** Try building or sketching one small example of {topic} today.\n"
            f"• **Buddy Check-in:** Want me to quiz you on Module {module_num}, give a code/real-life example, or move to Module {module_num + 1}?"
        )

    # ------------------------------------------------------------------
    # 5. Night-Shift Autonomous Worker
    # ------------------------------------------------------------------
    def queue_night_task(
        self,
        title: str,
        prompt: str,
        task_type: str = "research",
        run_now: bool = True,
    ) -> dict[str, Any]:
        """Queues a task for Rudra's Night-Shift worker and optionally starts executing it in the background."""
        with SessionLocal() as db:
            task = NightTask(
                title=title.strip() or prompt[:45].strip(),
                prompt=prompt.strip(),
                task_type=task_type.lower().strip(),
                status="queued",
            )
            db.add(task)
            db.commit()
            db.refresh(task)
            task_dict = task.to_dict()

        if run_now:
            threading.Thread(
                target=self._execute_single_night_task,
                args=(task_dict["id"],),
                daemon=True,
            ).start()

        return task_dict

    def _check_night_shift_queue(self):
        """Automatically processes queued night tasks during night hours (10 PM - 6 AM) or if queued."""
        now_hour = datetime.datetime.now().hour
        is_night_window = (now_hour >= 22 or now_hour < 6)
        if not is_night_window:
            return

        with SessionLocal() as db:
            next_task = (
                db.query(NightTask)
                .filter(NightTask.status == "queued")
                .order_by(NightTask.created_at.asc())
                .first()
            )
            if next_task:
                task_id = next_task.id
            else:
                task_id = None

        if task_id:
            self._execute_single_night_task(task_id)

    def run_all_queued_night_tasks(self) -> int:
        with SessionLocal() as db:
            queued = db.query(NightTask).filter(NightTask.status == "queued").all()
            ids = [t.id for t in queued]

        if ids:
            def _worker():
                for tid in ids:
                    self._execute_single_night_task(tid)
            threading.Thread(target=_worker, daemon=True).start()
        return len(ids)

    def _execute_single_night_task(self, task_id: str):
        with SessionLocal() as db:
            task = db.query(NightTask).filter(NightTask.id == task_id).first()
            if not task or task.status == "running":
                return
            task.status = "running"
            title = task.title
            prompt_text = task.prompt
            task_type = task.task_type
            db.commit()

        logger.info(f"Night-Shift Worker starting task '{title}' ({task_id})...")

        # Optionally enrich with live news headlines if research-related
        live_context = ""
        if any(k in prompt_text.lower() or k in title.lower() for k in ["news", "current", "trend", "market", "tech", "research"]):
            news_data = news_service.fetch_news(query=title, max_items=4)
            if news_data.get("headlines"):
                headlines_str = "\n".join([f"- {h['title']} ({h['source']})" for h in news_data["headlines"]])
                live_context = f"\n\nLive News Context:\n{headlines_str}"

        full_prompt = (
            f"You are RUDRA's Autonomous Night-Shift Worker. While the user sleeps or works, prepare a thorough, "
            f"well-structured executive brief / research guide for the following task:\n\n"
            f"Task Title: {title}\n"
            f"Instructions: {prompt_text}"
            f"{live_context}\n\n"
            f"Provide: 1) Executive Summary, 2) Deep-Dive Breakdown / Key Insights, 3) Action Plan for Tomorrow Morning."
        )

        try:
            active_model = ollama_service.get_active_model()
            res = ollama_service.client.chat(
                model=active_model,
                messages=[{"role": "user", "content": full_prompt}],
                options={"num_ctx": 2048, "num_predict": 600},
                keep_alive="1m",
            )
            result_text = res.get("message", {}).get("content", "").strip()
            if not result_text:
                raise ValueError("Empty LLM response")
        except Exception as e:
            logger.warning(f"Night task LLM fallback: {e}")
            result_text = (
                f"### 🌙 Night-Shift Report: {title}\n"
                f"**Task Prompt:** {prompt_text}\n"
                f"{live_context}\n\n"
                f"**Action Plan for Morning:**\n"
                f"1. Review key points gathered above.\n"
                f"2. Discuss next steps with Rudra during morning briefing."
            )

        # Save markdown report to disk
        safe_name = re.sub(r"[^a-zA-Z0-9_-]", "_", title[:30])
        report_file = NIGHT_REPORTS_DIR / f"{safe_name}_{task_id[:8]}.md"
        try:
            report_file.write_text(
                f"# 🌙 RUDRA Night-Shift Report: {title}\n"
                f"*Completed at: {datetime.datetime.now().strftime('%Y-%m-%d %I:%M %p')}*\n\n"
                f"{result_text}\n",
                encoding="utf-8",
            )
            report_path_str = str(report_file)
        except Exception:
            report_path_str = None

        with SessionLocal() as db:
            task = db.query(NightTask).filter(NightTask.id == task_id).first()
            if task:
                task.status = "completed"
                task.result_summary = result_text
                task.report_path = report_path_str
                task.completed_at = datetime.datetime.utcnow()
                db.commit()

        self._push_notification(
            title=f"🌙 Night-Shift Task Ready: {title}",
            message=f"**{title}** has been completed by Rudra's background worker!\n\n{result_text[:500]}...",
            category="night_shift",
        )
        logger.info(f"Night-Shift Worker completed task '{title}'.")

    def get_night_tasks(self, status: str | None = None, limit: int = 10) -> list[dict[str, Any]]:
        with SessionLocal() as db:
            q = db.query(NightTask)
            if status:
                q = q.filter(NightTask.status == status)
            tasks = q.order_by(NightTask.created_at.desc()).limit(limit).all()
            return [t.to_dict() for t in tasks]


organizer_service = OrganizerService()

