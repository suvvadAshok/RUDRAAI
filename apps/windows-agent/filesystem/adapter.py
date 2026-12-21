"""Scoped Windows filesystem adapter with path normalization, traversal & sensitive-file protection."""
from __future__ import annotations

import os
from pathlib import Path
import re
from typing import Any

MAX_READ_BYTES = 512 * 1024
SENSITIVE_PARTS = frozenset({
    ".env", ".git", ".ssh", "appdata", "credentials", "secrets", "id_rsa", "id_ed25519",
})
SENSITIVE_SUFFIXES = (".pem", ".key", ".p12", ".pfx", ".kdbx")


def get_approved_roots() -> list[Path]:
    raw = os.environ.get("RUDRA_APPROVED_ROOTS", "").strip()
    if raw:
        return [Path(p.strip()).expanduser().resolve() for p in re.split(r"[;,]", raw) if p.strip()]
    repo_root = Path(__file__).resolve().parent.parent.parent.parent
    home = Path.home()
    return [
        repo_root.resolve(),
        (home / "Desktop").resolve(),
        (home / "Documents").resolve(),
        (home / "Downloads").resolve(),
    ]


def is_sensitive_path(path: Path) -> bool:
    for part in path.parts:
        low = part.lower()
        if low in SENSITIVE_PARTS or low.startswith(".env"):
            return True
    name_low = path.name.lower()
    if name_low.endswith(SENSITIVE_SUFFIXES):
        return True
    return any(w in name_low for w in ("secret", "credential", "password"))


def validate_path(raw_path: str) -> tuple[bool, Path | None, str]:
    if not raw_path or not raw_path.strip():
        return False, None, "Empty path is not allowed."
    resolved = Path(raw_path).expanduser().resolve()
    if is_sensitive_path(resolved):
        return False, None, f"Access denied to sensitive path '{resolved.name}'."
    for root in get_approved_roots():
        try:
            resolved.relative_to(root)
            return True, resolved, "ok"
        except ValueError:
            continue
    return False, None, f"Path '{resolved}' is outside approved filesystem roots."


def search_files(query: str = "", root_dir: str = "") -> dict[str, Any]:
    if root_dir:
        ok, resolved, reason = validate_path(root_dir)
        if not ok or resolved is None:
            return {"status": "blocked", "error": reason, "count": 0, "results": []}
        roots = [resolved]
    else:
        roots = get_approved_roots()

    matches: list[str] = []
    q_low = (query or "").lower()
    for root in roots:
        if not root.exists():
            continue
        for dirpath, _, filenames in os.walk(root):
            if any(x in dirpath for x in (".git", "node_modules", ".venv", "__pycache__", "AppData")):
                continue
            for fn in filenames:
                if q_low in fn.lower():
                    p = Path(dirpath) / fn
                    if not is_sensitive_path(p):
                        matches.append(str(p))
                        if len(matches) >= 25:
                            break
            if len(matches) >= 25:
                break
    return {"status": "success", "query": query, "count": len(matches), "results": matches}


def read_file_content(file_path: str = "", max_lines: int = 150) -> dict[str, Any]:
    ok, path, reason = validate_path(file_path)
    if not ok or path is None:
        return {"status": "blocked", "message": reason}
    if not path.exists() or not path.is_file():
        return {"status": "error", "message": f"File not found: {file_path}"}
    if path.stat().st_size > MAX_READ_BYTES:
        return {"status": "error", "message": "File exceeds 512 KB read limit."}
    cap = max(1, min(int(max_lines), 500))
    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        lines = []
        for _ in range(cap):
            line = f.readline()
            if not line:
                break
            lines.append(line)
    return {
        "status": "success",
        "file_path": str(path),
        "total_lines_read": len(lines),
        "content": "".join(lines),
    }
