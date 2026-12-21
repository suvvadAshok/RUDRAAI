# RUDRA AI — Validated Local Setup Guide

This guide covers reproducing the RUDRA backend and test environment locally on Windows (Phase 0 / Ticket 01).

## 1. Prerequisites
- **Python**: 3.10+ (validated on Python 3.10.11)
- **Git**: For branch-based development
- **Ollama** *(optional for tests, required for live local LLM inference)*: [ollama.com](https://ollama.com) with `qwen2.5:3b` (and optionally `qwen2.5vl:3b` for vision)
- **Phase 2–3 Companion Tools** *(not required for backend development/tests)*: Tailscale, RustDesk, JDK 17 + Android Studio/SDK

## 2. Virtual Environment Setup

From the repository root (`RUDRA/`):

```powershell
python -m venv apps\backend\.venv
apps\backend\.venv\Scripts\python.exe -m pip install --upgrade pip
apps\backend\.venv\Scripts\python.exe -m pip install -r apps\backend\requirements.txt
apps\backend\.venv\Scripts\python.exe -m pip install pytest
```

## 3. Environment Configuration

Copy the safe template to `.env` and fill in only the local values you need:

```powershell
Copy-Item .env.example .env
```

> **Security rule:** Never commit `.env`, API keys, tokens, or app passwords to git. `.gitignore` ignores `.env` by default.

## 4. Validate Your Environment

Run the environment doctor script (never prints secret values):

```powershell
apps\backend\.venv\Scripts\python.exe scripts\check_env.py
```

For machine-readable output (CI/scripts):

```powershell
apps\backend\.venv\Scripts\python.exe scripts\check_env.py --json --skip-ollama
```

## 5. Run Automated Tests

`pyproject.toml` configures `pythonpath = ["apps/backend"]` and `testpaths = ["tests"]`, so `pytest` works directly from the repository root without setting `PYTHONPATH` manually:

```powershell
apps\backend\.venv\Scripts\pytest.exe -v
```

## 6. Start the Local Backend

```powershell
Set-Location apps\backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Verify health:
- Open `http://127.0.0.1:8000/api/v1/health`
- Interactive OpenAPI docs: `http://127.0.0.1:8000/docs`

> **Note:** Until **Ticket 04 (Protect sensitive API routes)** lands, bind local development to `127.0.0.1` rather than `0.0.0.0`.

## 7. Known Limitations (Tracked in Subsequent Phase 0 Tickets)
- Local `/api/v1/*` routes do not yet enforce authentication (addressed in **Ticket 04**).
- `run_command` and filesystem tools are not yet allowlist/root-restricted (addressed in **Ticket 05**).
- `scripts/laptop_agent.py` still uses a static shared secret and HTTP long-polling (hardened in **Ticket 06**, replaced with authenticated WebSocket in **Ticket 13**).
- `tests/test_memory_service.py` currently writes into the configured local SQLite/ChromaDB store; isolated test fixtures will be added in **Ticket 03**.
