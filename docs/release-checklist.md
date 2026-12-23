# RUDRA — Phone-to-Windows Release Checklist (Blueprint Section 17)

## Automated Verification Status (Verified in CI & Pytest)
- [x] **Sensitive APIs reject unauthenticated and unauthorized requests** (`tests/test_phase0_security.py`)
- [x] **Device pairing uses one-time expiring challenges; credentials can be rotated and revoked immediately** (`tests/test_p2w_t1_pairing_rotation_migrations.py`)
- [x] **Database migrations are versioned (`schema_migrations`) and secrets are never stored in plaintext** (`apps/backend/app/db/migrations.py`)
- [x] **All tools declare typed schemas, risk tiers (`R0–R3`), permission scopes, timeouts, and immutable audit behavior** (`docs/inventory.md`, `tests/test_inventory.py`)
- [x] **Approvals are bound to exact `(task_id, step_id, tool_name, target_hash)` and expire cleanly** (`tests/test_phase1_lifecycle.py`)
- [x] **Global emergency stop cancels active work and blocks queued/MCP/proactive actions** (`tests/test_phase1_lifecycle.py`, `tests/test_phase8_mcp_integrations.py`, `tests/test_phase9_proactive.py`)
- [x] **File listing, reading, downloading, and uploading are strictly restricted to approved directories with 1 MB caps, SHA-256 verification, and sensitive/executable blocks** (`tests/test_release_checklist_p2w.py`)
- [x] **Browser actions enforce domain policy, download blocking, non-sensitive form approval, and webpage prompt-injection detection** (`tests/test_release_checklist_p2w.py`)
- [x] **Windows desktop UI automation requires fresh non-redacted observations, accessibility targeting, and feature flags** (`tests/test_phase4_computer_use.py`, `tests/test_release_checklist_p2w.py`)
- [x] **Screen & microphone capture require explicit consent, visible indicator, and immediate stop/barge-in** (`tests/test_phase6_voice_multimodal.py`)
- [x] **Logs, crash reports, and model traces are secret-redacted; Memory v2 supports inspect, correct, export, project indexing, and permanent deletion** (`tests/test_phase5_memory_v2.py`, `tests/test_phase11_hardening.py`, `tests/test_release_checklist_p2w.py`)
- [x] **Rollback & recovery steps are documented** (`docs/production-hardening.md`, `docs/remote-access-runbook.md`)

## Physical Device Manual Smoke Tests (Run on Your Windows Laptop & Android Phone)
- [ ] **Tailscale + RustDesk manual remote desktop:** Verify screen, keyboard, mouse, clipboard, and file transfer over same Wi-Fi and mobile data **while Rudra backend is stopped** (`docs/remote-access-runbook.md`).
- [ ] **Android APK build & pairing:** Build `apps/android/` in Android Studio (JDK 17), install on phone, pair via `/api/v2/devices/pairing-challenge`, verify online laptop status, submit a guided task, approve/cancel, and test RustDesk handoff.
