import base64
import difflib
import fnmatch
import hashlib
import os
import re
import subprocess
from pathlib import Path

from app.safety.policy import get_approved_roots, is_sensitive_path, validate_filesystem_path
from app.tools.registry import tool_registry

MAX_READ_BYTES = 512 * 1024  # 512 KB cap for read_file_content
MAX_TRANSFER_BYTES = 1024 * 1024  # 1 MB cap for scoped file download/upload
BLOCKED_UPLOAD_SUFFIXES = (".exe", ".bat", ".cmd", ".ps1", ".vbs", ".msi", ".dll", ".sh", ".scr")


@tool_registry.register(
    name="search_files",
    description="Searches for files and documents by name or extension within approved directories.",
)
def search_files(query: str, root_dir: str = "") -> dict:
    if not root_dir:
        search_roots = get_approved_roots()
    else:
        ok, resolved, reason = validate_filesystem_path(root_dir)
        if not ok or resolved is None:
            return {"status": "blocked", "error": reason, "query": query, "count": 0, "results": []}
        search_roots = [resolved]

    matches = []
    query_lower = query.lower()

    for root in search_roots:
        if not root.exists():
            continue
        try:
            for dirpath, _, filenames in os.walk(root):
                if any(ignored in dirpath for ignored in [".git", "node_modules", ".venv", "__pycache__", "AppData"]):
                    continue
                for filename in filenames:
                    if query_lower in filename.lower():
                        full_path = Path(dirpath) / filename
                        if is_sensitive_path(full_path):
                            continue
                        matches.append(str(full_path))
                        if len(matches) >= 25:
                            break
                if len(matches) >= 25:
                    break
        except Exception:
            pass

    return {
        "query": query,
        "count": len(matches),
        "results": matches,
    }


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


@tool_registry.register(
    name="find_large_files",
    description="Finds and ranks the largest non-sensitive files within approved directories (Desktop, Documents, Downloads, and workspace).",
)
def find_large_files(min_size_mb: float = 25.0, limit: int = 15, root_dir: str = "") -> dict:
    raw_root = (root_dir or "").strip()
    if not raw_root:
        scan_roots = get_approved_roots()
    else:
        mapped = _resolve_user_folder(raw_root)
        ok, resolved, reason = validate_filesystem_path(mapped)
        if not ok or resolved is None:
            return {"status": "blocked", "error": reason, "count": 0, "files": []}
        scan_roots = [resolved]

    cap = max(1, min(int(limit), 50))
    min_bytes = max(0, int(float(min_size_mb) * 1024 * 1024))
    skip_dirs = {".git", "node_modules", ".venv", "__pycache__", "appdata", ".mypy_cache", ".ruff_cache"}
    seen_paths: set[str] = set()
    all_candidates: list[tuple[int, str, str]] = []
    scanned: list[str] = []

    for root in scan_roots:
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
                    if key in seen_paths:
                        continue
                    seen_paths.add(key)
                    sz = p.stat().st_size
                    all_candidates.append((sz, fn, key))
                except OSError:
                    continue

    all_candidates.sort(key=lambda item: item[0], reverse=True)
    filtered = [c for c in all_candidates if c[0] >= min_bytes]
    chosen = (filtered if filtered else all_candidates)[:cap]

    files = [
        {
            "name": name,
            "path": fpath,
            "size_bytes": sz,
            "size_mb": round(sz / (1024 ** 2), 2),
            "size_human": _format_size_human(sz),
        }
        for sz, name, fpath in chosen
    ]
    return {
        "status": "success",
        "min_size_mb": float(min_size_mb),
        "matched_threshold": bool(filtered),
        "scanned_roots": scanned,
        "count": len(files),
        "files": files,
    }


def _resolve_approved_path(raw_path: str, *, for_write: bool = False) -> str:
    """Resolves shorthand local project paths like 'makeacall-mcp' or 'desktop/makeacall-mcp/vercel.json' within approved roots."""
    cleaned = (raw_path or "").strip().strip('"').strip("'")
    if not cleaned:
        return ""
    p = Path(cleaned).expanduser()
    if p.is_absolute():
        return str(p)

    norm = cleaned.replace("\\", "/").strip("/")
    lower_norm = norm.lower()
    roots = get_approved_roots()

    # 1. Explicit folder alias prefixes like "desktop/makeacall-mcp" or "documents/notes.txt"
    for alias in ("desktop", "downloads", "documents", "pictures", "music", "videos"):
        if lower_norm == alias:
            return _resolve_user_folder(alias)
        prefix = alias + "/"
        if lower_norm.startswith(prefix):
            sub = norm[len(prefix) :]
            for rt in roots:
                if rt.name.lower() == alias:
                    cand = rt / sub
                    if cand.exists() or (for_write and cand.parent.exists()):
                        return str(cand)
            return str(Path(_resolve_user_folder(alias)) / sub)

    # 2. Relative project/file path searched across approved roots (exact existing match first)
    for rt in roots:
        cand = rt / norm
        if cand.exists():
            return str(cand)

    # 3. For writes to a new file inside an existing project folder (e.g. "makeacall-mcp/vercel.json")
    if for_write and "/" in norm:
        top_folder = norm.split("/", 1)[0]
        for rt in roots:
            if (rt / top_folder).is_dir():
                return str(rt / norm)

    return cleaned


@tool_registry.register(
    name="read_file_content",
    description=(
        "Reads text content of a non-sensitive file within approved filesystem roots "
        "(supports shorthand like 'makeacall-mcp/package.json' and start_line/max_lines pagination for large files)."
    ),
)
def read_file_content(file_path: str, max_lines: int = 300, start_line: int = 1) -> dict:
    resolved_input = _resolve_approved_path(file_path, for_write=False)
    ok, path, reason = validate_filesystem_path(resolved_input)
    if not ok or path is None:
        return {"status": "blocked", "message": reason}
    if not path.exists():
        return {"status": "error", "message": f"File does not exist: {file_path}"}
    if not path.is_file():
        return {"status": "error", "message": f"Path is not a file: {file_path}"}
    if path.stat().st_size > MAX_READ_BYTES:
        return {"status": "error", "message": f"File exceeds max readable size ({MAX_READ_BYTES // 1024} KB)."}

    safe_start = max(1, int(start_line))
    safe_lines = max(1, min(int(max_lines), 1000))
    try:
        with open(path, encoding="utf-8", errors="ignore") as f:
            all_lines = f.readlines()
        total_lines = len(all_lines)
        slice_lines = all_lines[safe_start - 1 : safe_start - 1 + safe_lines]
        end_line = safe_start - 1 + len(slice_lines)
        has_more = end_line < total_lines
        return {
            "status": "success",
            "file_path": str(path),
            "start_line": safe_start,
            "end_line": end_line,
            "total_lines": total_lines,
            "total_lines_read": len(slice_lines),
            "has_more": has_more,
            "next_start_line": (end_line + 1) if has_more else None,
            "content": "".join(slice_lines),
        }
    except Exception as e:
        return {"status": "error", "message": f"Failed to read file: {e!s}"}


@tool_registry.register(
    name="open_folder",
    description="Opens an approved folder in Windows File Explorer (e.g. 'Downloads', 'Documents', 'Desktop', 'Pictures', 'Music', 'Videos', or approved path).",
)
def open_folder(folder_name: str = "Desktop") -> dict:
    target = _resolve_user_folder(folder_name)
    ok, path, reason = validate_filesystem_path(target)
    if not ok or path is None:
        return {"status": "blocked", "message": reason}

    if not path.exists():
        return {"status": "error", "message": f"Folder not found: {target}"}

    try:
        if os.name == "nt":
            subprocess.Popen(["explorer.exe", str(path)])
        return {"status": "success", "path": str(path), "message": f"Opened folder '{path}' in Explorer."}
    except Exception as e:
        return {"status": "error", "message": f"Failed to open folder: {e!s}"}


@tool_registry.register(
    name="write_file_content",
    description=(
        "Safely writes or updates a non-sensitive text/source file inside approved folders "
        "(Desktop, Documents, Downloads, workspace; supports shorthand like 'makeacall-mcp/vercel.json') "
        "and returns a unified diff preview for user review."
    ),
)
def write_file_content(file_path: str, content: str) -> dict:
    resolved_input = _resolve_approved_path(file_path, for_write=True)
    ok, path, reason = validate_filesystem_path(resolved_input)
    if not ok or path is None:
        return {"status": "blocked", "message": reason}
    if path.name.lower().endswith(BLOCKED_UPLOAD_SUFFIXES):
        return {"status": "blocked", "message": f"Writing executable/script file '{path.name}' is blocked by policy."}

    encoded = (content or "").encode("utf-8")
    if len(encoded) > MAX_READ_BYTES:
        return {"status": "blocked", "message": f"Content exceeds max writable size ({MAX_READ_BYTES // 1024} KB)."}

    existed = path.exists()
    old_text = ""
    if existed:
        if not path.is_file():
            return {"status": "error", "message": f"Path is a directory, not a file: {path}"}
        try:
            old_text = path.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            old_text = ""

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")

    diff_lines = list(
        difflib.unified_diff(
            old_text.splitlines(),
            content.splitlines(),
            fromfile=f"a/{path.name}",
            tofile=f"b/{path.name}",
            lineterm="",
            n=2,
        )
    )
    diff_preview = "\n".join(diff_lines[:45])
    if len(diff_lines) > 45:
        diff_preview += f"\n... ({len(diff_lines) - 45} more diff lines)"

    return {
        "status": "success",
        "action": "updated" if existed else "created",
        "file_path": str(path),
        "bytes_written": len(encoded),
        "lines_written": len(content.splitlines()),
        "diff_preview": diff_preview,
    }


@tool_registry.register(
    name="patch_file_content",
    description=(
        "Surgically replaces an exact text snippet inside an approved non-sensitive file "
        "(supports shorthand like 'makeacall-mcp/index.js') and returns a unified diff preview."
    ),
)
def patch_file_content(
    file_path: str,
    target: str,
    replacement: str,
    replace_all: bool = False,
) -> dict:
    resolved_input = _resolve_approved_path(file_path, for_write=True)
    ok, path, reason = validate_filesystem_path(resolved_input)
    if not ok or path is None:
        return {"status": "blocked", "message": reason}
    if path.name.lower().endswith(BLOCKED_UPLOAD_SUFFIXES):
        return {"status": "blocked", "message": f"Editing executable/script file '{path.name}' is blocked by policy."}
    if not path.exists() or not path.is_file():
        return {"status": "error", "message": f"File not found: {file_path}"}
    if not target:
        return {"status": "error", "message": "Target snippet cannot be empty."}
    if path.stat().st_size > MAX_READ_BYTES:
        return {"status": "blocked", "message": f"File exceeds max editable size ({MAX_READ_BYTES // 1024} KB)."}

    old_text = path.read_text(encoding="utf-8", errors="ignore")
    occurrences = old_text.count(target)
    if occurrences == 0:
        return {
            "status": "error",
            "file_path": str(path),
            "message": "Exact target text was not found in the file. Read the file first and copy the exact lines.",
        }
    if occurrences > 1 and not replace_all:
        return {
            "status": "error",
            "file_path": str(path),
            "occurrences": occurrences,
            "message": f"Target text matched {occurrences} places. Include more surrounding context or pass replace_all=true.",
        }

    new_text = old_text.replace(target, replacement) if replace_all else old_text.replace(target, replacement, 1)
    if len(new_text.encode("utf-8")) > MAX_READ_BYTES:
        return {"status": "blocked", "message": f"Patched content exceeds max writable size ({MAX_READ_BYTES // 1024} KB)."}

    path.write_text(new_text, encoding="utf-8")
    diff_lines = list(
        difflib.unified_diff(
            old_text.splitlines(),
            new_text.splitlines(),
            fromfile=f"a/{path.name}",
            tofile=f"b/{path.name}",
            lineterm="",
            n=2,
        )
    )
    diff_preview = "\n".join(diff_lines[:45])
    if len(diff_lines) > 45:
        diff_preview += f"\n... ({len(diff_lines) - 45} more diff lines)"

    return {
        "status": "success",
        "action": "patched",
        "file_path": str(path),
        "replacements": occurrences if replace_all else 1,
        "diff_preview": diff_preview,
    }


@tool_registry.register(
    name="grep_in_files",
    description=(
        "Searches text or regex patterns across source files inside an approved folder "
        "(supports shorthand like 'makeacall-mcp'), skipping node_modules, .git, .venv, and secret files."
    ),
)
def grep_in_files(
    pattern: str,
    dir_path: str = "",
    file_glob: str = "",
    max_matches: int = 35,
) -> dict:
    clean_pat = (pattern or "").strip()
    if not clean_pat:
        return {"status": "error", "error": "Search pattern is required.", "matches": []}

    raw_dir = (dir_path or "").strip()
    if not raw_dir:
        roots = get_approved_roots()
        target_dir = str(roots[0]) if roots else str(Path.cwd())
    else:
        target_dir = _resolve_approved_path(raw_dir, for_write=False)

    ok, root_path, reason = validate_filesystem_path(target_dir)
    if not ok or root_path is None:
        return {"status": "blocked", "error": reason, "matches": []}
    if not root_path.exists() or not root_path.is_dir():
        return {"status": "error", "error": f"Directory not found: {dir_path}", "matches": []}

    try:
        regex = re.compile(clean_pat, re.IGNORECASE)
    except re.error:
        regex = re.compile(re.escape(clean_pat), re.IGNORECASE)

    cap = max(1, min(int(max_matches), 80))
    skip_dirs = {
        ".git", "node_modules", ".venv", "venv", "__pycache__", ".pytest_cache",
        "dist", "build", ".next", ".turbo", "coverage", "appdata", ".ruff_cache",
    }
    binary_suffixes = {
        ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".pdf", ".zip", ".gz",
        ".tar", ".exe", ".dll", ".pyd", ".pyc", ".db", ".sqlite", ".sqlite3", ".woff", ".woff2", ".mp3", ".mp4",
    }

    matches: list[dict] = []
    files_scanned = 0
    for cur_root, dirnames, filenames in os.walk(root_path):
        dirnames[:] = [d for d in sorted(dirnames) if d.lower() not in skip_dirs]
        for fn in sorted(filenames):
            if file_glob and not fnmatch.fnmatch(fn.lower(), file_glob.lower()):
                continue
            fpath = Path(cur_root) / fn
            if fpath.suffix.lower() in binary_suffixes or is_sensitive_path(fpath):
                continue
            try:
                if fpath.stat().st_size > MAX_READ_BYTES:
                    continue
                files_scanned += 1
                rel = fpath.relative_to(root_path).as_posix()
                with open(fpath, encoding="utf-8", errors="ignore") as fh:
                    for lineno, line in enumerate(fh, start=1):
                        if regex.search(line):
                            matches.append({
                                "file": rel,
                                "line": lineno,
                                "text": line.strip()[:180],
                            })
                            if len(matches) >= cap:
                                return {
                                    "status": "success",
                                    "dir_path": str(root_path),
                                    "pattern": clean_pat,
                                    "files_scanned": files_scanned,
                                    "count": len(matches),
                                    "truncated": True,
                                    "matches": matches,
                                }
            except OSError:
                continue

    return {
        "status": "success",
        "dir_path": str(root_path),
        "pattern": clean_pat,
        "files_scanned": files_scanned,
        "count": len(matches),
        "truncated": False,
        "matches": matches,
    }


@tool_registry.register(
    name="list_directory",
    description="Lists non-sensitive files and folders inside an approved directory (supports shorthand like 'makeacall-mcp' or 'desktop/makeacall-mcp').",
)
def list_directory(dir_path: str = "", limit: int = 50) -> dict:
    target = (dir_path or "").strip()
    if not target:
        roots = get_approved_roots()
        target = str(roots[0]) if roots else str(Path.cwd())
    else:
        target = _resolve_approved_path(target, for_write=False)
    ok, path, reason = validate_filesystem_path(target)
    if not ok or path is None:
        return {"status": "blocked", "error": reason, "count": 0, "entries": []}
    if not path.exists() or not path.is_dir():
        return {"status": "error", "error": f"Directory not found: {target}", "count": 0, "entries": []}

    cap = max(1, min(int(limit), 200))
    entries = []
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
    return {"status": "success", "dir_path": str(path), "count": len(entries), "entries": entries}


@tool_registry.register(
    name="download_file",
    description="Downloads a non-sensitive file within approved roots (max 1 MB) as base64 with SHA-256 checksum.",
)
def download_file(file_path: str) -> dict:
    ok, path, reason = validate_filesystem_path(file_path)
    if not ok or path is None:
        return {"status": "blocked", "error": reason}
    if not path.exists() or not path.is_file():
        return {"status": "error", "error": f"File not found: {file_path}"}
    if path.stat().st_size > MAX_TRANSFER_BYTES:
        return {"status": "blocked", "error": f"File exceeds max transfer size ({MAX_TRANSFER_BYTES // 1024} KB)."}

    data = path.read_bytes()
    return {
        "status": "success",
        "file_path": str(path),
        "size_bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "content_base64": base64.b64encode(data).decode("ascii"),
    }


@tool_registry.register(
    name="upload_file",
    description="Uploads a non-executable file (max 1 MB) into an approved root with optional SHA-256 verification.",
)
def upload_file(
    target_path: str,
    content_base64: str,
    expected_sha256: str = "",
    overwrite: bool = False,
) -> dict:
    ok, path, reason = validate_filesystem_path(target_path)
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
        return {"status": "blocked", "error": f"Upload exceeds max transfer size ({MAX_TRANSFER_BYTES // 1024} KB)."}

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
