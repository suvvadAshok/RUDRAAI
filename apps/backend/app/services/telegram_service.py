import os
import threading
import time
from pathlib import Path
from typing import Any
import httpx

from app.core.config import settings
from app.core.logger import logger
from app.services.agent_service import agent_service
from app.services.briefing_service import briefing_service
from app.services.gmail_service import gmail_service
from app.services.news_service import news_service
from app.services.organizer_service import organizer_service
from app.services.trader_service import trader_service
from app.tools.registry import tool_registry


class TelegramBotService:
    """Connects RUDRA to your phone from anywhere in the world via Telegram Long-Polling (zero port forwarding required)."""

    # Persistent bottom button pad on the user's phone inside Telegram (Laptop Remote Control)
    MAIN_REPLY_KEYBOARD = {
        "keyboard": [
            [{"text": "📸 Screen"}, {"text": "📊 Laptop Status"}, {"text": "🖥️ Running Apps"}],
            [{"text": "⏯️ Play/Pause"}, {"text": "🔇 Mute"}, {"text": "🔒 Lock Laptop"}],
            [{"text": "🌅 Briefing"}, {"text": "🧠 Analyze News"}, {"text": "📬 Mail"}],
            [{"text": "📈 US Stocks"}, {"text": "🇮🇳 India Stocks"}, {"text": "💼 Portfolio"}],
            [{"text": "💻 Build & Deploy"}, {"text": "🏛️ Buffett 13F"}, {"text": "📅 Schedule"}],
            [{"text": "⏰ Alarms"}, {"text": "💡 Ideas"}, {"text": "🎓 Learn"}],
            [{"text": "🌙 Night Shift"}, {"text": "🔊 Voice Reply"}, {"text": "🔄 Switch Persona"}],
        ],
        "resize_keyboard": True,
        "is_persistent": True,
    }

    def __init__(self):
        self._running = False
        self._thread: threading.Thread | None = None
        self._last_update_id = 0
        self.bot_token: str | None = settings.TELEGRAM_BOT_TOKEN
        self.allowed_chat_id: str | None = settings.TELEGRAM_ALLOWED_CHAT_ID
        self.last_active_chat_id: str | None = settings.TELEGRAM_ALLOWED_CHAT_ID
        self.persona: str = "jarvis"
        self.voice_reply_enabled: bool = True
        self.conversation_id: str | None = None
        self.bot_username: str | None = None
        self.polling_active: bool = False
        self.last_poll_error: str | None = None

    def _get_clean_token(self) -> str:
        import re
        raw = (self.bot_token or os.environ.get("TELEGRAM_BOT_TOKEN") or "").strip()
        m = re.search(r"(\d{6,15}:[A-Za-z0-9_-]{20,})", raw)
        return m.group(1) if m else raw

    def is_configured(self) -> bool:
        token = self._get_clean_token()
        return bool(token and ":" in token)

    def _get_base_url(self) -> str:
        token = self._get_clean_token()
        return f"https://api.telegram.org/bot{token}"

    def configure(self, bot_token: str, allowed_chat_id: str | None = None) -> dict[str, Any]:
        """Dynamically sets or updates the Telegram Bot token and starts the polling daemon."""
        self.bot_token = bot_token.strip()
        if allowed_chat_id is not None:
            self.allowed_chat_id = allowed_chat_id.strip() or None
            if self.allowed_chat_id:
                self.last_active_chat_id = self.allowed_chat_id

        # Verify token with getMe
        info = self.get_bot_info()
        if info.get("ok"):
            self.bot_username = info["result"].get("username")
            self.start_daemon()
            return {
                "success": True,
                "bot_username": self.bot_username,
                "message": f"Connected to @{self.bot_username}! Open Telegram on your phone and send /start.",
            }
        return {
            "success": False,
            "error": info.get("description", "Invalid Telegram Bot Token."),
        }

    def get_bot_info(self) -> dict[str, Any]:
        if not self.is_configured():
            return {"ok": False, "description": "TELEGRAM_BOT_TOKEN not configured."}
        try:
            with httpx.Client(timeout=8.0) as client:
                res = client.get(f"{self._get_base_url()}/getMe")
                return res.json()
        except Exception as e:
            return {"ok": False, "description": str(e)}

    def start_daemon(self):
        if self._running:
            return
        if not self.is_configured():
            logger.info("Telegram Bot Token not set in .env yet — Telegram remote access standing by.")
            return
        self._running = True
        self._thread = threading.Thread(target=self._poll_loop, daemon=True)
        self._thread.start()
        logger.info("RUDRA Telegram Phone Bridge daemon started.")

    def stop_daemon(self):
        self._running = False

    def send_message(self, chat_id: str | int, text: str, with_keyboard: bool = True) -> bool:
        if not self.is_configured():
            return False
        # Telegram max message length is 4096 chars
        clean_text = (text or "Done.").strip()
        chunks = [clean_text[i: i + 3900] for i in range(0, len(clean_text), 3900)] or ["Done."]

        try:
            with httpx.Client(timeout=15.0) as client:
                for chunk in chunks:
                    payload: dict[str, Any] = {
                        "chat_id": chat_id,
                        "text": chunk,
                        "parse_mode": "Markdown",
                    }
                    if with_keyboard:
                        payload["reply_markup"] = self.MAIN_REPLY_KEYBOARD

                    res = client.post(f"{self._get_base_url()}/sendMessage", json=payload)
                    if res.status_code != 200:
                        # Fallback without Markdown if special characters caused a parse error
                        payload.pop("parse_mode", None)
                        client.post(f"{self._get_base_url()}/sendMessage", json=payload)
            return True
        except Exception as e:
            logger.warning(f"Telegram sendMessage error: {e}")
            return False

    def send_photo(self, chat_id: str | int, image_path: str, caption: str = "") -> bool:
        if not self.is_configured() or not os.path.isfile(image_path):
            return False
        mime = "image/jpeg" if image_path.lower().endswith((".jpg", ".jpeg")) else "image/png"
        try:
            with httpx.Client(timeout=30.0) as client:
                with open(image_path, "rb") as img_file:
                    files = {"photo": (os.path.basename(image_path), img_file, mime)}
                    data = {"chat_id": str(chat_id), "caption": caption[:950]}
                    res = client.post(f"{self._get_base_url()}/sendPhoto", data=data, files=files)
                    return res.status_code == 200
        except Exception as e:
            logger.warning(f"Telegram sendPhoto error: {e}")
            return False

    def send_voice_reply(self, chat_id: str | int, text: str) -> bool:
        """Synthesizes RUDRA's reply into spoken audio and sends it to the user's phone on Telegram."""
        if not self.is_configured() or not text:
            return False
        from app.services.voice_service import voice_service
        wav_path = voice_service.synthesize_to_wav(text, persona=self.persona)
        if not wav_path or not os.path.isfile(wav_path):
            return False
        try:
            title = "RUDRA (Companion)" if self.persona == "companion" else "RUDRA (J.A.R.V.I.S.)"
            with httpx.Client(timeout=30.0) as client:
                with open(wav_path, "rb") as audio_file:
                    files = {"audio": ("rudra_reply.wav", audio_file, "audio/wav")}
                    data = {"chat_id": str(chat_id), "title": title, "performer": "RUDRA AI"}
                    res = client.post(f"{self._get_base_url()}/sendAudio", data=data, files=files)
                    return res.status_code == 200
        except Exception as e:
            logger.warning(f"Telegram sendAudio error: {e}")
            return False
        finally:
            try:
                os.remove(wav_path)
            except Exception:
                pass

    def send_push_notification(self, title: str, message: str) -> bool:
        """Pushes proactive alerts (Wake-Up Alarms, Completed Night-Shift reports) straight to the user's phone."""
        target_chat = self.allowed_chat_id or self.last_active_chat_id
        if not target_chat or not self.is_configured():
            return False
        return self.send_message(target_chat, f"🔔 *{title}*\n\n{message}")

    def _poll_loop(self):
        info = self.get_bot_info()
        if info.get("ok"):
            self.bot_username = info["result"].get("username")
            logger.info(f"Telegram Bot @{self.bot_username} online and polling for laptop commands.")

        while self._running:
            if not self.is_configured():
                self.polling_active = False
                time.sleep(5)
                continue

            try:
                with httpx.Client(timeout=25.0) as client:
                    res = client.get(
                        f"{self._get_base_url()}/getUpdates",
                        params={"offset": self._last_update_id + 1, "timeout": 15},
                    )
                    if res.status_code == 200:
                        self.polling_active = True
                        self.last_poll_error = None
                        data = res.json()
                        for upd in data.get("result", []):
                            self._last_update_id = upd["update_id"]
                            self._handle_update(upd)
                    elif res.status_code == 409:
                        self.polling_active = False
                        self.last_poll_error = (
                            "409 Conflict: Another bot instance (such as Hugging Face Space) "
                            "is already polling this TELEGRAM_BOT_TOKEN. Pause/stop the cloud instance "
                            "so your laptop can receive Telegram commands."
                        )
                        logger.warning(f"Telegram polling conflict: {self.last_poll_error}")
                        time.sleep(6)
                    else:
                        self.polling_active = False
                        self.last_poll_error = f"HTTP {res.status_code}: {res.text[:200]}"
                        logger.warning(f"Telegram getUpdates error: {self.last_poll_error}")
                        time.sleep(4)
            except Exception as e:
                self.polling_active = False
                self.last_poll_error = str(e)
                logger.warning(f"Telegram poll cycle error: {e}")
                time.sleep(4)

    def _transcribe_telegram_media(self, file_id: str) -> str | None:
        """Downloads a Telegram voice note or video note and transcribes it using local Faster-Whisper."""
        import tempfile
        from app.services.voice_service import voice_service

        token = self._get_clean_token()
        try:
            with httpx.Client(timeout=20.0) as client:
                r_meta = client.get(f"https://api.telegram.org/bot{token}/getFile", params={"file_id": file_id})
                if r_meta.status_code != 200:
                    return None
                file_path = r_meta.json().get("result", {}).get("file_path")
                if not file_path:
                    return None

                r_bytes = client.get(f"https://api.telegram.org/file/bot{token}/{file_path}")
                if r_bytes.status_code != 200:
                    return None

            suffix = os.path.splitext(file_path)[1] or ".ogg"
            with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
                tmp.write(r_bytes.content)
                tmp_path = tmp.name

            try:
                if voice_service.whisper_model:
                    segments, _ = voice_service.whisper_model.transcribe(tmp_path, beam_size=3)
                    text = " ".join([seg.text for seg in segments]).strip()
                    return text or None
            finally:
                try:
                    os.remove(tmp_path)
                except Exception:
                    pass
        except Exception as e:
            logger.warning(f"Telegram voice transcription error: {e}")
        return None

    def _handle_update(self, update: dict[str, Any]):
        msg = update.get("message") or update.get("edited_message")
        if not msg:
            return

        chat = msg.get("chat", {})
        chat_id = str(chat.get("id", ""))
        if not chat_id:
            return

        # Security check if TELEGRAM_ALLOWED_CHAT_ID is configured
        if self.allowed_chat_id and chat_id != str(self.allowed_chat_id).strip():
            self.send_message(
                chat_id,
                f"⛔ *Unauthorized Device.*\nYour Telegram Chat ID is `{chat_id}`.\nAdd `TELEGRAM_ALLOWED_CHAT_ID={chat_id}` in `.env` if this is your phone.",
                with_keyboard=False,
            )
            return

        self.last_active_chat_id = chat_id
        text = (msg.get("text") or "").strip()

        # Support Telegram Voice Notes, Audio, and Video Notes (camera button!)
        media_obj = msg.get("voice") or msg.get("audio") or msg.get("video_note")
        if not text and media_obj and media_obj.get("file_id"):
            def _voice_worker(cid=chat_id, fid=media_obj["file_id"]):
                transcribed = self._transcribe_telegram_media(fid)
                if transcribed:
                    self.send_message(cid, f"🎙️ *Heard:* _{transcribed}_")
                    self._process_phone_command(cid, transcribed, is_voice_input=True)
                else:
                    self.send_message(cid, "🎙️ Could not transcribe audio clearly. Please try speaking again.")
            threading.Thread(target=_voice_worker, daemon=True).start()
            return

        if not text:
            return

        logger.info(f"Telegram command from phone ({chat_id}): {text}")

        # Process command in background worker so polling stays responsive
        threading.Thread(
            target=self._process_phone_command,
            args=(chat_id, text, False),
            daemon=True,
        ).start()

    def _process_phone_command(self, chat_id: str, text: str, is_voice_input: bool = False):
        lower = text.lower().strip()

        # 1. Start / Menu
        if lower in ("/start", "/menu", "/help", "menu", "help"):
            from app.services.laptop_bridge_service import laptop_bridge_service

            if laptop_bridge_service.is_cloud_relay_mode():
                st = laptop_bridge_service.get_status()
                host = st["telemetry"].get("hostname") or "Windows Laptop"
                laptop_line = (
                    f"🟢 ONLINE (`{host}` via Cloud Bridge)"
                    if st["online"]
                    else "🔴 OFFLINE (Run `start_laptop_agent.bat` on your laptop)"
                )
            else:
                laptop_line = "🟢 ONLINE (Direct Local Mode)"

            welcome = (
                f"⚡ *RUDRA // LAPTOP REMOTE COMMAND CENTER ONLINE*\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"Control your Windows laptop directly from your phone! 📱➡️💻\n"
                f"• *Laptop Link:* {laptop_line}\n"
                f"• *Your Chat ID:* `{chat_id}`\n"
                f"• *Active Persona:* `{self.persona.upper()}`\n\n"
                f"*Quick Laptop Remote Controls:*\n"
                f"• `📸 Screen` — Capture a live screenshot of your laptop\n"
                f"• `📊 Laptop Status` — Battery, CPU, RAM & Free Disk\n"
                f"• `🖥️ Running Apps` — See open applications on your laptop\n"
                f"• `⏯️ Play/Pause` / `🔇 Mute` / `🔒 Lock Laptop`\n\n"
                f"*Or type/speak any laptop command:*\n"
                f"• *\"Open Chrome\"*, *\"Close Spotify\"*, *\"Open YouTube\"*\n"
                f"• *\"Set volume to 50\"*, *\"Volume up\"*, *\"Set brightness to 70\"*\n"
                f"• *\"Lock laptop\"*, *\"Next song\"*, *\"Open Downloads folder\"*\n"
                f"• *\"Analyze stock NVDA\"*, *\"Set alarm for 6:30 AM\"*!"
            )
            self.send_message(chat_id, welcome)
            return

        # 2. Switch Persona
        if lower in ("🔄 switch persona", "/persona"):
            self.persona = "companion" if self.persona == "jarvis" else "jarvis"
            organizer_service._persona = self.persona
            msg = (
                "💖 *Switched to Companion Mode!* Hey sweetheart, I'm right here on your phone whenever you need me! ✨"
                if self.persona == "companion"
                else "⚡ *Switched to Tactical Jarvis Mode.* All laptop and market systems standing by, Sir."
            )
            self.send_message(chat_id, msg)
            if self.voice_reply_enabled:
                self.send_voice_reply(chat_id, msg)
            return

        # 2b. Toggle Voice Reply Mode
        if lower in ("🔊 voice reply", "/voice"):
            self.voice_reply_enabled = not self.voice_reply_enabled
            state_str = "ENABLED 🔊 (I will speak back to you on your phone!)" if self.voice_reply_enabled else "VOICE-NOTES ONLY 🎙️"
            msg = f"🎙️ *Phone Voice Reply Mode:* {state_str}"
            self.send_message(chat_id, msg)
            if self.voice_reply_enabled:
                self.send_voice_reply(chat_id, "Voice reply mode is now active on your phone.")
            return

        # 3. Live Laptop Screenshot to Phone
        screen_triggers = (
            "📸 screen", "/screen", "screenshot", "take screenshot", "capture screen",
            "show screen", "show my screen", "what's on my screen", "what is on my screen",
            "whats on my screen", "look at my screen", "see my screen", "what am i looking at",
        )
        if lower in screen_triggers or any(t in lower for t in ("what's on my screen", "what is on my screen", "whats on my screen", "show my screen", "take a screenshot", "capture my screen")):
            self.send_message(chat_id, "📸 *Capturing live laptop screen...*")
            res = tool_registry.execute_tool("capture_screen", {})
            data = res.get("result") if isinstance(res.get("result"), dict) else {}
            if res.get("success") and data.get("status") == "success" and data.get("file_path"):
                img_path = data["file_path"]
                w = data.get("width", 0)
                h = data.get("height", 0)
                sent = self.send_photo(chat_id, img_path, caption=f"💻 Live Laptop Screen ({w}x{h})")
                if not sent:
                    self.send_message(chat_id, "⚠️ Captured screenshot, but Telegram failed to upload the photo.")
            else:
                err_msg = data.get("message") or res.get("error") or "Unknown screenshot error"
                self.send_message(chat_id, f"⚠️ Could not capture screen: {err_msg}")
            return

        # 4. Morning / Daily Briefing
        if lower in ("🌅 briefing", "/briefing"):
            self.send_message(chat_id, "🌅 *Assembling live briefing...*")
            b = briefing_service.generate_briefing(persona=self.persona, speak=False)
            self.send_message(chat_id, b.display_text)
            return

        # 5. Latest News & Deep Market Impact Analysis
        if lower in ("📰 news", "🧠 analyze news", "/news"):
            self.send_message(chat_id, "🧠 *Analyzing live news headlines & market impact...*")
            n = news_service.analyze_news_deep(category="business", max_items=5)
            self.send_message(chat_id, n.get("display_text", "No news found."))
            return

        # 5b. Live Portfolio & Trade Execution Menu
        if lower in ("💼 portfolio", "/portfolio"):
            pf = trader_service.get_portfolio_summary()
            help_footer = (
                "\n\n*To execute a trade from your phone, reply with:*\n"
                "• `Buy 10 shares of NVDA` or `Buy $500 of AAPL`\n"
                "• `Buy 5 shares of RELIANCE.NS` or `Sell 5 NVDA`"
            )
            self.send_message(chat_id, pf.get("display_text", "") + help_footer)
            return

        # 5c. DevPilot Build, Test & Deploy Menu
        if lower in ("💻 build & deploy", "/build", "/code"):
            guide = (
                "💻 *RUDRA DEVPILOT // AUTONOMOUS CODE BUILDER & DEPLOYER*\n"
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                "Send any coding, testing, or deployment command from your phone:\n"
                "• `Write code: Python script to track NIFTY 50 top gainers`\n"
                "• `Build and deploy: FastAPI webhook endpoint for stock alerts`\n"
                "• `Create and test: RSI momentum calculator`\n\n"
                "_I will write the code, auto-install missing requirements, run unit tests, ask you immediately on Telegram if any API key/clarification is needed, and deploy it!_"
            )
            self.send_message(chat_id, guide)
            return

        # 6. US Stocks Screener
        if lower in ("📈 us stocks", "/stocks"):
            self.send_message(chat_id, "📈 *Screening US Market Leaders (Live Momentum + RSI + SMA)...*")
            s = trader_service.discover_top_stocks(market="US", top_n=6)
            self.send_message(chat_id, s.get("display_text", ""))
            return

        # 7. India NSE Stocks Screener
        if lower in ("🇮🇳 india stocks", "/indiastocks"):
            self.send_message(chat_id, "🇮🇳 *Screening Indian NSE Blue-Chip & Growth Stocks...*")
            s = trader_service.discover_top_stocks(market="INDIA", top_n=6)
            self.send_message(chat_id, s.get("display_text", ""))
            return

        # 8. Buffett 13F Copycat
        if lower in ("🏛️ buffett 13f", "/buffett"):
            self.send_message(chat_id, "🏛️ *Reading Berkshire Hathaway (Warren Buffett) 13F-HR from SEC EDGAR...*")
            c = trader_service.copycat_investor(investor="buffett", top_n=5)
            self.send_message(chat_id, c.get("display_text", ""))
            return

        # 9. Schedule
        if lower in ("📅 schedule", "/schedule"):
            sched = organizer_service.get_today_schedule()
            self.send_message(chat_id, sched.get("display_text", "") + "\n\n_Reply with: `Add to my schedule at 4:00 PM: ...`_")
            return

        # 10. Alarms
        if lower in ("⏰ alarms", "/alarms"):
            alarms = organizer_service.list_alarms()
            if not alarms:
                msg = "⏰ *Active Alarms:* None set.\nReply with: `Set an alarm for 06:30 AM`"
            else:
                lines = ["⏰ *YOUR SCHEDULED ALARMS*"]
                for a in alarms:
                    lines.append(f"• *{a['time_str']}* — {a['label']} ({a['recurrence']})")
                msg = "\n".join(lines)
            self.send_message(chat_id, msg)
            return

        # 11. Idea Vault
        if lower in ("💡 ideas", "/ideas"):
            ideas = organizer_service.list_ideas()
            self.send_message(chat_id, ideas.get("display_text", "") + "\n\n_Reply with: `Save this idea: ...`_")
            return

        # 12. Learning Buddy
        if lower in ("🎓 learn", "/learn"):
            topics = organizer_service.list_learning_topics()
            if not topics:
                msg = "🎓 *Learning Buddy:* Reply with `I want to learn about [Topic]` and I'll create a 5-step roadmap and teach you!"
            else:
                lines = ["🎓 *YOUR ACTIVE LEARNING TOPICS*"]
                for t in topics:
                    lines.append(f"• *{t['topic']}* (Module {t['current_module']}/{t['total_modules']})")
                lines.append("\n_Reply with `I want to learn about [Topic]` to continue!_")
                msg = "\n".join(lines)
            self.send_message(chat_id, msg)
            return

        # 13. Night Shift
        if lower in ("🌙 night shift", "/night"):
            tasks = organizer_service.get_night_tasks(limit=5)
            if not tasks:
                msg = "🌙 *Night-Shift Worker:* No tasks queued yet.\nReply with: `Queue night shift: research ...`"
            else:
                lines = ["🌙 *NIGHT-SHIFT REPORTS*"]
                for t in tasks:
                    lines.append(f"• *{t['title']}* [{t['status'].upper()}]\n  {(t.get('result_summary') or '')[:300]}")
                msg = "\n\n".join(lines)
            self.send_message(chat_id, msg)
            return

        # 14. Gmail Inbox
        if lower in ("📬 mail", "/mail"):
            inbox = gmail_service.summarize_inbox(max_count=5)
            if not inbox.configured:
                self.send_message(chat_id, "📬 *Gmail not configured.* Add `GMAIL_EMAIL` and `GMAIL_APP_PASSWORD` in `.env`.")
            elif inbox.unread_count == 0:
                self.send_message(chat_id, "📬 *Gmail Inbox:* Zero unread emails! ✨")
            else:
                lines = [f"📬 *Gmail Inbox ({inbox.unread_count} unread):*"]
                for i, em in enumerate(inbox.emails, 1):
                    lines.append(f"*{i}. {em.subject}*\n   From: {em.sender}\n   _{em.snippet[:90]}..._")
                self.send_message(chat_id, "\n\n".join(lines))
            return

        # 15. Laptop Vitals (routes through laptop_bridge_service automatically in cloud mode!)
        if lower in ("📊 laptop status", "/status"):
            res = tool_registry.execute_tool("get_system_status", {})
            data = res.get("result") if isinstance(res.get("result"), dict) else {}
            if not res.get("success") or data.get("status") == "error":
                err = data.get("message") or res.get("error") or "Laptop is offline."
                self.send_message(chat_id, f"⚠️ *Laptop Status:* {err}")
                return
            batt = data.get("battery", {})
            if isinstance(batt, dict) and "percent" in batt:
                batt_str = f"{batt.get('percent')}% ({'Plugged in' if batt.get('power_plugged') else str(batt.get('time_left_minutes', 'On battery')) + ' min left'})"
            else:
                batt_str = batt.get("status", "N/A") if isinstance(batt, dict) else str(batt)
            msg = (
                f"💻 *LAPTOP SYSTEM VITALS ({data.get('os', 'Windows')})*\n"
                f"• *Battery:* {batt_str}\n"
                f"• *CPU Usage:* {data.get('cpu_usage_percent')}%\n"
                f"• *RAM Usage:* {data.get('ram_percent')}% ({data.get('ram_used_gb')} / {data.get('ram_total_gb')} GB)\n"
                f"• *Free Disk:* {data.get('disk_free_gb')} / {data.get('disk_total_gb')} GB"
            )
            self.send_message(chat_id, msg)
            return

        # 15b. Quick Laptop Remote Control Actions from Keypad
        if lower in ("🖥️ running apps", "/apps", "running apps"):
            res = tool_registry.execute_tool("list_running_applications", {})
            data = res.get("result") if isinstance(res.get("result"), dict) else {}
            if data.get("status") == "error":
                self.send_message(chat_id, f"⚠️ {data.get('message')}")
                return
            apps = data.get("apps", [])
            if apps:
                app_list = ", ".join(apps[:25])
                self.send_message(chat_id, f"🖥️ *Running Laptop Apps ({len(apps)}):*\n`{app_list}`\n\n_Reply `Close <app>` to close any app._")
            else:
                self.send_message(chat_id, "🖥️ Could not list running apps.")
            return

        if lower in ("⏯️ play/pause", "/play", "/pause", "play/pause"):
            res = tool_registry.execute_tool("media_control", {"action": "play_pause"})
            data = res.get("result") if isinstance(res.get("result"), dict) else {}
            self.send_message(chat_id, f"⏯️ {data.get('message', 'Toggled media playback on laptop.')}")
            return

        if lower in ("🔇 mute", "/mute"):
            res = tool_registry.execute_tool("media_control", {"action": "mute"})
            data = res.get("result") if isinstance(res.get("result"), dict) else {}
            self.send_message(chat_id, f"🔇 {data.get('message', 'Toggled mute on laptop.')}")
            return

        if lower in ("🔒 lock laptop", "/lock"):
            res = tool_registry.execute_tool("lock_laptop", {})
            data = res.get("result") if isinstance(res.get("result"), dict) else {}
            self.send_message(chat_id, f"🔒 {data.get('message', 'Locked laptop screen.')}")
            return

        # 16. General Natural Language Command -> RUDRA Agent (all 42 tools!)
        try:
            result = agent_service.run_agent(
                user_message=text,
                conversation_id=self.conversation_id,
                persona=self.persona,
            )
            self.conversation_id = result.get("conversation_id")
            raw_reply = result.get("response", "Done.")
            tools = result.get("tools_executed", [])
            reply = raw_reply
            if tools:
                tool_badges = "\n".join([f"⚙️ _Executed `{t.get('tool')}`_" for t in tools])
                reply = f"{tool_badges}\n\n{raw_reply}"
            self.send_message(chat_id, reply)
            if is_voice_input or self.voice_reply_enabled:
                self.send_voice_reply(chat_id, raw_reply)
        except Exception as e:
            self.send_message(chat_id, f"⚠️ Agent error: {e}")


telegram_service = TelegramBotService()

