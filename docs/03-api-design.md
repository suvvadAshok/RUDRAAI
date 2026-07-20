# API Design

## Philosophy

The desktop application never communicates directly with Ollama.

All requests go through the backend.

---

# Endpoints

GET /health

Returns backend status.

---

POST /chat

Send a prompt to the AI.

---

POST /memory

Store user memory.

---

GET /memory

Retrieve memory.

---

POST /files/search

Search indexed files.

---

POST /stocks/analyze

Analyze portfolio.

---

POST /vision/analyze

Analyze screenshots.

---

Future

- Authentication
- Plugin APIs
- Webhooks