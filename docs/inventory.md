# RUDRA AI — Live Endpoint & Tool Risk Inventory

> Auto-generated from the live FastAPI app and `ToolRegistry` by `scripts/generate_inventory.py` (Phase 0 / Ticket 02).
> Verified by automated tests so no new endpoint or tool can be added without risk/scope classification.

## Summary
- **HTTP Endpoints:** 167 total (`R0`: 84, `R1`: 41, `R2`: 40, `R3`: 2)
- **Registered Tools:** 142 total (`R0`: 62, `R1`: 38, `R2`: 37, `R3`: 5)

### Risk Tier Legend (Blueprint Section 5)
- **R0 (Read-only):** Authenticated, scoped read access; logged.
- **R1 (Reversible):** Explicit user request within approved scope; reversible where practical.
- **R2 (Sensitive):** Modifies files/state, accesses private data, or sends external comms; requires explicit approval.
- **R3 (Destructive / High Impact):** Arbitrary shell, code deploy, financial/trade execution, security/config changes; default-deny or strong step-up approval.

## 1. HTTP Endpoints Matrix

| Method | Path | Caller | Data Sensitivity | Side Effects | Permission Scope | Target Risk |
|---|---|---|---|---|---|---|
| `GET` | `/` | Public / Local | Public | Read-only | `health:read` | **R0** |
| `POST` | `/api/v1/agent/chat` | HUD / Android / API | Personal | LLM + Tool Orchestration | `agent:chat` | **R2** |
| `GET` | `/api/v1/agent/conversations` | HUD / Android / API | Personal/Chat | Read-only Saved Conversation History List | `agent:read` | **R0** |
| `DELETE` | `/api/v1/agent/conversations/{conversation_id}` | HUD / API | Personal/Chat | Deletes Saved Conversation & Messages | `agent:write` | **R1** |
| `GET` | `/api/v1/agent/conversations/{conversation_id}` | HUD / Android / API | Personal/Chat | Read-only Saved Conversation Message Thread | `agent:read` | **R0** |
| `PATCH` | `/api/v1/agent/conversations/{conversation_id}` | HUD / Android / API | Personal/Chat | Renames Saved Conversation or Toggles Pinned State | `agent:write` | **R1** |
| `GET` | `/api/v1/agent/conversations/{conversation_id}/export` | HUD / Android / API | Personal/Chat | Read-only Redacted Markdown/JSON Conversation Download | `agent:read` | **R0** |
| `POST` | `/api/v1/agent/execute` | Trusted API Only | System/Personal | Direct Tool Execution | `agent:execute` | **R3** |
| `GET` | `/api/v1/agent/tools` | HUD / Android / API | System | Read-only | `tools:read` | **R0** |
| `GET` | `/api/v1/briefing` | HUD / Android / API | Personal | Read + Optional TTS | `briefing:read` | **R0** |
| `POST` | `/api/v1/briefing` | HUD / Android / API | Personal | Read + Optional TTS | `briefing:read` | **R1** |
| `GET` | `/api/v1/capabilities` | HUD / Android / API | System | Read-only AI Capability Catalog & Validated Settings Metadata | `providers:read` | **R0** |
| `POST` | `/api/v1/chat/` | HUD / Android / API | Personal | LLM Inference | `chat:invoke` | **R0** |
| `GET` | `/api/v1/email/status` | HUD / Android / API | Personal/Email | IMAP Read-only | `email:read` | **R0** |
| `GET` | `/api/v1/email/summary` | HUD / Android / API | Personal/Email | IMAP Read + LLM | `email:read` | **R2** |
| `GET` | `/api/v1/email/unread` | HUD / Android / API | Personal/Email | IMAP Read-only | `email:read` | **R2** |
| `GET` | `/api/v1/health` | Public / Monitor | System | Read-only | `health:read` | **R0** |
| `GET` | `/api/v1/health/` | Public / Monitor | System | Read-only | `health:read` | **R0** |
| `GET` | `/api/v1/health_monitor/alerts` | HUD / Android / API | Personal | Read-only | `wellness:read` | **R0** |
| `POST` | `/api/v1/health_monitor/config` | HUD / Android / API | Personal | Config Change | `wellness:write` | **R1** |
| `POST` | `/api/v1/health_monitor/dismiss/{alert_id}` | HUD / Android / API | Personal | State Update | `wellness:write` | **R1** |
| `GET` | `/api/v1/health_monitor/status` | HUD / Android / API | Personal | Read-only | `wellness:read` | **R0** |
| `GET` | `/api/v1/job-hunter/analyze-me` | HUD / Android / API | Personal/Career | Read-only Candidate Readiness & Positioning Analysis | `jobs:read` | **R0** |
| `GET` | `/api/v1/job-hunter/download/{doc_name}` | HUD / Android / API | Personal/Career | Serves Generated Career Resume or Briefing PDF | `jobs:read` | **R0** |
| `POST` | `/api/v1/job-hunter/prep` | HUD / Android / API | Personal/Career | Builds Role-Specific Interview Prep Kit | `jobs:read` | **R0** |
| `GET` | `/api/v1/job-hunter/profile` | HUD / Android / API | Personal/Career | Read-only Master Career Profile | `jobs:read` | **R0** |
| `POST` | `/api/v1/job-hunter/resume/build` | HUD / Android / API | Personal/Career | Generates Full-Stack & Freelance ATS Resume PDFs | `jobs:draft` | **R1** |
| `POST` | `/api/v1/job-hunter/resume/tailor` | HUD / Android / API | Personal/Career | Generates Role-Tailored Resume PDF & Cover Note | `jobs:draft` | **R1** |
| `GET` | `/api/v1/job-hunter/scout` | HUD / Android / API | External/Career | External HTTP Job Feed Read & Local Cache/Briefing | `jobs:read` | **R0** |
| `GET` | `/api/v1/jobs` | HUD / Android / API | Personal/AI | Read-only Recent Execution Jobs Listing | `jobs:read` | **R0** |
| `POST` | `/api/v1/jobs` | HUD / Android / API | Personal/AI | Submits Idempotent Sync/Async AI Capability Execution Job | `jobs:write` | **R1** |
| `GET` | `/api/v1/jobs/{job_id}` | HUD / Android / API | Personal/AI | Read-only Normalized Job Status & Result | `jobs:read` | **R0** |
| `POST` | `/api/v1/jobs/{job_id}/cancel` | HUD / Android / API | Personal/AI | Best-Effort Cancellation of Non-Terminal Execution Job | `jobs:write` | **R1** |
| `GET` | `/api/v1/memory/` | HUD / Android / API | Personal | Read-only | `memory:read` | **R0** |
| `POST` | `/api/v1/memory/` | HUD / Android / API | Personal | DB + Vector Write | `memory:write` | **R1** |
| `GET` | `/api/v1/memory/profile` | HUD / Android / API | Personal | Read-only | `memory:read` | **R0** |
| `POST` | `/api/v1/memory/search` | HUD / Android / API | Personal | Read-only | `memory:read` | **R0** |
| `DELETE` | `/api/v1/memory/{memory_id}` | HUD / Android / API | Personal | DB + Vector Delete | `memory:delete` | **R2** |
| `GET` | `/api/v1/models/` | HUD / Android / API | System | Read-only | `models:read` | **R0** |
| `POST` | `/api/v1/models/select` | HUD / Android / API | System | Runtime State Change | `models:write` | **R1** |
| `GET` | `/api/v1/organizer/alarms` | HUD / Android / API | Personal | Read-only | `organizer:read` | **R0** |
| `POST` | `/api/v1/organizer/alarms` | HUD / Android / API | Personal | DB Write | `organizer:write` | **R1** |
| `DELETE` | `/api/v1/organizer/alarms/{alarm_id}` | HUD / Android / API | Personal | DB Delete | `organizer:write` | **R1** |
| `GET` | `/api/v1/organizer/ideas` | HUD / Android / API | Personal | Read-only | `organizer:read` | **R0** |
| `POST` | `/api/v1/organizer/ideas` | HUD / Android / API | Personal | DB Write + LLM | `organizer:write` | **R1** |
| `GET` | `/api/v1/organizer/learn` | HUD / Android / API | Personal | Read-only | `organizer:read` | **R0** |
| `POST` | `/api/v1/organizer/learn` | HUD / Android / API | Personal | DB Write + LLM | `organizer:write` | **R1** |
| `GET` | `/api/v1/organizer/news` | HUD / Android / API | Public | External HTTP Read | `news:read` | **R0** |
| `GET` | `/api/v1/organizer/night-tasks` | HUD / Android / API | Personal | Read-only | `organizer:read` | **R0** |
| `POST` | `/api/v1/organizer/night-tasks` | HUD / Android / API | Personal | Background Task Queue | `organizer:write` | **R1** |
| `POST` | `/api/v1/organizer/night-tasks/run-all` | HUD / Android / API | Personal | Background Execution | `organizer:write` | **R2** |
| `GET` | `/api/v1/organizer/notifications` | HUD / Android / API | Personal | Pops In-Memory Queue | `organizer:read` | **R0** |
| `GET` | `/api/v1/organizer/schedule` | HUD / Android / API | Personal | Read-only | `organizer:read` | **R0** |
| `POST` | `/api/v1/organizer/schedule` | HUD / Android / API | Personal | DB Write | `organizer:write` | **R1** |
| `POST` | `/api/v1/organizer/schedule/complete/{query_or_id}` | HUD / Android / API | Personal | DB Write | `organizer:write` | **R1** |
| `POST` | `/api/v1/phone/action` | HUD / API | Personal/Device | Remote Phone Control | `phone:control` | **R2** |
| `GET` | `/api/v1/phone/agent.py` | Setup / Termux | System | Serves Agent Script | `phone:read` | **R1** |
| `GET` | `/api/v1/phone/ask` | Phone Voice Shortcut | Personal | Agent Execution | `agent:chat` | **R2** |
| `POST` | `/api/v1/phone/ask` | Phone Voice Shortcut | Personal | Agent Execution | `agent:chat` | **R2** |
| `GET` | `/api/v1/phone/poll` | Termux Phone Agent | Device | Dequeues Phone Command | `phone:bridge` | **R2** |
| `POST` | `/api/v1/phone/result` | Termux Phone Agent | Device | Records Command Result | `phone:bridge` | **R1** |
| `GET` | `/api/v1/phone/status` | HUD / Android / API | System | Read-only | `phone:read` | **R0** |
| `GET` | `/api/v1/providers` | HUD / Android / API | System | Read-only Live AI Provider Availability & Models (Zero Secrets) | `providers:read` | **R0** |
| `GET` | `/api/v1/stock-studio/analyze/{ticker}` | HUD / Android / API | External/Market | External HTTP Read + Optional Local Chart PNG | `trader:read` | **R0** |
| `GET` | `/api/v1/stock-studio/chart/{filename}` | HUD / Android / API | Local/Media | Serves Generated Stock Chart PNG | `trader:read` | **R0** |
| `GET` | `/api/v1/stock-studio/dashboard` | HUD / Android / API | External/Market | External HTTP Read + Technical Analysis | `trader:read` | **R0** |
| `GET` | `/api/v1/stock-studio/learning/lesson/{topic}` | HUD / Android / API | Public/Education | Read-only Stock Lesson or Glossary Term | `trader:read` | **R0** |
| `GET` | `/api/v1/stock-studio/learning/lessons` | HUD / Android / API | Public/Education | Read-only Stock Curriculum Index | `trader:read` | **R0** |
| `GET` | `/api/v1/stock-studio/learning/pdf/{doc_type}` | HUD / Android / API | Public/Education | Generates/Serves Stock Learning or Paper Trading PDF | `trader:read` | **R0** |
| `POST` | `/api/v1/stock-studio/paper/order` | HUD / Android / API | Personal/Simulated | Records Simulated Virtual Paper Trade in Local Ledger | `trader:paper` | **R1** |
| `GET` | `/api/v1/stock-studio/paper/pick/{ticker}` | HUD / Android / API | External/Market | External HTTP Read + 100-Point Paper Trade Evaluation | `trader:read` | **R0** |
| `GET` | `/api/v1/stock-studio/paper/status` | HUD / Android / API | Personal/Simulated | Read-only Simulated Paper Portfolio & Scorecard | `trader:read` | **R0** |
| `GET` | `/api/v1/stock-studio/preferences` | HUD / Android / API | Personal/Market | Read-only Stock Studio Watchlist & Display Preferences | `trader:read` | **R0** |
| `POST` | `/api/v1/stock-studio/preferences` | HUD / Android / API | Personal/Market | Updates Local Stock Studio Preferences | `trader:write` | **R1** |
| `POST` | `/api/v1/telegram/config` | Admin Only | Credentials/Secret | Modifies Bot Config/Daemon | `telegram:admin` | **R3** |
| `POST` | `/api/v1/telegram/notify` | Trusted API Only | Personal/External | Sends External Message | `telegram:send` | **R2** |
| `GET` | `/api/v1/telegram/status` | HUD / API | System | Read-only | `telegram:read` | **R0** |
| `GET` | `/api/v1/trader/analyze/{ticker}` | HUD / Android / API | External/Market | External HTTP Read | `trader:read` | **R0** |
| `GET` | `/api/v1/trader/clock` | HUD / Android / API | Public | Read-only | `trader:read` | **R0** |
| `GET` | `/api/v1/trader/copycat` | HUD / Android / API | External/Market | External HTTP Read | `trader:read` | **R0** |
| `GET` | `/api/v1/trader/discover` | HUD / Android / API | External/Market | External HTTP Read | `trader:read` | **R0** |
| `GET` | `/api/v1/trader/pelosi` | HUD / Android / API | External/Market | External HTTP Read | `trader:read` | **R0** |
| `POST` | `/api/v1/trader/size` | HUD / Android / API | External/Market | Local Calculation/Proposal | `trader:read` | **R0** |
| `POST` | `/api/v1/voice/listen` | HUD / API | Personal/Audio | Microphone Capture | `voice:listen` | **R2** |
| `POST` | `/api/v1/voice/speak` | HUD / API | Personal | Local Audio Playback | `voice:speak` | **R1** |
| `GET` | `/api/v1/voice/status` | HUD / API | System | Read-only | `voice:read` | **R0** |
| `GET` | `/api/v2/capabilities` | HUD / Android / Planner | System | Read-only Capability Catalog & Progressive Discovery | `capabilities:read` | **R0** |
| `GET` | `/api/v2/capabilities/approvals` | HUD / Android / API | System | Read-only Capability Approval Queue | `capabilities:read` | **R0** |
| `POST` | `/api/v2/capabilities/approvals/{approval_id}/decide` | User / HUD / Android | System | Approves or Rejects Exact-Content Bound Action | `capabilities:approve` | **R2** |
| `POST` | `/api/v2/capabilities/invoke` | Orchestrator / HUD / API | Personal/System | Policy-Gated & Broker-Isolated Capability Execution | `capabilities:invoke` | **R2** |
| `POST` | `/api/v2/capabilities/register` | Admin / HUD / API | System | Registers Typed Capability Manifest in Catalog | `capabilities:admin` | **R2** |
| `POST` | `/api/v2/capabilities/{capability_id}/toggle` | Admin / HUD / API | System | Enables, Disables, or Revokes Capability | `capabilities:admin` | **R2** |
| `GET` | `/api/v2/computer-use/projects` | Android / HUD / API | System | Read-only Approved Projects | `computer_use:read` | **R0** |
| `GET` | `/api/v2/computer-use/status` | Android / HUD / API | System | Read-only Feature Flag Status | `computer_use:read` | **R0** |
| `POST` | `/api/v2/computer-use/workflows/project-health` | Android / HUD / API | System/Project | Runs Approved Project Health Workflow | `computer_use:project` | **R1** |
| `GET` | `/api/v2/devices` | Android / HUD / API | System | Read-only (Sanitized) | `devices:read` | **R0** |
| `POST` | `/api/v2/devices/pair` | Android / Windows Agent | Credentials/Secret | Creates Device Identity | `devices:pair` | **R2** |
| `POST` | `/api/v2/devices/pairing-challenge` | Admin / HUD / Android | Credentials/Secret | Issues One-Time Expiring Pairing Challenge | `devices:pair` | **R2** |
| `POST` | `/api/v2/devices/{device_id}/revoke` | Android / HUD / API | System | Revokes Device Access | `devices:revoke` | **R2** |
| `POST` | `/api/v2/devices/{device_id}/rotate` | Android / HUD / API | Credentials/Secret | Rotates Device Signing Secret Immediately | `devices:rotate` | **R2** |
| `POST` | `/api/v2/emergency-stop` | Android / HUD / API | System | Global Kill Switch | `safety:emergency_stop` | **R1** |
| `POST` | `/api/v2/emergency-stop/reset` | Android / HUD / API | System | Clears Emergency Stop | `safety:emergency_stop` | **R2** |
| `GET` | `/api/v2/integrations` | Android / HUD / API | System | Read-only Integration & Kill-Switch Status | `integrations:read` | **R0** |
| `POST` | `/api/v2/integrations/{integration_id}/toggle` | Android / HUD / API | System | Toggles Per-Integration Kill Switch (Audited) | `integrations:admin` | **R2** |
| `GET` | `/api/v2/jobs/applications` | User / HUD / API | Personal/Career | Read-only Job Matches, Scores & Application Tracker | `jobs:read` | **R0** |
| `GET` | `/api/v2/jobs/profile` | User / HUD / API | Personal/Career | Read-only Verified Career Profile | `jobs:read` | **R0** |
| `PUT` | `/api/v2/jobs/profile` | User / HUD / API | Personal/Career | Saves Verified Career Profile Facts (Zero Fabrication) | `jobs:profile` | **R1** |
| `POST` | `/api/v2/mcp/discover` | Admin / HUD / API | External/MCP | Connects Allowlisted MCP Server & Quarantines Discovered Tools | `mcp:discover` | **R2** |
| `POST` | `/api/v2/mcp/rpc` | Scoped MCP Client | Personal/System | Policy-Gated JSON-RPC 2.0 MCP Server Bridge | `mcp:rpc` | **R2** |
| `POST` | `/api/v2/mcp/servers` | Android / HUD / API | System | Registers Allowlisted External MCP Server | `mcp:admin` | **R2** |
| `POST` | `/api/v2/mcp/servers/{server_id}/invoke` | Android / HUD / API | Personal/External | Invokes Allowlisted External MCP Tool (Audited) | `mcp:invoke` | **R2** |
| `GET` | `/api/v2/memory` | Android / HUD / API | Personal | Read-only Memory Inspection | `memory:read` | **R0** |
| `POST` | `/api/v2/memory` | Android / HUD / API | Personal | Typed Memory Write + Provenance | `memory:write` | **R1** |
| `GET` | `/api/v2/memory/conflicts` | Android / HUD / API | Personal | Read-only Uncertain/Conflict Queue | `memory:read` | **R0** |
| `GET` | `/api/v2/memory/export` | Android / HUD / API | Personal | Exports Durable Memories (JSON) | `memory:read` | **R0** |
| `POST` | `/api/v2/memory/index-project` | Android / HUD / API | Workspace/Project | Indexes Approved Project Docs into Memory v2 | `memory:write` | **R1** |
| `POST` | `/api/v2/memory/search` | Android / HUD / API | Personal | Read-only Hybrid Retrieval | `memory:read` | **R0** |
| `DELETE` | `/api/v2/memory/{memory_id}` | Android / HUD / API | Personal | Permanent Memory Deletion | `memory:delete` | **R2** |
| `PATCH` | `/api/v2/memory/{memory_id}` | Android / HUD / API | Personal | Corrects/Verifies Memory Record | `memory:write` | **R1** |
| `GET` | `/api/v2/models/registry` | Android / HUD / API | System | Read-only Model Registry & Availability | `models:read` | **R0** |
| `POST` | `/api/v2/models/route` | Android / HUD / API | Personal/System | Policy-Aware Model Routing & Trace Recording | `models:invoke` | **R1** |
| `GET` | `/api/v2/models/traces` | Android / HUD / API | System | Read-only Sanitized Model Routing Traces | `models:read` | **R0** |
| `GET` | `/api/v2/oauth/callback/{provider}` | OAuth Redirect | Credentials/Secret | Validates State/PKCE & Encrypts Provider Token into Vault | `oauth:callback` | **R2** |
| `GET` | `/api/v2/oauth/providers` | HUD / Android / Admin | System | Read-only Connected OAuth Providers & Scope Explanations | `oauth:read` | **R0** |
| `POST` | `/api/v2/oauth/{provider}/disconnect` | User / HUD / Admin | Credentials/Secret | Revokes Local Vault Handle & Provider Token | `oauth:disconnect` | **R2** |
| `POST` | `/api/v2/oauth/{provider}/start` | User / HUD / Admin | Credentials/OAuth | Starts RFC 9700/8252 OAuth 2.0 PKCE + State Flow | `oauth:connect` | **R2** |
| `POST` | `/api/v2/observation/session` | Android / HUD / API | Personal/Screen | Starts Consented Screen Session | `screen:observe` | **R2** |
| `POST` | `/api/v2/observation/session/{session_id}/stop` | Android / HUD / API | System | Stops Screen Observation | `screen:observe` | **R0** |
| `GET` | `/api/v2/ops/crashes` | Android / HUD / Ops | System | Read-only Sanitized Crash Reports | `ops:read` | **R0** |
| `POST` | `/api/v2/ops/crashes` | Backend / Windows Agent / Android / HUD | System | Records Secret-Redacted Crash Report | `ops:write` | **R1** |
| `GET` | `/api/v2/ops/diagnostics` | Android / HUD / Ops | System | Read-only Zero-Secret Production Diagnostics Bundle | `ops:read` | **R0** |
| `GET` | `/api/v2/ops/migrations` | Android / HUD / Ops | System | Read-only Applied Versioned Schema Migrations | `ops:read` | **R0** |
| `POST` | `/api/v2/proactive/evaluate` | Android / HUD / Scheduler | Personal | Generates Grounded Proposal-Only Suggestions | `proactive:evaluate` | **R0** |
| `GET` | `/api/v2/proactive/preferences` | Android / HUD / API | Personal | Read-only Proactive Preferences & Quiet Hours | `proactive:read` | **R0** |
| `PUT` | `/api/v2/proactive/preferences` | Android / HUD / API | Personal | Updates Opt-In & Quiet Hours Preferences (Audited) | `proactive:write` | **R1** |
| `GET` | `/api/v2/proactive/suggestions` | Android / HUD / API | Personal | Read-only Proactive Suggestions Queue | `proactive:read` | **R0** |
| `POST` | `/api/v2/proactive/suggestions/{suggestion_id}/respond` | Android / HUD / API | Personal | Acknowledges, Snoozes, or Dismisses Suggestion | `proactive:write` | **R1** |
| `POST` | `/api/v2/remote-session` | Android Companion | System | Returns Manual Remote Handoff | `remote:handoff` | **R1** |
| `POST` | `/api/v2/skills/approve` | User / HUD / API | External/Code | Promotes Checksum-Verified Skill into Managed Store | `skills:approve` | **R2** |
| `POST` | `/api/v2/skills/quarantine` | HUD / API | External/Code | Statically Inspects & Quarantines GitHub/Local Skill (No Exec) | `skills:import` | **R1** |
| `POST` | `/api/v2/skills/{skill_id}/rollback` | User / HUD / API | System | Rolls Back Skill to Pinned Approved Version | `skills:admin` | **R2** |
| `GET` | `/api/v2/specialists/content-studio/drafts` | Android / HUD / API | Personal/Creative | Read-only Content Studio Drafts List | `specialists:read` | **R0** |
| `POST` | `/api/v2/specialists/content-studio/drafts` | Android / HUD / API | Personal/Creative | Generates Consent & Copyright-Checked Reel Draft | `specialists:content` | **R1** |
| `POST` | `/api/v2/specialists/india-paper/orders` | Android / HUD / API | Personal/Simulated | Records Risk-Checked Paper-Only NSE/BSE Order | `specialists:paper_trade` | **R1** |
| `GET` | `/api/v2/specialists/india-paper/portfolio` | Android / HUD / API | Personal/Simulated | Read-only Simulated INR Paper Portfolio | `specialists:read` | **R0** |
| `GET` | `/api/v2/specialists/status` | Android / HUD / API | System | Read-only Specialist Feature Flag Status | `specialists:read` | **R0** |
| `POST` | `/api/v2/tasks` | Android / HUD / API | Personal/System | Plans & Runs Policy-Checked Task | `tasks:create` | **R2** |
| `GET` | `/api/v2/tasks/{task_id}` | Android / HUD / API | Personal/System | Read-only Timeline & Audit | `tasks:read` | **R0** |
| `POST` | `/api/v2/tasks/{task_id}/approve` | Android / HUD / API | System | Approves/Denies Bound Action | `tasks:approve` | **R2** |
| `POST` | `/api/v2/tasks/{task_id}/cancel` | Android / HUD / API | System | Cancels Active & Queued Steps | `tasks:cancel` | **R1** |
| `GET` | `/api/v2/tools` | Android / HUD / API | System | Read-only Tool Metadata | `tools:read` | **R0** |
| `GET` | `/api/v2/vault/references` | Admin / HUD / API | System | Read-only Credential Metadata (Zero Plaintext Secrets) | `vault:read` | **R0** |
| `POST` | `/api/v2/vault/store` | Admin / HUD / API | Credentials/Secret | Encrypts & Stores Provider Credential in Vault | `vault:write` | **R2** |
| `POST` | `/api/v2/vault/{handle}/revoke` | Admin / HUD / API | Credentials/Secret | Revokes & Wipes Encrypted Vault Credential | `vault:revoke` | **R2** |
| `POST` | `/api/v2/voice/interrupt` | Android / HUD / API | System | Barge-In Cancels Active/Queued TTS | `voice:control` | **R0** |
| `POST` | `/api/v2/voice/multimodal/propose` | Android / HUD / API | Personal/Screen | Consented Screen Understanding -> Dry-Run/Guide Proposal | `screen:observe` | **R2** |
| `POST` | `/api/v2/voice/normalize` | Android / HUD / API | Personal | Normalizes Telugu-English & Builds Spoken Confirmation | `voice:read` | **R0** |
| `POST` | `/api/v2/voice/session` | Android / HUD / API | Personal/Audio | Configures Consented Push-to-Talk / Text Fallback | `voice:session` | **R2** |
| `GET` | `/api/v2/voice/status` | Android / HUD / API | System | Read-only Voice Session & Latency Status | `voice:read` | **R0** |
| `POST` | `/api/v2/whatsapp/opt-in` | User / HUD / Admin | Personal/Comms | Records Explicit WhatsApp Business Contact Opt-In | `whatsapp:admin` | **R2** |
| `GET` | `/api/v2/workflows` | HUD / Android / API | Personal | Read-only Durable Workflow Runs List | `workflows:read` | **R0** |
| `POST` | `/api/v2/workflows/content` | HUD / Android / API | Personal/Creative | Runs Durable Content Pipeline & Creates Approval Request | `workflows:create` | **R1** |
| `POST` | `/api/v2/workflows/weekly` | User / HUD / Android | Personal/Creative | Plans 1-7 Day Weekly Social Content Calendar (Approval-Gated) | `workflows:create` | **R1** |
| `GET` | `/api/v2/workflows/{workflow_id}` | HUD / Android / API | Personal | Read-only Durable Workflow State & Artifacts | `workflows:read` | **R0** |
| `POST` | `/api/v2/workflows/{workflow_id}/cancel` | User / HUD / Android | System | Cancels Pending Durable Workflow | `workflows:cancel` | **R1** |
| `POST` | `/api/v2/workflows/{workflow_id}/publish` | User / HUD / Android | Personal/External | Approves Exact Content Hash & Idempotently Publishes | `workflows:publish` | **R2** |
| `GET` | `/ui` | Public / Local HUD | Public | Serves Local Visual Control Center HTML | `ui:read` | **R0** |

## 2. Registered Agent Tools Matrix

| Tool Name | Data Sensitivity | Side Effects | Permission Scope | Target Risk |
|---|---|---|---|---|
| `add_schedule_item` | Personal | DB Write | `organizer:write` | **R1** |
| `adjust_volume` | System | Adjusts Audio Volume Relatively by Delta Percent | `system:settings` | **R1** |
| `analyze_news_and_market_impact` | Public/Market | External HTTP + LLM | `news:read` | **R0** |
| `analyze_stock` | External/Market | External HTTP Read | `trader:read` | **R0** |
| `build_test_and_deploy_code` | Workspace/Code | Writes Files, Installs Packages, Executes Code | `devpilot:execute` | **R3** |
| `calendar_create_event` | Personal/Calendar | Approval-Gated Google Calendar Event Creation | `calendar:write` | **R2** |
| `calendar_list_events` | Personal/Calendar | Read-only Google Calendar Upcoming Events via Vault | `calendar:read` | **R0** |
| `call_or_message_on_phone` | Personal/Comms | Places Call or Sends SMS/Message | `phone:comms` | **R3** |
| `capture_screen` | Personal/Screen | Captures & Saves Screenshot | `screen:capture` | **R2** |
| `check_unread_emails` | Personal/Email | IMAP Read-only | `email:read` | **R2** |
| `close_application` | System | Terminates Process | `apps:close` | **R2** |
| `close_browser_tab` | Personal/Browser | Closes Single Matching Chrome/Edge Tab via UIA | `browser:control` | **R2** |
| `complete_schedule_item` | Personal | DB Write | `organizer:write` | **R1** |
| `computer_use_click_target` | System/Desktop | Clicks Verified Accessible/Validated Target | `computer_use:input` | **R2** |
| `computer_use_scroll` | System/Desktop | Scrolls Freshly Observed Active Desktop View | `computer_use:input` | **R2** |
| `computer_use_type_text` | System/Desktop | Types Bounded Text into Verified Accessible Target | `computer_use:input` | **R2** |
| `confirm_and_install_skill` | Local/Skills | Explicitly Confirmed SHA-Pinned Skill Install & Enable | `skills:approve` | **R2** |
| `connector_confirm_action` | External/Connectors | Executes Explicitly Confirmed Hash-Bound Connector Write Action | `connectors:approve` | **R2** |
| `control_android_phone` | Personal/Device | Remote Android Action | `phone:control` | **R2** |
| `copycat_superinvestor_13f` | External/Market | SEC EDGAR Read | `trader:read` | **R0** |
| `create_project_task` | Personal/Tasks | Persists Cross-Session Project Task in SQLite | `tasks:write` | **R1** |
| `delete_alarm` | Personal | DB Delete | `organizer:write` | **R1** |
| `deploy_workspace_to_cloud` | Workspace/Git | Git Commit & Push to Remote/HF | `devpilot:deploy` | **R3** |
| `diagnose_laptop_performance` | System | Read-only CPU/RAM/Disk & Top Process Diagnostics | `system:read` | **R0** |
| `discover_top_stocks` | External/Market | External HTTP Read | `trader:read` | **R0** |
| `download_file` | Personal/Files | Bounded Base64 File Download with SHA-256 | `files:read` | **R2** |
| `execute_stock_trade` | Personal/Financial | Trade Execution (Must Gate/Disable) | `trader:execute` | **R3** |
| `fill_web_form` | External | Approval-Gated Non-Sensitive Demo Form Submission | `browser:form` | **R2** |
| `find_large_files` | Personal/Files | Read-only Largest-Files Scan within Approved Roots | `files:read` | **R0** |
| `get_clipboard_text` | Personal/Clipboard | Reads Redacted Text from Clipboard | `clipboard:read` | **R2** |
| `get_daily_briefing` | Personal | Aggregates Weather/Email/News/System | `briefing:read` | **R0** |
| `get_health_status` | Personal | Read-only | `wellness:read` | **R0** |
| `get_inbox_summary` | Personal/Email | IMAP Read + Optional LLM | `email:read` | **R2** |
| `get_latest_news` | Public | External HTTP Read | `news:read` | **R0** |
| `get_network_status` | System/Network | Read-only Wi-Fi, IPv4 & Tailscale Status | `system:read` | **R0** |
| `get_night_shift_reports` | Personal | Read-only | `organizer:read` | **R0** |
| `get_open_browser_tabs` | Personal/Browser | Read-only Redacted Chrome/Edge UIA Tab Listing | `browser:read` | **R0** |
| `get_phone_status` | Device | Read-only | `phone:read` | **R0** |
| `get_portfolio_summary` | Personal/Financial | Read-only | `trader:read` | **R0** |
| `get_system_status` | System | Read-only | `system:read` | **R0** |
| `get_today_schedule` | Personal | Read-only | `organizer:read` | **R0** |
| `get_user_profile` | Personal | Read-only | `memory:read` | **R0** |
| `git_project_diff` | Workspace/Git | Read-only Secret-Redacted Unified Git Diff | `project:read` | **R0** |
| `git_project_status` | Workspace/Git | Read-only Local Git Branch & Modified Files Check | `project:read` | **R0** |
| `github_account_status` | External/GitHub | Read-only Connected GitHub Profile & Scope Check via Vault | `github:read` | **R0** |
| `github_confirm_action` | External/GitHub | Executes Explicitly Confirmed Hash-Bound GitHub Write Action | `github:approve` | **R2** |
| `github_create_repository` | External/GitHub | Approval-Gated GitHub Repository Creation via Official REST API | `github:write` | **R2** |
| `github_discover_repo_skills` | External/GitHub | Read-only Static Discovery of SKILL.md Files in a GitHub Repo | `github:read` | **R0** |
| `github_get_repository` | External/GitHub | Read-only GitHub Repository Metadata via Official REST API | `github:read` | **R0** |
| `github_list_issues` | External/GitHub | Read-only GitHub Repository Issues Listing | `github:read` | **R0** |
| `github_list_pull_requests` | External/GitHub | Read-only GitHub Repository Pull Requests Listing | `github:read` | **R0** |
| `github_list_repositories` | External/GitHub | Read-only Connected GitHub Repository Listing & Empty/Single-File Scan | `github:read` | **R0** |
| `github_push_local_folder` | External/GitHub | Approval-Gated Secret-Filtered Local Folder Push to GitHub via REST API | `github:write` | **R2** |
| `github_search_skill_repos` | External/GitHub | Read-only GitHub Repository Search for Agent Skills | `github:read` | **R0** |
| `gmail_create_draft` | Personal/Email | Creates Private Unsent Gmail Draft | `gmail:draft` | **R1** |
| `gmail_search_messages` | Personal/Email | Read-only Gmail OAuth Message Search via Vault | `gmail:read` | **R0** |
| `gmail_send_message` | Personal/Email | Approval-Gated Gmail OAuth Outbound Email Send | `gmail:send` | **R2** |
| `grep_in_files` | Personal/Files | Read-only Regex/Text Search within Approved Roots (Skips Secrets) | `files:read` | **R0** |
| `inspect_web_page` | External | Read-only Domain-Checked Page Inspection & Prompt-Injection Scan | `browser:read` | **R0** |
| `instagram_get_account` | Personal/Social | Read-only Instagram Business Account Metadata via Vault | `instagram:read` | **R0** |
| `instagram_publish_media` | Personal/Social | Approval-Gated Instagram Media Publishing | `instagram:write` | **R2** |
| `job_analyze_my_fit` | Personal/Career | Read-only Candidate Readiness & Positioning Analysis | `jobs:read` | **R0** |
| `job_build_or_tailor_resume` | Personal/Career | Generates Local ATS Resume Markdown/PDF & Tailored Cover Note | `jobs:draft` | **R1** |
| `job_prepare_for_role` | Personal/Career | Read-only Role-Specific Interview Prep & Pitch Generation | `jobs:read` | **R0** |
| `job_scout_remote_and_freelance` | External/Career | External HTTP Job Feed Read & Local Morning Briefing Generation | `jobs:read` | **R0** |
| `jobs_draft_application` | Personal/Career | Drafts Verified-Facts-Only Cover Note in Local Tracker | `jobs:draft` | **R1** |
| `jobs_record_submission` | Personal/Career | Approval-Gated Job Application Submission Recording | `jobs:apply` | **R2** |
| `jobs_search_matches` | Personal/Career | Read-only Permitted Public Job Feed Search & Explainable Scoring | `jobs:read` | **R0** |
| `learn_topic_with_buddy` | Personal | DB Write + LLM | `organizer:write` | **R1** |
| `linkedin_get_profile` | Personal/Social | Read-only LinkedIn Profile Metadata via Vault | `linkedin:read` | **R0** |
| `linkedin_personal_compose` | Personal/Social | Opens Pre-Filled Personal LinkedIn Browser Composer + Clipboard Copy (User Posts) | `linkedin:personal` | **R1** |
| `linkedin_publish_post` | Personal/Social | Approval-Gated LinkedIn Post Publishing | `linkedin:write` | **R2** |
| `list_alarms` | Personal | Read-only | `organizer:read` | **R0** |
| `list_directory` | Personal/Files | Read-only Approved Directory Listing | `files:read` | **R0** |
| `list_ideas` | Personal | Read-only | `organizer:read` | **R0** |
| `list_open_windows` | Personal/Desktop | Read-only Redacted Visible Window List | `apps:read` | **R0** |
| `list_project_tasks` | Personal/Tasks | Read-only Persistent Project Tasks Listing | `tasks:read` | **R0** |
| `list_running_applications` | System | Read-only | `apps:read` | **R0** |
| `list_skills_status` | Local/Skills | Read-only List of Installed & Pending Quarantined Skills | `skills:read` | **R0** |
| `lock_laptop` | System | Locks Desktop Session | `system:lock` | **R2** |
| `manage_personal_contact` | Personal/Contacts | Local JSON Personal Contact Nickname Mapping (No Cloud Upload) | `contacts:write` | **R1** |
| `manage_window` | System/Desktop | Minimizes, Maximizes, Restores, or Snaps Window | `apps:window` | **R1** |
| `mcp_connect_server` | External/MCP | SSRF-Protected MCP Server Connection & Tool Discovery | `mcp:connect` | **R2** |
| `mcp_list_servers_and_tools` | System/MCP | Read-only MCP Bridge & Connected Server Status | `mcp:read` | **R0** |
| `media_control` | System | Sends Media Key | `system:settings` | **R1** |
| `obscura_browser_status` | System/Browser | Read-only Local Obscura Rust Headless Browser Status | `browser:read` | **R0** |
| `observe_desktop_state` | Personal/Screen | On-Demand Redacted Desktop Observation | `computer_use:observe` | **R0** |
| `open_application` | System | Launches Desktop App | `apps:open` | **R1** |
| `open_approved_project` | Workspace/Project | Verifies/Opens Approved Project Directory | `computer_use:project` | **R1** |
| `open_folder` | Personal/Files | Opens Explorer Window | `files:open` | **R1** |
| `open_url` | External | Opens Domain-Checked Browser Tab | `browser:open` | **R1** |
| `patch_file_content` | Personal/Files | Surgical Search-and-Replace Edit within Approved Roots with Diff Preview | `files:write` | **R2** |
| `play_youtube_video` | External | HTTP Search + Opens Browser | `browser:open` | **R1** |
| `press_hotkey` | System | Injects Keyboard Input | `desktop:input` | **R2** |
| `quarantine_github_skill` | External/Skills | Static Fetch & Security Scan into Isolated Quarantine (Zero Execution) | `skills:import` | **R1** |
| `queue_night_shift_task` | Personal | Queues Background LLM Job | `organizer:write` | **R1** |
| `read_document` | Personal/Files | Read-only PDF/DOCX/XLSX/CSV Document Extraction within Approved Roots | `files:read` | **R2** |
| `read_file_content` | Personal/Files | Reads File Content (Must Scope Roots) | `files:read` | **R2** |
| `recall_memory` | Personal | Read-only | `memory:read` | **R0** |
| `reject_quarantined_skill` | Local/Skills | Removes Uninstalled Quarantined Skill Import | `skills:admin` | **R1** |
| `remember_fact` | Personal | DB + ChromaDB Write | `memory:write` | **R1** |
| `research_web` | External | Read-only In-Chat Web Search & Prompt-Injection Scan | `browser:read` | **R0** |
| `run_command` | System/Secrets | PowerShell Execution (Replace w/ Allowlist) | `shell:execute` | **R3** |
| `run_project_check` | Workspace/Code | Allowlisted Local Build/Typecheck/Test Verification (No Arbitrary Shell) | `project:verify` | **R1** |
| `save_and_organize_idea` | Personal | DB Write + LLM | `organizer:write` | **R1** |
| `search_files` | Personal/Files | Filesystem Walk (Must Scope Roots) | `files:read` | **R0** |
| `search_web` | External | Opens Browser Search | `browser:open` | **R1** |
| `set_alarm` | Personal | DB Write | `organizer:write` | **R1** |
| `set_clipboard_text` | Personal/Clipboard | Copies Bounded UTF-8 Text to Clipboard | `clipboard:write` | **R1** |
| `set_screen_brightness` | System | Changes Display Brightness | `system:settings` | **R1** |
| `set_system_volume` | System | Changes Audio Volume | `system:settings` | **R1** |
| `size_and_risk_check_portfolio` | External/Market | Proposal Calculation | `trader:read` | **R0** |
| `sleep_laptop` | System | Confirmation-Gated Laptop Sleep (No Force Power-Off) | `system:power` | **R2** |
| `speak_aloud` | Personal | Local TTS Audio Output | `voice:speak` | **R1** |
| `stock_analyze_with_chart` | External/Market | External HTTP Read + Technical Analysis & Local Chart PNG | `trader:read` | **R0** |
| `stock_customize_view` | Personal/Market | Updates Local Stock Studio Watchlist & Display Preferences | `trader:write` | **R1** |
| `stock_customized_dashboard` | External/Market | External HTTP Read + Customized Watchlist Technical Analysis | `trader:read` | **R0** |
| `stock_learn_lesson` | Public/Education | Read-only Stock Lesson Lookup & Optional Learning PDF Generation | `trader:read` | **R0** |
| `stock_paper_trade` | Personal/Simulated | Simulated Virtual Paper Trading Status, Grading & Local Ledger Orders | `trader:paper` | **R1** |
| `switch_browser_tab` | Personal/Browser | Switches Chrome/Edge to Matching Tab via UIA | `browser:control` | **R1** |
| `switch_to_window` | System/Desktop | Restores & Focuses Visible Window | `apps:focus` | **R1** |
| `track_congress_pelosi_trades` | External/Market | House Clerk Read | `trader:read` | **R0** |
| `update_project_task` | Personal/Tasks | Updates Persistent Project Task Status/Note in SQLite | `tasks:write` | **R1** |
| `upload_file` | Personal/Files | Bounded Non-Executable File Upload within Approved Roots | `files:write` | **R2** |
| `vercel_account_status` | External/Vercel | Read-only Connected Vercel Account Verification via Vault | `vercel:read` | **R0** |
| `vercel_confirm_action` | External/Vercel | Executes Explicitly Confirmed Hash-Bound Vercel Write/Deploy Action | `vercel:approve` | **R2** |
| `vercel_create_project` | External/Vercel | Approval-Gated Vercel Project Creation & GitHub Repo Linking | `vercel:write` | **R2** |
| `vercel_get_deployment_logs` | External/Vercel | Read-only Secret-Redacted Vercel Deployment Error & Build Logs | `vercel:read` | **R0** |
| `vercel_list_deployments` | External/Vercel | Read-only Connected Vercel Deployments & URLs Listing | `vercel:read` | **R0** |
| `vercel_list_env_vars` | External/Vercel | Read-only Vercel Env Var Key Names (Never Secret Values) | `vercel:read` | **R0** |
| `vercel_list_projects` | External/Vercel | Read-only Connected Vercel Projects Listing | `vercel:read` | **R0** |
| `vercel_set_env_var` | External/Vercel | Approval-Gated Encrypted Vercel Env Var Update | `vercel:write` | **R2** |
| `vercel_trigger_deploy` | External/Vercel | Approval-Gated Vercel Production/Preview Deployment Trigger | `vercel:write` | **R2** |
| `verify_project_health` | System/Project | Localhost-Only HTTP Health Probe | `computer_use:health` | **R0** |
| `vidora_ask_video` | External/Media | Read-only Vidora Video Q&A | `vidora:read` | **R0** |
| `vidora_get_summary` | External/Media | Read-only Vidora Video Summary Fetch | `vidora:read` | **R0** |
| `vidora_submit_video` | External/Media | Submits Video URL to Vidora Summarizer | `vidora:write` | **R1** |
| `whatsapp_draft_message` | Personal/Comms | Prepares Opt-In Verified WhatsApp Business Draft | `whatsapp:draft` | **R1** |
| `whatsapp_personal_compose` | Personal/Comms | Opens Pre-Filled Personal WhatsApp Desktop/Web/Phone Composer (User Sends) | `whatsapp:personal` | **R1** |
| `whatsapp_send_message` | Personal/Comms | Approval-Gated WhatsApp Business Cloud Outbound Send | `whatsapp:send` | **R2** |
| `write_file_content` | Personal/Files | Writes Non-Sensitive Text File within Approved Roots with Diff Preview | `files:write` | **R2** |
| `write_or_edit_code_file` | Workspace/Code | Modifies Workspace Files | `devpilot:write` | **R2** |
