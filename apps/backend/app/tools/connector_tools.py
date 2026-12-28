"""Chat tools wiring all 7 built-in Phase 7 connectors (Calendar, Gmail OAuth, WhatsApp, LinkedIn, Instagram, Jobs, Vidora)
through the EncryptedCredentialVault & exact-content Approval Gateway."""
from __future__ import annotations

import threading
from datetime import datetime, timezone
from typing import Any

from app.adapters import (
    calendar_adapter,
    gmail_adapter,
    job_search_adapter,
    register_all_phase7_connectors,
    social_adapter,
    vidora_adapter,
    whatsapp_adapter,
)
from app.capabilities.policy import capability_policy_gateway
from app.capabilities.vault import credential_vault
from app.tools.registry import tool_registry

_PENDING_LOCK = threading.Lock()
_PENDING_ACTIONS: dict[str, dict[str, Any]] = {}


def _ensure_registered() -> None:
    register_all_phase7_connectors()


def _resolve_vault_handle(provider: str, account_id: str | None = None) -> tuple[str | None, str]:
    refs = credential_vault.list_references(provider=provider)
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    active: list[dict[str, Any]] = []
    for ref in refs:
        if ref.get("revoked"):
            continue
        exp_raw = ref.get("expires_at")
        if exp_raw:
            try:
                exp_dt = datetime.fromisoformat(str(exp_raw).replace("Z", "+00:00")).replace(tzinfo=None)
                if exp_dt < now:
                    continue
            except Exception:
                pass
        active.append(ref)
    if not active:
        return None, account_id or "default"
    if account_id:
        for ref in active:
            if ref.get("account_id") == account_id:
                return str(ref["handle"]), str(ref.get("account_id") or "default")
    return str(active[0]["handle"]), str(active[0].get("account_id") or "default")


def _not_connected(provider_label: str, provider_key: str) -> dict[str, Any]:
    return {
        "status": "not_connected",
        "connected": False,
        "provider": provider_key,
        "message": (
            f"{provider_label} is not connected in the encrypted Credential Vault yet. "
            f"Open Capability Hub -> Connected Platforms -> {provider_label} to link your account."
        ),
    }


def record_pending_connector_action(
    approval_id: str,
    *,
    provider: str,
    capability_id: str,
    arguments: dict[str, Any],
    account_id: str = "default",
    credential_handle: str | None = None,
    summary: str = "",
) -> None:
    with _PENDING_LOCK:
        _PENDING_ACTIONS[approval_id] = {
            "approval_id": approval_id,
            "provider": provider,
            "capability_id": capability_id,
            "arguments": dict(arguments),
            "account_id": account_id,
            "credential_handle": credential_handle,
            "summary": summary or capability_id,
        }


def get_pending_connector_action(approval_id: str | None = None) -> dict[str, Any] | None:
    with _PENDING_LOCK:
        if approval_id:
            return _PENDING_ACTIONS.get(approval_id)
        if not _PENDING_ACTIONS:
            return None
        last_key = list(_PENDING_ACTIONS.keys())[-1]
        return _PENDING_ACTIONS.get(last_key)


def pop_pending_connector_action(approval_id: str) -> dict[str, Any] | None:
    with _PENDING_LOCK:
        return _PENDING_ACTIONS.pop(approval_id, None)


def _handle_adapter_result(
    res: Any,
    *,
    provider: str,
    capability_id: str,
    arguments: dict[str, Any],
    account_id: str = "default",
    credential_handle: str | None = None,
    summary: str = "",
) -> dict[str, Any]:
    if getattr(res, "status", "") == "approval_required" and getattr(res, "approval_id", None):
        aid = str(res.approval_id)
        record_pending_connector_action(
            aid,
            provider=provider,
            capability_id=capability_id,
            arguments=arguments,
            account_id=account_id,
            credential_handle=credential_handle,
            summary=summary or capability_id,
        )
        return {
            "status": "approval_required",
            "approval_id": aid,
            "provider": provider,
            "capability_id": capability_id,
            "summary": summary or capability_id,
            "arguments": arguments,
        }
    if not getattr(res, "success", False):
        return {"status": "error", "message": getattr(res, "error", None) or f"{capability_id} failed."}
    data = dict(getattr(res, "output", None) or {})
    data["status"] = "success"
    return data


# --- 1. Google Calendar ---

@tool_registry.register(
    name="calendar_list_events",
    description="Lists upcoming Google Calendar events and meetings from the connected primary calendar.",
)
def calendar_list_events(time_min: str = "", limit: int = 10) -> dict[str, Any]:
    _ensure_registered()
    handle, acc = _resolve_vault_handle("calendar")
    if not handle:
        return _not_connected("Google Calendar", "calendar")
    args: dict[str, Any] = {"limit": limit}
    if time_min:
        args["time_min"] = time_min
    res = calendar_adapter.invoke("calendar.list_events", args, account_id=acc, credential_handle=handle, actor="agent")
    return _handle_adapter_result(res, provider="calendar", capability_id="calendar.list_events", arguments=args)


@tool_registry.register(
    name="calendar_create_event",
    description="Proposes creating a Google Calendar event (ISO timestamps). Requires explicit user confirmation via connector_confirm_action.",
)
def calendar_create_event(
    summary: str,
    start_iso: str,
    end_iso: str,
    attendees: list[str] | None = None,
) -> dict[str, Any]:
    _ensure_registered()
    handle, acc = _resolve_vault_handle("calendar")
    if not handle:
        return _not_connected("Google Calendar", "calendar")
    args: dict[str, Any] = {"summary": summary, "start_iso": start_iso, "end_iso": end_iso}
    if attendees:
        args["attendees"] = attendees
    res = calendar_adapter.invoke("calendar.create_event", args, account_id=acc, credential_handle=handle, actor="agent")
    return _handle_adapter_result(
        res,
        provider="calendar",
        capability_id="calendar.create_event",
        arguments=args,
        account_id=acc,
        credential_handle=handle,
        summary=f"Create Calendar event '{summary}' ({start_iso} -> {end_iso})",
    )


# --- 2. Gmail OAuth (Search / Draft / Approval-Gated Send) ---

@tool_registry.register(
    name="gmail_search_messages",
    description="Searches Gmail messages via the connected OAuth Gmail account and returns sender, subject, and snippet.",
)
def gmail_search_messages(query: str = "is:unread", limit: int = 8) -> dict[str, Any]:
    _ensure_registered()
    handle, acc = _resolve_vault_handle("gmail")
    if not handle:
        return _not_connected("Gmail OAuth", "gmail")
    args = {"query": query, "limit": limit}
    res = gmail_adapter.invoke("gmail.search_messages", args, account_id=acc, credential_handle=handle, actor="agent")
    return _handle_adapter_result(res, provider="gmail", capability_id="gmail.search_messages", arguments=args)


@tool_registry.register(
    name="gmail_create_draft",
    description="Creates an unsent private Gmail draft for review (never sends automatically).",
)
def gmail_create_draft(to: str, subject: str, body: str) -> dict[str, Any]:
    _ensure_registered()
    handle, acc = _resolve_vault_handle("gmail")
    if not handle:
        return _not_connected("Gmail OAuth", "gmail")
    args = {"to": to, "subject": subject, "body": body}
    res = gmail_adapter.invoke("gmail.create_draft", args, account_id=acc, credential_handle=handle, actor="agent")
    return _handle_adapter_result(res, provider="gmail", capability_id="gmail.create_draft", arguments=args)


@tool_registry.register(
    name="gmail_send_message",
    description="Proposes sending an email via Gmail OAuth. Requires explicit exact-content user confirmation before sending.",
)
def gmail_send_message(to: str, subject: str, body: str) -> dict[str, Any]:
    _ensure_registered()
    handle, acc = _resolve_vault_handle("gmail")
    if not handle:
        return _not_connected("Gmail OAuth", "gmail")
    args = {"to": to, "subject": subject, "body": body}
    res = gmail_adapter.invoke("gmail.send_message", args, account_id=acc, credential_handle=handle, actor="agent")
    return _handle_adapter_result(
        res,
        provider="gmail",
        capability_id="gmail.send_message",
        arguments=args,
        account_id=acc,
        credential_handle=handle,
        summary=f"Send email to `{to}` with subject '{subject}'",
    )


# --- 3. WhatsApp Business Cloud ---

@tool_registry.register(
    name="whatsapp_draft_message",
    description="Prepares a WhatsApp Business outbound draft with opt-in & 24h window verification (never sends).",
)
def whatsapp_draft_message(recipient_e164: str, text: str = "", template_name: str = "") -> dict[str, Any]:
    _ensure_registered()
    handle, acc = _resolve_vault_handle("whatsapp")
    if not handle:
        return _not_connected("WhatsApp Business", "whatsapp")
    args: dict[str, Any] = {"recipient_e164": recipient_e164}
    if text:
        args["text"] = text
    if template_name:
        args["template_name"] = template_name
    res = whatsapp_adapter.invoke("whatsapp.draft_message", args, account_id=acc, credential_handle=handle, actor="agent")
    return _handle_adapter_result(res, provider="whatsapp", capability_id="whatsapp.draft_message", arguments=args)


@tool_registry.register(
    name="whatsapp_send_message",
    description="Proposes sending a WhatsApp Business message (requires opt-in, 24h window/template, and explicit confirmation).",
)
def whatsapp_send_message(
    phone_number_id: str,
    recipient_e164: str,
    text: str = "",
    template_name: str = "",
) -> dict[str, Any]:
    _ensure_registered()
    handle, acc = _resolve_vault_handle("whatsapp")
    if not handle:
        return _not_connected("WhatsApp Business", "whatsapp")
    args: dict[str, Any] = {"phone_number_id": phone_number_id, "recipient_e164": recipient_e164}
    if text:
        args["text"] = text
    if template_name:
        args["template_name"] = template_name
    res = whatsapp_adapter.invoke("whatsapp.send_message", args, account_id=acc, credential_handle=handle, actor="agent")
    return _handle_adapter_result(
        res,
        provider="whatsapp",
        capability_id="whatsapp.send_message",
        arguments=args,
        account_id=acc,
        credential_handle=handle,
        summary=f"Send WhatsApp message to `{recipient_e164}`",
    )


# --- 4. LinkedIn & Instagram ---

@tool_registry.register(
    name="linkedin_get_profile",
    description="Reads the connected LinkedIn user profile metadata.",
)
def linkedin_get_profile() -> dict[str, Any]:
    _ensure_registered()
    handle, acc = _resolve_vault_handle("linkedin")
    if not handle:
        return _not_connected("LinkedIn", "linkedin")
    res = social_adapter.invoke("linkedin.get_profile", {}, account_id=acc, credential_handle=handle, actor="agent")
    return _handle_adapter_result(res, provider="linkedin", capability_id="linkedin.get_profile", arguments={})


@tool_registry.register(
    name="linkedin_publish_post",
    description="Proposes publishing a LinkedIn text post. Requires explicit user confirmation before publishing.",
)
def linkedin_publish_post(author_urn: str, text: str, visibility: str = "PUBLIC") -> dict[str, Any]:
    _ensure_registered()
    handle, acc = _resolve_vault_handle("linkedin")
    if not handle:
        return _not_connected("LinkedIn", "linkedin")
    args = {"author_urn": author_urn, "text": text, "visibility": visibility}
    res = social_adapter.invoke("linkedin.publish_post", args, account_id=acc, credential_handle=handle, actor="agent")
    return _handle_adapter_result(
        res,
        provider="linkedin",
        capability_id="linkedin.publish_post",
        arguments=args,
        account_id=acc,
        credential_handle=handle,
        summary=f"Publish LinkedIn post ({visibility}): '{text[:80]}'",
    )


@tool_registry.register(
    name="instagram_get_account",
    description="Reads connected Instagram Business/Creator account profile metadata.",
)
def instagram_get_account(ig_user_id: str) -> dict[str, Any]:
    _ensure_registered()
    handle, acc = _resolve_vault_handle("instagram")
    if not handle:
        return _not_connected("Instagram", "instagram")
    args = {"ig_user_id": ig_user_id}
    res = social_adapter.invoke("instagram.get_account", args, account_id=acc, credential_handle=handle, actor="agent")
    return _handle_adapter_result(res, provider="instagram", capability_id="instagram.get_account", arguments=args)


@tool_registry.register(
    name="instagram_publish_media",
    description="Proposes publishing an Instagram image post. Requires explicit user confirmation before publishing.",
)
def instagram_publish_media(ig_user_id: str, image_url: str, caption: str) -> dict[str, Any]:
    _ensure_registered()
    handle, acc = _resolve_vault_handle("instagram")
    if not handle:
        return _not_connected("Instagram", "instagram")
    args = {"ig_user_id": ig_user_id, "image_url": image_url, "caption": caption}
    res = social_adapter.invoke("instagram.publish_media", args, account_id=acc, credential_handle=handle, actor="agent")
    return _handle_adapter_result(
        res,
        provider="instagram",
        capability_id="instagram.publish_media",
        arguments=args,
        account_id=acc,
        credential_handle=handle,
        summary=f"Publish Instagram post to `{ig_user_id}`: '{caption[:80]}'",
    )


# --- 5. Job Search & Application Tracker ---

@tool_registry.register(
    name="jobs_search_matches",
    description="Searches permitted public job feeds, flags scam signals, and scores matches against your verified career profile.",
)
def jobs_search_matches(query: str = "software engineer", profile_id: str = "", limit: int = 8) -> dict[str, Any]:
    _ensure_registered()
    args: dict[str, Any] = {"query": query, "limit": limit}
    if profile_id:
        args["profile_id"] = profile_id
    res = job_search_adapter.invoke("jobs.search_permitted_feeds", args, actor="agent")
    return _handle_adapter_result(res, provider="jobs", capability_id="jobs.search_permitted_feeds", arguments=args)


@tool_registry.register(
    name="jobs_draft_application",
    description="Drafts a tailored cover note grounded strictly in verified career profile facts (never fabricates claims).",
)
def jobs_draft_application(
    company: str,
    role: str,
    location: str = "",
    source_url: str = "",
    profile_id: str = "",
    required_skills: list[str] | None = None,
) -> dict[str, Any]:
    _ensure_registered()
    args: dict[str, Any] = {"company": company, "role": role}
    if location:
        args["location"] = location
    if source_url:
        args["source_url"] = source_url
    if profile_id:
        args["profile_id"] = profile_id
    if required_skills:
        args["required_skills"] = required_skills
    res = job_search_adapter.invoke("jobs.draft_application", args, actor="agent")
    return _handle_adapter_result(res, provider="jobs", capability_id="jobs.draft_application", arguments=args)


@tool_registry.register(
    name="jobs_record_submission",
    description="Proposes recording/submitting a job application (T3: requires explicit human confirmation).",
)
def jobs_record_submission(application_id: str, company: str, role: str, follow_up_date: str = "") -> dict[str, Any]:
    _ensure_registered()
    args: dict[str, Any] = {"application_id": application_id, "company": company, "role": role}
    if follow_up_date:
        args["follow_up_date"] = follow_up_date
    res = job_search_adapter.invoke("jobs.record_submission", args, actor="agent")
    return _handle_adapter_result(
        res,
        provider="jobs",
        capability_id="jobs.record_submission",
        arguments=args,
        summary=f"Submit/record job application for {role} at {company}",
    )


# --- 6. Vidora Video Intelligence ---

@tool_registry.register(
    name="vidora_submit_video",
    description="Submits a video URL to Vidora for AI summarization, chapters, and study notes.",
)
def vidora_submit_video(video_url: str) -> dict[str, Any]:
    _ensure_registered()
    handle, acc = _resolve_vault_handle("vidora")
    args = {"video_url": video_url}
    res = vidora_adapter.invoke("vidora.submit_video", args, user_id=acc, credential_handle=handle, actor="agent")
    return _handle_adapter_result(res, provider="vidora", capability_id="vidora.submit_video", arguments=args)


@tool_registry.register(
    name="vidora_get_summary",
    description="Fetches the AI summary for a processed Vidora video ID.",
)
def vidora_get_summary(video_id: str) -> dict[str, Any]:
    _ensure_registered()
    handle, acc = _resolve_vault_handle("vidora")
    args = {"video_id": video_id}
    res = vidora_adapter.invoke("vidora.get_summary", args, user_id=acc, credential_handle=handle, actor="agent")
    return _handle_adapter_result(res, provider="vidora", capability_id="vidora.get_summary", arguments=args)


@tool_registry.register(
    name="vidora_ask_video",
    description="Asks a specific question about a video indexed in Vidora.",
)
def vidora_ask_video(video_id: str, question: str) -> dict[str, Any]:
    _ensure_registered()
    handle, acc = _resolve_vault_handle("vidora")
    args = {"video_id": video_id, "question": question}
    res = vidora_adapter.invoke("vidora.ask_video", args, user_id=acc, credential_handle=handle, actor="agent")
    return _handle_adapter_result(res, provider="vidora", capability_id="vidora.ask_video", arguments=args)


# --- 7. Unified Connector Confirmation Tool ---

@tool_registry.register(
    name="connector_confirm_action",
    description="Approves or rejects a pending Calendar, Gmail, WhatsApp, LinkedIn, Instagram, or Job application action.",
)
def connector_confirm_action(approval_id: str = "", approve: bool = True) -> dict[str, Any]:
    _ensure_registered()
    pending = get_pending_connector_action(approval_id or None)
    if pending is None:
        return {"status": "error", "message": "No pending connector action found waiting for confirmation."}
    aid = str(pending["approval_id"])
    try:
        capability_policy_gateway.decide_approval(aid, approve=approve, actor="user_chat_confirmed")
    except Exception as exc:
        pop_pending_connector_action(aid)
        return {"status": "error", "message": str(exc)}

    pop_pending_connector_action(aid)
    if not approve:
        return {"status": "rejected", "approval_id": aid, "provider": pending["provider"], "summary": pending["summary"]}

    provider = str(pending["provider"])
    cap_id = str(pending["capability_id"])
    args = dict(pending["arguments"])
    acc = str(pending.get("account_id") or "default")
    handle = pending.get("credential_handle")

    if provider == "calendar":
        res = calendar_adapter.invoke(cap_id, args, account_id=acc, credential_handle=handle, approval_id=aid, actor="user_chat_confirmed")
    elif provider == "gmail":
        res = gmail_adapter.invoke(cap_id, args, account_id=acc, credential_handle=handle, approval_id=aid, actor="user_chat_confirmed")
    elif provider == "whatsapp":
        res = whatsapp_adapter.invoke(cap_id, args, account_id=acc, credential_handle=handle, approval_id=aid, actor="user_chat_confirmed")
    elif provider in ("linkedin", "instagram"):
        res = social_adapter.invoke(cap_id, args, account_id=acc, credential_handle=handle, approval_id=aid, actor="user_chat_confirmed")
    elif provider == "jobs":
        res = job_search_adapter.invoke(cap_id, args, account_id=acc, approval_id=aid, actor="user_chat_confirmed")
    else:
        return {"status": "error", "message": f"Unsupported connector provider '{provider}'."}

    if not res.success:
        return {"status": "error", "approval_id": aid, "message": res.error or "Connector action failed after approval."}
    data = dict(res.output or {})
    data["status"] = "success"
    data["provider"] = provider
    data["capability_id"] = cap_id
    data["approval_id"] = aid
    return data
