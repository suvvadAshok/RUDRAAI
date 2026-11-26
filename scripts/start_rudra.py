import subprocess
import sys
import time
import os
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "apps" / "backend"
DESKTOP_DIR = ROOT_DIR / "apps" / "desktop"
VENV_PYTHON = BACKEND_DIR / ".venv" / "Scripts" / "python.exe"

if not VENV_PYTHON.exists():
    VENV_PYTHON = Path(sys.executable)


def main():
    print("=" * 60)
    print("   ⚡ RUDRA AI - Jarvis & Companion Desktop Assistant ⚡")
    print("=" * 60)
    print("[1/2] Starting Rudra AI Backend (FastAPI)...")

    # Start FastAPI backend in background
    backend_proc = subprocess.Popen(
        [
            str(VENV_PYTHON),
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "0.0.0.0",
            "--port",
            "8000",
            "--reload",
        ],
        cwd=str(BACKEND_DIR),
    )

    print("      Backend started on http://0.0.0.0:8000 (LAN & Localhost)")
    print("[2/2] Launching Floating Screen Icon & HUD...")
    time.sleep(1.5)

    try:
        # Start Floating Desktop Widget in foreground
        widget_proc = subprocess.Popen(
            [str(VENV_PYTHON), str(DESKTOP_DIR / "floating_widget.py")],
            cwd=str(ROOT_DIR),
        )
        widget_proc.wait()
    except KeyboardInterrupt:
        pass
    finally:
        print("\nShutting down Rudra AI backend...")
        backend_proc.terminate()
        print("Goodbye!")


if __name__ == "__main__":
    main()
