"""Scoped Windows filesystem adapter with path normalization, traversal & sensitive-file protection."""
from __future__ import annotations

import base64
import hashlib
import os
import re
from pathlib import Path
from typing import Any

MAX_READ_BYTES = 512 * 1024
MAX_TRANSFER_BYTES = 1024 * 1024  # 1 MB cap for scoped download/upload
SENSITIVE_PARTS = frozenset({
    ".env", ".git", ".ssh", "appdata", "credentials", "secrets", "id_rsa", "id_ed25519",
})
SENSITIVE_SUFFIXES = (".pem", ".key", ".p12", ".pfx", ".kdbx")
BLOCKED_UPLOAD_SUFFIXES = (".exe", ".bat", ".cmd", ".ps1", ".vbs", ".msi", ".dll", ".sh", ".scr")


def get_approved_roots() -> list[Path]:
    raw = os.environ.get("RUDRA_APPROVED_ROOTS", "").strip()
    if raw:
        return [Path(p.strip()).expanduser().resolve() for p in re.split(r"[;,]", raw) if p.strip()]
    repo_root = Path(__file__).resolve().parent.parent.parent.parent
    home = Path.home()
    candidates = [
        repo_root.resolve(),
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


def _format_size_human(size_bytes: int) -> str:
    if size_bytes >= 1024 ** 3:
        return f"{size_bytes / (1024 ** 3):.2f} GB"
    if size_bytes >= 1024 ** 2:
        return f"{size_bytes / (1024 ** 2):.1f} MB"
    if size_bytes >= 1024:
        return f"{size_bytes / 1024:.1f} KB"
    return f"{size_bytes} B"


def _resolve_user_folder(name: str) -> str:
    home = Path.home()
    key = (name or "").strip().lower()
    folder_titles = {
        "desktop": "Desktop",
        "downloads": "Downloads",
        "documents": "Documents",
        "pictures": "Pictures",
        "music": "Music",
        "videos": "Videos",
    }
    title = folder_titles.get(key)
    if not title:
        return (name or "").strip()
    od_path = home / "OneDrive" / title
    if title in ("Desktop", "Documents", "Pictures") and od_path.exists():
        return str(od_path)
    return str(home / title)


def find_large_files(min_size_mb: float = 25.0, limit: int = 15, root_dir: str = "") -> dict[str, Any]:
    """Finds and ranks the largest non-sensitive files across approved roots (Desktop, Documents, Downloads, workspace)."""
    raw_root = (root_dir or "").strip()
    if raw_root:
        ok, resolved, reason = validate_path(_resolve_user_folder(raw_root))
        if not ok or resolved is None:
            return {"status": "blocked", "error": reason, "count": 0, "files": []}
        roots = [resolved]
    else:
        roots = get_approved_roots()

    cap = max(1, min(int(limit), 50))
    min_bytes = max(0, int(float(min_size_mb) * 1024 * 1024))
    skip_dirs = {".git", "node_modules", ".venv", "__pycache__", "appdata", ".mypy_cache", ".ruff_cache"}
    seen: set[str] = set()
    candidates: list[tuple[int, str, str]] = []
    scanned: list[str] = []

    for root in roots:
        if not root.exists():
            continue
        scanned.append(str(root))
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d.lower() not in skip_dirs]
            for fn in filenames:
                p = Path(dirpath) / fn
                if is_sensitive_path(p):
                    continue
                try:
                    key = str(p.resolve())
                    if key in seen:
                        continue
                    seen.add(key)
                    candidates.append((p.stat().st_size, fn, key))
                except OSError:
                    continue

    candidates.sort(key=lambda item: item[0], reverse=True)
    filtered = [c for c in candidates if c[0] >= min_bytes]
    chosen = (filtered if filtered else candidates)[:cap]
    return {
        "status": "success",
        "min_size_mb": float(min_size_mb),
        "matched_threshold": bool(filtered),
        "scanned_roots": scanned,
        "count": len(chosen),
        "files": [
            {
                "name": name,
                "path": fpath,
                "size_bytes": sz,
                "size_mb": round(sz / (1024 ** 2), 2),
                "size_human": _format_size_human(sz),
            }
            for sz, name, fpath in chosen
        ],
    }


def read_file_content(file_path: str = "", max_lines: int = 150) -> dict[str, Any]:
    ok, path, reason = validate_path(file_path)
    if not ok or path is None:
        return {"status": "blocked", "message": reason}
    if not path.exists() or not path.is_file():
        return {"status": "error", "message": f"File not found: {file_path}"}
    if path.stat().st_size > MAX_READ_BYTES:
        return {"status": "error", "message": "File exceeds 512 KB read limit."}
    cap = max(1, min(int(max_lines), 500))
    with open(path, encoding="utf-8", errors="ignore") as f:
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


def list_directory(dir_path: str = "", limit: int = 50) -> dict[str, Any]:
    target = (dir_path or "").strip()
    if not target:
        roots = get_approved_roots()
        target = str(roots[0]) if roots else str(Path.cwd())
    ok, path, reason = validate_path(target)
    if not ok or path is None:
        return {"status": "blocked", "error": reason, "entries": []}
    if not path.exists() or not path.is_dir():
        return {"status": "error", "error": f"Directory not found: {target}", "entries": []}

    cap = max(1, min(int(limit), 200))
    entries: list[dict[str, Any]] = []
    for child in sorted(path.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
        if is_sensitive_path(child):
            continue
        entries.append(
            {
                "name": child.name,
                "kind": "dir" if child.is_dir() else "file",
                "size_bytes": child.stat().st_size if child.is_file() else 0,
            }
        )
        if len(entries) >= cap:
            break
    return {
        "status": "success",
        "dir_path": str(path),
        "count": len(entries),
        "entries": entries,
    }


def download_file(file_path: str = "") -> dict[str, Any]:
    ok, path, reason = validate_path(file_path)
    if not ok or path is None:
        return {"status": "blocked", "error": reason}
    if not path.exists() or not path.is_file():
        return {"status": "error", "error": f"File not found: {file_path}"}
    size = path.stat().st_size
    if size > MAX_TRANSFER_BYTES:
        return {"status": "blocked", "error": f"File exceeds {MAX_TRANSFER_BYTES // 1024} KB transfer limit."}

    data = path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    return {
        "status": "success",
        "file_path": str(path),
        "size_bytes": len(data),
        "sha256": digest,
        "content_base64": base64.b64encode(data).decode("ascii"),
    }


def upload_file(
    target_path: str = "",
    content_base64: str = "",
    expected_sha256: str = "",
    overwrite: bool = False,
) -> dict[str, Any]:
    ok, path, reason = validate_path(target_path)
    if not ok or path is None:
        return {"status": "blocked", "error": reason}
    if path.name.lower().endswith(BLOCKED_UPLOAD_SUFFIXES):
        return {"status": "blocked", "error": f"Uploading executable/script file '{path.name}' is blocked by policy."}
    if path.exists() and not overwrite:
        return {"status": "blocked", "error": f"Target file '{path.name}' already exists (set overwrite=true)."}

    try:
        raw = base64.b64decode(content_base64.encode("ascii"), validate=True)
    except Exception as exc:
        return {"status": "error", "error": f"Invalid base64 payload: {exc}"}

    if len(raw) > MAX_TRANSFER_BYTES:
        return {"status": "blocked", "error": f"Upload payload exceeds {MAX_TRANSFER_BYTES // 1024} KB transfer limit."}

    actual_sha = hashlib.sha256(raw).hexdigest()
    if expected_sha256 and actual_sha.lower() != expected_sha256.strip().lower():
        return {"status": "error", "error": "SHA-256 integrity mismatch; upload aborted."}

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    return {
        "status": "success",
        "file_path": str(path),
        "size_bytes": len(raw),
        "sha256": actual_sha,
    }


def open_folder(folder_name: str = "Desktop") -> dict[str, Any]:
    """Opens an approved folder in Windows File Explorer."""
    import subprocess

    raw_target = _resolve_user_folder(folder_name or "Desktop")
    ok, path, reason = validate_path(raw_target)
    if not ok or path is None:
        return {"status": "blocked", "message": reason}
    if not path.exists():
        return {"status": "error", "message": f"Folder not found: {raw_target}"}
    try:
        if os.name == "nt":
            subprocess.Popen(["explorer.exe", str(path)])
        return {"status": "success", "path": str(path), "message": f"Opened folder '{path}'."}
    except Exception as exc:
        return {"status": "error", "message": f"Failed to open folder: {exc}"}
