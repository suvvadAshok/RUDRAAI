#!/usr/bin/env python3
"""
RUDRA AI — Machine-Verified Endpoint & Tool Inventory Generator (Phase 0 / Ticket 02)
Introspects the live FastAPI app and ToolRegistry, maps every route and tool to its
caller, data sensitivity, side effects, permission scope, and target risk tier (R0-R3),
and writes `docs/inventory.md`.

Use `--check` in CI/tests to guarantee no unregistered endpoint or tool escapes review.
"""
from __future__ import annotations

import argparse
import contextlib
import io
import sys
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "apps" / "backend"
OUT_FILE = ROOT_DIR / "docs" / "inventory.md"

if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# Explicit endpoint classification: (METHOD, PATH) -> metadata
ENDPOINT_CLASSIFICATIONS: dict[tuple[str, str], dict[str, str]] = {
    ("GET", "/"): {"caller": "Public / Local", "data": "Public", "side_effects": "Read-only", "scope": "health:read", "risk": "R0"},
    ("GET", "/ui"): {"caller": "Public / Local HUD", "data": "Public", "side_effects": "Serves Local Visual Control Center HTML", "scope": "ui:read", "risk": "R0"},
    ("GET", "/api/v1/health"): {"caller": "Public / Monitor", "data": "System", "side_effects": "Read-only", "scope": "health:read", "risk": "R0"},
    ("GET", "/api/v1/health/"): {"caller": "Public / Monitor", "data": "System", "side_effects": "Read-only", "scope": "health:read", "risk": "R0"},
    ("GET", "/api/v1/models/"): {"caller": "HUD / Android / API", "data": "System", "side_effects": "Read-only", "scope": "models:read", "risk": "R0"},
    ("POST", "/api/v1/models/select"): {"caller": "HUD / Android / API", "data": "System", "side_effects": "Runtime State Change", "scope": "models:write", "risk": "R1"},
    # Unified AI Provider Architecture (Capabilities, Providers & Durable Async Jobs)
    ("GET", "/api/v1/capabilities"): {"caller": "HUD / Android / API", "data": "System", "side_effects": "Read-only AI Capability Catalog & Validated Settings Metadata", "scope": "providers:read", "risk": "R0"},
    ("GET", "/api/v1/providers"): {"caller": "HUD / Android / API", "data": "System", "side_effects": "Read-only Live AI Provider Availability & Models (Zero Secrets)", "scope": "providers:read", "risk": "R0"},
    ("POST", "/api/v1/jobs"): {"caller": "HUD / Android / API", "data": "Personal/AI", "side_effects": "Submits Idempotent Sync/Async AI Capability Execution Job", "scope": "jobs:write", "risk": "R1"},
    ("GET", "/api/v1/jobs"): {"caller": "HUD / Android / API", "data": "Personal/AI", "side_effects": "Read-only Recent Execution Jobs Listing", "scope": "jobs:read", "risk": "R0"},
    ("GET", "/api/v1/jobs/{job_id}"): {"caller": "HUD / Android / API", "data": "Personal/AI", "side_effects": "Read-only Normalized Job Status & Result", "scope": "jobs:read", "risk": "R0"},
    ("POST", "/api/v1/jobs/{job_id}/cancel"): {"caller": "HUD / Android / API", "data": "Personal/AI", "side_effects": "Best-Effort Cancellation of Non-Terminal Execution Job", "scope": "jobs:write", "risk": "R1"},
    ("POST", "/api/v1/chat/"): {"caller": "HUD / Android / API", "data": "Personal", "side_effects": "LLM Inference", "scope": "chat:invoke", "risk": "R0"},
    ("POST", "/api/v1/agent/chat"): {"caller": "HUD / Android / API", "data": "Personal", "side_effects": "LLM + Tool Orchestration", "scope": "agent:chat", "risk": "R2"},
    ("GET", "/api/v1/agent/conversations"): {"caller": "HUD / Android / API", "data": "Personal/Chat", "side_effects": "Read-only Saved Conversation History List", "scope": "agent:read", "risk": "R0"},
    ("GET", "/api/v1/agent/conversations/{conversation_id}"): {"caller": "HUD / Android / API", "data": "Personal/Chat", "side_effects": "Read-only Saved Conversation Message Thread", "scope": "agent:read", "risk": "R0"},
    ("PATCH", "/api/v1/agent/conversations/{conversation_id}"): {"caller": "HUD / Android / API", "data": "Personal/Chat", "side_effects": "Renames Saved Conversation or Toggles Pinned State", "scope": "agent:write", "risk": "R1"},
    ("GET", "/api/v1/agent/conversations/{conversation_id}/export"): {"caller": "HUD / Android / API", "data": "Personal/Chat", "side_effects": "Read-only Redacted Markdown/JSON Conversation Download", "scope": "agent:read", "risk": "R0"},
    ("DELETE", "/api/v1/agent/conversations/{conversation_id}"): {"caller": "HUD / API", "data": "Personal/Chat", "side_effects": "Deletes Saved Conversation & Messages", "scope": "agent:write", "risk": "R1"},
    ("GET", "/api/v1/agent/tools"): {"caller": "HUD / Android / API", "data": "System", "side_effects": "Read-only", "scope": "tools:read", "risk": "R0"},
    ("POST", "/api/v1/agent/execute"): {"caller": "Trusted API Only", "data": "System/Personal", "side_effects": "Direct Tool Execution", "scope": "agent:execute", "risk": "R3"},
    ("GET", "/api/v1/health_monitor/status"): {"caller": "HUD / Android / API", "data": "Personal", "side_effects": "Read-only", "scope": "wellness:read", "risk": "R0"},
    ("GET", "/api/v1/health_monitor/alerts"): {"caller": "HUD / Android / API", "data": "Personal", "side_effects": "Read-only", "scope": "wellness:read", "risk": "R0"},
    ("POST", "/api/v1/health_monitor/config"): {"caller": "HUD / Android / API", "data": "Personal", "side_effects": "Config Change", "scope": "wellness:write", "risk": "R1"},
    ("POST", "/api/v1/health_monitor/dismiss/{alert_id}"): {"caller": "HUD / Android / API", "data": "Personal", "side_effects": "State Update", "scope": "wellness:write", "risk": "R1"},
    ("GET", "/api/v1/memory/"): {"caller": "HUD / Android / API", "data": "Personal", "side_effects": "Read-only", "scope": "memory:read", "risk": "R0"},
    ("POST", "/api/v1/memory/"): {"caller": "HUD / Android / API", "data": "Personal", "side_effects": "DB + Vector Write", "scope": "memory:write", "risk": "R1"},
    ("POST", "/api/v1/memory/search"): {"caller": "HUD / Android / API", "data": "Personal", "side_effects": "Read-only", "scope": "memory:read", "risk": "R0"},
    ("GET", "/api/v1/memory/profile"): {"caller": "HUD / Android / API", "data": "Personal", "side_effects": "Read-only", "scope": "memory:read", "risk": "R0"},
    ("DELETE", "/api/v1/memory/{memory_id}"): {"caller": "HUD / Android / API", "data": "Personal", "side_effects": "DB + Vector Delete", "scope": "memory:delete", "risk": "R2"},
    ("GET", "/api/v1/voice/status"): {"caller": "HUD / API", "data": "System", "side_effects": "Read-only", "scope": "voice:read", "risk": "R0"},
    ("POST", "/api/v1/voice/speak"): {"caller": "HUD / API", "data": "Personal", "side_effects": "Local Audio Playback", "scope": "voice:speak", "risk": "R1"},
    ("POST", "/api/v1/voice/listen"): {"caller": "HUD / API", "data": "Personal/Audio", "side_effects": "Microphone Capture", "scope": "voice:listen", "risk": "R2"},
    ("GET", "/api/v1/briefing"): {"caller": "HUD / Android / API", "data": "Personal", "side_effects": "Read + Optional TTS", "scope": "briefing:read", "risk": "R0"},
    ("POST", "/api/v1/briefing"): {"caller": "HUD / Android / API", "data": "Personal", "side_effects": "Read + Optional TTS", "scope": "briefing:read", "risk": "R1"},
    ("GET", "/api/v1/email/status"): {"caller": "HUD / Android / API", "data": "Personal/Email", "side_effects": "IMAP Read-only", "scope": "email:read", "risk": "R0"},
    ("GET", "/api/v1/email/unread"): {"caller": "HUD / Android / API", "data": "Personal/Email", "side_effects": "IMAP Read-only", "scope": "email:read", "risk": "R2"},
    ("GET", "/api/v1/email/summary"): {"caller": "HUD / Android / API", "data": "Personal/Email", "side_effects": "IMAP Read + LLM", "scope": "email:read", "risk": "R2"},
    ("GET", "/api/v1/organizer/news"): {"caller": "HUD / Android / API", "data": "Public", "side_effects": "External HTTP Read", "scope": "news:read", "risk": "R0"},
    ("GET", "/api/v1/organizer/alarms"): {"caller": "HUD / Android / API", "data": "Personal", "side_effects": "Read-only", "scope": "organizer:read", "risk": "R0"},
    ("POST", "/api/v1/organizer/alarms"): {"caller": "HUD / Android / API", "data": "Personal", "side_effects": "DB Write", "scope": "organizer:write", "risk": "R1"},
    ("DELETE", "/api/v1/organizer/alarms/{alarm_id}"): {"caller": "HUD / Android / API", "data": "Personal", "side_effects": "DB Delete", "scope": "organizer:write", "risk": "R1"},
    ("GET", "/api/v1/organizer/schedule"): {"caller": "HUD / Android / API", "data": "Personal", "side_effects": "Read-only", "scope": "organizer:read", "risk": "R0"},
    ("POST", "/api/v1/organizer/schedule"): {"caller": "HUD / Android / API", "data": "Personal", "side_effects": "DB Write", "scope": "organizer:write", "risk": "R1"},
    ("POST", "/api/v1/organizer/schedule/complete/{query_or_id}"): {"caller": "HUD / Android / API", "data": "Personal", "side_effects": "DB Write", "scope": "organizer:write", "risk": "R1"},
    ("GET", "/api/v1/organizer/ideas"): {"caller": "HUD / Android / API", "data": "Personal", "side_effects": "Read-only", "scope": "organizer:read", "risk": "R0"},
    ("POST", "/api/v1/organizer/ideas"): {"caller": "HUD / Android / API", "data": "Personal", "side_effects": "DB Write + LLM", "scope": "organizer:write", "risk": "R1"},
    ("GET", "/api/v1/organizer/learn"): {"caller": "HUD / Android / API", "data": "Personal", "side_effects": "Read-only", "scope": "organizer:read", "risk": "R0"},
    ("POST", "/api/v1/organizer/learn"): {"caller": "HUD / Android / API", "data": "Personal", "side_effects": "DB Write + LLM", "scope": "organizer:write", "risk": "R1"},
    ("GET", "/api/v1/organizer/night-tasks"): {"caller": "HUD / Android / API", "data": "Personal", "side_effects": "Read-only", "scope": "organizer:read", "risk": "R0"},
    ("POST", "/api/v1/organizer/night-tasks"): {"caller": "HUD / Android / API", "data": "Personal", "side_effects": "Background Task Queue", "scope": "organizer:write", "risk": "R1"},
    ("POST", "/api/v1/organizer/night-tasks/run-all"): {"caller": "HUD / Android / API", "data": "Personal", "side_effects": "Background Execution", "scope": "organizer:write", "risk": "R2"},
    ("GET", "/api/v1/organizer/notifications"): {"caller": "HUD / Android / API", "data": "Personal", "side_effects": "Pops In-Memory Queue", "scope": "organizer:read", "risk": "R0"},
    ("GET", "/api/v1/trader/discover"): {"caller": "HUD / Android / API", "data": "External/Market", "side_effects": "External HTTP Read", "scope": "trader:read", "risk": "R0"},
    ("GET", "/api/v1/trader/analyze/{ticker}"): {"caller": "HUD / Android / API", "data": "External/Market", "side_effects": "External HTTP Read", "scope": "trader:read", "risk": "R0"},
    ("GET", "/api/v1/trader/copycat"): {"caller": "HUD / Android / API", "data": "External/Market", "side_effects": "External HTTP Read", "scope": "trader:read", "risk": "R0"},
    ("GET", "/api/v1/trader/pelosi"): {"caller": "HUD / Android / API", "data": "External/Market", "side_effects": "External HTTP Read", "scope": "trader:read", "risk": "R0"},
    ("POST", "/api/v1/trader/size"): {"caller": "HUD / Android / API", "data": "External/Market", "side_effects": "Local Calculation/Proposal", "scope": "trader:read", "risk": "R0"},
    ("GET", "/api/v1/trader/clock"): {"caller": "HUD / Android / API", "data": "Public", "side_effects": "Read-only", "scope": "trader:read", "risk": "R0"},
    # Standalone Stock Analysis Studio & Job Hunter Suite (v1)
    ("GET", "/api/v1/stock-studio/preferences"): {"caller": "HUD / Android / API", "data": "Personal/Market", "side_effects": "Read-only Stock Studio Watchlist & Display Preferences", "scope": "trader:read", "risk": "R0"},
    ("POST", "/api/v1/stock-studio/preferences"): {"caller": "HUD / Android / API", "data": "Personal/Market", "side_effects": "Updates Local Stock Studio Preferences", "scope": "trader:write", "risk": "R1"},
    ("GET", "/api/v1/stock-studio/dashboard"): {"caller": "HUD / Android / API", "data": "External/Market", "side_effects": "External HTTP Read + Technical Analysis", "scope": "trader:read", "risk": "R0"},
    ("GET", "/api/v1/stock-studio/analyze/{ticker}"): {"caller": "HUD / Android / API", "data": "External/Market", "side_effects": "External HTTP Read + Optional Local Chart PNG", "scope": "trader:read", "risk": "R0"},
    ("GET", "/api/v1/stock-studio/chart/{filename}"): {"caller": "HUD / Android / API", "data": "Local/Media", "side_effects": "Serves Generated Stock Chart PNG", "scope": "trader:read", "risk": "R0"},
    ("GET", "/api/v1/stock-studio/learning/lessons"): {"caller": "HUD / Android / API", "data": "Public/Education", "side_effects": "Read-only Stock Curriculum Index", "scope": "trader:read", "risk": "R0"},
    ("GET", "/api/v1/stock-studio/learning/lesson/{topic}"): {"caller": "HUD / Android / API", "data": "Public/Education", "side_effects": "Read-only Stock Lesson or Glossary Term", "scope": "trader:read", "risk": "R0"},
    ("GET", "/api/v1/stock-studio/learning/pdf/{doc_type}"): {"caller": "HUD / Android / API", "data": "Public/Education", "side_effects": "Generates/Serves Stock Learning or Paper Trading PDF", "scope": "trader:read", "risk": "R0"},
    ("GET", "/api/v1/stock-studio/paper/status"): {"caller": "HUD / Android / API", "data": "Personal/Simulated", "side_effects": "Read-only Simulated Paper Portfolio & Scorecard", "scope": "trader:read", "risk": "R0"},
    ("GET", "/api/v1/stock-studio/paper/pick/{ticker}"): {"caller": "HUD / Android / API", "data": "External/Market", "side_effects": "External HTTP Read + 100-Point Paper Trade Evaluation", "scope": "trader:read", "risk": "R0"},
    ("POST", "/api/v1/stock-studio/paper/order"): {"caller": "HUD / Android / API", "data": "Personal/Simulated", "side_effects": "Records Simulated Virtual Paper Trade in Local Ledger", "scope": "trader:paper", "risk": "R1"},
    ("GET", "/api/v1/job-hunter/profile"): {"caller": "HUD / Android / API", "data": "Personal/Career", "side_effects": "Read-only Master Career Profile", "scope": "jobs:read", "risk": "R0"},
    ("GET", "/api/v1/job-hunter/scout"): {"caller": "HUD / Android / API", "data": "External/Career", "side_effects": "External HTTP Job Feed Read & Local Cache/Briefing", "scope": "jobs:read", "risk": "R0"},
    ("POST", "/api/v1/job-hunter/resume/build"): {"caller": "HUD / Android / API", "data": "Personal/Career", "side_effects": "Generates Full-Stack & Freelance ATS Resume PDFs", "scope": "jobs:draft", "risk": "R1"},
    ("POST", "/api/v1/job-hunter/resume/tailor"): {"caller": "HUD / Android / API", "data": "Personal/Career", "side_effects": "Generates Role-Tailored Resume PDF & Cover Note", "scope": "jobs:draft", "risk": "R1"},
    ("GET", "/api/v1/job-hunter/download/{doc_name}"): {"caller": "HUD / Android / API", "data": "Personal/Career", "side_effects": "Serves Generated Career Resume or Briefing PDF", "scope": "jobs:read", "risk": "R0"},
    ("POST", "/api/v1/job-hunter/prep"): {"caller": "HUD / Android / API", "data": "Personal/Career", "side_effects": "Builds Role-Specific Interview Prep Kit", "scope": "jobs:read", "risk": "R0"},
    ("GET", "/api/v1/job-hunter/analyze-me"): {"caller": "HUD / Android / API", "data": "Personal/Career", "side_effects": "Read-only Candidate Readiness & Positioning Analysis", "scope": "jobs:read", "risk": "R0"},
    ("GET", "/api/v1/telegram/status"): {"caller": "HUD / API", "data": "System", "side_effects": "Read-only", "scope": "telegram:read", "risk": "R0"},
    ("POST", "/api/v1/telegram/config"): {"caller": "Admin Only", "data": "Credentials/Secret", "side_effects": "Modifies Bot Config/Daemon", "scope": "telegram:admin", "risk": "R3"},
    ("POST", "/api/v1/telegram/notify"): {"caller": "Trusted API Only", "data": "Personal/External", "side_effects": "Sends External Message", "scope": "telegram:send", "risk": "R2"},
    ("GET", "/api/v1/phone/status"): {"caller": "HUD / Android / API", "data": "System", "side_effects": "Read-only", "scope": "phone:read", "risk": "R0"},
    ("POST", "/api/v1/phone/action"): {"caller": "HUD / API", "data": "Personal/Device", "side_effects": "Remote Phone Control", "scope": "phone:control", "risk": "R2"},
    ("GET", "/api/v1/phone/poll"): {"caller": "Termux Phone Agent", "data": "Device", "side_effects": "Dequeues Phone Command", "scope": "phone:bridge", "risk": "R2"},
    ("POST", "/api/v1/phone/result"): {"caller": "Termux Phone Agent", "data": "Device", "side_effects": "Records Command Result", "scope": "phone:bridge", "risk": "R1"},
    ("GET", "/api/v1/phone/agent.py"): {"caller": "Setup / Termux", "data": "System", "side_effects": "Serves Agent Script", "scope": "phone:read", "risk": "R1"},
    ("GET", "/api/v1/phone/ask"): {"caller": "Phone Voice Shortcut", "data": "Personal", "side_effects": "Agent Execution", "scope": "agent:chat", "risk": "R2"},
    ("POST", "/api/v1/phone/ask"): {"caller": "Phone Voice Shortcut", "data": "Personal", "side_effects": "Agent Execution", "scope": "agent:chat", "risk": "R2"},
    # RUDRA v2 Control Plane (Phase 1 / Tickets 09-12)
    ("POST", "/api/v2/devices/pairing-challenge"): {"caller": "Admin / HUD / Android", "data": "Credentials/Secret", "side_effects": "Issues One-Time Expiring Pairing Challenge", "scope": "devices:pair", "risk": "R2"},
    ("POST", "/api/v2/devices/pair"): {"caller": "Android / Windows Agent", "data": "Credentials/Secret", "side_effects": "Creates Device Identity", "scope": "devices:pair", "risk": "R2"},
    ("GET", "/api/v2/devices"): {"caller": "Android / HUD / API", "data": "System", "side_effects": "Read-only (Sanitized)", "scope": "devices:read", "risk": "R0"},
    ("POST", "/api/v2/devices/{device_id}/rotate"): {"caller": "Android / HUD / API", "data": "Credentials/Secret", "side_effects": "Rotates Device Signing Secret Immediately", "scope": "devices:rotate", "risk": "R2"},
    ("POST", "/api/v2/devices/{device_id}/revoke"): {"caller": "Android / HUD / API", "data": "System", "side_effects": "Revokes Device Access", "scope": "devices:revoke", "risk": "R2"},
    ("POST", "/api/v2/tasks"): {"caller": "Android / HUD / API", "data": "Personal/System", "side_effects": "Plans & Runs Policy-Checked Task", "scope": "tasks:create", "risk": "R2"},
    ("GET", "/api/v2/tasks/{task_id}"): {"caller": "Android / HUD / API", "data": "Personal/System", "side_effects": "Read-only Timeline & Audit", "scope": "tasks:read", "risk": "R0"},
    ("POST", "/api/v2/tasks/{task_id}/approve"): {"caller": "Android / HUD / API", "data": "System", "side_effects": "Approves/Denies Bound Action", "scope": "tasks:approve", "risk": "R2"},
    ("POST", "/api/v2/tasks/{task_id}/cancel"): {"caller": "Android / HUD / API", "data": "System", "side_effects": "Cancels Active & Queued Steps", "scope": "tasks:cancel", "risk": "R1"},
    ("POST", "/api/v2/emergency-stop"): {"caller": "Android / HUD / API", "data": "System", "side_effects": "Global Kill Switch", "scope": "safety:emergency_stop", "risk": "R1"},
    ("POST", "/api/v2/emergency-stop/reset"): {"caller": "Android / HUD / API", "data": "System", "side_effects": "Clears Emergency Stop", "scope": "safety:emergency_stop", "risk": "R2"},
    ("GET", "/api/v2/tools"): {"caller": "Android / HUD / API", "data": "System", "side_effects": "Read-only Tool Metadata", "scope": "tools:read", "risk": "R0"},
    ("POST", "/api/v2/remote-session"): {"caller": "Android Companion", "data": "System", "side_effects": "Returns Manual Remote Handoff", "scope": "remote:handoff", "risk": "R1"},
    ("POST", "/api/v2/observation/session"): {"caller": "Android / HUD / API", "data": "Personal/Screen", "side_effects": "Starts Consented Screen Session", "scope": "screen:observe", "risk": "R2"},
    ("POST", "/api/v2/observation/session/{session_id}/stop"): {"caller": "Android / HUD / API", "data": "System", "side_effects": "Stops Screen Observation", "scope": "screen:observe", "risk": "R0"},
    # Phase 4 Controlled Computer-Use (Ticket 16)
    ("GET", "/api/v2/computer-use/status"): {"caller": "Android / HUD / API", "data": "System", "side_effects": "Read-only Feature Flag Status", "scope": "computer_use:read", "risk": "R0"},
    ("GET", "/api/v2/computer-use/projects"): {"caller": "Android / HUD / API", "data": "System", "side_effects": "Read-only Approved Projects", "scope": "computer_use:read", "risk": "R0"},
    ("POST", "/api/v2/computer-use/workflows/project-health"): {"caller": "Android / HUD / API", "data": "System/Project", "side_effects": "Runs Approved Project Health Workflow", "scope": "computer_use:project", "risk": "R1"},
    # Phase 5 Personal Memory v2 (Tickets 17-18)
    ("POST", "/api/v2/memory"): {"caller": "Android / HUD / API", "data": "Personal", "side_effects": "Typed Memory Write + Provenance", "scope": "memory:write", "risk": "R1"},
    ("GET", "/api/v2/memory"): {"caller": "Android / HUD / API", "data": "Personal", "side_effects": "Read-only Memory Inspection", "scope": "memory:read", "risk": "R0"},
    ("GET", "/api/v2/memory/conflicts"): {"caller": "Android / HUD / API", "data": "Personal", "side_effects": "Read-only Uncertain/Conflict Queue", "scope": "memory:read", "risk": "R0"},
    ("GET", "/api/v2/memory/export"): {"caller": "Android / HUD / API", "data": "Personal", "side_effects": "Exports Durable Memories (JSON)", "scope": "memory:read", "risk": "R0"},
    ("POST", "/api/v2/memory/index-project"): {"caller": "Android / HUD / API", "data": "Workspace/Project", "side_effects": "Indexes Approved Project Docs into Memory v2", "scope": "memory:write", "risk": "R1"},
    ("POST", "/api/v2/memory/search"): {"caller": "Android / HUD / API", "data": "Personal", "side_effects": "Read-only Hybrid Retrieval", "scope": "memory:read", "risk": "R0"},
    ("PATCH", "/api/v2/memory/{memory_id}"): {"caller": "Android / HUD / API", "data": "Personal", "side_effects": "Corrects/Verifies Memory Record", "scope": "memory:write", "risk": "R1"},
    ("DELETE", "/api/v2/memory/{memory_id}"): {"caller": "Android / HUD / API", "data": "Personal", "side_effects": "Permanent Memory Deletion", "scope": "memory:delete", "risk": "R2"},
    # Phase 6 Voice & Multimodal (Ticket 19)
    ("GET", "/api/v2/voice/status"): {"caller": "Android / HUD / API", "data": "System", "side_effects": "Read-only Voice Session & Latency Status", "scope": "voice:read", "risk": "R0"},
    ("POST", "/api/v2/voice/session"): {"caller": "Android / HUD / API", "data": "Personal/Audio", "side_effects": "Configures Consented Push-to-Talk / Text Fallback", "scope": "voice:session", "risk": "R2"},
    ("POST", "/api/v2/voice/interrupt"): {"caller": "Android / HUD / API", "data": "System", "side_effects": "Barge-In Cancels Active/Queued TTS", "scope": "voice:control", "risk": "R0"},
    ("POST", "/api/v2/voice/normalize"): {"caller": "Android / HUD / API", "data": "Personal", "side_effects": "Normalizes Telugu-English & Builds Spoken Confirmation", "scope": "voice:read", "risk": "R0"},
    ("POST", "/api/v2/voice/multimodal/propose"): {"caller": "Android / HUD / API", "data": "Personal/Screen", "side_effects": "Consented Screen Understanding -> Dry-Run/Guide Proposal", "scope": "screen:observe", "risk": "R2"},
    # Phase 7 Model Intelligence Platform & Traces (Ticket 20)
    ("GET", "/api/v2/models/registry"): {"caller": "Android / HUD / API", "data": "System", "side_effects": "Read-only Model Registry & Availability", "scope": "models:read", "risk": "R0"},
    ("POST", "/api/v2/models/route"): {"caller": "Android / HUD / API", "data": "Personal/System", "side_effects": "Policy-Aware Model Routing & Trace Recording", "scope": "models:invoke", "risk": "R1"},
    ("GET", "/api/v2/models/traces"): {"caller": "Android / HUD / API", "data": "System", "side_effects": "Read-only Sanitized Model Routing Traces", "scope": "models:read", "risk": "R0"},
    # Phase 8 Scoped MCP & Policy-Gated Integrations
    ("GET", "/api/v2/integrations"): {"caller": "Android / HUD / API", "data": "System", "side_effects": "Read-only Integration & Kill-Switch Status", "scope": "integrations:read", "risk": "R0"},
    ("POST", "/api/v2/integrations/{integration_id}/toggle"): {"caller": "Android / HUD / API", "data": "System", "side_effects": "Toggles Per-Integration Kill Switch (Audited)", "scope": "integrations:admin", "risk": "R2"},
    ("POST", "/api/v2/mcp/servers"): {"caller": "Android / HUD / API", "data": "System", "side_effects": "Registers Allowlisted External MCP Server", "scope": "mcp:admin", "risk": "R2"},
    ("POST", "/api/v2/mcp/servers/{server_id}/invoke"): {"caller": "Android / HUD / API", "data": "Personal/External", "side_effects": "Invokes Allowlisted External MCP Tool (Audited)", "scope": "mcp:invoke", "risk": "R2"},
    ("POST", "/api/v2/mcp/rpc"): {"caller": "Scoped MCP Client", "data": "Personal/System", "side_effects": "Policy-Gated JSON-RPC 2.0 MCP Server Bridge", "scope": "mcp:rpc", "risk": "R2"},
    # Phase 9 Proactive Intelligence (Opt-in, Quiet-Hours-Aware, Explainable)
    ("GET", "/api/v2/proactive/preferences"): {"caller": "Android / HUD / API", "data": "Personal", "side_effects": "Read-only Proactive Preferences & Quiet Hours", "scope": "proactive:read", "risk": "R0"},
    ("PUT", "/api/v2/proactive/preferences"): {"caller": "Android / HUD / API", "data": "Personal", "side_effects": "Updates Opt-In & Quiet Hours Preferences (Audited)", "scope": "proactive:write", "risk": "R1"},
    ("POST", "/api/v2/proactive/evaluate"): {"caller": "Android / HUD / Scheduler", "data": "Personal", "side_effects": "Generates Grounded Proposal-Only Suggestions", "scope": "proactive:evaluate", "risk": "R0"},
    ("GET", "/api/v2/proactive/suggestions"): {"caller": "Android / HUD / API", "data": "Personal", "side_effects": "Read-only Proactive Suggestions Queue", "scope": "proactive:read", "risk": "R0"},
    ("POST", "/api/v2/proactive/suggestions/{suggestion_id}/respond"): {"caller": "Android / HUD / API", "data": "Personal", "side_effects": "Acknowledges, Snoozes, or Dismisses Suggestion", "scope": "proactive:write", "risk": "R1"},
    # Phase 10 Isolated Specialist Modules (Disabled by default; Paper-only & Consent-guarded)
    ("GET", "/api/v2/specialists/status"): {"caller": "Android / HUD / API", "data": "System", "side_effects": "Read-only Specialist Feature Flag Status", "scope": "specialists:read", "risk": "R0"},
    ("GET", "/api/v2/specialists/india-paper/portfolio"): {"caller": "Android / HUD / API", "data": "Personal/Simulated", "side_effects": "Read-only Simulated INR Paper Portfolio", "scope": "specialists:read", "risk": "R0"},
    ("POST", "/api/v2/specialists/india-paper/orders"): {"caller": "Android / HUD / API", "data": "Personal/Simulated", "side_effects": "Records Risk-Checked Paper-Only NSE/BSE Order", "scope": "specialists:paper_trade", "risk": "R1"},
    ("POST", "/api/v2/specialists/content-studio/drafts"): {"caller": "Android / HUD / API", "data": "Personal/Creative", "side_effects": "Generates Consent & Copyright-Checked Reel Draft", "scope": "specialists:content", "risk": "R1"},
    ("GET", "/api/v2/specialists/content-studio/drafts"): {"caller": "Android / HUD / API", "data": "Personal/Creative", "side_effects": "Read-only Content Studio Drafts List", "scope": "specialists:read", "risk": "R0"},
    # Phase 11 Production Hardening (Ops Diagnostics & Sanitized Crash Reporting)
    ("GET", "/api/v2/ops/diagnostics"): {"caller": "Android / HUD / Ops", "data": "System", "side_effects": "Read-only Zero-Secret Production Diagnostics Bundle", "scope": "ops:read", "risk": "R0"},
    ("POST", "/api/v2/ops/crashes"): {"caller": "Backend / Windows Agent / Android / HUD", "data": "System", "side_effects": "Records Secret-Redacted Crash Report", "scope": "ops:write", "risk": "R1"},
    ("GET", "/api/v2/ops/crashes"): {"caller": "Android / HUD / Ops", "data": "System", "side_effects": "Read-only Sanitized Crash Reports", "scope": "ops:read", "risk": "R0"},
    ("GET", "/api/v2/ops/migrations"): {"caller": "Android / HUD / Ops", "data": "System", "side_effects": "Read-only Applied Versioned Schema Migrations", "scope": "ops:read", "risk": "R0"},
    # Capability Platform (Sprints 1-5: Catalog, Vault, Skills, MCP Discovery, Workflows)
    ("GET", "/api/v2/capabilities"): {"caller": "HUD / Android / Planner", "data": "System", "side_effects": "Read-only Capability Catalog & Progressive Discovery", "scope": "capabilities:read", "risk": "R0"},
    ("POST", "/api/v2/capabilities/register"): {"caller": "Admin / HUD / API", "data": "System", "side_effects": "Registers Typed Capability Manifest in Catalog", "scope": "capabilities:admin", "risk": "R2"},
    ("POST", "/api/v2/capabilities/{capability_id}/toggle"): {"caller": "Admin / HUD / API", "data": "System", "side_effects": "Enables, Disables, or Revokes Capability", "scope": "capabilities:admin", "risk": "R2"},
    ("POST", "/api/v2/capabilities/invoke"): {"caller": "Orchestrator / HUD / API", "data": "Personal/System", "side_effects": "Policy-Gated & Broker-Isolated Capability Execution", "scope": "capabilities:invoke", "risk": "R2"},
    ("GET", "/api/v2/capabilities/approvals"): {"caller": "HUD / Android / API", "data": "System", "side_effects": "Read-only Capability Approval Queue", "scope": "capabilities:read", "risk": "R0"},
    ("POST", "/api/v2/capabilities/approvals/{approval_id}/decide"): {"caller": "User / HUD / Android", "data": "System", "side_effects": "Approves or Rejects Exact-Content Bound Action", "scope": "capabilities:approve", "risk": "R2"},
    ("GET", "/api/v2/vault/references"): {"caller": "Admin / HUD / API", "data": "System", "side_effects": "Read-only Credential Metadata (Zero Plaintext Secrets)", "scope": "vault:read", "risk": "R0"},
    ("POST", "/api/v2/vault/store"): {"caller": "Admin / HUD / API", "data": "Credentials/Secret", "side_effects": "Encrypts & Stores Provider Credential in Vault", "scope": "vault:write", "risk": "R2"},
    ("POST", "/api/v2/vault/{handle}/revoke"): {"caller": "Admin / HUD / API", "data": "Credentials/Secret", "side_effects": "Revokes & Wipes Encrypted Vault Credential", "scope": "vault:revoke", "risk": "R2"},
    ("POST", "/api/v2/skills/quarantine"): {"caller": "HUD / API", "data": "External/Code", "side_effects": "Statically Inspects & Quarantines GitHub/Local Skill (No Exec)", "scope": "skills:import", "risk": "R1"},
    ("POST", "/api/v2/skills/approve"): {"caller": "User / HUD / API", "data": "External/Code", "side_effects": "Promotes Checksum-Verified Skill into Managed Store", "scope": "skills:approve", "risk": "R2"},
    ("POST", "/api/v2/skills/{skill_id}/rollback"): {"caller": "User / HUD / API", "data": "System", "side_effects": "Rolls Back Skill to Pinned Approved Version", "scope": "skills:admin", "risk": "R2"},
    ("POST", "/api/v2/mcp/discover"): {"caller": "Admin / HUD / API", "data": "External/MCP", "side_effects": "Connects Allowlisted MCP Server & Quarantines Discovered Tools", "scope": "mcp:discover", "risk": "R2"},
    ("POST", "/api/v2/workflows/content"): {"caller": "HUD / Android / API", "data": "Personal/Creative", "side_effects": "Runs Durable Content Pipeline & Creates Approval Request", "scope": "workflows:create", "risk": "R1"},
    ("GET", "/api/v2/workflows"): {"caller": "HUD / Android / API", "data": "Personal", "side_effects": "Read-only Durable Workflow Runs List", "scope": "workflows:read", "risk": "R0"},
    ("GET", "/api/v2/workflows/{workflow_id}"): {"caller": "HUD / Android / API", "data": "Personal", "side_effects": "Read-only Durable Workflow State & Artifacts", "scope": "workflows:read", "risk": "R0"},
    ("POST", "/api/v2/workflows/{workflow_id}/publish"): {"caller": "User / HUD / Android", "data": "Personal/External", "side_effects": "Approves Exact Content Hash & Idempotently Publishes", "scope": "workflows:publish", "risk": "R2"},
    ("POST", "/api/v2/workflows/{workflow_id}/cancel"): {"caller": "User / HUD / Android", "data": "System", "side_effects": "Cancels Pending Durable Workflow", "scope": "workflows:cancel", "risk": "R1"},
    ("POST", "/api/v2/workflows/weekly"): {"caller": "User / HUD / Android", "data": "Personal/Creative", "side_effects": "Plans 1-7 Day Weekly Social Content Calendar (Approval-Gated)", "scope": "workflows:create", "risk": "R1"},
    # Phase 7 Official External Connectors (OAuth PKCE, Jobs, WhatsApp)
    ("GET", "/api/v2/oauth/providers"): {"caller": "HUD / Android / Admin", "data": "System", "side_effects": "Read-only Connected OAuth Providers & Scope Explanations", "scope": "oauth:read", "risk": "R0"},
    ("POST", "/api/v2/oauth/{provider}/start"): {"caller": "User / HUD / Admin", "data": "Credentials/OAuth", "side_effects": "Starts RFC 9700/8252 OAuth 2.0 PKCE + State Flow", "scope": "oauth:connect", "risk": "R2"},
    ("GET", "/api/v2/oauth/callback/{provider}"): {"caller": "OAuth Redirect", "data": "Credentials/Secret", "side_effects": "Validates State/PKCE & Encrypts Provider Token into Vault", "scope": "oauth:callback", "risk": "R2"},
    ("POST", "/api/v2/oauth/{provider}/disconnect"): {"caller": "User / HUD / Admin", "data": "Credentials/Secret", "side_effects": "Revokes Local Vault Handle & Provider Token", "scope": "oauth:disconnect", "risk": "R2"},
    ("PUT", "/api/v2/jobs/profile"): {"caller": "User / HUD / API", "data": "Personal/Career", "side_effects": "Saves Verified Career Profile Facts (Zero Fabrication)", "scope": "jobs:profile", "risk": "R1"},
    ("GET", "/api/v2/jobs/profile"): {"caller": "User / HUD / API", "data": "Personal/Career", "side_effects": "Read-only Verified Career Profile", "scope": "jobs:read", "risk": "R0"},
    ("GET", "/api/v2/jobs/applications"): {"caller": "User / HUD / API", "data": "Personal/Career", "side_effects": "Read-only Job Matches, Scores & Application Tracker", "scope": "jobs:read", "risk": "R0"},
    ("POST", "/api/v2/whatsapp/opt-in"): {"caller": "User / HUD / Admin", "data": "Personal/Comms", "side_effects": "Records Explicit WhatsApp Business Contact Opt-In", "scope": "whatsapp:admin", "risk": "R2"},
}

# Explicit tool classification: tool_name -> metadata
TOOL_CLASSIFICATIONS: dict[str, dict[str, str]] = {
    # System / Desktop
    "get_system_status": {"data": "System", "side_effects": "Read-only", "scope": "system:read", "risk": "R0"},
    "diagnose_laptop_performance": {"data": "System", "side_effects": "Read-only CPU/RAM/Disk & Top Process Diagnostics", "scope": "system:read", "risk": "R0"},
    "get_network_status": {"data": "System/Network", "side_effects": "Read-only Wi-Fi, IPv4 & Tailscale Status", "scope": "system:read", "risk": "R0"},
    "get_health_status": {"data": "Personal", "side_effects": "Read-only", "scope": "wellness:read", "risk": "R0"},
    "list_running_applications": {"data": "System", "side_effects": "Read-only", "scope": "apps:read", "risk": "R0"},
    "list_open_windows": {"data": "Personal/Desktop", "side_effects": "Read-only Redacted Visible Window List", "scope": "apps:read", "risk": "R0"},
    "switch_to_window": {"data": "System/Desktop", "side_effects": "Restores & Focuses Visible Window", "scope": "apps:focus", "risk": "R1"},
    "manage_window": {"data": "System/Desktop", "side_effects": "Minimizes, Maximizes, Restores, or Snaps Window", "scope": "apps:window", "risk": "R1"},
    "open_application": {"data": "System", "side_effects": "Launches Desktop App", "scope": "apps:open", "risk": "R1"},
    "close_application": {"data": "System", "side_effects": "Terminates Process", "scope": "apps:close", "risk": "R2"},
    "set_system_volume": {"data": "System", "side_effects": "Changes Audio Volume", "scope": "system:settings", "risk": "R1"},
    "adjust_volume": {"data": "System", "side_effects": "Adjusts Audio Volume Relatively by Delta Percent", "scope": "system:settings", "risk": "R1"},
    "media_control": {"data": "System", "side_effects": "Sends Media Key", "scope": "system:settings", "risk": "R1"},
    "set_screen_brightness": {"data": "System", "side_effects": "Changes Display Brightness", "scope": "system:settings", "risk": "R1"},
    "set_clipboard_text": {"data": "Personal/Clipboard", "side_effects": "Copies Bounded UTF-8 Text to Clipboard", "scope": "clipboard:write", "risk": "R1"},
    "get_clipboard_text": {"data": "Personal/Clipboard", "side_effects": "Reads Redacted Text from Clipboard", "scope": "clipboard:read", "risk": "R2"},
    "lock_laptop": {"data": "System", "side_effects": "Locks Desktop Session", "scope": "system:lock", "risk": "R2"},
    "sleep_laptop": {"data": "System", "side_effects": "Confirmation-Gated Laptop Sleep (No Force Power-Off)", "scope": "system:power", "risk": "R2"},
    "press_hotkey": {"data": "System", "side_effects": "Injects Keyboard Input", "scope": "desktop:input", "risk": "R2"},
    # Filesystem
    "search_files": {"data": "Personal/Files", "side_effects": "Filesystem Walk (Must Scope Roots)", "scope": "files:read", "risk": "R0"},
    "find_large_files": {"data": "Personal/Files", "side_effects": "Read-only Largest-Files Scan within Approved Roots", "scope": "files:read", "risk": "R0"},
    "list_directory": {"data": "Personal/Files", "side_effects": "Read-only Approved Directory Listing", "scope": "files:read", "risk": "R0"},
    "grep_in_files": {"data": "Personal/Files", "side_effects": "Read-only Regex/Text Search within Approved Roots (Skips Secrets)", "scope": "files:read", "risk": "R0"},
    "read_file_content": {"data": "Personal/Files", "side_effects": "Reads File Content (Must Scope Roots)", "scope": "files:read", "risk": "R2"},
    "read_document": {"data": "Personal/Files", "side_effects": "Read-only PDF/DOCX/XLSX/CSV Document Extraction within Approved Roots", "scope": "files:read", "risk": "R2"},
    "write_file_content": {"data": "Personal/Files", "side_effects": "Writes Non-Sensitive Text File within Approved Roots with Diff Preview", "scope": "files:write", "risk": "R2"},
    "patch_file_content": {"data": "Personal/Files", "side_effects": "Surgical Search-and-Replace Edit within Approved Roots with Diff Preview", "scope": "files:write", "risk": "R2"},
    "git_project_status": {"data": "Workspace/Git", "side_effects": "Read-only Local Git Branch & Modified Files Check", "scope": "project:read", "risk": "R0"},
    "git_project_diff": {"data": "Workspace/Git", "side_effects": "Read-only Secret-Redacted Unified Git Diff", "scope": "project:read", "risk": "R0"},
    "run_project_check": {"data": "Workspace/Code", "side_effects": "Allowlisted Local Build/Typecheck/Test Verification (No Arbitrary Shell)", "scope": "project:verify", "risk": "R1"},
    "download_file": {"data": "Personal/Files", "side_effects": "Bounded Base64 File Download with SHA-256", "scope": "files:read", "risk": "R2"},
    "upload_file": {"data": "Personal/Files", "side_effects": "Bounded Non-Executable File Upload within Approved Roots", "scope": "files:write", "risk": "R2"},
    "open_folder": {"data": "Personal/Files", "side_effects": "Opens Explorer Window", "scope": "files:open", "risk": "R1"},
    # Browser
    "open_url": {"data": "External", "side_effects": "Opens Domain-Checked Browser Tab", "scope": "browser:open", "risk": "R1"},
    "get_open_browser_tabs": {"data": "Personal/Browser", "side_effects": "Read-only Redacted Chrome/Edge UIA Tab Listing", "scope": "browser:read", "risk": "R0"},
    "switch_browser_tab": {"data": "Personal/Browser", "side_effects": "Switches Chrome/Edge to Matching Tab via UIA", "scope": "browser:control", "risk": "R1"},
    "close_browser_tab": {"data": "Personal/Browser", "side_effects": "Closes Single Matching Chrome/Edge Tab via UIA", "scope": "browser:control", "risk": "R2"},
    "inspect_web_page": {"data": "External", "side_effects": "Read-only Domain-Checked Page Inspection & Prompt-Injection Scan", "scope": "browser:read", "risk": "R0"},
    "fill_web_form": {"data": "External", "side_effects": "Approval-Gated Non-Sensitive Demo Form Submission", "scope": "browser:form", "risk": "R2"},
    "play_youtube_video": {"data": "External", "side_effects": "HTTP Search + Opens Browser", "scope": "browser:open", "risk": "R1"},
    "search_web": {"data": "External", "side_effects": "Opens Browser Search", "scope": "browser:open", "risk": "R1"},
    "research_web": {"data": "External", "side_effects": "Read-only In-Chat Web Search & Prompt-Injection Scan", "scope": "browser:read", "risk": "R0"},
    # Vision / Screen
    "capture_screen": {"data": "Personal/Screen", "side_effects": "Captures & Saves Screenshot", "scope": "screen:capture", "risk": "R2"},
    # Shell
    "run_command": {"data": "System/Secrets", "side_effects": "PowerShell Execution (Replace w/ Allowlist)", "scope": "shell:execute", "risk": "R3"},
    # Memory
    "remember_fact": {"data": "Personal", "side_effects": "DB + ChromaDB Write", "scope": "memory:write", "risk": "R1"},
    "recall_memory": {"data": "Personal", "side_effects": "Read-only", "scope": "memory:read", "risk": "R0"},
    "get_user_profile": {"data": "Personal", "side_effects": "Read-only", "scope": "memory:read", "risk": "R0"},
    # Voice
    "speak_aloud": {"data": "Personal", "side_effects": "Local TTS Audio Output", "scope": "voice:speak", "risk": "R1"},
    # Briefing & Email
    "get_daily_briefing": {"data": "Personal", "side_effects": "Aggregates Weather/Email/News/System", "scope": "briefing:read", "risk": "R0"},
    "check_unread_emails": {"data": "Personal/Email", "side_effects": "IMAP Read-only", "scope": "email:read", "risk": "R2"},
    "get_inbox_summary": {"data": "Personal/Email", "side_effects": "IMAP Read + Optional LLM", "scope": "email:read", "risk": "R2"},
    # Organizer & News
    "get_latest_news": {"data": "Public", "side_effects": "External HTTP Read", "scope": "news:read", "risk": "R0"},
    "analyze_news_and_market_impact": {"data": "Public/Market", "side_effects": "External HTTP + LLM", "scope": "news:read", "risk": "R0"},
    "set_alarm": {"data": "Personal", "side_effects": "DB Write", "scope": "organizer:write", "risk": "R1"},
    "list_alarms": {"data": "Personal", "side_effects": "Read-only", "scope": "organizer:read", "risk": "R0"},
    "delete_alarm": {"data": "Personal", "side_effects": "DB Delete", "scope": "organizer:write", "risk": "R1"},
    "add_schedule_item": {"data": "Personal", "side_effects": "DB Write", "scope": "organizer:write", "risk": "R1"},
    "get_today_schedule": {"data": "Personal", "side_effects": "Read-only", "scope": "organizer:read", "risk": "R0"},
    "complete_schedule_item": {"data": "Personal", "side_effects": "DB Write", "scope": "organizer:write", "risk": "R1"},
    "save_and_organize_idea": {"data": "Personal", "side_effects": "DB Write + LLM", "scope": "organizer:write", "risk": "R1"},
    "list_ideas": {"data": "Personal", "side_effects": "Read-only", "scope": "organizer:read", "risk": "R0"},
    "learn_topic_with_buddy": {"data": "Personal", "side_effects": "DB Write + LLM", "scope": "organizer:write", "risk": "R1"},
    "queue_night_shift_task": {"data": "Personal", "side_effects": "Queues Background LLM Job", "scope": "organizer:write", "risk": "R1"},
    "get_night_shift_reports": {"data": "Personal", "side_effects": "Read-only", "scope": "organizer:read", "risk": "R0"},
    # Trader (Specialist Module)
    "discover_top_stocks": {"data": "External/Market", "side_effects": "External HTTP Read", "scope": "trader:read", "risk": "R0"},
    "analyze_stock": {"data": "External/Market", "side_effects": "External HTTP Read", "scope": "trader:read", "risk": "R0"},
    "copycat_superinvestor_13f": {"data": "External/Market", "side_effects": "SEC EDGAR Read", "scope": "trader:read", "risk": "R0"},
    "track_congress_pelosi_trades": {"data": "External/Market", "side_effects": "House Clerk Read", "scope": "trader:read", "risk": "R0"},
    "size_and_risk_check_portfolio": {"data": "External/Market", "side_effects": "Proposal Calculation", "scope": "trader:read", "risk": "R0"},
    "get_portfolio_summary": {"data": "Personal/Financial", "side_effects": "Read-only", "scope": "trader:read", "risk": "R0"},
    "execute_stock_trade": {"data": "Personal/Financial", "side_effects": "Trade Execution (Must Gate/Disable)", "scope": "trader:execute", "risk": "R3"},
    # Android / Phone
    "get_phone_status": {"data": "Device", "side_effects": "Read-only", "scope": "phone:read", "risk": "R0"},
    "control_android_phone": {"data": "Personal/Device", "side_effects": "Remote Android Action", "scope": "phone:control", "risk": "R2"},
    "call_or_message_on_phone": {"data": "Personal/Comms", "side_effects": "Places Call or Sends SMS/Message", "scope": "phone:comms", "risk": "R3"},
    # DevPilot (Code Generation & Deployment)
    "build_test_and_deploy_code": {"data": "Workspace/Code", "side_effects": "Writes Files, Installs Packages, Executes Code", "scope": "devpilot:execute", "risk": "R3"},
    "write_or_edit_code_file": {"data": "Workspace/Code", "side_effects": "Modifies Workspace Files", "scope": "devpilot:write", "risk": "R2"},
    "deploy_workspace_to_cloud": {"data": "Workspace/Git", "side_effects": "Git Commit & Push to Remote/HF", "scope": "devpilot:deploy", "risk": "R3"},
    # Phase 4 Controlled Computer-Use (feature-flagged, disabled by default)
    "observe_desktop_state": {"data": "Personal/Screen", "side_effects": "On-Demand Redacted Desktop Observation", "scope": "computer_use:observe", "risk": "R0"},
    "open_approved_project": {"data": "Workspace/Project", "side_effects": "Verifies/Opens Approved Project Directory", "scope": "computer_use:project", "risk": "R1"},
    "verify_project_health": {"data": "System/Project", "side_effects": "Localhost-Only HTTP Health Probe", "scope": "computer_use:health", "risk": "R0"},
    "computer_use_click_target": {"data": "System/Desktop", "side_effects": "Clicks Verified Accessible/Validated Target", "scope": "computer_use:input", "risk": "R2"},
    "computer_use_type_text": {"data": "System/Desktop", "side_effects": "Types Bounded Text into Verified Accessible Target", "scope": "computer_use:input", "risk": "R2"},
    "computer_use_scroll": {"data": "System/Desktop", "side_effects": "Scrolls Freshly Observed Active Desktop View", "scope": "computer_use:input", "risk": "R2"},
    # Connected GitHub read-only tools
    "github_account_status": {"data": "External/GitHub", "side_effects": "Read-only Connected GitHub Profile & Scope Check via Vault", "scope": "github:read", "risk": "R0"},
    "github_list_repositories": {"data": "External/GitHub", "side_effects": "Read-only Connected GitHub Repository Listing & Empty/Single-File Scan", "scope": "github:read", "risk": "R0"},
    "github_get_repository": {"data": "External/GitHub", "side_effects": "Read-only GitHub Repository Metadata via Official REST API", "scope": "github:read", "risk": "R0"},
    "github_list_issues": {"data": "External/GitHub", "side_effects": "Read-only GitHub Repository Issues Listing", "scope": "github:read", "risk": "R0"},
    "github_list_pull_requests": {"data": "External/GitHub", "side_effects": "Read-only GitHub Repository Pull Requests Listing", "scope": "github:read", "risk": "R0"},
    "github_create_repository": {"data": "External/GitHub", "side_effects": "Approval-Gated GitHub Repository Creation via Official REST API", "scope": "github:write", "risk": "R2"},
    "github_push_local_folder": {"data": "External/GitHub", "side_effects": "Approval-Gated Secret-Filtered Local Folder Push to GitHub via REST API", "scope": "github:write", "risk": "R2"},
    "github_confirm_action": {"data": "External/GitHub", "side_effects": "Executes Explicitly Confirmed Hash-Bound GitHub Write Action", "scope": "github:approve", "risk": "R2"},
    "github_discover_repo_skills": {"data": "External/GitHub", "side_effects": "Read-only Static Discovery of SKILL.md Files in a GitHub Repo", "scope": "github:read", "risk": "R0"},
    "github_search_skill_repos": {"data": "External/GitHub", "side_effects": "Read-only GitHub Repository Search for Agent Skills", "scope": "github:read", "risk": "R0"},
    "quarantine_github_skill": {"data": "External/Skills", "side_effects": "Static Fetch & Security Scan into Isolated Quarantine (Zero Execution)", "scope": "skills:import", "risk": "R1"},
    "confirm_and_install_skill": {"data": "Local/Skills", "side_effects": "Explicitly Confirmed SHA-Pinned Skill Install & Enable", "scope": "skills:approve", "risk": "R2"},
    "list_skills_status": {"data": "Local/Skills", "side_effects": "Read-only List of Installed & Pending Quarantined Skills", "scope": "skills:read", "risk": "R0"},
    "reject_quarantined_skill": {"data": "Local/Skills", "side_effects": "Removes Uninstalled Quarantined Skill Import", "scope": "skills:admin", "risk": "R1"},
    # Connected Vercel deployment connector tools
    "vercel_account_status": {"data": "External/Vercel", "side_effects": "Read-only Connected Vercel Account Verification via Vault", "scope": "vercel:read", "risk": "R0"},
    "vercel_list_projects": {"data": "External/Vercel", "side_effects": "Read-only Connected Vercel Projects Listing", "scope": "vercel:read", "risk": "R0"},
    "vercel_list_deployments": {"data": "External/Vercel", "side_effects": "Read-only Connected Vercel Deployments & URLs Listing", "scope": "vercel:read", "risk": "R0"},
    "vercel_get_deployment_logs": {"data": "External/Vercel", "side_effects": "Read-only Secret-Redacted Vercel Deployment Error & Build Logs", "scope": "vercel:read", "risk": "R0"},
    "vercel_list_env_vars": {"data": "External/Vercel", "side_effects": "Read-only Vercel Env Var Key Names (Never Secret Values)", "scope": "vercel:read", "risk": "R0"},
    "vercel_set_env_var": {"data": "External/Vercel", "side_effects": "Approval-Gated Encrypted Vercel Env Var Update", "scope": "vercel:write", "risk": "R2"},
    "vercel_create_project": {"data": "External/Vercel", "side_effects": "Approval-Gated Vercel Project Creation & GitHub Repo Linking", "scope": "vercel:write", "risk": "R2"},
    "vercel_trigger_deploy": {"data": "External/Vercel", "side_effects": "Approval-Gated Vercel Production/Preview Deployment Trigger", "scope": "vercel:write", "risk": "R2"},
    "vercel_confirm_action": {"data": "External/Vercel", "side_effects": "Executes Explicitly Confirmed Hash-Bound Vercel Write/Deploy Action", "scope": "vercel:approve", "risk": "R2"},
    # Wired Phase 7 external connectors (vault-backed + exact-content approval for writes)
    "calendar_list_events": {"data": "Personal/Calendar", "side_effects": "Read-only Google Calendar Upcoming Events via Vault", "scope": "calendar:read", "risk": "R0"},
    "calendar_create_event": {"data": "Personal/Calendar", "side_effects": "Approval-Gated Google Calendar Event Creation", "scope": "calendar:write", "risk": "R2"},
    "gmail_search_messages": {"data": "Personal/Email", "side_effects": "Read-only Gmail OAuth Message Search via Vault", "scope": "gmail:read", "risk": "R0"},
    "gmail_create_draft": {"data": "Personal/Email", "side_effects": "Creates Private Unsent Gmail Draft", "scope": "gmail:draft", "risk": "R1"},
    "gmail_send_message": {"data": "Personal/Email", "side_effects": "Approval-Gated Gmail OAuth Outbound Email Send", "scope": "gmail:send", "risk": "R2"},
    "whatsapp_draft_message": {"data": "Personal/Comms", "side_effects": "Prepares Opt-In Verified WhatsApp Business Draft", "scope": "whatsapp:draft", "risk": "R1"},
    "whatsapp_send_message": {"data": "Personal/Comms", "side_effects": "Approval-Gated WhatsApp Business Cloud Outbound Send", "scope": "whatsapp:send", "risk": "R2"},
    "linkedin_get_profile": {"data": "Personal/Social", "side_effects": "Read-only LinkedIn Profile Metadata via Vault", "scope": "linkedin:read", "risk": "R0"},
    "linkedin_publish_post": {"data": "Personal/Social", "side_effects": "Approval-Gated LinkedIn Post Publishing", "scope": "linkedin:write", "risk": "R2"},
    "instagram_get_account": {"data": "Personal/Social", "side_effects": "Read-only Instagram Business Account Metadata via Vault", "scope": "instagram:read", "risk": "R0"},
    "instagram_publish_media": {"data": "Personal/Social", "side_effects": "Approval-Gated Instagram Media Publishing", "scope": "instagram:write", "risk": "R2"},
    "jobs_search_matches": {"data": "Personal/Career", "side_effects": "Read-only Permitted Public Job Feed Search & Explainable Scoring", "scope": "jobs:read", "risk": "R0"},
    "jobs_draft_application": {"data": "Personal/Career", "side_effects": "Drafts Verified-Facts-Only Cover Note in Local Tracker", "scope": "jobs:draft", "risk": "R1"},
    "jobs_record_submission": {"data": "Personal/Career", "side_effects": "Approval-Gated Job Application Submission Recording", "scope": "jobs:apply", "risk": "R2"},
    "vidora_submit_video": {"data": "External/Media", "side_effects": "Submits Video URL to Vidora Summarizer", "scope": "vidora:write", "risk": "R1"},
    "vidora_get_summary": {"data": "External/Media", "side_effects": "Read-only Vidora Video Summary Fetch", "scope": "vidora:read", "risk": "R0"},
    "vidora_ask_video": {"data": "External/Media", "side_effects": "Read-only Vidora Video Q&A", "scope": "vidora:read", "risk": "R0"},
    "connector_confirm_action": {"data": "External/Connectors", "side_effects": "Executes Explicitly Confirmed Hash-Bound Connector Write Action", "scope": "connectors:approve", "risk": "R2"},
    # Cross-session persistent project tasks & MCP client bridge
    "create_project_task": {"data": "Personal/Tasks", "side_effects": "Persists Cross-Session Project Task in SQLite", "scope": "tasks:write", "risk": "R1"},
    "list_project_tasks": {"data": "Personal/Tasks", "side_effects": "Read-only Persistent Project Tasks Listing", "scope": "tasks:read", "risk": "R0"},
    "update_project_task": {"data": "Personal/Tasks", "side_effects": "Updates Persistent Project Task Status/Note in SQLite", "scope": "tasks:write", "risk": "R1"},
    "mcp_list_servers_and_tools": {"data": "System/MCP", "side_effects": "Read-only MCP Bridge & Connected Server Status", "scope": "mcp:read", "risk": "R0"},
    "mcp_connect_server": {"data": "External/MCP", "side_effects": "SSRF-Protected MCP Server Connection & Tool Discovery", "scope": "mcp:connect", "risk": "R2"},
    # Standalone Stock Analysis Studio & Job Hunter Suite tools
    "stock_customized_dashboard": {"data": "External/Market", "side_effects": "External HTTP Read + Customized Watchlist Technical Analysis", "scope": "trader:read", "risk": "R0"},
    "stock_customize_view": {"data": "Personal/Market", "side_effects": "Updates Local Stock Studio Watchlist & Display Preferences", "scope": "trader:write", "risk": "R1"},
    "stock_analyze_with_chart": {"data": "External/Market", "side_effects": "External HTTP Read + Technical Analysis & Local Chart PNG", "scope": "trader:read", "risk": "R0"},
    "stock_learn_lesson": {"data": "Public/Education", "side_effects": "Read-only Stock Lesson Lookup & Optional Learning PDF Generation", "scope": "trader:read", "risk": "R0"},
    "stock_paper_trade": {"data": "Personal/Simulated", "side_effects": "Simulated Virtual Paper Trading Status, Grading & Local Ledger Orders", "scope": "trader:paper", "risk": "R1"},
    "job_scout_remote_and_freelance": {"data": "External/Career", "side_effects": "External HTTP Job Feed Read & Local Morning Briefing Generation", "scope": "jobs:read", "risk": "R0"},
    "job_build_or_tailor_resume": {"data": "Personal/Career", "side_effects": "Generates Local ATS Resume Markdown/PDF & Tailored Cover Note", "scope": "jobs:draft", "risk": "R1"},
    "job_prepare_for_role": {"data": "Personal/Career", "side_effects": "Read-only Role-Specific Interview Prep & Pitch Generation", "scope": "jobs:read", "risk": "R0"},
    "job_analyze_my_fit": {"data": "Personal/Career", "side_effects": "Read-only Candidate Readiness & Positioning Analysis", "scope": "jobs:read", "risk": "R0"},
    # Obscura lightweight browser & personal-account handoff tools
    "obscura_browser_status": {"data": "System/Browser", "side_effects": "Read-only Local Obscura Rust Headless Browser Status", "scope": "browser:read", "risk": "R0"},
    "manage_personal_contact": {"data": "Personal/Contacts", "side_effects": "Local JSON Personal Contact Nickname Mapping (No Cloud Upload)", "scope": "contacts:write", "risk": "R1"},
    "whatsapp_personal_compose": {"data": "Personal/Comms", "side_effects": "Opens Pre-Filled Personal WhatsApp Desktop/Web/Phone Composer (User Sends)", "scope": "whatsapp:personal", "risk": "R1"},
    "linkedin_personal_compose": {"data": "Personal/Social", "side_effects": "Opens Pre-Filled Personal LinkedIn Browser Composer + Clipboard Copy (User Posts)", "scope": "linkedin:personal", "risk": "R1"},
}


def collect_live_surface() -> tuple[list[tuple[str, str]], list[str]]:
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        from app.factory import create_app
        from app.tools.registry import tool_registry

        app = create_app(enable_lifespan=False)
        paths = app.openapi().get("paths", {})
        endpoints: list[tuple[str, str]] = []
        for path, methods in sorted(paths.items()):
            for method in sorted(methods.keys()):
                endpoints.append((method.upper(), path))
        tools = sorted(t.name for t in tool_registry.get_all_tools())
    return endpoints, tools


def validate_inventory() -> dict[str, Any]:
    endpoints, tools = collect_live_surface()
    ep_set = set(endpoints)
    tool_set = set(tools)

    unclassified_endpoints = sorted(ep_set - set(ENDPOINT_CLASSIFICATIONS.keys()))
    stale_endpoints = sorted(set(ENDPOINT_CLASSIFICATIONS.keys()) - ep_set)
    unclassified_tools = sorted(tool_set - set(TOOL_CLASSIFICATIONS.keys()))
    stale_tools = sorted(set(TOOL_CLASSIFICATIONS.keys()) - tool_set)

    ok = not (unclassified_endpoints or stale_endpoints or unclassified_tools or stale_tools)
    return {
        "ok": ok,
        "endpoints": endpoints,
        "tools": tools,
        "unclassified_endpoints": unclassified_endpoints,
        "stale_endpoints": stale_endpoints,
        "unclassified_tools": unclassified_tools,
        "stale_tools": stale_tools,
    }


def render_markdown(endpoints: list[tuple[str, str]], tools: list[str]) -> str:
    risk_counts_ep = {r: 0 for r in ("R0", "R1", "R2", "R3")}
    for ep in endpoints:
        meta = ENDPOINT_CLASSIFICATIONS.get(ep, {"risk": "UNCLASSIFIED"})
        if meta["risk"] in risk_counts_ep:
            risk_counts_ep[meta["risk"]] += 1

    risk_counts_tool = {r: 0 for r in ("R0", "R1", "R2", "R3")}
    for t in tools:
        meta = TOOL_CLASSIFICATIONS.get(t, {"risk": "UNCLASSIFIED"})
        if meta["risk"] in risk_counts_tool:
            risk_counts_tool[meta["risk"]] += 1

    lines = [
        "# RUDRA AI — Live Endpoint & Tool Risk Inventory",
        "",
        "> Auto-generated from the live FastAPI app and `ToolRegistry` by `scripts/generate_inventory.py` (Phase 0 / Ticket 02).",
        "> Verified by automated tests so no new endpoint or tool can be added without risk/scope classification.",
        "",
        "## Summary",
        f"- **HTTP Endpoints:** {len(endpoints)} total (`R0`: {risk_counts_ep['R0']}, `R1`: {risk_counts_ep['R1']}, `R2`: {risk_counts_ep['R2']}, `R3`: {risk_counts_ep['R3']})",
        f"- **Registered Tools:** {len(tools)} total (`R0`: {risk_counts_tool['R0']}, `R1`: {risk_counts_tool['R1']}, `R2`: {risk_counts_tool['R2']}, `R3`: {risk_counts_tool['R3']})",
        "",
        "### Risk Tier Legend (Blueprint Section 5)",
        "- **R0 (Read-only):** Authenticated, scoped read access; logged.",
        "- **R1 (Reversible):** Explicit user request within approved scope; reversible where practical.",
        "- **R2 (Sensitive):** Modifies files/state, accesses private data, or sends external comms; requires explicit approval.",
        "- **R3 (Destructive / High Impact):** Arbitrary shell, code deploy, financial/trade execution, security/config changes; default-deny or strong step-up approval.",
        "",
        "## 1. HTTP Endpoints Matrix",
        "",
        "| Method | Path | Caller | Data Sensitivity | Side Effects | Permission Scope | Target Risk |",
        "|---|---|---|---|---|---|---|",
    ]
    for method, path in endpoints:
        m = ENDPOINT_CLASSIFICATIONS[(method, path)]
        lines.append(
            f"| `{method}` | `{path}` | {m['caller']} | {m['data']} | {m['side_effects']} | `{m['scope']}` | **{m['risk']}** |"
        )

    lines.extend([
        "",
        "## 2. Registered Agent Tools Matrix",
        "",
        "| Tool Name | Data Sensitivity | Side Effects | Permission Scope | Target Risk |",
        "|---|---|---|---|---|",
    ])
    for name in tools:
        m = TOOL_CLASSIFICATIONS[name]
        lines.append(
            f"| `{name}` | {m['data']} | {m['side_effects']} | `{m['scope']}` | **{m['risk']}** |"
        )

    lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate or verify RUDRA endpoint/tool inventory.")
    parser.add_argument("--check", action="store_true", help="Fail if any live route/tool is unclassified or stale.")
    args = parser.parse_args()

    result = validate_inventory()
    if not result["ok"]:
        print("INVENTORY MISMATCH:")
        if result["unclassified_endpoints"]:
            print("  Unclassified endpoints:", result["unclassified_endpoints"])
        if result["stale_endpoints"]:
            print("  Stale endpoint entries:", result["stale_endpoints"])
        if result["unclassified_tools"]:
            print("  Unclassified tools:", result["unclassified_tools"])
        if result["stale_tools"]:
            print("  Stale tool entries:", result["stale_tools"])
        return 1

    if not args.check:
        md = render_markdown(result["endpoints"], result["tools"])
        OUT_FILE.parent.mkdir(parents=True, exist_ok=True)
        OUT_FILE.write_text(md, encoding="utf-8")
        print(f"Wrote {OUT_FILE} ({len(result['endpoints'])} endpoints, {len(result['tools'])} tools).")
    else:
        print(f"Inventory check PASS ({len(result['endpoints'])} endpoints, {len(result['tools'])} tools).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
