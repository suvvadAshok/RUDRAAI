"""Strict GitHub HTTPS repository URL parser & allowlist validator (Sprint 3 / GH-01)."""
from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urlparse

ALLOWED_GIT_HOSTS = frozenset({"github.com", "www.github.com"})
OWNER_REPO_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")
REF_RE = re.compile(r"^[A-Za-z0-9._/\-]{1,120}$")


@dataclass(frozen=True)
class ParsedGitHubRepo:
    owner: str
    repo: str
    ref: str
    canonical_url: str


def parse_github_url(raw_url: str) -> ParsedGitHubRepo:
    """Accepts only allowlisted GitHub HTTPS repo URLs; rejects credentials, traversal, and other hosts."""
    cleaned = (raw_url or "").strip()
    if not cleaned:
        raise ValueError("Repository URL cannot be empty.")
    if ".." in cleaned or "\\" in cleaned:
        raise ValueError("Path traversal sequences are prohibited in repository URL.")

    parsed = urlparse(cleaned)
    if parsed.scheme != "https":
        raise ValueError("Only https:// GitHub repository URLs are allowed.")
    if parsed.username or parsed.password:
        raise ValueError("Embedded credentials in repository URL are prohibited.")

    host = (parsed.hostname or "").lower()
    if host not in ALLOWED_GIT_HOSTS:
        raise ValueError(f"Host '{host}' is not in the allowlisted Git hosts ({sorted(ALLOWED_GIT_HOSTS)}).")

    parts = [p for p in (parsed.path or "").split("/") if p]
    if len(parts) < 2:
        raise ValueError("GitHub URL must include /<owner>/<repo>.")

    owner = parts[0]
    repo = parts[1][:-4] if parts[1].endswith(".git") else parts[1]
    if not OWNER_REPO_RE.match(owner) or not OWNER_REPO_RE.match(repo):
        raise ValueError(f"Invalid GitHub owner/repo segment: '{owner}/{repo}'.")

    ref = ""
    if len(parts) >= 4 and parts[2] == "tree":
        ref = "/".join(parts[3:])
        if not REF_RE.match(ref) or ".." in ref:
            raise ValueError(f"Invalid git ref '{ref}'.")

    canonical = f"https://github.com/{owner}/{repo}"
    return ParsedGitHubRepo(owner=owner, repo=repo, ref=ref, canonical_url=canonical)
