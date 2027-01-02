"""Central Safety Policy Engine (Phase 0 / Ticket 05 — Blueprint Section 5)."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any

from app.core.config import ROOT_DIR, settings


class RiskTier(str, Enum):
    R0 = "R0"  # Read-only
    R1 = "R1"  # Reversible
    R2 = "R2"  # Sensitive (explicit approval required for high-impact mutations)
    R3 = "R3"  # Destructive / high impact (default deny unless explicitly enabled & approved)


@dataclass(frozen=True)
class ToolPolicySpec:
    risk_tier: RiskTier
    permission_scope: str
    timeout_seconds: int = 20


@dataclass(frozen=True)
class PolicyDecision:
    allowed: bool
    risk_tier: RiskTier
    scope: str
    reason: str
    requires_approval: bool = False


# Strict read-only PowerShell command allowlist (replaces blacklist-only filtering)
SAFE_SHELL_ALLOWLIST: frozenset[str] = frozenset({
    "get-date",
    "hostname",
    "whoami",
    "get-location",
    "pwd",
    "python --version",
    "git status",
    "git branch",
    "git rev-parse --short head",
})

# Characters that allow command chaining, subshells, redirection, or injection
SHELL_METACHAR_RE = re.compile(r"[;&|`$><\r\n]")

# Sensitive file names / path segments that must NEVER be read or exposed by file tools
SENSITIVE_PATH_PARTS: frozenset[str] = frozenset({
    ".env",
    ".git",
    ".ssh",
    "appdata",
    "credentials",
    "secrets",
    "id_rsa",
    "id_ed25519",
})

SENSITIVE_FILE_SUFFIXES: tuple[str, ...] = (".pem", ".key", ".p12", ".pfx", ".kdbx")

# Complete risk & scope table for all registered tools
TOOL_POLICY_MAP: dict[str, ToolPolicySpec] = {
    "get_system_status": ToolPolicySpec(RiskTier.R0, "system:read", 10),
    "diagnose_laptop_performance": ToolPolicySpec(RiskTier.R0, "system:read", 15),
    "get_network_status": ToolPolicySpec(RiskTier.R0, "system:read", 10),
    "get_health_status": ToolPolicySpec(RiskTier.R0, "wellness:read", 10),
    "list_running_applications": ToolPolicySpec(RiskTier.R0, "apps:read", 10),
    "list_open_windows": ToolPolicySpec(RiskTier.R0, "apps:read", 10),
    "switch_to_window": ToolPolicySpec(RiskTier.R1, "apps:focus", 10),
    "manage_window": ToolPolicySpec(RiskTier.R1, "apps:window", 10),
    "open_application": ToolPolicySpec(RiskTier.R1, "apps:open", 15),
    "close_application": ToolPolicySpec(RiskTier.R2, "apps:close", 15),
    "set_system_volume": ToolPolicySpec(RiskTier.R1, "system:settings", 10),
    "adjust_volume": ToolPolicySpec(RiskTier.R1, "system:settings", 10),
    "media_control": ToolPolicySpec(RiskTier.R1, "system:settings", 10),
    "set_screen_brightness": ToolPolicySpec(RiskTier.R1, "system:settings", 10),
    "set_clipboard_text": ToolPolicySpec(RiskTier.R1, "clipboard:write", 10),
    "get_clipboard_text": ToolPolicySpec(RiskTier.R2, "clipboard:read", 10),
    "lock_laptop": ToolPolicySpec(RiskTier.R2, "system:lock", 10),
    "sleep_laptop": ToolPolicySpec(RiskTier.R2, "system:power", 10),
    "press_hotkey": ToolPolicySpec(RiskTier.R2, "desktop:input", 10),
    "search_files": ToolPolicySpec(RiskTier.R0, "files:read", 15),
    "find_large_files": ToolPolicySpec(RiskTier.R0, "files:read", 20),
    "list_directory": ToolPolicySpec(RiskTier.R0, "files:read", 15),
    "grep_in_files": ToolPolicySpec(RiskTier.R0, "files:read", 20),
    "read_file_content": ToolPolicySpec(RiskTier.R2, "files:read", 15),
    "read_document": ToolPolicySpec(RiskTier.R2, "files:read", 25),
    "write_file_content": ToolPolicySpec(RiskTier.R2, "files:write", 15),
    "patch_file_content": ToolPolicySpec(RiskTier.R2, "files:write", 15),
    "git_project_status": ToolPolicySpec(RiskTier.R0, "project:read", 15),
    "git_project_diff": ToolPolicySpec(RiskTier.R0, "project:read", 15),
    "run_project_check": ToolPolicySpec(RiskTier.R1, "project:verify", 60),
    "download_file": ToolPolicySpec(RiskTier.R2, "files:read", 20),
    "upload_file": ToolPolicySpec(RiskTier.R2, "files:write", 20),
    "open_folder": ToolPolicySpec(RiskTier.R1, "files:open", 10),
    "open_url": ToolPolicySpec(RiskTier.R1, "browser:open", 10),
    "get_open_browser_tabs": ToolPolicySpec(RiskTier.R0, "browser:read", 15),
    "switch_browser_tab": ToolPolicySpec(RiskTier.R1, "browser:control", 15),
    "close_browser_tab": ToolPolicySpec(RiskTier.R2, "browser:control", 15),
    "inspect_web_page": ToolPolicySpec(RiskTier.R0, "browser:read", 15),
    "fill_web_form": ToolPolicySpec(RiskTier.R2, "browser:form", 15),
    "play_youtube_video": ToolPolicySpec(RiskTier.R1, "browser:open", 15),
    "search_web": ToolPolicySpec(RiskTier.R1, "browser:open", 10),
    "research_web": ToolPolicySpec(RiskTier.R0, "browser:read", 15),
    "capture_screen": ToolPolicySpec(RiskTier.R2, "screen:capture", 15),
    "run_command": ToolPolicySpec(RiskTier.R3, "shell:execute", 15),
    "remember_fact": ToolPolicySpec(RiskTier.R1, "memory:write", 15),
    "recall_memory": ToolPolicySpec(RiskTier.R0, "memory:read", 15),
    "get_user_profile": ToolPolicySpec(RiskTier.R0, "memory:read", 10),
    "speak_aloud": ToolPolicySpec(RiskTier.R1, "voice:speak", 15),
    "get_daily_briefing": ToolPolicySpec(RiskTier.R0, "briefing:read", 25),
    "check_unread_emails": ToolPolicySpec(RiskTier.R2, "email:read", 20),
    "get_inbox_summary": ToolPolicySpec(RiskTier.R2, "email:read", 25),
    "get_latest_news": ToolPolicySpec(RiskTier.R0, "news:read", 15),
    "analyze_news_and_market_impact": ToolPolicySpec(RiskTier.R0, "news:read", 25),
    "set_alarm": ToolPolicySpec(RiskTier.R1, "organizer:write", 10),
    "list_alarms": ToolPolicySpec(RiskTier.R0, "organizer:read", 10),
    "delete_alarm": ToolPolicySpec(RiskTier.R1, "organizer:write", 10),
    "add_schedule_item": ToolPolicySpec(RiskTier.R1, "organizer:write", 10),
    "get_today_schedule": ToolPolicySpec(RiskTier.R0, "organizer:read", 10),
    "complete_schedule_item": ToolPolicySpec(RiskTier.R1, "organizer:write", 10),
    "save_and_organize_idea": ToolPolicySpec(RiskTier.R1, "organizer:write", 20),
    "list_ideas": ToolPolicySpec(RiskTier.R0, "organizer:read", 10),
    "learn_topic_with_buddy": ToolPolicySpec(RiskTier.R1, "organizer:write", 25),
    "queue_night_shift_task": ToolPolicySpec(RiskTier.R1, "organizer:write", 15),
    "get_night_shift_reports": ToolPolicySpec(RiskTier.R0, "organizer:read", 10),
    "discover_top_stocks": ToolPolicySpec(RiskTier.R0, "trader:read", 25),
    "analyze_stock": ToolPolicySpec(RiskTier.R0, "trader:read", 25),
    "copycat_superinvestor_13f": ToolPolicySpec(RiskTier.R0, "trader:read", 25),
    "track_congress_pelosi_trades": ToolPolicySpec(RiskTier.R0, "trader:read", 25),
    "size_and_risk_check_portfolio": ToolPolicySpec(RiskTier.R0, "trader:read", 15),
    "get_portfolio_summary": ToolPolicySpec(RiskTier.R0, "trader:read", 10),
    "execute_stock_trade": ToolPolicySpec(RiskTier.R3, "trader:execute", 20),
    "get_phone_status": ToolPolicySpec(RiskTier.R0, "phone:read", 10),
    "control_android_phone": ToolPolicySpec(RiskTier.R2, "phone:control", 15),
    "call_or_message_on_phone": ToolPolicySpec(RiskTier.R3, "phone:comms", 15),
    "build_test_and_deploy_code": ToolPolicySpec(RiskTier.R3, "devpilot:execute", 60),
    "write_or_edit_code_file": ToolPolicySpec(RiskTier.R2, "devpilot:write", 20),
    "deploy_workspace_to_cloud": ToolPolicySpec(RiskTier.R3, "devpilot:deploy", 30),
    # Phase 4 Controlled Computer-Use (feature-flagged, disabled by default)
    "observe_desktop_state": ToolPolicySpec(RiskTier.R0, "computer_use:observe", 10),
    "open_approved_project": ToolPolicySpec(RiskTier.R1, "computer_use:project", 15),
    "verify_project_health": ToolPolicySpec(RiskTier.R0, "computer_use:health", 15),
    "computer_use_click_target": ToolPolicySpec(RiskTier.R2, "computer_use:input", 10),
    "computer_use_type_text": ToolPolicySpec(RiskTier.R2, "computer_use:input", 10),
    "computer_use_scroll": ToolPolicySpec(RiskTier.R2, "computer_use:input", 10),
    # Connected GitHub read-only tools (backed by EncryptedCredentialVault + ExecutionBroker)
    "github_account_status": ToolPolicySpec(RiskTier.R0, "github:read", 15),
    "github_list_repositories": ToolPolicySpec(RiskTier.R0, "github:read", 25),
    "github_get_repository": ToolPolicySpec(RiskTier.R0, "github:read", 15),
    "github_list_issues": ToolPolicySpec(RiskTier.R0, "github:read", 15),
    "github_list_pull_requests": ToolPolicySpec(RiskTier.R0, "github:read", 15),
    "github_create_repository": ToolPolicySpec(RiskTier.R2, "github:write", 20),
    "github_push_local_folder": ToolPolicySpec(RiskTier.R2, "github:write", 60),
    "github_confirm_action": ToolPolicySpec(RiskTier.R2, "github:approve", 60),
    "github_discover_repo_skills": ToolPolicySpec(RiskTier.R0, "github:read", 25),
    "github_search_skill_repos": ToolPolicySpec(RiskTier.R0, "github:read", 20),
    "quarantine_github_skill": ToolPolicySpec(RiskTier.R1, "skills:import", 30),
    "confirm_and_install_skill": ToolPolicySpec(RiskTier.R2, "skills:approve", 20),
    "list_skills_status": ToolPolicySpec(RiskTier.R0, "skills:read", 10),
    "reject_quarantined_skill": ToolPolicySpec(RiskTier.R1, "skills:admin", 10),
    # Connected Vercel deployment connector tools (vault-backed + exact-content approval for writes)
    "vercel_account_status": ToolPolicySpec(RiskTier.R0, "vercel:read", 15),
    "vercel_list_projects": ToolPolicySpec(RiskTier.R0, "vercel:read", 20),
    "vercel_list_deployments": ToolPolicySpec(RiskTier.R0, "vercel:read", 20),
    "vercel_get_deployment_logs": ToolPolicySpec(RiskTier.R0, "vercel:read", 25),
    "vercel_list_env_vars": ToolPolicySpec(RiskTier.R0, "vercel:read", 15),
    "vercel_set_env_var": ToolPolicySpec(RiskTier.R2, "vercel:write", 20),
    "vercel_create_project": ToolPolicySpec(RiskTier.R2, "vercel:write", 20),
    "vercel_trigger_deploy": ToolPolicySpec(RiskTier.R2, "vercel:write", 25),
    "vercel_confirm_action": ToolPolicySpec(RiskTier.R2, "vercel:approve", 25),
    # Wired Phase 7 external connectors (vault-backed + exact-content approval for external writes)
    "calendar_list_events": ToolPolicySpec(RiskTier.R0, "calendar:read", 15),
    "calendar_create_event": ToolPolicySpec(RiskTier.R2, "calendar:write", 20),
    "gmail_search_messages": ToolPolicySpec(RiskTier.R0, "gmail:read", 20),
    "gmail_create_draft": ToolPolicySpec(RiskTier.R1, "gmail:draft", 20),
    "gmail_send_message": ToolPolicySpec(RiskTier.R2, "gmail:send", 20),
    "whatsapp_draft_message": ToolPolicySpec(RiskTier.R1, "whatsapp:draft", 15),
    "whatsapp_send_message": ToolPolicySpec(RiskTier.R2, "whatsapp:send", 20),
    "linkedin_get_profile": ToolPolicySpec(RiskTier.R0, "linkedin:read", 15),
    "linkedin_publish_post": ToolPolicySpec(RiskTier.R2, "linkedin:write", 20),
    "instagram_get_account": ToolPolicySpec(RiskTier.R0, "instagram:read", 15),
    "instagram_publish_media": ToolPolicySpec(RiskTier.R2, "instagram:write", 20),
    "jobs_search_matches": ToolPolicySpec(RiskTier.R0, "jobs:read", 25),
    "jobs_draft_application": ToolPolicySpec(RiskTier.R1, "jobs:draft", 20),
    "jobs_record_submission": ToolPolicySpec(RiskTier.R2, "jobs:apply", 20),
    "vidora_submit_video": ToolPolicySpec(RiskTier.R1, "vidora:write", 20),
    "vidora_get_summary": ToolPolicySpec(RiskTier.R0, "vidora:read", 20),
    "vidora_ask_video": ToolPolicySpec(RiskTier.R0, "vidora:read", 20),
    "connector_confirm_action": ToolPolicySpec(RiskTier.R2, "connectors:approve", 25),
    # Persistent cross-session project tasks & MCP bridge status
    "create_project_task": ToolPolicySpec(RiskTier.R1, "tasks:write", 15),
    "list_project_tasks": ToolPolicySpec(RiskTier.R0, "tasks:read", 15),
    "update_project_task": ToolPolicySpec(RiskTier.R1, "tasks:write", 15),
    "mcp_list_servers_and_tools": ToolPolicySpec(RiskTier.R0, "mcp:read", 15),
    "mcp_connect_server": ToolPolicySpec(RiskTier.R2, "mcp:connect", 20),
    # Standalone Stock Analysis Studio & Job Hunter Suite tools
    "stock_customized_dashboard": ToolPolicySpec(RiskTier.R0, "trader:read", 30),
    "stock_customize_view": ToolPolicySpec(RiskTier.R1, "trader:write", 15),
    "stock_analyze_with_chart": ToolPolicySpec(RiskTier.R0, "trader:read", 30),
    "stock_learn_lesson": ToolPolicySpec(RiskTier.R0, "trader:read", 25),
    "stock_paper_trade": ToolPolicySpec(RiskTier.R1, "trader:paper", 25),
    "job_scout_remote_and_freelance": ToolPolicySpec(RiskTier.R0, "jobs:read", 35),
    "job_build_or_tailor_resume": ToolPolicySpec(RiskTier.R1, "jobs:draft", 25),
    "job_prepare_for_role": ToolPolicySpec(RiskTier.R0, "jobs:read", 20),
    "job_analyze_my_fit": ToolPolicySpec(RiskTier.R0, "jobs:read", 15),
    # Obscura lightweight browser & personal-account handoff tools (zero Meta Business / zero password storage)
    "obscura_browser_status": ToolPolicySpec(RiskTier.R0, "browser:read", 10),
    "manage_personal_contact": ToolPolicySpec(RiskTier.R1, "contacts:write", 10),
    "whatsapp_personal_compose": ToolPolicySpec(RiskTier.R1, "whatsapp:personal", 15),
    "linkedin_personal_compose": ToolPolicySpec(RiskTier.R1, "linkedin:personal", 15),
}


def get_approved_roots() -> list[Path]:
    """Returns resolved filesystem roots approved for file tools."""
    raw = (os.environ.get("RUDRA_APPROVED_ROOTS") or settings.RUDRA_APPROVED_ROOTS or "").strip()
    if raw:
        parts = [p.strip() for p in re.split(r"[;,]", raw) if p.strip()]
        roots = [Path(p).expanduser().resolve() for p in parts]
        return roots
    home = Path.home()
    candidates = [
        ROOT_DIR.resolve(),
        (home / "Desktop").resolve(),
        (home / "Documents").resolve(),
        (home / "Downloads").resolve(),
        (home / "Pictures").resolve(),
        (home / "Music").resolve(),
        (home / "Videos").resolve(),
    ]
    onedrive = home / "OneDrive"
    if onedrive.exists():
        for sub in ("Desktop", "Documents", "Pictures"):
            od_sub = (onedrive / sub).resolve()
            if od_sub.exists():
                candidates.append(od_sub)
    return list(dict.fromkeys(candidates))


def is_sensitive_path(path: Path) -> bool:
    """Returns True if the path targets secrets, credentials, or sensitive directories."""
    lower_parts = [p.lower() for p in path.parts]
    for part in lower_parts:
        if part in SENSITIVE_PATH_PARTS or part.startswith(".env"):
            return True
    name_low = path.name.lower()
    if name_low.endswith(SENSITIVE_FILE_SUFFIXES):
        return True
    return "secret" in name_low or "credential" in name_low or "password" in name_low


def validate_filesystem_path(raw_path: str) -> tuple[bool, Path | None, str]:
    """
    Normalizes and validates a filesystem path against approved roots and sensitive-file exclusions.
    Blocks path traversal (../), unapproved roots, and secret files like .env.
    """
    if not raw_path or not raw_path.strip():
        return False, None, "Empty path is not allowed."
    try:
        resolved = Path(raw_path).expanduser().resolve()
    except Exception as exc:
        return False, None, f"Invalid path: {exc}"

    if is_sensitive_path(resolved):
        return False, None, f"Access denied to sensitive path '{resolved.name}'."

    approved = get_approved_roots()
    for root in approved:
        try:
            resolved.relative_to(root)
            return True, resolved, "ok"
        except ValueError:
            continue

    return False, None, f"Path '{resolved}' is outside approved filesystem roots."


def validate_shell_command(command: str, *, allow_arbitrary: bool = False) -> tuple[bool, str]:
    """
    Validates a shell command using strict allowlisting (never blacklist-only).
    Blocks command chaining/metacharacters and non-allowlisted commands by default.
    """
    cleaned = (command or "").strip()
    if not cleaned:
        return False, "Empty command is not allowed."

    if SHELL_METACHAR_RE.search(cleaned):
        return False, "Shell metacharacters (;, |, &, `, $, >, <, newlines) are blocked by policy."

    normalized = " ".join(cleaned.lower().split())
    if normalized in SAFE_SHELL_ALLOWLIST:
        return True, "allowlisted"

    if allow_arbitrary:
        return True, "explicitly_enabled"

    return (
        False,
        (
            f"Command '{cleaned}' is not in the read-only allowlist. "
            "Unrestricted PowerShell is disabled by policy (RUDRA_ALLOW_ARBITRARY_SHELL=false)."
        ),
    )


class SafetyPolicyEngine:
    """Central policy evaluator invoked before any tool execution."""

    def get_tool_spec(self, tool_name: str) -> ToolPolicySpec | None:
        return TOOL_POLICY_MAP.get(tool_name)

    def evaluate_tool_call(
        self,
        tool_name: str,
        arguments: dict[str, Any] | None = None,
        *,
        approved: bool = False,
    ) -> PolicyDecision:
        args = arguments or {}
        spec = self.get_tool_spec(tool_name)
        if spec is None:
            return PolicyDecision(
                allowed=False,
                risk_tier=RiskTier.R3,
                scope="unknown",
                reason=f"Tool '{tool_name}' has no registered safety policy.",
                requires_approval=True,
            )

        # 1. Kill switch: Live trading disabled by default (Blueprint Section 17)
        if tool_name == "execute_stock_trade":
            allow_live = settings.RUDRA_ALLOW_LIVE_TRADING or os.environ.get("RUDRA_ALLOW_LIVE_TRADING", "").lower() == "true"
            if not allow_live:
                return PolicyDecision(
                    allowed=False,
                    risk_tier=spec.risk_tier,
                    scope=spec.permission_scope,
                    reason="Live/autonomous stock trade execution is disabled by policy (RUDRA_ALLOW_LIVE_TRADING=false).",
                    requires_approval=True,
                )
            if not approved:
                return PolicyDecision(
                    allowed=False,
                    risk_tier=spec.risk_tier,
                    scope=spec.permission_scope,
                    reason="Trade execution requires explicit step-up approval.",
                    requires_approval=True,
                )

        # 2. Kill switch: DevPilot write/execute/deploy disabled by default
        if tool_name in ("build_test_and_deploy_code", "write_or_edit_code_file", "deploy_workspace_to_cloud"):
            allow_dp = settings.RUDRA_ALLOW_DEVPILOT_MUTATIONS or os.environ.get("RUDRA_ALLOW_DEVPILOT_MUTATIONS", "").lower() == "true"
            if not allow_dp:
                return PolicyDecision(
                    allowed=False,
                    risk_tier=spec.risk_tier,
                    scope=spec.permission_scope,
                    reason=f"Tool '{tool_name}' is disabled by policy (RUDRA_ALLOW_DEVPILOT_MUTATIONS=false).",
                    requires_approval=True,
                )
            if not approved:
                return PolicyDecision(
                    allowed=False,
                    risk_tier=spec.risk_tier,
                    scope=spec.permission_scope,
                    reason=f"Tool '{tool_name}' requires explicit approval.",
                    requires_approval=True,
                )

        # 3. Shell command strict allowlist
        if tool_name == "run_command":
            allow_arb = (
                settings.RUDRA_ALLOW_ARBITRARY_SHELL
                or os.environ.get("RUDRA_ALLOW_ARBITRARY_SHELL", "").lower() == "true"
            ) and approved
            ok, reason = validate_shell_command(str(args.get("command", "")), allow_arbitrary=allow_arb)
            if not ok:
                return PolicyDecision(
                    allowed=False,
                    risk_tier=RiskTier.R3,
                    scope=spec.permission_scope,
                    reason=reason,
                    requires_approval=True,
                )
            return PolicyDecision(allowed=True, risk_tier=RiskTier.R0, scope=spec.permission_scope, reason=reason)

        # 4. Filesystem path boundary & sensitive-file protection
        if tool_name in ("read_file_content", "read_document", "download_file", "write_file_content", "patch_file_content"):
            raw_fp = str(args.get("file_path", ""))
            if tool_name in ("read_file_content", "read_document", "write_file_content", "patch_file_content"):
                from app.tools.file_tools import _resolve_approved_path

                raw_fp = _resolve_approved_path(raw_fp, for_write=(tool_name in ("write_file_content", "patch_file_content")))
            ok, _, reason = validate_filesystem_path(raw_fp)
            if not ok:
                return PolicyDecision(allowed=False, risk_tier=spec.risk_tier, scope=spec.permission_scope, reason=reason)
        elif tool_name == "upload_file":
            ok, _, reason = validate_filesystem_path(str(args.get("target_path", "")))
            if not ok:
                return PolicyDecision(allowed=False, risk_tier=spec.risk_tier, scope=spec.permission_scope, reason=reason)
        elif tool_name in ("list_directory", "grep_in_files"):
            dir_path = str(args.get("dir_path", "") or "").strip()
            if dir_path:
                from app.tools.file_tools import _resolve_approved_path

                resolved_dir = _resolve_approved_path(dir_path, for_write=False)
                ok, _, reason = validate_filesystem_path(resolved_dir)
                if not ok:
                    return PolicyDecision(allowed=False, risk_tier=spec.risk_tier, scope=spec.permission_scope, reason=reason)
        elif tool_name in ("git_project_status", "git_project_diff", "run_project_check"):
            proj_dir = str(args.get("project_dir", "") or "").strip()
            if proj_dir:
                from app.tools.file_tools import _resolve_approved_path

                resolved_dir = _resolve_approved_path(proj_dir, for_write=False)
                ok, _, reason = validate_filesystem_path(resolved_dir)
                if not ok:
                    return PolicyDecision(allowed=False, risk_tier=spec.risk_tier, scope=spec.permission_scope, reason=reason)
        elif tool_name in ("search_files", "find_large_files"):
            root_dir = str(args.get("root_dir", "") or "").strip()
            if root_dir and root_dir.lower() not in {"desktop", "downloads", "documents"}:
                ok, _, reason = validate_filesystem_path(root_dir)
                if not ok:
                    return PolicyDecision(allowed=False, risk_tier=spec.risk_tier, scope=spec.permission_scope, reason=reason)
        elif tool_name == "open_folder":
            folder_name = str(args.get("folder_name", "Desktop") or "Desktop").strip()
            safe_aliases = {"desktop", "downloads", "documents", "pictures", "music", "videos"}
            if folder_name.lower() not in safe_aliases:
                ok, _, reason = validate_filesystem_path(folder_name)
                if not ok:
                    return PolicyDecision(allowed=False, risk_tier=spec.risk_tier, scope=spec.permission_scope, reason=reason)

        # 4b. Feature flags for Phase 4 Computer-Use subsystem (disabled by default per Blueprint Section 13)
        if tool_name in (
            "observe_desktop_state",
            "open_approved_project",
            "verify_project_health",
            "computer_use_click_target",
            "computer_use_type_text",
            "computer_use_scroll",
        ):
            from app.computer_use.controller import is_computer_use_enabled, is_drive_mode_enabled

            if not is_computer_use_enabled():
                return PolicyDecision(
                    allowed=False,
                    risk_tier=spec.risk_tier,
                    scope=spec.permission_scope,
                    reason=(
                        f"Computer-use tool '{tool_name}' is disabled by default "
                        "(set COMPUTER_USE_ENABLED=true to enable controlled computer-use)."
                    ),
                    requires_approval=True,
                )
            if tool_name in ("computer_use_click_target", "computer_use_type_text", "computer_use_scroll") and not is_drive_mode_enabled():
                return PolicyDecision(
                    allowed=False,
                    risk_tier=spec.risk_tier,
                    scope=spec.permission_scope,
                    reason=(
                        "Active UI input requires bounded Drive mode "
                        "(set COMPUTER_USE_ALLOW_DRIVE=true after safety verification)."
                    ),
                    requires_approval=True,
                )

        # 4c. Phase 8 per-integration kill switches (no bypass across v1, v2, or MCP)
        from app.integrations.registry import integration_registry

        integ_ok, _, integ_reason = integration_registry.check_tool_allowed(tool_name)
        if not integ_ok:
            return PolicyDecision(
                allowed=False,
                risk_tier=spec.risk_tier,
                scope=spec.permission_scope,
                reason=integ_reason,
                requires_approval=True,
            )

        # 5. Remaining R3 tools default-deny without explicit approval
        if spec.risk_tier == RiskTier.R3 and not approved:
            return PolicyDecision(
                allowed=False,
                risk_tier=spec.risk_tier,
                scope=spec.permission_scope,
                reason=f"High-impact tool '{tool_name}' (R3) requires explicit approval.",
                requires_approval=True,
            )

        return PolicyDecision(allowed=True, risk_tier=spec.risk_tier, scope=spec.permission_scope, reason="allowed")


safety_policy_engine = SafetyPolicyEngine()
