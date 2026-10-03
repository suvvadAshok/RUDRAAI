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

---

POST /agent/chat

Executes natural language prompts through the autonomous Agent with live laptop OS tool execution and persona modes ('jarvis' or 'companion').

---

GET /agent/tools

Returns all registered laptop tools with parameters and capabilities.

---

POST /agent/execute

Directly executes an agent tool by name with arguments.

---

POST /vision/analyze

Analyze screenshots.

---

Future

- Authentication
- Plugin APIs
- Webhooks