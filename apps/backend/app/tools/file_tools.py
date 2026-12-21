import os
import subprocess
from pathlib import Path

from app.safety.policy import get_approved_roots, is_sensitive_path, validate_filesystem_path
from app.tools.registry import tool_registry

MAX_READ_BYTES = 512 * 1024  # 512 KB cap for read_file_content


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


@tool_registry.register(
    name="read_file_content",
    description="Reads text content of a non-sensitive file within approved filesystem roots.",
)
def read_file_content(file_path: str, max_lines: int = 150) -> dict:
    ok, path, reason = validate_filesystem_path(file_path)
    if not ok or path is None:
        return {"status": "blocked", "message": reason}
    if not path.exists():
        return {"status": "error", "message": f"File does not exist: {file_path}"}
    if not path.is_file():
        return {"status": "error", "message": f"Path is not a file: {file_path}"}
    if path.stat().st_size > MAX_READ_BYTES:
        return {"status": "error", "message": f"File exceeds max readable size ({MAX_READ_BYTES // 1024} KB)."}

    safe_lines = max(1, min(int(max_lines), 500))
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            lines = []
            for _ in range(safe_lines):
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
    except Exception as e:
        return {"status": "error", "message": f"Failed to read file: {str(e)}"}


@tool_registry.register(
    name="open_folder",
    description="Opens an approved folder in Windows File Explorer (e.g. 'Downloads', 'Documents', 'Desktop', or approved path).",
)
def open_folder(folder_name: str = "Desktop") -> dict:
    folder_mapping = {
        "desktop": str(Path.home() / "Desktop"),
        "downloads": str(Path.home() / "Downloads"),
        "documents": str(Path.home() / "Documents"),
        "pictures": str(Path.home() / "Pictures"),
        "music": str(Path.home() / "Music"),
        "videos": str(Path.home() / "Videos"),
    }

    target = folder_mapping.get(folder_name.lower().strip(), folder_name.strip())
    ok, path, reason = validate_filesystem_path(target)
    if not ok or path is None:
        return {"status": "blocked", "message": reason}

    if not path.exists():
        return {"status": "error", "message": f"Folder not found: {target}"}

    try:
        subprocess.Popen(["explorer.exe", str(path)])
        return {"status": "success", "message": f"Opened folder '{path}' in Explorer."}
    except Exception as e:
        return {"status": "error", "message": f"Failed to open folder: {str(e)}"}
