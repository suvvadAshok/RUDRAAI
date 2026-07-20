# Architecture

                        Desktop
                           │
                           ▼
                    FastAPI Backend
                           │
        ┌──────────────────┼──────────────────┐
        │                  │                  │
      AI Service      Memory Service     Plugin Manager
        │                  │                  │
        └──────────────────┴──────────────────┘
                           │
                        Ollama
                           │
                   Local Language Models

---

Responsibilities

Desktop

- UI
- Shortcuts
- Notifications

Backend

- APIs
- AI orchestration
- Plugins
- Memory

Packages

Reusable business logic

Plugins

Independent feature modules