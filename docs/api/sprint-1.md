# Sprint 1 API Specification

Version: v1
Status: Draft
Sprint: 1

---

# Objective

The goal of Sprint 1 is to establish the backend foundation for RudraAI.

This sprint focuses only on communication between the backend and Ollama.

No database, authentication, memory, or plugins are included in this sprint.

---

# API Base URL

```
/api/v1
```

---

# Endpoints

| Method | Endpoint | Description |
|---------|----------|-------------|
| GET | /health | Backend health check |
| GET | /models | List installed Ollama models |
| POST | /models/select | Select active model |
| POST | /chat | Send prompt to AI |

---

# GET /health

## Description

Returns the current backend status.

### Response

```json
{
  "status": "healthy",
  "version": "0.1.0",
  "ollama": {
    "connected": true
  }
}
```

---

# GET /models

## Description

Returns all locally installed Ollama models.

### Response

```json
{
  "activeModel": "qwen2.5:3b",
  "models": [
    {
      "name": "qwen2.5:3b",
      "size": "1.9 GB"
    }
  ]
}
```

---

# POST /models/select

## Description

Changes the active model.

### Request

```json
{
  "model": "qwen2.5:3b"
}
```

### Success

```json
{
  "success": true,
  "activeModel": "qwen2.5:3b"
}
```

### Error

```json
{
  "success": false,
  "message": "Model not found."
}
```

---

# POST /chat

## Description

Sends a prompt to the currently selected model.

### Request

```json
{
  "message": "Explain FastAPI",
  "stream": false
}
```

### Response

```json
{
  "model": "qwen2.5:3b",
  "response": "FastAPI is..."
}
```

---

# Folder Structure

```
apps/backend/

app/

api/
    v1/
        health.py
        chat.py
        models.py

services/
    ollama_service.py
    model_service.py

schemas/
    health.py
    chat.py
    models.py

core/
    config.py

utils/

main.py
```

---

# Data Flow

Desktop

↓

Backend

↓

Service Layer

↓

Ollama

↓

Response

---

# Out of Scope

The following features are intentionally excluded from Sprint 1.

- SQLite
- ChromaDB
- Memory
- Authentication
- Screenshot Analysis
- Browser Extension
- Plugins
- Voice
- Stocks

---

# Completion Criteria

Sprint 1 is complete when:

- Backend starts successfully.
- Swagger documentation is available.
- GET /health works.
- GET /models works.
- POST /models/select works.
- POST /chat returns a response from Ollama.

---

# Future Work

Sprint 2

- React Desktop
- Chat UI
- Streaming Responses
- Markdown Rendering