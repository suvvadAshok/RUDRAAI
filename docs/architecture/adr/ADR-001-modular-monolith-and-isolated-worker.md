# ADR-001: Modular Monolith with Isolated Subprocess Tool Worker

- **Status:** Accepted (Sprint 0 — 2026-12-25)
- **Context:** RUDRA runs primarily on a single-user local Windows laptop (8 GB RAM) with optional remote Android/HF access. Splitting into Kubernetes/microservices adds operational overhead without benefit, yet running third-party capability code inside the privileged FastAPI process exposes `.env` and SQLite directly.
- **Decision:** Keep the core backend as a **modular monolith** (`apps/backend/app/`) with strict internal package boundaries (`capabilities`, `workers`, `skills`, `integrations`, `adapters`, `workflows`), and execute untrusted/sandboxed capability handlers in an **isolated subprocess worker** (`app/workers/sandbox_runner.py`) with a stripped environment, temporary working directory, timeout, and output size cap.
- **Consequences:** Simple single-command local startup (`start_local_rudra.bat`), low RAM overhead, and strong process-level isolation preventing ambient secret exfiltration.
