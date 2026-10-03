import subprocess
from app.tools.registry import tool_registry

# Dangerous patterns to block for safe laptop operations
BLOCKED_PATTERNS = [
    "format",
    "del /s /q c:",
    "rmdir /s /q c:",
    "rm -rf /",
    ":(){ :|:& };:",
    "diskpart",
    "shutdown /r /t 0",
    "reg delete",
    "drop database",
]


@tool_registry.register(
    name="run_command",
    description="Executes a safe PowerShell command on the laptop and returns the standard output.",
)
def run_command(command: str) -> dict:
    cmd_lower = command.lower().strip()

    for blocked in BLOCKED_PATTERNS:
        if blocked in cmd_lower:
            return {
                "status": "blocked",
                "error": f"Command was blocked by safety policy: contains '{blocked}'.",
            }

    try:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-Command", command],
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
