import os
import shlex
import subprocess

from app.safety.policy import validate_shell_command
from app.tools.registry import tool_registry

_POSIX_COMMAND_MAP = {
    "get-date": ["date"],
    "get-location": ["pwd"],
}


def _build_allowlisted_argv(command: str) -> list[str]:
    cleaned = command.strip()
    if os.name == "nt":
        return ["powershell", "-NoProfile", "-Command", cleaned]
    normalized = " ".join(cleaned.lower().split())
    if normalized in _POSIX_COMMAND_MAP:
        return _POSIX_COMMAND_MAP[normalized]
    return shlex.split(cleaned)


@tool_registry.register(
    name="run_command",
    description="Executes an allowlisted read-only system check command and returns stdout.",
)
def run_command(command: str) -> dict:
    ok, reason = validate_shell_command(command, allow_arbitrary=False)
    if not ok:
        return {
            "status": "blocked",
            "error": reason,
        }

    try:
        argv = _build_allowlisted_argv(command)
        result = subprocess.run(
            argv,
            check=False,
            capture_output=True,
            text=True,
            timeout=15,
        )

        return {
            "status": "success" if result.returncode == 0 else "failed",
            "returncode": result.returncode,
            "stdout": result.stdout.strip() if result.stdout else "",
            "stderr": result.stderr.strip() if result.stderr else "",
        }
    except subprocess.TimeoutExpired:
        return {"status": "timeout", "error": "Command execution timed out after 15 seconds."}
    except Exception as e:
        return {"status": "error", "error": str(e)}
