"""Personal-Account Desktop & App Handoff Tools (WhatsApp Personal & LinkedIn Personal).

Allows RUDRA to draft and hand off messages/posts straight into the user's ALREADY-LOGGED-IN
personal WhatsApp Desktop / WhatsApp Web / Android Phone Bridge and personal LinkedIn Chrome
session — with ZERO Meta Business Cloud API setup, ZERO separate LinkedIn business account,
ZERO raw password storage, and ZERO account-ban risk.
"""
from __future__ import annotations

import json
import os
import re
import urllib.parse
import webbrowser
from pathlib import Path
from typing import Any

from app.core.config import ROOT_DIR
from app.tools.registry import tool_registry

_DEFAULT_CONTACTS_PATH = ROOT_DIR / "data" / "personal_contacts.json"


def _contacts_file() -> Path:
    override = (os.environ.get("RUDRA_PERSONAL_CONTACTS_FILE") or "").strip()
    return Path(override).expanduser() if override else _DEFAULT_CONTACTS_PATH


def _load_contacts() -> dict[str, dict[str, str]]:
    path = _contacts_file()
    if not path.exists():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            return {str(k).lower(): v for k, v in raw.items() if isinstance(v, dict)}
    except Exception:
        pass
    return {}


def _save_contacts(data: dict[str, dict[str, str]]) -> None:
    path = _contacts_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def normalize_phone_digits(raw: str, default_country_code: str | None = None) -> str:
    """Normalizes a phone string into pure international digits (no '+' prefix) for wa.me / whatsapp://."""
    cleaned = str(raw or "").strip()
    if not cleaned:
        return ""
    has_plus = cleaned.startswith("+")
    digits = re.sub(r"\D", "", cleaned)
    if not digits:
        return ""
    if digits.startswith("00") and len(digits) > 8:
        digits = digits[2:]
    elif digits.startswith("0") and len(digits) == 11:
        digits = digits[1:]

    cc = re.sub(r"\D", "", default_country_code or os.environ.get("RUDRA_DEFAULT_COUNTRY_CODE", "91")) or "91"
    if not has_plus and len(digits) == 10:
        digits = f"{cc}{digits}"
    return digits if 8 <= len(digits) <= 15 else ""


def is_whatsapp_desktop_installed() -> bool:
    """Detects whether the native WhatsApp Desktop app (whatsapp:// URI scheme) is registered on Windows."""
    if os.name != "nt":
        return False
    try:
        import winreg

        for root, subkey in (
            (winreg.HKEY_CLASSES_ROOT, "whatsapp"),
            (winreg.HKEY_CURRENT_USER, r"Software\Classes\whatsapp"),
        ):
            try:
                with winreg.OpenKey(root, subkey):
                    return True
            except OSError:
                continue
    except Exception:
        pass
    return False


def _launch_uri(uri: str) -> tuple[bool, str]:
    """Opens an https:// or whatsapp:// URI in the user's local desktop/browser cleanly."""
    if os.environ.get("PYTEST_CURRENT_TEST"):
        return True, "simulated_in_pytest"
    try:
        if os.name == "nt" and uri.lower().startswith("whatsapp://"):
            os.startfile(uri)  # type: ignore[attr-defined]
            return True, "whatsapp_desktop"
        webbrowser.open(uri)
        return True, "default_browser"
    except Exception as exc:
        return False, str(exc)


def _copy_clipboard_best_effort(text: str) -> bool:
    if not text or os.environ.get("PYTEST_CURRENT_TEST"):
        return False
    try:
        from app.tools.system_tools import set_clipboard_text

        res = set_clipboard_text(text)
        return res.get("status") == "success"
    except Exception:
        return False


def _lookup_contact(query: str) -> dict[str, str] | None:
    q = (query or "").strip().lower()
    if not q:
        return None
    contacts = _load_contacts()
    if q in contacts:
        return contacts[q]
    for key, rec in contacts.items():
        if q in key or key in q or q in str(rec.get("display_name", "")).lower():
            return rec
    return None


@tool_registry.register(
    name="manage_personal_contact",
    description=(
        "Saves, lists, looks up, or removes local personal contacts (nickname -> phone number) "
        "so RUDRA can open personal WhatsApp chats by name (e.g. 'Mom', 'Sai') without any cloud API."
    ),
)
def manage_personal_contact(
    action: str = "list",
    name: str = "",
    phone: str = "",
    notes: str = "",
) -> dict[str, Any]:
    act = (action or "list").strip().lower()
    contacts = _load_contacts()

    if act in ("save", "add", "set", "update"):
        clean_name = (name or "").strip()
        digits = normalize_phone_digits(phone)
        if not clean_name:
            return {"status": "error", "error": "Contact name is required."}
        if not digits:
            return {
                "status": "error",
                "error": f"Invalid phone number '{phone}'. Provide a valid number (e.g. +919876543210 or 9876543210).",
            }
        contacts[clean_name.lower()] = {
            "display_name": clean_name,
            "phone": f"+{digits}",
            "digits": digits,
            "notes": (notes or "").strip()[:200],
        }
        _save_contacts(contacts)
        return {
            "status": "success",
            "action": "saved",
            "contact": contacts[clean_name.lower()],
            "message": f"Saved personal contact '{clean_name}' (+{digits}) locally for quick WhatsApp handoff.",
        }

    if act in ("delete", "remove"):
        clean_key = (name or "").strip().lower()
        if clean_key in contacts:
            removed = contacts.pop(clean_key)
            _save_contacts(contacts)
            return {
                "status": "success",
                "action": "deleted",
                "removed": removed,
                "message": f"Removed personal contact '{removed.get('display_name', name)}'.",
            }
        return {"status": "error", "error": f"No saved contact named '{name}'."}

    if act in ("find", "get", "lookup"):
        found = _lookup_contact(name)
        if not found:
            return {"status": "not_found", "query": name, "message": f"No saved contact matching '{name}'."}
        return {"status": "success", "contact": found}

    # Default: list
    ordered = sorted(contacts.values(), key=lambda c: str(c.get("display_name", "")).lower())
    return {
        "status": "success",
        "count": len(ordered),
        "contacts": ordered,
    }


@tool_registry.register(
    name="whatsapp_personal_compose",
    description=(
        "Opens a pre-filled WhatsApp message using your EXISTING personal WhatsApp Desktop app, "
        "WhatsApp Web, or Android Phone Bridge — NO Meta Business account required! "
        "Pass a saved contact name (e.g. 'Mom') or phone number in 'recipient' and the draft text in 'message'."
    ),
)
def whatsapp_personal_compose(
    recipient: str,
    message: str,
    channel: str = "auto",
    open_now: bool = True,
) -> dict[str, Any]:
    clean_recipient = (recipient or "").strip()
    clean_msg = (message or "").strip()[:3000]
    if not clean_msg:
        return {"status": "error", "error": "Message text cannot be empty."}

    mode = (channel or "auto").strip().lower()
    if mode not in ("auto", "desktop", "web", "phone"):
        return {"status": "error", "error": f"Unsupported channel '{channel}'. Use auto, desktop, web, or phone."}

    # Resolve phone number from raw input OR local personal contacts
    digits = normalize_phone_digits(clean_recipient)
    resolved_name = clean_recipient
    if not digits and clean_recipient:
        contact = _lookup_contact(clean_recipient)
        if contact:
            digits = str(contact.get("digits") or normalize_phone_digits(contact.get("phone", "")))
            resolved_name = str(contact.get("display_name") or clean_recipient)

    # Phone bridge mode (routes through Android Termux / ADB — resolves Android phone contacts natively!)
    if mode == "phone":
        from app.tools.phone_tools import call_or_message_on_phone

        res = call_or_message_on_phone(mode="whatsapp", number=digits or clean_recipient, text=clean_msg)
        return {
            "status": "success" if res.get("status") not in ("error", "blocked") else "error",
            "channel": "phone_bridge",
            "recipient": resolved_name,
            "phone": f"+{digits}" if digits else "",
            "message": clean_msg,
            "phone_result": res,
            "next_step": "Check WhatsApp on your connected Android phone to confirm and send.",
        }

    encoded_text = urllib.parse.quote(clean_msg, safe="")
    desktop_available = is_whatsapp_desktop_installed()

    # Build deep link for WhatsApp Desktop (whatsapp://) or WhatsApp Web (https://wa.me/)
    use_desktop = (mode == "desktop") or (mode == "auto" and desktop_available)
    if use_desktop:
        if digits:
            uri = f"whatsapp://send?phone={digits}&text={encoded_text}"
        else:
            uri = f"whatsapp://send?text={encoded_text}"
        chosen_channel = "whatsapp_desktop"
    else:
        if digits:
            uri = f"https://wa.me/{digits}?text={encoded_text}"
        else:
            uri = f"https://api.whatsapp.com/send?text={encoded_text}"
        chosen_channel = "whatsapp_web"

    clipboard_copied = _copy_clipboard_best_effort(clean_msg)
    launched = False
    launch_detail = "not_launched"
    if open_now:
        launched, launch_detail = _launch_uri(uri)

    tip = (
        f"Opened pre-filled chat with {resolved_name} (+{digits}). Review the message and press Enter to send."
        if digits
        else (
            f"Opened WhatsApp with your draft pre-filled (no phone number saved locally for '{clean_recipient}' yet). "
            f"Pick '{clean_recipient}' and press Enter — or tell RUDRA to save their number once with manage_personal_contact."
        )
    )

    return {
        "status": "success" if (launched or not open_now) else "error",
        "channel": chosen_channel,
        "desktop_app_detected": desktop_available,
        "recipient": resolved_name,
        "phone": f"+{digits}" if digits else "",
        "message": clean_msg,
        "deep_link": uri,
        "clipboard_copied": clipboard_copied,
        "launched": launched,
        "launch_detail": launch_detail,
        "requires_meta_business": False,
        "next_step": tip,
    }


@tool_registry.register(
    name="linkedin_personal_compose",
    description=(
        "Opens LinkedIn's post composer in your ALREADY-LOGGED-IN personal Chrome/Edge browser with your draft "
        "pre-filled and copied to clipboard — NO separate LinkedIn business account or password needed!"
    ),
)
def linkedin_personal_compose(
    text: str,
    url: str = "",
    open_now: bool = True,
) -> dict[str, Any]:
    clean_text = (text or "").strip()[:3000]
    clean_url = (url or "").strip()
    if not clean_text:
        return {"status": "error", "error": "LinkedIn post text cannot be empty."}

    full_body = f"{clean_text}\n\n{clean_url}".strip() if clean_url else clean_text
    # LinkedIn supports pre-filled feed composer via shareActive=true&text=...
    # Keep URL query bounded (~1800 chars) and ALWAYS copy full text to clipboard as backup.
    encoded = urllib.parse.quote(full_body[:1800], safe="")
    composer_url = f"https://www.linkedin.com/feed/?shareActive=true&text={encoded}"

    clipboard_copied = _copy_clipboard_best_effort(full_body)
    launched = False
    launch_detail = "not_launched"
    if open_now:
        launched, launch_detail = _launch_uri(composer_url)

    # Check whether official LinkedIn OAuth is ALSO connected in Vault
    oauth_connected = False
    try:
        from app.capabilities.vault import credential_vault

        refs = credential_vault.list_references(provider="linkedin")
        oauth_connected = any(not r.get("revoked") for r in refs)
    except Exception:
        pass

    return {
        "status": "success" if (launched or not open_now) else "error",
        "channel": "linkedin_personal_browser",
        "post_text": full_body,
        "char_count": len(full_body),
        "composer_url": composer_url,
        "clipboard_copied": clipboard_copied,
        "launched": launched,
        "launch_detail": launch_detail,
        "official_oauth_connected": oauth_connected,
        "requires_business_account": False,
        "next_step": (
            "Opened your personal LinkedIn post composer with the draft pre-filled (and copied to clipboard). "
            "Review it and click Post!"
        ),
    }
