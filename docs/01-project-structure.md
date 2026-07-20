# RudraAI - Initial Project Structure

## Overview

RudraAI is designed using a modular architecture so that new features can be added without affecting the entire application.

Instead of organizing the project by technology, it is organized by responsibility.

This makes the codebase easier to maintain, test, and extend.

---

# Folder Structure

```text
RUDRA/
│
├── apps/
│   ├── backend/
│   └── desktop/
│
├── packages/
│   ├── ai/
│   ├── browser/
│   ├── files/
│   ├── memory/
│   ├── screenshots/
│   ├── shared/
│   └── stocks/
│
├── docker/
├── docs/
├── scripts/
├── tests/
│
├── .gitignore
├── README.md
└── .env.example
```

---

# Why this structure?

The project follows a feature-based architecture rather than a technology-based architecture.

Instead of separating folders like:

```
React/
TypeScript/
FastAPI/
SQLite/
```

everything is grouped by its responsibility inside the application.

This allows every module to evolve independently.

---

# apps/

Contains runnable applications.

## backend/

The FastAPI server.

Responsibilities:

- REST APIs
- AI orchestration
- Plugin execution
- Memory management
- Communication with Ollama
- Future authentication

The backend is the single entry point for every client.

---

## desktop/

The desktop application.

Technology:

- Tauri
- React
- TypeScript

Responsibilities:

- User Interface
- Chat Window
- Global Shortcuts
- Notifications
- Window Management

The desktop application never communicates directly with Ollama.

It always communicates with the backend.

---

# packages/

Reusable business logic.

Every package should be independent.

## ai/

Responsible for AI communication.

Examples:

- Chat
- Streaming
- Embeddings
- Vision Models

Future files:

```
chat.py
stream.py
models.py
embeddings.py
```

---

## memory/

Responsible for long-term memory.

Future:

- SQLite
- ChromaDB
- Conversation Memory
- Semantic Search

---

## browser/

Logic shared with the browser extension.

Examples:

- Page summarization
- Selected text
- Context extraction

---

## files/

Local document indexing.

Future:

- PDFs
- Markdown
- Word Documents
- Code Search

---

## screenshots/

Screenshot analysis.

Future:

- OCR
- Image preprocessing
- Vision model integration

---

## stocks/

Portfolio management.

Future:

- Holdings
- Profit/Loss
- News
- Technical Analysis

---

## shared/

Reusable code used across packages.

Examples:

- Types
- Constants
- Utilities
- Common Models

---

# docker/

Contains Docker configuration files.

Future:

- ChromaDB
- Redis
- PostgreSQL (optional)

---

# docs/

Project documentation.

Examples:

- Architecture
- Roadmap
- API Design
- Development Notes

---

# scripts/

Utility scripts.

Examples:

- Setup
- Database migrations
- Build scripts
- Data import/export

---

# tests/

Project-wide automated tests.

Examples:

- Unit Tests
- Integration Tests
- API Tests

---

# Architecture

```
Desktop App
        │
        ▼
FastAPI Backend
        │
 ┌──────┼────────────┐
 │      │            │
AI   Memory      Plugins
 │      │            │
 └──────┴────────────┘
        │
     Ollama
```

The desktop application is intentionally separated from the AI engine.

All AI requests flow through the backend.

This allows us to add memory, plugins, logging, authentication, and additional AI providers without changing the frontend.

---

# Design Principles

- Modular Architecture
- Feature-based Organization
- Single Backend Entry Point
- Reusable Packages
- Easy to Extend
- Easy to Test
- Local-first AI
- Plugin-first Design

---

# Initial Goal

Milestone 1

- Setup FastAPI backend
- Connect Ollama
- Create `/health` endpoint
- Create `/chat` endpoint
- Verify communication with the local model

After Milestone 1, the desktop application will communicate only with the backend.