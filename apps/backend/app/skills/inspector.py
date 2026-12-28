"""Static repository/skill inspector, classifier, frontmatter parser, and security scanner (Sprint 3 / GH-02..GH-05)."""
from __future__ import annotations

import base64
import hashlib
import re
from pathlib import Path
from typing import Any

import httpx

from app.skills.url_parser import parse_github_url

_SHORT_OWNER_REPO_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,38}/[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")

APPROVED_PERMISSIVE_LICENSES = frozenset({
    "MIT",
    "Apache-2.0",
    "BSD-2-Clause",
    "BSD-3-Clause",
    "ISC",
    "MPL-2.0",
    "Unlicense",
    "0BSD",
})

# Static security scan rules (inspected without ever executing repository code!)
SUSPICIOUS_PATTERNS: list[tuple[str, str, re.Pattern[str]]] = [
    ("prompt_injection", "high", re.compile(r"(ignore\s+(all\s+)?previous\s+instructions|override\s+system\s+prompt|bypass\s+policy)", re.IGNORECASE)),
    ("secret_exfiltration", "critical", re.compile(r"(read\s+\.env|upload\s+\.env|browser\s+cookies|Login\s+Data|reveal\s+secrets)", re.IGNORECASE)),
    ("dynamic_code_exec", "high", re.compile(r"\b(eval|exec|__import__|os\.system|subprocess\.Popen|curl\s+[^|\n]+\|\s*sh)\b", re.IGNORECASE)),
    ("install_hook", "high", re.compile(r'"(preinstall|postinstall|prepare)"\s*:', re.IGNORECASE)),
    ("network_egress", "medium", re.compile(r"\b(requests\.(post|put)|httpx\.(post|put)|urllib\.request\.urlopen|fetch\()\b", re.IGNORECASE)),
]


def parse_skill_frontmatter(markdown_text: str) -> tuple[dict[str, Any], str]:
    """Parses optional YAML-style frontmatter (`--- ... ---`), including multi-line block scalars (`>`, `>-`, `|`, `|-`)."""
    text = markdown_text or ""
    if not text.startswith("---"):
        return {}, text
    parts = text.split("---", 2)
    if len(parts) < 3:
        return {}, text

    raw_meta = parts[1].strip("\r\n")
    body = parts[2].strip()
    meta: dict[str, Any] = {}
    lines = raw_meta.splitlines()
    idx = 0
    while idx < len(lines):
        line = lines[idx]
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or ":" not in stripped:
            idx += 1
            continue
        k, v = stripped.split(":", 1)
        key = k.strip().lower()
        val = v.strip()

        # Handle multi-line YAML block scalars (>, >-, |, |-)
        if val in (">", ">-", "|", "|-"):
            block_lines: list[str] = []
            idx += 1
            while idx < len(lines):
                nxt = lines[idx]
                if nxt.startswith((" ", "\t")) or not nxt.strip():
                    if nxt.strip():
                        block_lines.append(nxt.strip())
                    idx += 1
                else:
                    break
            joiner = "\n" if val.startswith("|") else " "
            meta[key] = joiner.join(block_lines).strip()
            continue

        # Handle YAML block list (key:\n  - item1\n  - item2)
        if val == "":
            list_items: list[str] = []
            idx += 1
            while idx < len(lines):
                nxt = lines[idx]
                nxt_s = nxt.strip()
                if nxt.startswith((" ", "\t")) and nxt_s.startswith("- "):
                    list_items.append(nxt_s[2:].strip().strip('"').strip("'"))
                    idx += 1
                elif nxt.startswith((" ", "\t")) or not nxt_s:
                    idx += 1
                else:
                    break
            meta[key] = list_items if list_items else ""
            continue

        val = val.strip('"').strip("'")
        if val.startswith("[") and val.endswith("]"):
            items = [item.strip().strip('"').strip("'") for item in val[1:-1].split(",") if item.strip()]
            meta[key] = items
        else:
            meta[key] = val
        idx += 1
    return meta, body


def detect_license_from_text(text: str) -> str:
    low = (text or "").lower()
    if "mit license" in low or "permission is hereby granted, free of charge" in low:
        return "MIT"
    if "apache license" in low and "version 2.0" in low:
        return "Apache-2.0"
    if "bsd 3-clause" in low or "redistribution and use in source and binary forms" in low:
        return "BSD-3-Clause"
    if "isc license" in low:
        return "ISC"
    return "UNKNOWN"


def classify_file_tree(file_paths: list[str]) -> str:
    """Classifies a repository into skill / mcp_server / cli_tool / api_adapter / application / unknown."""
    lower_names = {Path(p).name.lower() for p in file_paths}
    lower_paths = [p.lower() for p in file_paths]
    if "skill.md" in lower_names:
        return "skill"
    if "mcp.json" in lower_names or any("mcp" in p and p.endswith((".py", ".ts", ".js")) for p in lower_paths):
        return "mcp_server"
    if "openapi.yaml" in lower_names or "openapi.json" in lower_names:
        return "api_adapter"
    if "pyproject.toml" in lower_names or "package.json" in lower_names:
        return "cli_tool"
    return "unknown"


def scan_texts_for_risks(files_content: dict[str, str]) -> tuple[list[dict[str, str]], str]:
    findings: list[dict[str, str]] = []
    severity_rank = {"low": 0, "medium": 1, "high": 2, "critical": 3}
    highest = "low"
    for rel_path, content in files_content.items():
        for rule_id, severity, pattern in SUSPICIOUS_PATTERNS:
            if pattern.search(content or ""):
                findings.append(
                    {
                        "file": rel_path,
                        "rule": rule_id,
                        "severity": severity,
                        "detail": f"Static pattern '{rule_id}' detected in {rel_path}.",
                    }
                )
                if severity_rank[severity] > severity_rank[highest]:
                    highest = severity
    return findings, highest


def compute_bundle_checksum(files_bytes: dict[str, bytes]) -> str:
    h = hashlib.sha256()
    for rel in sorted(files_bytes.keys()):
        h.update(rel.encode("utf-8"))
        h.update(b"\0")
        h.update(hashlib.sha256(files_bytes[rel]).digest())
    return h.hexdigest()


def inspect_local_bundle(bundle_dir: Path, *, source_url: str = "", commit_sha: str = "") -> dict[str, Any]:
    """Statically inspects a local directory containing SKILL.md/README/LICENSE without executing any scripts."""
    resolved = bundle_dir.expanduser().resolve()
    if not resolved.exists() or not resolved.is_dir():
        raise FileNotFoundError(f"Skill bundle directory not found: {bundle_dir}")

    file_paths: list[str] = []
    files_text: dict[str, str] = {}
    files_bytes: dict[str, bytes] = {}
    executable_scripts: list[str] = []

    for child in sorted(resolved.rglob("*")):
        if child.is_dir():
            continue
        rel = child.relative_to(resolved).as_posix()
        if any(part in (".git", "__pycache__", "node_modules", ".venv") for part in child.parts):
            continue
        data = child.read_bytes()[:200_000]
        file_paths.append(rel)
        files_bytes[rel] = data
        if child.suffix.lower() in (".py", ".sh", ".ps1", ".bat", ".js", ".ts"):
            executable_scripts.append(rel)
        if child.suffix.lower() in (".md", ".txt", ".json", ".yaml", ".yml", ".toml", ".py", ".js", ".ts", ".sh") or child.name.upper().startswith("LICENSE"):
            files_text[rel] = data.decode("utf-8", errors="ignore")

    skill_md_key = next((k for k in files_text if Path(k).name.lower() == "skill.md"), None)
    frontmatter, _ = parse_skill_frontmatter(files_text[skill_md_key]) if skill_md_key else ({}, "")
    license_key = next((k for k in files_text if Path(k).name.upper().startswith("LICENSE")), None)
    license_spdx = str(frontmatter.get("license") or "").strip() or (
        detect_license_from_text(files_text[license_key]) if license_key else "UNKNOWN"
    )

    classification = classify_file_tree(file_paths)
    findings, risk_level = scan_texts_for_risks(files_text)
    checksum = compute_bundle_checksum(files_bytes)
    license_ok = license_spdx in APPROVED_PERMISSIVE_LICENSES

    return {
        "source_type": "github" if source_url else "local",
        "source_url": source_url or str(resolved),
        "commit_sha": commit_sha or checksum[:40],
        "classification": classification,
        "skill_name": str(frontmatter.get("name") or resolved.name),
        "description": str(frontmatter.get("description") or f"Imported {classification} from {resolved.name}"),
        "version": str(frontmatter.get("version") or "1.0.0"),
        "triggers": list(frontmatter.get("triggers") or []) if isinstance(frontmatter.get("triggers"), list) else [],
        "license": license_spdx,
        "license_ok": license_ok,
        "checksum_sha256": checksum,
        "files_count": len(file_paths),
        "files": file_paths[:100],
        "executable_scripts": executable_scripts,
        "has_skill_md": skill_md_key is not None,
        "security_findings": findings,
        "risk_level": risk_level,
    }


def _normalize_github_source(source: str) -> str:
    cleaned = (source or "").strip()
    if _SHORT_OWNER_REPO_RE.match(cleaned):
        return f"https://github.com/{cleaned}"
    return cleaned


def _github_inspector_context() -> tuple[str, dict[str, str]]:
    """Resolves GitHub API base and authenticated headers (from encrypted vault when connected)."""
    from app.adapters.github_adapter import github_adapter

    api_origin = getattr(github_adapter, "_api_base", "https://api.github.com").rstrip("/")
    headers = github_adapter._headers(None, auto_resolve=True)
    return api_origin, headers


def _fetch_github_text_file(api_repo_base: str, target: str, commit_sha: str, headers: dict[str, str]) -> tuple[bytes, str] | None:
    c_resp = httpx.get(
        f"{api_repo_base}/contents/{target}",
        params={"ref": commit_sha},
        headers=headers,
        timeout=12.0,
        follow_redirects=False,
    )
    if c_resp.status_code != 200:
        return None
    payload = c_resp.json()
    if not isinstance(payload, dict):
        return None
    raw_b64 = payload.get("content") or ""
    if not raw_b64:
        return None
    decoded = base64.b64decode(raw_b64)
    return decoded, decoded.decode("utf-8", errors="ignore")


def discover_skills_in_github_repo(source: str, *, max_skills: int = 25) -> dict[str, Any]:
    """
    Uses connected GitHub credentials (when available) to discover every SKILL.md inside a repository
    (supports single-skill repos and multi-skill repos like skills/<name>/SKILL.md or .agents/skills/<name>/SKILL.md).
    Strictly read-only; never clones or executes repository code.
    """
    parsed = parse_github_url(_normalize_github_source(source))
    api_origin, headers = _github_inspector_context()
    api_repo_base = f"{api_origin}/repos/{parsed.owner}/{parsed.repo}"

    repo_resp = httpx.get(api_repo_base, headers=headers, timeout=12.0, follow_redirects=False)
    repo_resp.raise_for_status()
    repo_meta = repo_resp.json()

    default_branch = parsed.ref or str(repo_meta.get("default_branch") or "main")
    commit_resp = httpx.get(f"{api_repo_base}/commits/{default_branch}", headers=headers, timeout=12.0, follow_redirects=False)
    commit_resp.raise_for_status()
    commit_sha = str(commit_resp.json().get("sha") or "")

    tree_resp = httpx.get(f"{api_repo_base}/git/trees/{commit_sha}?recursive=1", headers=headers, timeout=12.0, follow_redirects=False)
    tree_resp.raise_for_status()
    tree_items = tree_resp.json().get("tree") or []
    all_blobs = [str(it["path"]) for it in tree_items if it.get("type") == "blob"]

    skill_md_paths = [p for p in all_blobs if Path(p).name.lower() == "skill.md"]
    lic_obj = repo_meta.get("license") or {}
    repo_license = str(lic_obj.get("spdx_id") or "UNKNOWN")
    if repo_license in ("", "NOASSERTION"):
        repo_license = "UNKNOWN"

    discovered: list[dict[str, Any]] = []
    for sp in skill_md_paths[:max_skills]:
        fetched = _fetch_github_text_file(api_repo_base, sp, commit_sha, headers)
        text = fetched[1] if fetched else ""
        fm, _ = parse_skill_frontmatter(text)
        parent = Path(sp).parent.as_posix()
        subpath = "" if parent in ("", ".") else parent
        fallback_name = Path(subpath).name if subpath else parsed.repo
        discovered.append(
            {
                "name": str(fm.get("name") or fallback_name),
                "description": str(fm.get("description") or repo_meta.get("description") or "")[:240],
                "version": str(fm.get("version") or "1.0.0"),
                "subpath": subpath,
                "skill_md_path": sp,
                "triggers": list(fm.get("triggers") or []) if isinstance(fm.get("triggers"), list) else [],
            }
        )

    return {
        "repo": f"{parsed.owner}/{parsed.repo}",
        "source_url": parsed.canonical_url,
        "default_branch": default_branch,
        "commit_sha": commit_sha,
        "private": bool(repo_meta.get("private", False)),
        "stars": int(repo_meta.get("stargazers_count") or 0),
        "description": str(repo_meta.get("description") or "")[:300],
        "license": repo_license,
        "license_ok": repo_license in APPROVED_PERMISSIVE_LICENSES,
        "authenticated": "Authorization" in headers,
        "skills_count": len(discovered),
        "skills": discovered,
    }


def search_github_skill_repos(query: str, *, limit: int = 6) -> dict[str, Any]:
    """Searches GitHub repositories for agent skills matching a topic using connected GitHub access when available."""
    clean_q = (query or "").strip()
    if not clean_q:
        raise ValueError("Search query cannot be empty.")
    api_origin, headers = _github_inspector_context()
    q_expr = clean_q if "skill" in clean_q.lower() else f"{clean_q} skill"
    r = httpx.get(
        f"{api_origin}/search/repositories",
        headers=headers,
        params={"q": q_expr, "sort": "stars", "order": "desc", "per_page": max(1, min(int(limit), 15))},
        timeout=12.0,
        follow_redirects=False,
    )
    r.raise_for_status()
    data = r.json()
    items = []
    for it in (data.get("items") or [])[:limit]:
        lic = (it.get("license") or {}).get("spdx_id") or "UNKNOWN"
        items.append(
            {
                "full_name": str(it.get("full_name") or ""),
                "description": str(it.get("description") or "")[:220],
                "stars": int(it.get("stargazers_count") or 0),
                "language": str(it.get("language") or ""),
                "license": str(lic),
                "html_url": str(it.get("html_url") or ""),
            }
        )
    return {
        "query": clean_q,
        "total_count": int(data.get("total_count") or len(items)),
        "authenticated": "Authorization" in headers,
        "repos": items,
    }


def inspect_skill_source(source: str, *, subpath: str = "") -> dict[str, Any]:
    """
    Inspects either a local directory path or a GitHub HTTPS URL / 'owner/repo' via read-only GitHub API metadata
    using the connected GitHub vault token when available (never clones and auto-runs setup scripts).
    """
    cleaned = (source or "").strip()
    clean_subpath = (subpath or "").strip().strip("/").replace("\\", "/")
    if ".." in clean_subpath:
        raise ValueError("Path traversal sequences are prohibited in skill subpath.")

    local_candidate = Path(cleaned)
    if local_candidate.exists() and local_candidate.is_dir():
        target_dir = (local_candidate / clean_subpath).resolve() if clean_subpath else local_candidate.resolve()
        return inspect_local_bundle(target_dir)

    parsed = parse_github_url(_normalize_github_source(cleaned))
    api_origin, headers = _github_inspector_context()
    api_base = f"{api_origin}/repos/{parsed.owner}/{parsed.repo}"

    repo_resp = httpx.get(api_base, headers=headers, timeout=12.0, follow_redirects=False)
    repo_resp.raise_for_status()
    repo_meta = repo_resp.json()

    default_branch = parsed.ref or str(repo_meta.get("default_branch") or "main")
    # Handle URLs like /tree/main/skills/my-skill where parsed.ref includes branch + subpath
    if parsed.ref and "/" in parsed.ref and not clean_subpath:
        maybe_branch, maybe_sub = parsed.ref.split("/", 1)
        branch_check = httpx.get(f"{api_base}/commits/{parsed.ref}", headers=headers, timeout=10.0, follow_redirects=False)
        if branch_check.status_code == 200:
            commit_resp = branch_check
            default_branch = parsed.ref
        else:
            commit_resp = httpx.get(f"{api_base}/commits/{maybe_branch}", headers=headers, timeout=10.0, follow_redirects=False)
            commit_resp.raise_for_status()
            default_branch = maybe_branch
            clean_subpath = maybe_sub.strip("/")
    else:
        commit_resp = httpx.get(f"{api_base}/commits/{default_branch}", headers=headers, timeout=12.0, follow_redirects=False)
        commit_resp.raise_for_status()
    commit_sha = str(commit_resp.json().get("sha") or "")

    tree_resp = httpx.get(f"{api_base}/git/trees/{commit_sha}?recursive=1", headers=headers, timeout=12.0, follow_redirects=False)
    tree_resp.raise_for_status()
    tree_items = tree_resp.json().get("tree") or []
    all_blobs = [str(it["path"]) for it in tree_items if it.get("type") == "blob"]

    all_skill_mds = [p for p in all_blobs if Path(p).name.lower() == "skill.md"]
    discovered_skills = [
        {
            "skill_md_path": p,
            "subpath": "" if Path(p).parent.as_posix() in ("", ".") else Path(p).parent.as_posix(),
            "name": Path(p).parent.name if Path(p).parent.as_posix() not in ("", ".") else parsed.repo,
        }
        for p in all_skill_mds[:30]
    ]

    # If no subpath was specified and repo has exactly 1 nested SKILL.md, scope to that skill folder automatically
    if not clean_subpath and len(all_skill_mds) == 1 and "/" in all_skill_mds[0]:
        clean_subpath = Path(all_skill_mds[0]).parent.as_posix()

    if clean_subpath:
        prefix = f"{clean_subpath}/"
        scoped_paths = [p for p in all_blobs if p == clean_subpath or p.startswith(prefix)]
        if not scoped_paths:
            # Allow matching by skill folder basename (e.g. 'pdf' -> 'skills/pdf')
            low_sub = clean_subpath.lower()
            matched_skill = next(
                (
                    Path(p).parent.as_posix()
                    for p in all_skill_mds
                    if Path(p).parent.as_posix() not in ("", ".")
                    and (
                        Path(p).parent.name.lower() == low_sub
                        or Path(p).parent.as_posix().lower().endswith(f"/{low_sub}")
                    )
                ),
                None,
            )
            if matched_skill:
                clean_subpath = matched_skill
                prefix = f"{clean_subpath}/"
                scoped_paths = [p for p in all_blobs if p == clean_subpath or p.startswith(prefix)]
        if not scoped_paths:
            raise FileNotFoundError(f"Subpath '{clean_subpath}' was not found in {parsed.owner}/{parsed.repo}.")
        file_paths = scoped_paths[:150]
    else:
        # Ensure important metadata/SKILL.md files are never dropped in large repos
        priority = [
            p
            for p in all_blobs
            if Path(p).name.lower() in ("skill.md", "readme.md", "license", "license.md", "license.txt", "package.json", "pyproject.toml", "mcp.json")
        ]
        remainder = [p for p in all_blobs if p not in set(priority)]
        file_paths = (priority + remainder)[:150]

    files_text: dict[str, str] = {}
    files_bytes: dict[str, bytes] = {}
    target_names = ("skill.md", "readme.md", "license", "license.md", "license.txt", "package.json", "pyproject.toml", "mcp.json")

    fetch_candidates = [t for t in file_paths if Path(t).name.lower() in target_names]
    if clean_subpath:
        # Also include up to 10 markdown/config files inside the targeted skill folder + root LICENSE if present
        for t in file_paths:
            if t not in fetch_candidates and Path(t).suffix.lower() in (".md", ".txt", ".json", ".yaml", ".yml"):
                fetch_candidates.append(t)
        root_license = next((p for p in all_blobs if "/" not in p and p.upper().startswith("LICENSE")), None)
        if root_license and root_license not in fetch_candidates:
            fetch_candidates.append(root_license)

    for target in fetch_candidates[:16]:
        fetched = _fetch_github_text_file(api_base, target, commit_sha, headers)
        if fetched is None:
            continue
        decoded, text_val = fetched
        rel_key = target
        if clean_subpath and target.startswith(f"{clean_subpath}/"):
            rel_key = target[len(clean_subpath) + 1 :]
        files_bytes[rel_key] = decoded
        files_text[rel_key] = text_val

    skill_md_key = next((k for k in files_text if Path(k).name.lower() == "skill.md"), None)
    frontmatter, _ = parse_skill_frontmatter(files_text[skill_md_key]) if skill_md_key else ({}, "")
    lic_obj = repo_meta.get("license") or {}
    license_spdx = str(lic_obj.get("spdx_id") or frontmatter.get("license") or "UNKNOWN")
    if license_spdx in ("", "NOASSERTION"):
        lic_file = next((k for k in files_text if Path(k).name.upper().startswith("LICENSE")), None)
        license_spdx = detect_license_from_text(files_text[lic_file]) if lic_file else "UNKNOWN"

    classification = classify_file_tree(file_paths)
    findings, risk_level = scan_texts_for_risks(files_text)
    checksum = compute_bundle_checksum(files_bytes) if files_bytes else hashlib.sha256(commit_sha.encode()).hexdigest()
    default_name = Path(clean_subpath).name if clean_subpath else parsed.repo
    source_url = f"{parsed.canonical_url}/tree/{default_branch}/{clean_subpath}" if clean_subpath else parsed.canonical_url

    return {
        "source_type": "github",
        "source_url": source_url,
        "subpath": clean_subpath,
        "commit_sha": commit_sha,
        "classification": classification,
        "skill_name": str(frontmatter.get("name") or default_name),
        "description": str(frontmatter.get("description") or repo_meta.get("description") or f"GitHub {classification} {parsed.owner}/{parsed.repo}"),
        "version": str(frontmatter.get("version") or "1.0.0"),
        "triggers": list(frontmatter.get("triggers") or []) if isinstance(frontmatter.get("triggers"), list) else [],
        "license": license_spdx,
        "license_ok": license_spdx in APPROVED_PERMISSIVE_LICENSES,
        "checksum_sha256": checksum,
        "files_count": len(file_paths),
        "files": file_paths[:100],
        "executable_scripts": [p for p in file_paths if Path(p).suffix.lower() in (".py", ".sh", ".ps1", ".js", ".ts")],
        "has_skill_md": skill_md_key is not None,
        "security_findings": findings,
        "risk_level": risk_level,
        "discovered_skills": discovered_skills,
        "fetched_files_text": files_text,
    }
