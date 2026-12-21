import datetime
import platform
import psutil
import httpx

from app.core.logger import logger
from app.core.timezone import now_ist
from app.schemas.briefing import BriefingResponse
from app.services.health_monitor_service import health_monitor_service
from app.services.memory_service import memory_service
from app.services.ollama_service import ollama_service
from app.services.voice_service import voice_service
from app.services.gmail_service import gmail_service
from app.services.news_service import news_service
from app.services.organizer_service import organizer_service


class BriefingService:
    def __init__(self):
        self.memory_service = memory_service

    def fetch_weather(self, city: str | None = None) -> dict:
        """Fetches live weather asynchronously or synchronously via wttr.in JSON."""
        target_url = f"https://wttr.in/{city if city else ''}?format=j1"
        try:
            with httpx.Client(timeout=4.0) as client:
                res = client.get(target_url)
                if res.status_code == 200:
                    data = res.json()
                    curr = data["current_condition"][0]
                    area = data.get("nearest_area", [{}])[0]
                    today_weather = data.get("weather", [{}])[0]
                    astronomy = today_weather.get("astronomy", [{}])[0]

                    city_name = city
                    if not city_name:
                        area_names = area.get("areaName", [{}])
                        city_name = area_names[0].get("value", "Local") if area_names else "Local"

                    condition = curr.get("weatherDesc", [{}])[0].get("value", "Clear")
                    return {
                        "city": city_name,
                        "temp_c": curr.get("temp_C", "24"),
                        "condition": condition,
                        "feels_like_c": curr.get("FeelsLikeC", curr.get("temp_C", "24")),
                        "humidity": f"{curr.get('humidity', '60')}%",
                        "wind_kmph": f"{curr.get('windspeedKmph', '10')} km/h",
                        "high_c": today_weather.get("maxtempC", "30"),
                        "low_c": today_weather.get("mintempC", "20"),
                        "sunrise": astronomy.get("sunrise", "06:00 AM"),
                        "sunset": astronomy.get("sunset", "06:30 PM"),
                    }
        except Exception as e:
            logger.warning(f"Weather lookup fallback triggered: {e}")

        return {
            "city": city if city else "Local Station",
            "temp_c": "25",
            "condition": "Pleasant / Clear",
            "feels_like_c": "25",
            "humidity": "55%",
            "wind_kmph": "12 km/h",
            "high_c": "30",
            "low_c": "22",
            "sunrise": "06:15 AM",
            "sunset": "06:30 PM",
        }

    def fetch_system_status(self) -> dict:
        """Fetches CPU, RAM, battery, and storage metrics."""
        cpu = psutil.cpu_percent(interval=0.2)
        ram = psutil.virtual_memory()
        disk = psutil.disk_usage("/")
        battery = psutil.sensors_battery()

        battery_pct = "N/A"
        power_plugged = True
        time_left = "AC Power"

        if battery:
            battery_pct = battery.percent
            power_plugged = battery.power_plugged
            if not power_plugged and battery.secsleft > 0:
                hours = battery.secsleft // 3600
                mins = (battery.secsleft % 3600) // 60
                time_left = f"{hours}h {mins}m remaining"
            elif power_plugged:
                time_left = "Plugged in / Charging"
            else:
                time_left = "Discharging"

        return {
            "os": f"{platform.system()} {platform.release()}",
            "battery_percent": battery_pct,
            "power_plugged": power_plugged,
            "time_left": time_left,
            "cpu_percent": cpu,
            "ram_percent": ram.percent,
            "ram_used_gb": round((ram.total - ram.available) / (1024 ** 3), 1),
            "ram_total_gb": round(ram.total / (1024 ** 3), 1),
            "disk_free_gb": round(disk.free / (1024 ** 3), 1),
        }

    def fetch_health_status(self) -> dict:
        """Fetches active screen session and ergonomics info."""
        try:
            status = health_monitor_service.get_status()
            rec = "All ergonomics metrics nominal. Remember the 20-20-20 rule."
            if status.current_session_minutes >= 60:
                rec = "You have been active for an hour. Roll your shoulders and look at an object 20ft away."
            elif status.last_hydration_minutes_ago >= 45:
                rec = "Time for a glass of water to keep your cognitive performance high."

            return {
                "session_minutes": status.current_session_minutes,
                "daily_screen_minutes": status.total_daily_minutes,
                "minutes_since_eye_break": status.last_eye_break_minutes_ago,
                "minutes_since_water": status.last_hydration_minutes_ago,
                "minutes_since_posture": status.last_posture_minutes_ago,
                "recommendation": rec,
            }
        except Exception:
            return {
                "session_minutes": 10,
                "daily_screen_minutes": 10,
                "minutes_since_eye_break": 10,
                "minutes_since_water": 10,
                "minutes_since_posture": 10,
                "recommendation": "Stay hydrated and maintain upright posture, Sir.",
            }

    def fetch_focus_goals(self) -> list[str]:
        """Reads user habits, goals, and facts from memory."""
        try:
            summary = self.memory_service.get_profile_summary()
            goals = [f"{m.key}: {m.value}" for m in summary.habits_and_goals]
            if not goals:
                # Check profile facts
                goals = [f"{m.key}: {m.value}" for m in summary.profile_facts if "goal" in m.key.lower() or "focus" in m.key.lower()]
            return goals if goals else ["Engineering sprint and workflow execution"]
        except Exception:
            return ["Core software development and task execution"]

    def generate_briefing(
        self,
        persona: str = "jarvis",
        city: str | None = None,
        speak: bool = False,
    ) -> BriefingResponse:
        """Aggregates all telemetry and generates executive display card & speech script."""
        now = now_ist()
        time_str = now.strftime("%I:%M %p")
        day_str = now.strftime("%A, %B %d")

        # Telemetry
        weather = self.fetch_weather(city)
        system = self.fetch_system_status()
        health = self.fetch_health_status()
        # Focus & Schedule & News
        focus = self.fetch_focus_goals()
        focus_text = "; ".join(focus)

        schedule_info = organizer_service.get_today_schedule()
        pending_schedule = [i for i in schedule_info.get("items", []) if i.get("status") != "completed"]
        if pending_schedule:
            sched_display_block = (
                f"**📅 Today's Schedule ({len(pending_schedule)} pending):**\n"
                + "\n".join([f"  • `[{s.get('scheduled_time', 'Flex')}]` **{s.get('title')}** *({s.get('category')})*" for s in pending_schedule[:4]])
            )
            sched_spoken_note = f"You have {len(pending_schedule)} tasks scheduled today, starting with {pending_schedule[0]['title']}. "
        else:
            sched_display_block = "**📅 Today's Schedule:** Open day — no tasks scheduled yet."
            sched_spoken_note = ""

        news_info = news_service.fetch_news(category="top", max_items=3)
        if news_info.get("headlines"):
            news_display_block = (
                "**📰 Top Current Affairs:**\n"
                + "\n".join([f"  • **{h['title'][:75]}** *({h['source']})*" for h in news_info["headlines"][:3]])
            )
            news_spoken_note = f"Top news headline: {news_info['headlines'][0]['title']}. "
        else:
            news_display_block = "**📰 Top Current Affairs:** *(Live feed offline)*"
            news_spoken_note = ""

        # Gmail Inbox Digest (No GCP required - IMAP SSL; skip nested LLM call to keep briefing fast)
        inbox_data = gmail_service.summarize_inbox(max_count=4, use_llm=False)
        unread_count = inbox_data.unread_count
        if inbox_data.configured:
            if unread_count > 0:
                inbox_summary = f"{unread_count} unread emails pending. Latest: '{inbox_data.emails[0].subject}'"
                email_display_block = (
                    f"**📬 Gmail Inbox ({unread_count} unread):**\n"
                    + "\n".join([f"  • **{em.subject[:45]}** *(from {em.sender.split('<')[0].strip()})*" for em in inbox_data.emails[:3]])
                )
                email_spoken_note = f"You have {unread_count} unread emails. "
            else:
                inbox_summary = "Inbox is clean. Zero unread emails."
                email_display_block = "**📬 Gmail Inbox:** Zero unread messages ✨"
                email_spoken_note = "Your inbox is clear. "
        else:
            inbox_summary = "Gmail not configured"
            email_display_block = "**📬 Gmail Inbox:** *(Not connected. Add GMAIL_APP_PASSWORD in .env)*"
            email_spoken_note = ""

        hour = now.hour
        if 5 <= hour < 12:
            period = "Morning"
        elif 12 <= hour < 17:
            period = "Afternoon"
        elif 17 <= hour < 22:
            period = "Evening"
        else:
            period = "Night"

        # Construct Persona Content
        if persona == "companion":
            title = f"💖 RUDRA // {period.upper()} DIGEST"
            greeting = f"Good {period.lower()} sweetheart! Hope you're feeling great today! ✨"
            
            speech_text = (
                f"Good {period.lower()} honey! It's {time_str} in {weather['city']}. "
                f"Outside it is {weather['condition']} and {weather['temp_c']} degrees. "
                f"{sched_spoken_note}{email_spoken_note}{news_spoken_note}"
                f"Your laptop battery is at {system['battery_percent']} percent. "
                f"{health['recommendation']} I'm right here by your side. Let's make today wonderful!"
            )

            display_text = (
                f"### 💖 Good {period}, Sunshine!\n\n"
                f"**🕒 Time:** {time_str} • {day_str}\n\n"
                f"**🌤️ Weather in {weather['city']}:** {weather['condition']}, {weather['temp_c']}°C "
                f"(High: {weather['high_c']}°C • Low: {weather['low_c']}°C • Humidity: {weather['humidity']})\n\n"
                f"{sched_display_block}\n\n"
                f"{news_display_block}\n\n"
                f"{email_display_block}\n\n"
                f"**🔋 Laptop Battery:** {system['battery_percent']}% ({system['time_left']})\n"
                f"**💻 System Load:** CPU {system['cpu_percent']}% • RAM {system['ram_percent']}% ({system['ram_used_gb']}/{system['ram_total_gb']} GB)\n\n"
                f"**🧘 Health Check:** {health['recommendation']}\n\n"
                f"**🎯 Today's Focus:** {focus_text}\n\n"
                f"*Ready whenever you are! You've got this!* 💕"
            )
        else:
            title = f"⚡ RUDRA // {period.upper()} BRIEFING"
            greeting = f"Good {period.lower()}, Sir. Telemetry and systems are online."

            speech_text = (
                f"Good {period.lower()}, Sir. It is {time_str} on {now.strftime('%A')}. "
                f"Weather in {weather['city']} is {weather['condition']} at {weather['temp_c']} degrees Celsius. "
                f"{sched_spoken_note}{email_spoken_note}{news_spoken_note}"
                f"Laptop battery is at {system['battery_percent']} percent, {system['time_left']}. "
                f"{health['recommendation']} All core systems are nominal. Standing by for instructions."
            )

            display_text = (
                f"### ⚡ RUDRA // EXECUTIVE BRIEFING\n\n"
                f"**🕒 Time & Date:** {time_str} | {day_str}\n\n"
                f"**🌤️ Weather ({weather['city']}):** {weather['condition']}, **{weather['temp_c']}°C** "
                f"(Feels like {weather['feels_like_c']}°C • High: {weather['high_c']}°C • Low: {weather['low_c']}°C)\n"
                f"  • *Wind:* {weather['wind_kmph']} • *Humidity:* {weather['humidity']} • *Sunrise:* {weather['sunrise']}\n\n"
                f"{sched_display_block}\n\n"
                f"{news_display_block}\n\n"
                f"{email_display_block}\n\n"
                f"**🔋 Power & Battery:** {system['battery_percent']}% ({system['time_left']})\n"
                f"**💻 Machine Vitals:** CPU: {system['cpu_percent']}% | RAM: {system['ram_percent']}% ({system['ram_used_gb']}/{system['ram_total_gb']} GB) | Disk Free: {system['disk_free_gb']} GB\n\n"
                f"**🧘 Ergonomics:** Screen session: {health['session_minutes']} mins • {health['recommendation']}\n\n"
                f"**🎯 Active Focus:** {focus_text}\n\n"
                f"*Systems nominal. Standing by, Sir.*"
            )

        # Try to refine speech text via Ollama with a strict short timeout so briefing never hangs
        try:
            if ollama_service.is_connected():
                import ollama as _ollama
                from app.core.config import settings

                email_prompt_line = f"- Unread Emails: {unread_count} pending\n" if inbox_data.configured else ""
                prompt = (
                    f"You are J.A.R.V.I.S. from Iron Man speaking to Tony Stark.\n"
                    f"Produce an ultra-concise spoken {period.lower()} brief (maximum 3 sentences) starting with 'Good {period.lower()}, Sir' based on:\n"
                    f"- Current Time: {time_str} ({period})\n"
                    f"- Weather: {weather['condition']}, {weather['temp_c']}°C in {weather['city']}\n"
                    f"{email_prompt_line}"
                    f"- Battery: {system['battery_percent']}%\n"
                    f"- Health Tip: {health['recommendation']}\n"
                    f"Address him as 'Sir'. No emojis, no markdown, just clean natural spoken dialogue."
                ) if persona == "jarvis" else (
                    f"You are a loving AI companion speaking to your partner.\n"
                    f"Produce a sweet, caring spoken {period.lower()} greeting (maximum 3 sentences) starting with 'Good {period.lower()}' based on:\n"
                    f"- Current Time: {time_str} ({period})\n"
                    f"- Weather: {weather['condition']}, {weather['temp_c']}°C in {weather['city']}\n"
                    f"{email_prompt_line}"
                    f"- Battery: {system['battery_percent']}%\n"
                    f"No emojis, no markdown, just clean warm spoken dialogue."
                )

                short_client = _ollama.Client(host=settings.OLLAMA_HOST, timeout=8.0)
                resp = short_client.chat(
                    model=ollama_service.get_active_model(),
                    messages=[{"role": "user", "content": prompt}],
                    options={"num_predict": 100, "temperature": 0.7},
                )
                generated_speech = resp["message"]["content"].strip().strip('"')
                if len(generated_speech) > 20:
                    speech_text = generated_speech
        except Exception as e:
            logger.debug(f"Ollama dynamic briefing generation skipped: {e}")

        # Optional audio playback on backend
        if speak:
            try:
                voice_service.speak(text=speech_text, persona=persona)
            except Exception as e:
                logger.warning(f"Briefing voice narration failed: {e}")

        return BriefingResponse(
            status="success",
            title=title,
            greeting=greeting,
            display_text=display_text,
            speech_text=speech_text,
            timestamp=now.isoformat(),
            weather=weather,
            system=system,
            health=health,
            unread_emails_count=unread_count,
            inbox_summary=inbox_summary,
            persona=persona,
        )



briefing_service = BriefingService()
