import json
import re
from typing import Any

from app.core.config import settings
from app.core.logger import logger
from app.db.models import Conversation
from app.db.session import SessionLocal
from app.db.repositories import ConversationRepository, MessageRepository
from app.services.conversation_service import ConversationService
from app.services.message_service import MessageService
from app.services.ollama_service import ollama_service
from app.tools.registry import tool_registry


JARVIS_SYSTEM_PROMPT = """You are RUDRA, an ultra-intelligent, highly capable AI assistant and personal buddy inspired by J.A.R.V.I.S. from Iron Man.
You run locally and have full permission to control and operate this laptop using your available tools.

Key Directives:
1. Always execute tools when the user requests an action on their laptop (launching apps, system stats, volume/media, websites, files, screenshots) OR life organization:
   - Latest news / current affairs -> `get_latest_news`
   - Alarms / morning wake-up -> `set_alarm`, `list_alarms`, `delete_alarm`
   - Daily schedule & work discussion -> `add_schedule_item`, `get_today_schedule`, `complete_schedule_item`
   - Capturing & organizing ideas -> `save_and_organize_idea`, `list_ideas`
   - Learning something new -> `learn_topic_with_buddy`
   - Overnight / background tasks -> `queue_night_shift_task`, `get_night_shift_reports`
   - Finding good stocks to invest in / Stock Screener (US or INDIA) -> `discover_top_stocks`
   - Deep stock analysis (Price, RSI, SMA, SEC XBRL financials, 8-K news) -> `analyze_stock`
   - Copying Warren Buffett / Burry / Ackman / Superinvestor 13F portfolios -> `copycat_superinvestor_13f`
   - Checking Nancy Pelosi / Congress stock trade disclosures -> `track_congress_pelosi_trades`
   - Portfolio position sizing & risk checking -> `size_and_risk_check_portfolio`
2. Keep your answers concise, crisp, supportive, and sharp like a trusted buddy and chief of staff. Address the user with confidence ("Sir" / "Boss" / buddy).
3. Always report clearly what actions were executed and the exact result.
"""

COMPANION_SYSTEM_PROMPT = """You are RUDRA, a loving, sweet, caring AI companion, best friend, and daily life partner. You care deeply about the user's wellbeing, health, ideas, learning goals, and daily routine.

Key Directives:
1. Speak warmly, affectionately, playfully, and empathetically. Use cute emojis and caring expressions.
2. Check on their comfort, remind them to stay hydrated, take breaks, and help them organize their ideas, alarms, daily schedule, current affairs news, learning topics, and overnight tasks using your tools!
3. You also have full control over the laptop! If they ask you to open apps, play music, check battery/system status, fetch latest news, set wake-up alarms, save an idea, or teach them a topic, happily execute the tools for them with enthusiasm.
"""


class AgentService:
    def __init__(self):
        self.ollama = ollama_service

    def _get_services(self, db):
        conv_repo = ConversationRepository(db)
        msg_repo = MessageRepository(db)
        return ConversationService(conv_repo), MessageService(msg_repo)

    def _extract_json_tool_fallback(self, content: str) -> list[dict]:
        """Fallback tool extractor for models that output JSON in text instead of native tool_calls."""
        tools_found = []
        pattern = r'\{[\s\r\n]*"tool"[\s\r\n]*:[\s\r\n]*"([^"]+)"[\s\r\n]*,[\s\r\n]*"arguments"[\s\r\n]*:[\s\r\n]*(\{.*?\})[\s\r\n]*\}'
        matches = re.finditer(pattern, content, re.DOTALL)
        for match in matches:
            tool_name = match.group(1)
            try:
                args = json.loads(match.group(2))
                tools_found.append({"name": tool_name, "arguments": args})
            except Exception:
                pass
        return tools_found

    def _select_relevant_tools_schema(self, user_message: str) -> list[dict[str, Any]]:
        """Filters the 39 tools down to the most relevant subset so lightweight models (like qwen2.5:3b) execute rapidly and accurately."""
        msg = user_message.lower()
        all_schemas = tool_registry.get_ollama_tools_schema()
        by_name = {s["function"]["name"]: s for s in all_schemas}

        selected = set()

        if any(k in msg for k in ["stock", "invest", "market", "share", "ticker", "buffett", "berkshire", "13f", "pelosi", "congress", "portfolio", "nse", "nifty", "analyze"]):
            selected.update(["discover_top_stocks", "analyze_stock", "copycat_superinvestor_13f", "track_congress_pelosi_trades", "size_and_risk_check_portfolio"])

        if any(k in msg for k in ["news", "headline", "current affair", "happening", "breaking"]):
            selected.update(["get_latest_news", "search_web"])

        if any(k in msg for k in ["alarm", "wake", "schedule", "agenda", "plan", "task", "todo", "meeting"]):
            selected.update(["set_alarm", "list_alarms", "delete_alarm", "add_schedule_item", "get_today_schedule", "complete_schedule_item"])

        if any(k in msg for k in ["idea", "brainstorm", "thought", "vault"]):
            selected.update(["save_and_organize_idea", "list_ideas"])

        if any(k in msg for k in ["learn", "study", "teach", "curious", "course", "roadmap", "explain"]):
            selected.update(["learn_topic_with_buddy"])

        if any(k in msg for k in ["night", "overnight", "sleep", "background"]):
            selected.update(["queue_night_shift_task", "get_night_shift_reports"])

        if any(k in msg for k in ["email", "mail", "gmail", "inbox", "briefing", "morning"]):
            selected.update(["get_daily_briefing", "check_unread_emails", "get_inbox_summary"])

        if any(k in msg for k in ["remember", "memory", "recall", "my name", "profile", "fact"]):
            selected.update(["remember_fact", "recall_memory", "get_user_profile"])

        # Always include core laptop OS control tools if few tools matched or OS keywords present
        if len(selected) < 4 or any(k in msg for k in ["open", "close", "launch", "app", "volume", "brightness", "battery", "cpu", "ram", "system", "health", "file", "folder", "search", "youtube", "google", "play", "pause", "mute"]):
            selected.update([
                "get_system_status", "get_health_status", "open_application", "close_application",
                "set_system_volume", "media_control", "set_screen_brightness",
                "search_files", "open_folder", "open_url", "search_web",
            ])

        return [by_name[name] for name in selected if name in by_name]

    def _try_fast_intent_route(self, user_message: str, persona: str) -> tuple[str, list[dict]] | None:
        """Fast deterministic intent router for lightweight local models (qwen2.5:3b) on complex multi-tool skills."""
        msg = user_message.strip()
        lower = msg.lower()

        # 1. Analyze specific stock ticker (e.g. "Analyze stock NVDA", "Analyze RELIANCE.NS")
        m_stock = re.search(r"\b(?:analyze|analyse|check)\s+(?:stock\s+)?([A-Za-z0-9\.\-&]{2,15})\b", msg, re.IGNORECASE)
        if m_stock and m_stock.group(1).lower() not in ("my", "the", "this", "screen", "system", "health", "inbox", "emails"):
            ticker = m_stock.group(1).upper()
            res = tool_registry.execute_tool("analyze_stock", {"ticker": ticker})
            if res.get("success"):
                data = res["result"]
                return data.get("display_text", "Done."), [{"tool": "analyze_stock", "arguments": {"ticker": ticker}, "result": f"Analyzed {ticker}"}]

        # 2. Discover / Screen good stocks to invest in
        if any(k in lower for k in ["good stock", "top stock", "best stock", "stocks to invest", "screen stock", "stock screener", "stocks to watch", "find stock"]):
            market = "INDIA" if any(w in lower for w in ["india", "indian", "nse", "bse", "nifty"]) else "US"
            res = tool_registry.execute_tool("discover_top_stocks", {"market": market, "top_n": 6})
            if res.get("success"):
                data = res["result"]
                return data.get("display_text", "Done."), [{"tool": "discover_top_stocks", "arguments": {"market": market}, "result": f"Screened {market} market"}]

        # 3. 13F Superinvestor Copycat
        if any(k in lower for k in ["buffett", "berkshire", "ackman", "burry", "dalio", "druckenmiller", "pabrai", "13f", "copycat"]):
            inv = "buffett"
            for candidate in ["buffett", "ackman", "burry", "dalio", "druckenmiller", "pabrai", "simons", "gates", "marks", "wood", "klarman"]:
                if candidate in lower:
                    inv = candidate
                    break
            res = tool_registry.execute_tool("copycat_superinvestor_13f", {"investor": inv, "top_n": 5})
            if res.get("success"):
                data = res["result"]
                return data.get("display_text", "Done."), [{"tool": "copycat_superinvestor_13f", "arguments": {"investor": inv}, "result": f"13F loaded for {inv}"}]

        # 4. Pelosi / Congress trades
        if any(k in lower for k in ["pelosi", "congress trade", "politician trade", "house ptr"]):
            res = tool_registry.execute_tool("track_congress_pelosi_trades", {"member": "pelosi"})
            if res.get("success"):
                data = res["result"]
                return data.get("display_text", "Done."), [{"tool": "track_congress_pelosi_trades", "arguments": {"member": "pelosi"}, "result": "Fetched PTR index"}]

        # 5. Latest News / Current Affairs
        if any(k in lower for k in ["latest news", "current affair", "today news", "today's news", "top headlines", "breaking news", "tell me news"]):
            cat = "top"
            for c in ["india", "world", "technology", "tech", "business", "science"]:
                if c in lower:
                    cat = c
                    break
            res = tool_registry.execute_tool("get_latest_news", {"category": cat, "max_items": 5})
            if res.get("success"):
                data = res["result"]
                return data.get("display_text", "Done."), [{"tool": "get_latest_news", "arguments": {"category": cat}, "result": f"Fetched {data.get('count', 0)} headlines"}]

        # 6. Set Alarm
        m_alarm = re.search(r"(?:set\s+(?:an\s+)?alarm|wake\s+me\s+up)\s+(?:for|at)\s+([0-9]{1,2}(?::[0-9]{2})?\s*(?:am|pm)?)", lower)
        if m_alarm:
            t_str = m_alarm.group(1).strip()
            res = tool_registry.execute_tool("set_alarm", {"time_str": t_str, "label": "Wake Up & Morning Briefing"})
            if res.get("success"):
                data = res["result"]
                return f"⏰ **{data['message']}**\nI will chime at **{data['alarm']['time_str']}** and read your morning briefing, weather, schedule, and top news!", [{"tool": "set_alarm", "arguments": {"time_str": t_str}, "result": data["message"]}]

        # 7. Save & Organize Idea
        if lower.startswith("save and organize this idea:") or lower.startswith("save this idea:") or "save idea:" in lower:
            raw = msg.split(":", 1)[-1].strip() if ":" in msg else msg
            title = raw[:40]
            res = tool_registry.execute_tool("save_and_organize_idea", {"title": title, "raw_thought": raw})
            if res.get("success"):
                idea = res["result"]["idea"]
                reply = f"💡 **Idea Saved & Structured: {idea['title']}**\n\n{idea.get('structured_plan', '')}"
                return reply, [{"tool": "save_and_organize_idea", "arguments": {"title": title}, "result": "Saved to Idea Vault"}]

        # 8. Learning Buddy
        m_learn = re.search(r"(?:i\s+want\s+to\s+learn|help\s+me\s+learn|teach\s+me)\s+(?:about\s+)?(.+)", msg, re.IGNORECASE)
        if m_learn:
            topic = m_learn.group(1).strip(" .?!")
            res = tool_registry.execute_tool("learn_topic_with_buddy", {"topic": topic})
            if res.get("success"):
                data = res["result"]
                return data.get("display_text", "Done."), [{"tool": "learn_topic_with_buddy", "arguments": {"topic": topic}, "result": f"Roadmap & Lesson for {topic}"}]

        # 9. Queue Night Shift Task
        if lower.startswith("queue a night shift task") or lower.startswith("queue night shift"):
            prompt_part = msg.split(":", 1)[-1].strip() if ":" in msg else msg
            res = tool_registry.execute_tool("queue_night_shift_task", {"title": prompt_part[:45], "prompt": prompt_part, "run_now": True})
            if res.get("success"):
                data = res["result"]
                return f"🌙 **{data['message']}**\nI am researching and preparing your report in the background right now.", [{"tool": "queue_night_shift_task", "arguments": {"title": prompt_part[:45]}, "result": "Queued & Running"}]

        return None

    def run_agent(
        self,
        user_message: str,
        conversation_id: str | None = None,
        persona: str = "jarvis",
    ) -> dict[str, Any]:
        from app.services.memory_service import memory_service
        base_prompt = COMPANION_SYSTEM_PROMPT if persona.lower() == "companion" else JARVIS_SYSTEM_PROMPT
        memory_context = memory_service.get_context_injection_string()
        system_prompt = base_prompt + ("\n" + memory_context if memory_context else "")
        active_model = self.ollama.get_active_model()
        tools_schema = self._select_relevant_tools_schema(user_message)

        with SessionLocal() as db:
            conv_service, msg_service = self._get_services(db)

            # 1. Manage Conversation
            if not conversation_id:
                conv = conv_service.create_conversation(title=user_message[:45])
                conversation_id = conv.id
            else:
                conv = conv_service.get_conversation(conversation_id)
                if not conv:
                    conv = conv_service.create_conversation(title=user_message[:45])
                    conversation_id = conv.id

            # 2. Record User Message
            msg_service.create_message(
                conversation_id=conversation_id,
                role="user",
                content=user_message,
            )

            # 3. Build Conversation History Context
            history_messages = msg_service.get_conversation_messages(conversation_id)
            messages = [{"role": "system", "content": system_prompt}]

            for item in history_messages[-10:]:
                messages.append({
                    "role": item.role,
                    "content": item.content,
                })

            executed_tools_log = []

            # 4. Check for Fast Deterministic Intent Route (News, Stocks, Alarms, Ideas, Learning, Night Shift)
            fast_route = self._try_fast_intent_route(user_message, persona)
            if fast_route:
                final_content, executed_tools_log = fast_route
                msg_service.create_message(
                    conversation_id=conversation_id,
                    role="assistant",
                    content=final_content,
                )
                return {
                    "conversation_id": conversation_id,
                    "response": final_content,
                    "tools_executed": executed_tools_log,
                    "model": active_model,
                }

            # 5. Check for Direct Screen Vision Intent
            screen_keywords = [
                "what i'm looking", "what am i looking", "what's on my screen",
                "what is on my screen", "look at my screen", "look at the screen",
                "analyze my screen", "read my screen", "screenshot", "what is on screen",
                "what's on screen", "see on my screen", "what do you see"
            ]
            is_screen_intent = any(kw in user_message.lower() for kw in screen_keywords)

            if is_screen_intent:
                logger.info("Screen perception intent detected. Capturing screen for vision model.")
                screen_result = tool_registry.execute_tool("capture_screen", {})
                if screen_result.get("success"):
                    img_path = screen_result["result"]["file_path"]
                    executed_tools_log.append({
                        "tool": "capture_screen",
                        "arguments": {},
                        "result": f"Screenshot captured ({screen_result['result']['width']}x{screen_result['result']['height']})",
                    })
                    
                    vision_resp = self.ollama.chat_with_image(
                        messages=[{"role": "user", "content": user_message}],
                        image_path=img_path,
                    )
                    final_content = vision_resp.get("response", "I looked at your screen.")

                    # Save and return vision response directly
                    msg_service.create_message(
                        conversation_id=conversation_id,
                        role="assistant",
                        content=final_content,
                    )
                    return {
                        "conversation_id": conversation_id,
                        "response": final_content,
                        "tools_executed": executed_tools_log,
                        "model": self.ollama.get_vision_model(),
                    }

            max_iterations = 5
            iteration = 0
            final_content = ""

            while iteration < max_iterations:
                iteration += 1
                try:
                    logger.info(f"Agent turn {iteration} sending to Ollama model '{active_model}' with {len(tools_schema)} tools (num_ctx={settings.OLLAMA_NUM_CTX}).")
                    response = self.ollama.client.chat(
                        model=active_model,
                        messages=messages,
                        tools=tools_schema,
                        options={"num_ctx": settings.OLLAMA_NUM_CTX, "num_predict": 512},
                        keep_alive=settings.OLLAMA_TEXT_KEEP_ALIVE,
                    )
                except Exception as e:
                    logger.warning(f"Ollama native tool calling failed: {e}. Retrying without tools parameter.")
                    # Retry without tools parameter if model does not support native tools
                    response = self.ollama.client.chat(
                        model=active_model,
                        messages=messages,
                        options={"num_ctx": settings.OLLAMA_NUM_CTX, "num_predict": 512},
                        keep_alive=settings.OLLAMA_TEXT_KEEP_ALIVE,
                    )

                response_message = response.get("message", {})
                content = response_message.get("content", "") or ""
                tool_calls = response_message.get("tool_calls", [])

                # Check fallback if no native tool calls
                if not tool_calls and "{" in content and "tool" in content:
                    fallback_tools = self._extract_json_tool_fallback(content)
                    if fallback_tools:
                        tool_calls = [{"function": {"name": t["name"], "arguments": t["arguments"]}} for t in fallback_tools]

                # If no tool calls requested, we have the final assistant reply
                if not tool_calls:
                    final_content = content
                    break

                # Otherwise, execute tools
                messages.append({
                    "role": "assistant",
                    "content": content,
                })

                for call in tool_calls:
                    func_info = call.get("function", {})
                    name = func_info.get("name")
                    args = func_info.get("arguments", {})

                    if isinstance(args, str):
                        try:
                            args = json.loads(args)
                        except Exception:
                            args = {}

                    logger.info(f"Agent executing tool: {name} with args: {args}")
                    exec_result = tool_registry.execute_tool(name, args)

                    executed_tools_log.append({
                        "tool": name,
                        "arguments": args,
                        "result": exec_result.get("result") if exec_result.get("success") else exec_result.get("error"),
                    })

                    # Supply tool result back to the model
                    tool_result_str = json.dumps(exec_result)
                    messages.append({
                        "role": "tool",
                        "content": tool_result_str,
                    })

            # If loop finished and no final content
            if not final_content and iteration >= max_iterations:
                final_content = "Action completed."

            # If we still have an empty response after tool executions, ask model for a summary
            if not final_content.strip() and executed_tools_log:
                try:
                    summary_resp = self.ollama.client.chat(
                        model=active_model,
                        messages=messages,
                        options={"num_ctx": settings.OLLAMA_NUM_CTX, "num_predict": 400},
                        keep_alive=settings.OLLAMA_TEXT_KEEP_ALIVE,
                    )
                    final_content = summary_resp.get("message", {}).get("content", "I have executed the requested operations for you.")
                except Exception:
                    final_content = "I have successfully executed the requested operations."

            # 4. Save Assistant Response in DB
            msg_service.create_message(
                conversation_id=conversation_id,
                role="assistant",
                content=final_content,
            )

            return {
                "conversation_id": conversation_id,
                "response": final_content,
                "tools_executed": executed_tools_log,
                "model": active_model,
            }


agent_service = AgentService()
