# RUDRA Phase 0 — Repository Audit & Architecture Baseline

> Completed per **RUDRA Master Architecture & Security Blueprint (Section 3)** and **Developer Execution Plan (Section 5, Sprint 0 / R0.1–R0.6)**.
> **Baseline Commit:** `aa16962` on branch `feat/local-freefall-control` (clean ahead of `origin/main`).

---

## 1. Live Surface & Test Baseline
- **HTTP Endpoints:** `111` classified routes in [docs/inventory.md](../inventory.md) (`GET /`, `GET /ui`, `/api/v1/*`, `/api/v2/*`).
- **Registered Tools:** `74` classified tools across system, desktop, filesystem, browser, memory, organizer, email, trader, phone, devpilot, and computer-use.
- **Automated Verification:** `96` passing pytest tests, `0` Ruff errors, `0` Pyright errors, `scripts/generate_inventory.py --check` green.
- **Runtime Stack:** FastAPI + SQLAlchemy/SQLite (`apps/backend/data/rudra.db`, versioned migrations `0001`–`0002`) + ChromaDB (`apps/backend/data/chroma`) + local Ollama (`qwen3:1.7b` text + `qwen2.5vl:3b` vision on NVIDIA MX330 / CPU).

---

## 2. Feature & Module Inventory Matrix

| Subsystem | Location | Status | Notes / Action |
|---|---|---|---|
| FastAPI App Factory & Auth | `apps/backend/app/factory.py`, `app/safety/auth.py` | **Working** | Retain; central `require_auth` on all v1/v2 routers |
| Safety Policy & Audit | `app/safety/policy.py`, `approvals.py`, `audit.py` | **Working** | Extend in Sprint 1 with `T0–T4` capability policy & encrypted vault |
| v2 Task Orchestrator | `app/planning/`, `decision/`, `execution/`, `orchestration/` | **Working** | Extend in Sprint 5 with idempotency keys & `needs_reconciliation` |
| Windows Agent & WS Bridge | `apps/windows-agent/`, `app/gateway/device_gateway.py` | **Working** | Retain; HMAC-SHA256 device pairing, rotation, revocation, auto-re-pair |
| Native Windows Input & UIA | `apps/windows-agent/desktop/win_input.py`, `adapter.py` | **Working** | Retain; tagged `SendInput` (`0x52554452`) + `Esc` human takeover + `#1..#40` UIA |
| Visual Local Desktop HUD | `apps/backend/app/ui/dashboard.html` (`GET /ui`) | **Working** | Extend in Sprints 1–5 with Capabilities, Skill Import, Approvals & Workflows tabs |
| Local Voice & Telugu-English | `app/voice/`, `scripts/rudra_voice_control.py` | **Working** | Retain; push-to-talk `[MIC ACTIVE]`, barge-in, `R2` confirmation |
| Memory v2 & Model Router | `app/memory/`, `app/models/` | **Working** | Retain; typed memories with provenance, local-first + opt-in cloud adapter |
| Scoped MCP & Integrations | `app/integrations/registry.py`, `mcp_bridge.py` | **Partial** | Extend in Sprints 1 & 4 with Capability Catalog, Vault, real MCP Client & Vidora Adapter |
| Content Studio & Paper Trader | `app/specialists/content_studio.py`, `india_paper_trader.py` | **Experimental** | Retain behind feature flags; wire Sprint 5 Content Workflow cleanly |
| Android Companion APK | `apps/android/` | **Working** | Retain; automated CI build publishes to GitHub Releases |
| Gmail IMAP / Telegram Bot | `app/services/email_service.py`, `telegram_service.py` | **Working** | Retain; migrate Gmail to scoped OAuth + approval-gated send in Phase 7 |

---

## 3. Secret, Credential & Data Storage Map

| Artifact | Location | Committed to Git? | Protection / Policy |
|---|---|---|---|
| Local runtime env vars | `.env` (workspace root) | **No** (`.gitignore`) | Never logged; excluded from `scripts/backup_rudra.py` archives |
| SQLite operational DB | `apps/backend/data/rudra.db` | **No** (`.gitignore`) | Online backup via `scripts/backup_rudra.py`; encrypted vault stores references only |
| Vector store (ChromaDB) | `apps/backend/data/chroma/` | **No** (`.gitignore`) | Never store tokens, passwords, or secrets in semantic memory |
| Screenshots & logs | `apps/backend/data/screenshots/`, `*.log` | **No** (`.gitignore`) | `SecretRedactionFilter` strips Bearer, `hf_`, `sk-`, Telegram bot tokens, keys |
| Encrypted Credential Vault | `apps/backend/data/vault/` (Sprint 1) | **No** (`.gitignore`) | Envelope-encrypted / Windows DPAPI; separate key material; opaque handles only |

---

## 4. Network Listeners & Trust Boundaries

```mermaid
flowchart LR
  UI["Visual HUD (/ui) / Android APK / Voice"] -->|"Boundary A: X-Rudra-Token / Device HMAC"| API["FastAPI Backend (0.0.0.0:8000 / 127.0.0.1)"]
  API -->|"Boundary B: Capability Catalog & Policy"| BROKER["Execution Broker & Isolated Worker"]
  BROKER -->|"Boundary C: Allowlisted HTTPS + Vault Handle"| EXT["External Providers (GitHub / MCP / Vidora / APIs)"]
  API -->|"Boundary D & E: Signed WS / Allowlisted OS Tools"| WIN["Windows Agent (Default Desktop Session)"]
  EXT -->|"Boundary F: Untrusted Data Tagging"| API
```

- **Local listeners:** FastAPI (`8000`, LAN/loopback; protected by `RUDRA_API_TOKEN` + Windows Firewall), local Ollama (`127.0.0.1:11434`, loopback only).
- **Windows / WSL2 note:** Desktop UIA, `SendInput`, audio COM, and clipboard run strictly inside the interactive Windows desktop session (`apps/windows-agent/` or local Windows Python), never inside WSL2 or headless services.

---

## 5. Threat Model Summary (Pre-Sprint 1)
1. **Malicious GitHub repo / skill (`SKILL.md` prompt injection or setup scripts):** Mitigated via Sprint 3 static inspector, quarantine folder, zero auto-executed install scripts, immutable commit SHA pinning, and untrusted instruction boundary.
2. **Third-party tool reading `.env` / host secrets:** Mitigated via Sprint 2 subprocess sandbox runner with stripped environment (zero ambient `.env` vars) and isolated temporary working directory.
3. **Token leakage in logs / prompts / DB:** Mitigated via Sprint 1 Encrypted Credential Vault (`credential_handle` indirection) + `SecretRedactionFilter`.
4. **Duplicate external writes (double post / double send):** Mitigated via Sprint 5 idempotency keys, exact-content SHA-256 approval binding, and `needs_reconciliation` state.
