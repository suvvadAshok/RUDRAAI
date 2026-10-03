import os
import subprocess
from pathlib import Path
from app.tools.registry import tool_registry


@tool_registry.register(
    name="search_files",
    description="Searches for files and documents by name or extension on the laptop (e.g. searching 'resume', 'budget', '.py', '.pdf').",
)
def search_files(query: str, root_dir: str = "") -> dict:
    if not root_dir:
        # Default to user's home directory (Desktop, Documents, Downloads)
        search_roots = [
            Path.home() / "Desktop",
            Path.home() / "Documents",
            Path.home() / "Downloads",
            Path.cwd(),
        ]
    else:
        search_roots = [Path(root_dir)]

    matches = []
    query_lower = query.lower()

    for root in search_roots:
        if not root.exists():
            continue
        try:
            for dirpath, _, filenames in os.walk(root):
                # Skip hidden directories / node_modules / git / venvs
                if any(ignored in dirpath for ignored in [".git", "node_modules", ".venv", "__pycache__", "AppData"]):
                    continue
                for filename in filenames:
                    if query_lower in filename.lower():
                        full_path = os.path.join(dirpath, filename)
                        matches.append(full_path)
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
    description="Reads and returns the text content of a file on the laptop given its absolute path.",
)
def read_file_content(file_path: str, max_lines: int = 150) -> dict:
    path = Path(file_path)
    if not path.exists():
        return {"status": "error", "message": f"File does not exist: {file_path}"}
    if not path.is_file():
        return {"status": "error", "message": f"Path is not a file: {file_path}"}

    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            lines = [f.readline() for _ in range(max_lines)]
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
    description="Opens a folder in Windows File Explorer (e.g. 'Downloads', 'Documents', 'Desktop', or specific path).",
)
def open_folder(folder_name: str = "Desktop") -> dict:
    folder_mapping = {
        "desktop": str(Path.home() / "Desktop"),
        "downloads": str(Path.home() / "Downloads"),
        "documents": str(Path.home() / "Documents"),
        "pictures": str(Path.home() / "Pictures"),
        "music": str(Path.home() / "Music"),
        "videos": str(Path.home() / "Videos"),
        "home": str(Path.home()),
    }

    target = folder_mapping.get(folder_name.lower().strip(), folder_name.strip())
    path = Path(target)

    if not path.exists():
        return {"status": "error", "message": f"Folder not found: {target}"}

    try:
        subprocess.Popen(f'explorer.exe "{path}"', shell=True)
        return {"status": "success", "message": f"Opened folder '{path}' in Explorer."}
    except Exception as e:
        return {"status": "error", "message": f"Failed to open folder: {str(e)}"}
