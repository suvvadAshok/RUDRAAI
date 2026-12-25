"""Static repository/skill inspector, classifier, frontmatter parser, and security scanner (Sprint 3 / GH-02..GH-05)."""
from __future__ import annotations

import base64
import hashlib
import re
from pathlib import Path
from typing import Any

import httpx

from app.skills.url_parser import parse_github_url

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
    """Parses optional YAML-style frontmatter (`--- ... ---`) from a SKILL.md document."""
    text = markdown_text or ""
    if not text.startswith("---"):
        return {}, text
    parts = text.split("---", 2)
    if len(parts) < 3:
        return {}, text

    raw_meta = parts[1].strip()
    body = parts[2].strip()
    meta: dict[str, Any] = {}
    for line in raw_meta.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or ":" not in stripped:
            continue
        k, v = stripped.split(":", 1)
        key = k.strip().lower()
        val = v.strip().strip('"').strip("'")
        if val.startswith("[") and val.endswith("]"):
            items = [item.strip().strip('"').strip("'") for item in val[1:-1].split(",") if item.strip()]
            meta[key] = items
        else:
            meta[key] = val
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


def inspect_skill_source(source: str) -> dict[str, Any]:
    """
    Inspects either a local directory path or a GitHub HTTPS URL via read-only GitHub API metadata
    (never clones and auto-runs setup scripts).
    """
    cleaned = (source or "").strip()
    local_candidate = Path(cleaned)
    if local_candidate.exists() and local_candidate.is_dir():
        return inspect_local_bundle(local_candidate)

    parsed = parse_github_url(cleaned)
    api_base = f"https://api.github.com/repos/{parsed.owner}/{parsed.repo}"
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "RudraCapabilityInspector/1.0"}

    repo_resp = httpx.get(api_base, headers=headers, timeout=10.0)
    repo_resp.raise_for_status()
    repo_meta = repo_resp.json()

    default_branch = parsed.ref or str(repo_meta.get("default_branch") or "main")
    commit_resp = httpx.get(f"{api_base}/commits/{default_branch}", headers=headers, timeout=10.0)
    commit_resp.raise_for_status()
    commit_sha = str(commit_resp.json().get("sha") or "")

    tree_resp = httpx.get(f"{api_base}/git/trees/{commit_sha}?recursive=1", headers=headers, timeout=10.0)
    tree_resp.raise_for_status()
    tree_items = tree_resp.json().get("tree") or []
    file_paths = [str(it["path"]) for it in tree_items if it.get("type") == "blob"][:150]

    files_text: dict[str, str] = {}
    files_bytes: dict[str, bytes] = {}
    for target in file_paths:
        if Path(target).name.lower() in ("skill.md", "readme.md", "license", "license.md", "package.json", "pyproject.toml", "mcp.json"):
            c_resp = httpx.get(f"{api_base}/contents/{target}?ref={commit_sha}", headers=headers, timeout=10.0)
            if c_resp.status_code == 200:
                raw_b64 = c_resp.json().get("content") or ""
                decoded = base64.b64decode(raw_b64)
                files_bytes[target] = decoded
                files_text[target] = decoded.decode("utf-8", errors="ignore")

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

    return {
        "source_type": "github",
        "source_url": parsed.canonical_url,
        "commit_sha": commit_sha,
        "classification": classification,
        "skill_name": str(frontmatter.get("name") or parsed.repo),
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
        "fetched_files_text": files_text,
    }
