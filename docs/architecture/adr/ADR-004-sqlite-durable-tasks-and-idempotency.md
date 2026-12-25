# ADR-004: SQLite Durable Task State, Idempotency & Reconciliation

- **Status:** Accepted (Sprint 0 — 2026-12-25)
- **Context:** Local-first RUDRA needs zero-setup persistence that survives backend restarts without running an external Postgres/Redis stack, while preventing duplicate external writes (e.g., double-posting on LinkedIn or double-sending emails) after transient network timeouts.
- **Decision:** Retain SQLite with versioned idempotent migrations (`apps/backend/app/db/migrations.py`) and extend task/workflow state to persist **idempotency keys**, **exact-content SHA-256 approval hashes**, `provider_request_id` / `provider_object_id`, and `needs_reconciliation` / `partially_succeeded` states. Before retrying any uncertain external write, the orchestrator checks existing idempotency/reconciliation records.
- **Consequences:** Survives restarts cleanly, supports online backups via `scripts/backup_rudra.py`, and eliminates duplicate external side effects.
