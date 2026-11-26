---
title: RudraAI
emoji: ⚡
colorFrom: blue
colorTo: indigo
sdk: gradio
sdk_version: 5.9.1
app_file: hf_space.py
pinned: false
---

# RudraAI

A local-first & 24/7 cloud-capable AI assistant built with FastAPI, Gradio, Ollama, Telegram Voice Bridge, and Termux Android Phone Control.

## Features

- 💬 AI Chat (Jarvis & Companion Personas)
- 📱 Android Phone Control via Termux (Calls, Contacts, Flashlight, Ring, WhatsApp, SMS)
- 🎙️ 2-Way Telegram Voice & Remote Command Center
- 📈 Stock Screener (US & India NSE), Superinvestor 13F Copycat & Pelosi Tracker
- ⏰ Time-Aligned Alarms, Daily Schedule, Idea Vault & Night-Shift Worker
- 🧠 Long-Term Memory (SQLite & ChromaDB)

## Local Development

```powershell
.\apps\backend\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
.\apps\backend\.venv\Scripts\python.exe apps\desktop\floating_widget.py
```
