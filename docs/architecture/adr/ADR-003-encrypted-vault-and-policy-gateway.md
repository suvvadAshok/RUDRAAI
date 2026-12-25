# ADR-003: Encrypted Credential Vault & Deny-by-Default Policy Gateway

- **Status:** Accepted (Sprint 0 — 2026-12-25)
- **Context:** Connecting external providers (GitHub, Gmail, LinkedIn, Instagram, Vidora, MCP servers) introduces high-value OAuth tokens and service keys. Passing raw tokens into prompts, tool arguments, logs, or ordinary SQLite columns risks account takeover.
- **Decision:** Store provider secrets only in an **Encrypted Credential Vault** (`app/capabilities/vault.py`) backed by Windows DPAPI (with authenticated encrypted envelope fallback on Linux CI using separately stored key material). Capabilities and agents receive opaque `credential_handle` IDs resolved strictly at execution time inside the broker. All invocations pass a **deny-by-default Policy Gateway** enforcing `T0–T4` tiers, scope checks, exact-content approval hashes, and append-only redacted audit logs.
- **Consequences:** Zero raw secrets in LLM context, ChromaDB, API responses, or backups; immediate per-plugin revocation and emergency stop.
