# RUDRA AI — Production Hardening & Operations Runbook (Phase 11)

> Grounded in RUDRA Unified Master Blueprint v3.0 (Phases 0–11).

## 1. Reproducible Installation
- **Windows (PowerShell):**
  ```powershell
  .\scripts\install_rudra.ps1
  ```
- **Linux / macOS:**
  ```bash
  bash scripts/install_rudra.sh
  ```
Both scripts are idempotent, never overwrite an existing `.env`, and run `scripts/check_env.py --skip-ollama` plus `scripts/generate_inventory.py --check`.

## 2. Security Posture Checklist (Default-Safe Configuration)
Verify `GET /api/v2/ops/diagnostics` returns the expected posture before exposing RUDRA over your private Tailscale network:
- `require_auth: true` (`RUDRA_API_TOKEN` set to a strong random token; never reuse `TELEGRAM_BOT_TOKEN`).
- `arbitrary_shell_enabled: false` (`RUDRA_ALLOW_ARBITRARY_SHELL=false`).
- `live_trading_enabled: false` (`RUDRA_ALLOW_LIVE_TRADING=false`).
- `computer_use_enabled: false` and `computer_use_drive_enabled: false` until explicitly verified on approved projects.
- `cloud_llm_enabled: false` unless opting into a configured OpenAI-compatible provider (private data still fails closed).
- `mcp_server_enabled: false` until scopes and rate limits are reviewed.
- `specialist_india_paper_enabled: false` and `specialist_content_studio_enabled: false` unless explicitly needed.

## 3. Backup, Export & Disaster Recovery
1. **SQLite Database Backup:** Stop backend or use SQLite online backup of `data/rudra.db`.
2. **Portable Memory v2 Export:** Call `GET /api/v2/memory/export` to save a human-readable JSON snapshot of all durable personal memories with provenance.
3. **Secret Rotation & Device Revocation:**
   - Rotate `RUDRA_API_TOKEN` in `.env` and restart the backend.
   - Revoke any lost phone or desktop device immediately via `POST /api/v2/devices/{device_id}/revoke`.
   - Activate global kill switch immediately if unexpected behavior occurs: `POST /api/v2/emergency-stop`.

## 4. Diagnostics & Sanitized Crash Reporting
- Inspect host, memory, security posture, and database health without exposing secrets:
  - `GET /api/v2/ops/diagnostics`
- Submit and review redacted crash reports from backend, Windows agent, HUD, or Android companion:
  - `POST /api/v2/ops/crashes`
  - `GET /api/v2/ops/crashes?unresolved_only=true`

## 5. Hardware & Workload Benchmarking (Before Buying Hardware)
Run the repeatable hardware & core workload benchmark on your target machine:
```powershell
.\apps\backend\.venv\Scripts\python.exe scripts\benchmark_hardware.py
```
- **8 GB RAM laptop profile:** Keep `qwen2.5:3b` (Q4), `OLLAMA_NUM_CTX=2048`, lazy-loaded Faster-Whisper, and deterministic routing for simple commands.
- **Upgrade threshold:** Only upgrade RAM (`>= 16 GB`) or add a dedicated `8–12 GB` VRAM GPU if measured workloads show sustained swapping or you require local `7B–8B+` models alongside voice/vision.

## 6. Continuous Verification Gates (CI)
Every branch runs:
1. `ruff check` (0 lint errors across backend, Windows agent, scripts, and tests)
2. `scripts/check_env.py --skip-ollama`
3. `scripts/generate_inventory.py --check` (0 unclassified or stale endpoints/tools)
4. `scripts/eval_memory.py` (Memory v2 retrieval, attribution, conflict, correction, deletion harness)
5. `scripts/measure_voice_baseline.py` (Telugu-English & barge-in interruption harness)
6. `scripts/benchmark_models.py` (Multi-provider policy routing & privacy fail-closed harness)
7. `scripts/benchmark_hardware.py` (Host & core workload benchmark harness)
8. `pytest -v` (Full unit, API, lifecycle, security, device, computer-use, memory, voice, model, MCP, proactive, specialist, and hardening test suite)
