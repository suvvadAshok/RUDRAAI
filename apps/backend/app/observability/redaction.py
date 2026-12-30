"""Log secret redaction filter (Phase 0 / Ticket 07 — fixes raw token leaks in logs)."""
from __future__ import annotations

import logging
import re

# Patterns that must never appear unredacted in logs
SECRET_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    # Telegram Bot API URLs: https://api.telegram.org/bot123456:ABC.../getUpdates
    (re.compile(r"(bot)\d{6,}:[A-Za-z0-9_-]{20,}", re.IGNORECASE), r"\1<REDACTED>"),
    # Bearer tokens
    (re.compile(r"(Bearer\s+)[A-Za-z0-9._~+/=-]{8,}", re.IGNORECASE), r"\1<REDACTED>"),
    # Hugging Face tokens
    (re.compile(r"\bhf_[A-Za-z0-9]{12,}\b"), "hf_<REDACTED>"),
    # GitHub & Vercel personal access tokens
    (re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{12,}\b"), "gh_<REDACTED>"),
    (re.compile(r"\bgithub_pat_[A-Za-z0-9_]{16,}\b"), "github_pat_<REDACTED>"),
    (re.compile(r"\bvcp_[A-Za-z0-9_-]{12,}\b"), "vcp_<REDACTED>"),
    # OpenAI / Anthropic style keys
    (re.compile(r"\bsk-[A-Za-z0-9_-]{12,}\b"), "sk-<REDACTED>"),
    # Header/key-value secrets
    (
        re.compile(
            r"((?:x-bridge-secret|x-rudra-token|x-signature|password|app_password|api_key|api_token|device_secret|secret)\s*[:=]\s*['\"]?)([^'\"\s,&}]+)",
            re.IGNORECASE,
        ),
        r"\1<REDACTED>",
    ),
]


def redact_secrets(text: str) -> str:
    if not text:
        return text
    sanitized = text
    for pattern, repl in SECRET_PATTERNS:
        sanitized = pattern.sub(repl, sanitized)
    return sanitized


class SecretRedactionFilter(logging.Filter):
    """Logging filter that redacts secrets from message and formatted args before emission."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            rendered = record.getMessage()
            redacted = redact_secrets(rendered)
            if redacted != rendered:
                record.msg = redacted
                record.args = ()
        except Exception:
            pass
        return True
