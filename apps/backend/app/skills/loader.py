"""On-demand progressive skill loader and Humanizer fact-preservation validator (Sprint 3 / S3.6)."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from app.capabilities.catalog import capability_catalog
from app.capabilities.schemas import CapabilityStatus, TrustState
from app.skills.inspector import parse_skill_frontmatter

_NUMBER_RE = re.compile(r"\b\d+(?:[.,]\d+)?%?\b")
_URL_RE = re.compile(r"https?://[^\s)\]>]+", re.IGNORECASE)
_UNSUPPORTED_ANECDOTE_RE = re.compile(
    r"\b(yesterday\s+i|last\s+(?:week|month|year)\s+i|when\s+i\s+worked\s+at|my\s+client\s+paid|i\s+personally\s+earned)\b",
    re.IGNORECASE,
)

# Common AI-sounding filler phrases Humanizer trims when polishing drafts
_AI_FILLER_REPLACEMENTS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bIn today's fast-paced digital landscape,?\s*", re.IGNORECASE), ""),
    (re.compile(r"\bIt is important to note that\s+", re.IGNORECASE), ""),
    (re.compile(r"\bDelve into\b", re.IGNORECASE), "explore"),
    (re.compile(r"\bLeverage\b"), "Use"),
    (re.compile(r"\bleverage\b"), "use"),
    (re.compile(r"\bUtilize\b"), "Use"),
    (re.compile(r"\butilize\b"), "use"),
    (re.compile(r"\bgame-changer\b", re.IGNORECASE), "practical shift"),
    (re.compile(r"\bunlock the full potential of\b", re.IGNORECASE), "get real value from"),
    (re.compile(r"\bIn conclusion,?\s*", re.IGNORECASE), "Bottom line: "),
]


def load_skill_instructions(skill_id: str, *, version: str | None = None) -> dict[str, Any]:
    """
    Loads full SKILL.md only when a matching task invokes it (progressive disclosure).
    Explicitly tags the loaded text as untrusted guidance that CANNOT override backend security policy.
    """
    mf = capability_catalog.get(skill_id, version=version)
    if mf is None:
        raise KeyError(f"Skill '{skill_id}' is not registered.")
    if mf.status != CapabilityStatus.ENABLED or mf.trust_state != TrustState.APPROVED:
        raise PermissionError(f"Skill '{mf.id}@{mf.version}' is not enabled & approved (status={mf.status.value}, trust={mf.trust_state.value}).")

    installed_path = Path(str(mf.metadata.get("installed_path") or ""))
    skill_md = installed_path / "SKILL.md"
    if not skill_md.exists():
        raise FileNotFoundError(f"SKILL.md missing for installed skill '{mf.id}@{mf.version}'.")

    raw = skill_md.read_text(encoding="utf-8", errors="ignore")
    frontmatter, body = parse_skill_frontmatter(raw)
    return {
        "skill_id": mf.id,
        "version": mf.version,
        "checksum_sha256": mf.source.checksum,
        "trust_boundary": "skill_guidance_cannot_override_policy",
        "frontmatter": frontmatter,
        "instructions": body[:16000],
    }


def validate_fact_preservation(original_draft: str, rewritten_draft: str) -> dict[str, Any]:
    """
    Deterministic Humanizer fact-preservation check (Blueprint Page 8):
    Compares numbers/metrics, URLs, and flags any newly invented personal anecdotes or numeric claims.
    """
    orig_nums = set(_NUMBER_RE.findall(original_draft or ""))
    new_nums = set(_NUMBER_RE.findall(rewritten_draft or ""))
    added_numbers = sorted(new_nums - orig_nums)
    dropped_numbers = sorted(orig_nums - new_nums)

    orig_urls = set(_URL_RE.findall(original_draft or ""))
    new_urls = set(_URL_RE.findall(rewritten_draft or ""))
    added_urls = sorted(new_urls - orig_urls)

    orig_anecdotes = {m.group(0).lower() for m in _UNSUPPORTED_ANECDOTE_RE.finditer(original_draft or "")}
    new_anecdotes = {m.group(0).lower() for m in _UNSUPPORTED_ANECDOTE_RE.finditer(rewritten_draft or "")}
    invented_anecdotes = sorted(new_anecdotes - orig_anecdotes)

    issues: list[str] = []
    if added_numbers:
        issues.append(f"New unverified numeric claim(s) introduced: {added_numbers}")
    if added_urls:
        issues.append(f"New unverified URL(s) introduced: {added_urls}")
    if invented_anecdotes:
        issues.append(f"Unsupported personal anecdote(s) introduced: {invented_anecdotes}")

    return {
        "passed": len(issues) == 0,
        "issues": issues,
        "added_numbers": added_numbers,
        "dropped_numbers": dropped_numbers,
        "added_urls": added_urls,
        "invented_anecdotes": invented_anecdotes,
    }


def run_humanizer_polish(
    draft: str,
    *,
    skill_id: str = "skill.humanizer",
    require_installed_skill: bool = True,
) -> dict[str, Any]:
    """
    Polishes a draft using the installed Humanizer skill instructions and verifies fact preservation.
    Never invents new claims, numbers, URLs, or personal stories.
    """
    skill_meta: dict[str, Any] = {"skill_id": skill_id, "version": "builtin-fallback"}
    if require_installed_skill:
        loaded = load_skill_instructions(skill_id)
        skill_meta = {
            "skill_id": loaded["skill_id"],
            "version": loaded["version"],
            "checksum_sha256": loaded["checksum_sha256"],
        }

    polished = (draft or "").strip()
    applied_rules = 0
    for pattern, repl in _AI_FILLER_REPLACEMENTS:
        updated = pattern.sub(repl, polished)
        if updated != polished:
            applied_rules += 1
            polished = updated

    # Normalize spacing & crisp sentence casing
    polished = re.sub(r"[ \t]{2,}", " ", polished)
    polished = re.sub(r"\n{3,}", "\n\n", polished).strip()
    if polished and polished[0].islower():
        polished = polished[0].upper() + polished[1:]

    fact_check = validate_fact_preservation(draft, polished)
    return {
        "status": "success" if fact_check["passed"] else "fact_check_flagged",
        "skill": skill_meta,
        "applied_edits": applied_rules,
        "original": draft,
        "polished": polished,
        "fact_preservation": fact_check,
    }
