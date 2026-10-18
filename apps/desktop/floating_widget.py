import json
import math
import sys
import threading
import time
import tkinter as tk
from tkinter import ttk, messagebox
import httpx

API_BASE_URL = "http://127.0.0.1:8000/api/v1"

# Theme Colors
THEMES = {
    "jarvis": {
        "primary": "#00f0ff",
        "primary_dark": "#0088aa",
        "glow": "#00e5ff",
        "bg_dark": "#090d16",
        "bg_card": "#111827",
        "bg_input": "#1a2234",
        "text": "#e2e8f0",
        "text_muted": "#94a3b8",
        "accent": "#38bdf8",
        "border": "#0284c7",
        "title": "⚡ RUDRA // JARVIS",
    },
    "companion": {
        "primary": "#f43f5e",
        "primary_dark": "#be123c",
        "glow": "#fb7185",
        "bg_dark": "#180d16",
        "bg_card": "#261322",
        "bg_input": "#381a33",
        "text": "#ffe4e6",
        "text_muted": "#fda4af",
        "accent": "#ec4899",
        "border": "#e11d48",
        "title": "💖 RUDRA // COMPANION",
    },
}


class FloatingAssistantWidget:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("Rudra AI")
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        
        # Persona State
        self.persona = "jarvis"
        self.theme = THEMES[self.persona]
        self.is_expanded = False
        self.conversation_id = None

        # Dimensions & Screen Position
        self.orb_size = 76
        self.hud_width = 410
        self.hud_height = 600
        
        screen_w = self.root.winfo_screenwidth()
        screen_h = self.root.winfo_screenheight()
        self.pos_x = screen_w - self.orb_size - 40
        self.pos_y = screen_h - self.orb_size - 100

        # Dragging variables
        self._drag_start_x = 0
        self._drag_start_y = 0
        self._is_dragging = False

        # Animation state
        self.pulse_phase = 0.0
        self.is_thinking = False

        # Build UI Elements
        self._setup_floating_orb()
        self._setup_expanded_hud()
        
        # Start in Orb mode
        self._show_orb_mode()

        # Start Pulse Animation Loop
        self._animate_orb()

        # Check backend connection & health alerts asynchronously
        threading.Thread(target=self._check_backend_status, daemon=True).start()

    def _setup_floating_orb(self):
        """Creates the floating circular Arc Reactor canvas."""
        self.orb_frame = tk.Frame(self.root, bg="#000000", cursor="hand2")
        
        self.canvas = tk.Canvas(
            self.orb_frame,
            width=self.orb_size,
            height=self.orb_size,
            bg="#000000",
            highlightthickness=0,
            cursor="hand2"
        )
        self.canvas.pack(fill="both", expand=True)

        # Bind mouse drag & click
        self.canvas.bind("<Button-1>", self._on_orb_click)
        self.canvas.bind("<B1-Motion>", self._on_orb_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_orb_release)
        self.canvas.bind("<Button-3>", self._show_context_menu)

        # Context Menu
        self.context_menu = tk.Menu(self.root, tearoff=0, bg="#111827", fg="#00f0ff")
        self.context_menu.add_command(label="⚡ Open Rudra HUD", command=self._toggle_expand)
        self.context_menu.add_command(label="🌅 Morning Briefing", command=self._trigger_briefing)
        self.context_menu.add_command(label="📬 Check Unread Emails", command=self._check_mail_action)
        self.context_menu.add_command(label="🔄 Toggle Persona (Jarvis/Companion)", command=self._toggle_persona)
        self.context_menu.add_command(label="❤️ Health & Screen Stats", command=lambda: self._quick_action("get_health_status"))
        self.context_menu.add_command(label="📊 Quick System Health", command=lambda: self._quick_action("get_system_status"))
        self.context_menu.add_command(label="📸 Capture Screenshot", command=lambda: self._quick_action("capture_screen"))
        self.context_menu.add_separator()
        self.context_menu.add_command(label="❌ Exit", command=self._exit_app)

    def _setup_expanded_hud(self):
        """Creates the full Jarvis HUD overlay."""
        self.hud_frame = tk.Frame(
            self.root,
            bg=self.theme["bg_dark"],
            highlightbackground=self.theme["border"],
            highlightthickness=2,
        )

        # Header Bar
        self.header = tk.Frame(self.hud_frame, bg=self.theme["bg_card"], height=48)
        self.header.pack(fill="x", side="top", padx=2, pady=2)
        self.header.bind("<Button-1>", self._on_hud_drag_start)
        self.header.bind("<B1-Motion>", self._on_hud_drag)

        self.lbl_title = tk.Label(
            self.header,
            text=self.theme["title"],
            font=("Segoe UI", 10, "bold"),
            bg=self.theme["bg_card"],
            fg=self.theme["primary"],
        )
        self.lbl_title.pack(side="left", padx=10, pady=8)

        # Persona Switch Button
        self.btn_persona = tk.Button(
            self.header,
            text="🔄 Switch",
            font=("Segoe UI", 8),
            bg=self.theme["bg_input"],
            fg=self.theme["text"],
            activebackground=self.theme["primary"],
            activeforeground="#000",
            relief="flat",
            bd=0,
            padx=6,
            command=self._toggle_persona,
        )
        self.btn_persona.pack(side="right", padx=3, pady=6)

        # Voice Speech Output Toggle
        self.voice_output_enabled = True
        self.btn_voice_toggle = tk.Button(
            self.header,
            text="🔊 Voice ON",
            font=("Segoe UI", 8),
            bg=self.theme["bg_input"],
            fg="#22c55e",
            activebackground=self.theme["primary"],
            activeforeground="#000",
            relief="flat",
            bd=0,
            padx=6,
            command=self._toggle_voice_output,
        )
        self.btn_voice_toggle.pack(side="right", padx=3, pady=6)

        # Minimize Button
        self.btn_min = tk.Button(
            self.header,
            text="  ─  ",
            font=("Segoe UI", 9, "bold"),
            bg=self.theme["bg_input"],
            fg=self.theme["text"],
            activebackground="#ef4444",
            activeforeground="#fff",
            relief="flat",
            bd=0,
            command=self._toggle_expand,
        )
        self.btn_min.pack(side="right", padx=2, pady=6)

        # Status Bar Indicator
        self.status_bar = tk.Frame(self.hud_frame, bg=self.theme["bg_dark"], height=22)
        self.status_bar.pack(fill="x", side="top", padx=10, pady=2)

        self.lbl_status = tk.Label(
            self.status_bar,
            text="● Online & Listening",
            font=("Segoe UI", 8),
            bg=self.theme["bg_dark"],
            fg="#22c55e",
        )
        self.lbl_status.pack(side="left")

        # Quick Action Buttons Bar
        self.quick_bar = tk.Frame(self.hud_frame, bg=self.theme["bg_dark"])
        self.quick_bar.pack(fill="x", side="top", padx=10, pady=4)

        # Dedicated Morning Briefing Button
        self.btn_briefing = tk.Button(
            self.quick_bar,
            text="🌅 Briefing",
            font=("Segoe UI", 8, "bold"),
            bg=self.theme["primary_dark"],
            fg="#ffffff",
            activebackground=self.theme["primary"],
            activeforeground="#000000",
            relief="flat",
            bd=0,
            padx=7,
            pady=2,
            command=self._trigger_briefing,
        )
        self.btn_briefing.pack(side="left", padx=2)

        # Dedicated Mail Button
        self.btn_mail = tk.Button(
            self.quick_bar,
            text="📬 Mail",
            font=("Segoe UI", 8),
            bg=self.theme["bg_card"],
            fg=self.theme["text"],
            activebackground=self.theme["primary_dark"],
            activeforeground="#ffffff",
            relief="flat",
            bd=0,
            padx=6,
            pady=2,
            command=self._check_mail_action,
        )
        self.btn_mail.pack(side="left", padx=2)

        actions = [
            ("📊 Status", "Give me a quick system and battery status update."),
            ("❤️ Health", "Give me an ergonomics and screen time health update."),
            ("📸 Screen", "Take a screenshot of my screen."),
        ]
        for label, prompt in actions:
            btn = tk.Button(
                self.quick_bar,
                text=label,
                font=("Segoe UI", 8),
                bg=self.theme["bg_card"],
                fg=self.theme["text_muted"],
                activebackground=self.theme["primary_dark"],
                activeforeground="#fff",
                relief="flat",
                bd=0,
                padx=5,
                pady=2,
                command=lambda p=prompt: self._send_user_message(p),
            )
            btn.pack(side="left", padx=2)

        # Chat Message History Area
        chat_container = tk.Frame(self.hud_frame, bg=self.theme["bg_dark"])
        chat_container.pack(fill="both", expand=True, padx=10, pady=4)

        self.chat_text = tk.Text(
            chat_container,
            bg=self.theme["bg_card"],
            fg=self.theme["text"],
            font=("Segoe UI", 9),
            wrap="word",
            relief="flat",
            bd=0,
            padx=10,
            pady=10,
            state="disabled",
        )
        self.chat_text.pack(fill="both", expand=True)

        # Configure Text Tags for Chat styling
        self._update_text_tags()

        # Input Box & Send Button
        input_frame = tk.Frame(self.hud_frame, bg=self.theme["bg_card"], height=45)
        input_frame.pack(fill="x", side="bottom", padx=10, pady=10)

        self.entry_message = tk.Entry(
            input_frame,
            bg=self.theme["bg_input"],
            fg=self.theme["text"],
            insertbackground=self.theme["primary"],
            font=("Segoe UI", 10),
            relief="flat",
            bd=0,
        )
        self.entry_message.pack(fill="both", expand=True, side="left", ipady=8, padx=(6, 4), pady=4)
        self.entry_message.bind("<Return>", lambda event: self._on_send_click())

        # Microphone Button
        self.btn_mic = tk.Button(
            input_frame,
            text="🎙️",
            font=("Segoe UI", 10),
            bg=self.theme["bg_input"],
            fg=self.theme["primary"],
            activebackground=self.theme["primary"],
            activeforeground="#000000",
            relief="flat",
            bd=0,
            padx=8,
            command=self._on_mic_click,
        )
        self.btn_mic.pack(side="right", padx=(2, 4), pady=4)

        self.btn_send = tk.Button(
            input_frame,
            text="⚡ Send",
            font=("Segoe UI", 9, "bold"),
            bg=self.theme["primary_dark"],
            fg="#ffffff",
            activebackground=self.theme["primary"],
            activeforeground="#000000",
            relief="flat",
            bd=0,
            padx=10,
            command=self._on_send_click,
        )
        self.btn_send.pack(side="right", padx=2, pady=4)

        # Add Welcome Message
        self._append_message("Rudra", "Greetings Sir. RUDRA Core online with proactive health and screen monitoring. How may I assist you today?", is_assistant=True)

    def _update_text_tags(self):
        self.chat_text.tag_config("user_name", foreground=self.theme["primary"], font=("Segoe UI", 8, "bold"))
        self.chat_text.tag_config("user_msg", foreground="#ffffff", font=("Segoe UI", 9))
        self.chat_text.tag_config("bot_name", foreground=self.theme["glow"], font=("Segoe UI", 8, "bold"))
        self.chat_text.tag_config("bot_msg", foreground=self.theme["text"], font=("Segoe UI", 9))
        self.chat_text.tag_config("tool_card", foreground="#38bdf8", background=self.theme["bg_input"], font=("Consolas", 8))
        self.chat_text.tag_config("wellness_alert", foreground="#fbbf24", background=self.theme["bg_input"], font=("Segoe UI", 8, "italic"))

    def _show_orb_mode(self):
        self.is_expanded = False
        self.hud_frame.pack_forget()
        self.orb_frame.pack(fill="both", expand=True)
        self.root.geometry(f"{self.orb_size}x{self.orb_size}+{self.pos_x}+{self.pos_y}")

    def _show_hud_mode(self):
        self.is_expanded = True
        self.orb_frame.pack_forget()
        self.hud_frame.pack(fill="both", expand=True)
        # Position HUD near the orb
        screen_w = self.root.winfo_screenwidth()
        screen_h = self.root.winfo_screenheight()
        hud_x = max(20, min(self.pos_x - self.hud_width + self.orb_size, screen_w - self.hud_width - 20))
        hud_y = max(20, min(self.pos_y - self.hud_height + self.orb_size, screen_h - self.hud_height - 20))
        self.root.geometry(f"{self.hud_width}x{self.hud_height}+{hud_x}+{hud_y}")
        self.entry_message.focus_set()

    def _toggle_expand(self):
        if self.is_expanded:
            self._show_orb_mode()
        else:
            self._show_hud_mode()

    def _toggle_persona(self):
        self.persona = "companion" if self.persona == "jarvis" else "jarvis"
        self.theme = THEMES[self.persona]
        
        # Update colors
        self.hud_frame.config(bg=self.theme["bg_dark"], highlightbackground=self.theme["border"])
        self.header.config(bg=self.theme["bg_card"])
        self.lbl_title.config(text=self.theme["title"], bg=self.theme["bg_card"], fg=self.theme["primary"])
        self.status_bar.config(bg=self.theme["bg_dark"])
        self.quick_bar.config(bg=self.theme["bg_dark"])
        self.chat_text.config(bg=self.theme["bg_card"], fg=self.theme["text"])
        self.btn_send.config(bg=self.theme["primary_dark"])
        if hasattr(self, "btn_briefing"):
            self.btn_briefing.config(bg=self.theme["primary_dark"])
        self.entry_message.config(bg=self.theme["bg_input"], fg=self.theme["text"], insertbackground=self.theme["primary"])
        self._update_text_tags()

        # Notify backend health daemon of persona switch
        threading.Thread(target=self._sync_backend_persona, daemon=True).start()

        welcome = "Hey sweetheart! 💖 I'm right here with you. How's your day going?" if self.persona == "companion" else "Switched to Tactical Jarvis mode. Ready for system operations, Sir."
        self._append_message("Rudra", welcome, is_assistant=True)

    def _sync_backend_persona(self):
        try:
            with httpx.Client(timeout=3.0) as client:
                client.post(f"{API_BASE_URL}/health_monitor/config", json={
                    "enabled": True,
                    "eye_break_interval_minutes": 20,
                    "hydration_interval_minutes": 45,
                    "posture_interval_minutes": 60,
                    "idle_threshold_seconds": 120,
                    "persona": self.persona,
                })
        except Exception:
            pass

    def _animate_orb(self):
        """Draws the dynamic animated glowing Arc Reactor."""
        if not self.is_expanded:
            self.canvas.delete("all")
            c = self.orb_size / 2
            self.pulse_phase += 0.08
            
            # Pulsing radius
            pulse = math.sin(self.pulse_phase) * 3
            primary_color = self.theme["primary"]
            glow_color = self.theme["glow"]

            if self.is_thinking:
                primary_color = "#f59e0b"
                glow_color = "#fbbf24"

            # Outer glow ring
            self.canvas.create_oval(
                4 - pulse, 4 - pulse, self.orb_size - 4 + pulse, self.orb_size - 4 + pulse,
                outline=glow_color, width=1
            )
            # Secondary ring
            self.canvas.create_oval(
                10, 10, self.orb_size - 10, self.orb_size - 10,
                outline=primary_color, width=2
            )
            # Inner circle core
            self.canvas.create_oval(
                20, 20, self.orb_size - 20, self.orb_size - 20,
                fill=self.theme["bg_card"], outline=glow_color, width=1.5
            )

            # Arc Reactor cross lines
            angle = self.pulse_phase * 1.5
            for i in range(4):
                a = angle + (i * math.pi / 2)
                x1 = c + math.cos(a) * 14
                y1 = c + math.sin(a) * 14
                x2 = c + math.cos(a) * 24
                y2 = c + math.sin(a) * 24
                self.canvas.create_line(x1, y1, x2, y2, fill=primary_color, width=2)

            # Center symbol
            symbol = "💖" if self.persona == "companion" else "⚡"
            self.canvas.create_text(
                c, c,
                text=symbol,
                fill=self.theme["primary"],
                font=("Segoe UI", 12, "bold")
            )

        self.root.after(40, self._animate_orb)

    def _on_orb_click(self, event):
        self._drag_start_x = event.x
        self._drag_start_y = event.y
        self._is_dragging = False

    def _on_orb_drag(self, event):
        self._is_dragging = True
        dx = event.x - self._drag_start_x
        dy = event.y - self._drag_start_y
        self.pos_x += dx
        self.pos_y += dy
        self.root.geometry(f"+{self.pos_x}+{self.pos_y}")

    def _on_orb_release(self, event):
        if not self._is_dragging:
            self._toggle_expand()
        self._is_dragging = False

    def _on_hud_drag_start(self, event):
        self._drag_start_x = event.x
        self._drag_start_y = event.y

    def _on_hud_drag(self, event):
        dx = event.x - self._drag_start_x
        dy = event.y - self._drag_start_y
        curr_x = self.root.winfo_x() + dx
        curr_y = self.root.winfo_y() + dy
        self.root.geometry(f"+{curr_x}+{curr_y}")

    def _show_context_menu(self, event):
        self.context_menu.tk_popup(event.x_root, event.y_root)

    def _append_message(self, sender: str, text: str, is_assistant: bool = False, tools: list = None, tag: str = None):
        self.chat_text.config(state="normal")
        tag_name = "bot_name" if is_assistant else "user_name"
        tag_msg = tag or ("bot_msg" if is_assistant else "user_msg")

        self.chat_text.insert("end", f"\n{sender}\n", tag_name)
        self.chat_text.insert("end", f"{text}\n", tag_msg)

        if tools:
            for t in tools:
                tool_name = t.get("tool", "Action")
                res = str(t.get("result", ""))[:120]
                self.chat_text.insert("end", f"  ⚙️ [Executed {tool_name}]: {res}\n", "tool_card")

        self.chat_text.see("end")
        self.chat_text.config(state="disabled")

    def _on_send_click(self):
        msg = self.entry_message.get().strip()
        if not msg:
            return
        self.entry_message.delete(0, "end")
        self._send_user_message(msg)

    def _send_user_message(self, message: str):
        if not self.is_expanded:
            self._show_hud_mode()

        self._append_message("You", message, is_assistant=False)
        self.is_thinking = True
        self.lbl_status.config(text="● Thinking & Executing...", fg="#f59e0b")

        threading.Thread(target=self._query_backend, args=(message,), daemon=True).start()

    def _query_backend(self, message: str):
        try:
            with httpx.Client(timeout=90.0) as client:
                payload = {
                    "message": message,
                    "conversation_id": self.conversation_id,
                    "persona": self.persona,
                }
                response = client.post(f"{API_BASE_URL}/agent/chat", json=payload)
                
                if response.status_code == 200:
                    data = response.json()
                    self.conversation_id = data.get("conversation_id")
                    bot_reply = data.get("response", "Done.")
                    tools = data.get("tools_executed", [])
                    self.root.after(0, lambda: self._handle_bot_response(bot_reply, tools))
                else:
                    err = f"API Error ({response.status_code}): {response.text}"
                    self.root.after(0, lambda: self._handle_bot_response(err, None))
        except Exception as e:
            err = f"Could not connect to Rudra Backend: {str(e)}"
            self.root.after(0, lambda: self._handle_bot_response(err, None))

    def _toggle_voice_output(self):
        self.voice_output_enabled = not self.voice_output_enabled
        if self.voice_output_enabled:
            self.btn_voice_toggle.config(text="🔊 Voice ON", fg="#22c55e")
        else:
            self.btn_voice_toggle.config(text="🔇 Voice OFF", fg="#94a3b8")

    def _on_mic_click(self):
        """Triggers real-time microphone listening and voice transcription."""
        if not self.is_expanded:
            self._show_hud_mode()

        self.lbl_status.config(text="🎙️ Listening to you...", fg="#ef4444")
        self.btn_mic.config(bg="#ef4444", fg="#ffffff")
        self.is_thinking = True
        
        threading.Thread(target=self._listen_microphone_worker, daemon=True).start()

    def _listen_microphone_worker(self):
        try:
            with httpx.Client(timeout=18.0) as client:
                res = client.post(f"{API_BASE_URL}/voice/listen")
                if res.status_code == 200:
                    data = res.json()
                    transcription = data.get("transcription", "").strip()
                    if transcription:
                        self.root.after(0, lambda: self._on_transcription_received(transcription))
                    else:
                        err = data.get("error") or "No speech detected."
                        self.root.after(0, lambda: self._on_mic_finished(err))
                else:
                    self.root.after(0, lambda: self._on_mic_finished("Voice service error."))
        except Exception as e:
            self.root.after(0, lambda: self._on_mic_finished(f"Mic error: {e}"))

    def _on_transcription_received(self, text: str):
        self.btn_mic.config(bg=self.theme["bg_input"], fg=self.theme["primary"])
        self._send_user_message(text)

    def _on_mic_finished(self, err_msg: str):
        self.is_thinking = False
        self.lbl_status.config(text="● Online & Listening", fg="#22c55e")
        self.btn_mic.config(bg=self.theme["bg_input"], fg=self.theme["primary"])
        if err_msg:
            self._append_message("System", f"🎙️ {err_msg}", is_assistant=True)

    def _handle_bot_response(self, reply: str, tools: list):
        self.is_thinking = False
        self.lbl_status.config(text="● Online & Listening", fg="#22c55e")
        self._append_message("Rudra", reply, is_assistant=True, tools=tools)

        # If voice output is enabled, speak aloud asynchronously
        if self.voice_output_enabled and reply:
            clean_speech = reply.split("```")[0].replace("*", "").replace("#", "").strip()
            if clean_speech:
                threading.Thread(target=self._speak_aloud_async, args=(clean_speech,), daemon=True).start()

    def _speak_aloud_async(self, text: str):
        try:
            with httpx.Client(timeout=10.0) as client:
                client.post(f"{API_BASE_URL}/voice/speak", json={
                    "text": text[:300],
                    "persona": self.persona,
                })
        except Exception:
            pass

    def _quick_action(self, tool_name: str):
        threading.Thread(target=self._run_tool_direct, args=(tool_name,), daemon=True).start()

    def _trigger_briefing(self):
        """Fetches and displays the morning/daily executive briefing."""
        if not self.is_expanded:
            self._show_hud_mode()

        self.is_thinking = True
        self.lbl_status.config(text="● Generating Briefing...", fg="#f59e0b")
        self._append_message("System", "🌅 Assembling live weather, battery vitals, and system telemetry...", is_assistant=True)

        threading.Thread(target=self._fetch_briefing_worker, daemon=True).start()

    def _fetch_briefing_worker(self):
        try:
            with httpx.Client(timeout=35.0) as client:
                res = client.post(f"{API_BASE_URL}/briefing", json={
                    "persona": self.persona,
                    "speak": False,
                })
                if res.status_code == 200:
                    data = res.json()
                    display_text = data.get("display_text", "")
                    speech_text = data.get("speech_text", "")
                    title = data.get("title", "Morning Briefing")
                    self.root.after(0, lambda: self._handle_briefing_response(title, display_text, speech_text))
                else:
                    err = f"Briefing failed ({res.status_code}): {res.text}"
                    self.root.after(0, lambda: self._handle_briefing_error(err))
        except Exception as e:
            self.root.after(0, lambda: self._handle_briefing_error(str(e)))

    def _handle_briefing_response(self, title: str, display_text: str, speech_text: str):
        self.is_thinking = False
        self.lbl_status.config(text="● Online & Listening", fg="#22c55e")
        self._append_message("Rudra", display_text, is_assistant=True)

        if self.voice_output_enabled and speech_text:
            threading.Thread(target=self._speak_aloud_async, args=(speech_text,), daemon=True).start()

    def _handle_briefing_error(self, err: str):
        self.is_thinking = False
        self.lbl_status.config(text="● Online & Listening", fg="#22c55e")
        self._append_message("System", f"⚠️ Briefing Error: {err}", is_assistant=True)

    def _check_mail_action(self):
        """Fetches and displays unread emails directly in the HUD."""
        if not self.is_expanded:
            self._show_hud_mode()

        self.is_thinking = True
        self.lbl_status.config(text="● Checking Gmail Inbox...", fg="#f59e0b")
        self._append_message("System", "📬 Connecting to Gmail over IMAP SSL...", is_assistant=True)

        threading.Thread(target=self._fetch_mail_worker, daemon=True).start()

    def _fetch_mail_worker(self):
        try:
            with httpx.Client(timeout=25.0) as client:
                res = client.get(f"{API_BASE_URL}/email/summary?max_count=5")
                if res.status_code == 200:
                    data = res.json()
                    unread_count = data.get("unread_count", 0)
                    spoken = data.get("spoken_summary", "")
                    emails = data.get("emails", [])

                    if unread_count == 0:
                        msg = "📬 **Gmail Inbox:** All caught up! Zero unread emails. ✨"
                    else:
                        msg = f"📬 **Gmail Inbox — {unread_count} Unread Messages Pending:**\n\n"
                        for i, em in enumerate(emails, 1):
                            clean_sender = em.get("sender", "Unknown").split("<")[0].strip().replace('"', '')
                            msg += f"**{i}. {em.get('subject')}**\n   *From:* {clean_sender} • *Date:* {em.get('date')[:16]}\n   *Preview:* {em.get('snippet')[:100]}...\n\n"
                    
                    self.root.after(0, lambda: self._handle_mail_response(msg, spoken))
                else:
                    err = f"Failed to check mail ({res.status_code}): {res.text}"
                    self.root.after(0, lambda: self._handle_mail_error(err))
        except Exception as e:
            self.root.after(0, lambda: self._handle_mail_error(str(e)))

    def _handle_mail_response(self, display_text: str, spoken_text: str):
        self.is_thinking = False
        self.lbl_status.config(text="● Online & Listening", fg="#22c55e")
        self._append_message("Rudra", display_text, is_assistant=True)

        if self.voice_output_enabled and spoken_text:
            threading.Thread(target=self._speak_aloud_async, args=(spoken_text,), daemon=True).start()

    def _handle_mail_error(self, err: str):
        self.is_thinking = False
        self.lbl_status.config(text="● Online & Listening", fg="#22c55e")
        self._append_message("System", f"⚠️ Mail Error: {err}", is_assistant=True)

    def _run_tool_direct(self, tool_name: str):
        try:
            with httpx.Client(timeout=10.0) as client:
                res = client.post(f"{API_BASE_URL}/agent/execute", json={"tool_name": tool_name, "arguments": {}})
                if res.status_code == 200:
                    data = res.json()
                    self.root.after(0, lambda: self._append_message("System", f"Tool '{tool_name}' executed:\n{json.dumps(data.get('result', {}), indent=2)}", is_assistant=True))
        except Exception as e:
            self.root.after(0, lambda: self._append_message("System", f"Failed to execute '{tool_name}': {e}", is_assistant=True))

    def _check_backend_status(self):
        seen_alert_ids = set()
        while True:
            try:
                with httpx.Client(timeout=3.0) as client:
                    res = client.get(f"{API_BASE_URL}/health")
                    if res.status_code == 200:
                        self.root.after(0, lambda: self.lbl_status.config(text="● Online (Rudra Core Connected)", fg="#22c55e"))
                        
                        # Check for proactive health alerts
                        alert_res = client.get(f"{API_BASE_URL}/health_monitor/alerts")
                        if alert_res.status_code == 200:
                            alerts = alert_res.json()
                            for a in alerts:
                                a_id = a.get("id")
                                if a_id not in seen_alert_ids:
                                    seen_alert_ids.add(a_id)
                                    msg = f"🔔 [{a.get('title')}]: {a.get('message')}"
                                    self.root.after(0, lambda m=msg: self._append_message("Rudra (Wellness)", m, is_assistant=True, tag="wellness_alert"))
                                    # Flash thinking / alert
                                    self.is_thinking = True
                                    self.root.after(3000, lambda: setattr(self, "is_thinking", False))
                    else:
                        self.root.after(0, lambda: self.lbl_status.config(text="● Backend Error", fg="#f59e0b"))
            except Exception:
                self.root.after(0, lambda: self.lbl_status.config(text="● Backend Offline (Start Server)", fg="#ef4444"))
            time.sleep(8)

    def _exit_app(self):
        self.root.destroy()
        sys.exit(0)

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    app = FloatingAssistantWidget()
    app.run()
