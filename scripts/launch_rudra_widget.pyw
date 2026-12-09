"""
Silent one-click launcher for the RUDRA AI Desktop Floating Widget.

Designed to be run via pythonw.exe (no console window):
  1. Prevents duplicate floating widgets via a Windows named mutex.
  2. Starts Ollama silently in the background if installed and not already running.
  3. Starts the RUDRA FastAPI backend silently (if port 8000 is not already active).
  4. Launches the always-on-top Floating Arc-Reactor Widget (apps/desktop/floating_widget.py).
  5. Cleanly stops the backend process it started when the user exits the widget.
"""
import ctypes
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "apps" / "backend"
DESKTOP_DIR = ROOT_DIR / "apps" / "desktop"
DATA_DIR = BACKEND_DIR / "data"
LOG_FILE = DATA_DIR / "rudra_widget_backend.log"

VENV_PYTHON = BACKEND_DIR / ".venv" / "Scripts" / "python.exe"
VENV_PYTHONW = BACKEND_DIR / ".venv" / "Scripts" / "pythonw.exe"

PYTHON_BIN = str(VENV_PYTHON) if VENV_PYTHON.exists() else sys.executable
PYTHONW_BIN = str(VENV_PYTHONW) if VENV_PYTHONW.exists() else PYTHON_BIN

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
ERROR_ALREADY_EXISTS = 183


def _is_port_open(host: str, port: int, timeout: float = 0.5) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _acquire_single_instance_mutex():
    """Return mutex handle if this is the first instance, else None."""
    if sys.platform != "win32":
        return True
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.CreateMutexW(None, False, "RudraAI_DesktopWidget_SingleInstance")
    if kernel32.GetLastError() == ERROR_ALREADY_EXISTS:
        if handle:
            kernel32.CloseHandle(handle)
        return None
    return handle


def _ensure_ollama_running() -> None:
    if _is_port_open("127.0.0.1", 11434):
        return
    ollama_bin = shutil.which("ollama")
    if not ollama_bin:
        return
    try:
        subprocess.Popen(
            [ollama_bin, "serve"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=CREATE_NO_WINDOW,
        )
    except OSError:
        pass


def main() -> None:
    mutex = _acquire_single_instance_mutex()
    if mutex is None:
        return

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    _ensure_ollama_running()

    backend_proc = None
    log_fh = None

    try:
        if not _is_port_open("127.0.0.1", 8000):
            log_fh = open(LOG_FILE, "a", encoding="utf-8")
            log_fh.write(f"\n=== RUDRA Desktop Launch ({time.strftime('%Y-%m-%d %H:%M:%S')}) ===\n")
            log_fh.flush()
            backend_proc = subprocess.Popen(
                [
                    PYTHON_BIN,
                    "-m",
                    "uvicorn",
                    "app.main:app",
                    "--host",
                    "0.0.0.0",
                    "--port",
                    "8000",
                ],
                cwd=str(BACKEND_DIR),
                stdout=log_fh,
                stderr=log_fh,
                creationflags=CREATE_NO_WINDOW,
            )
            # Brief wait so backend begins listening before widget's first health check
            for _ in range(15):
                if _is_port_open("127.0.0.1", 8000, timeout=0.2):
                    break
                time.sleep(0.2)

        widget_proc = subprocess.Popen(
            [PYTHONW_BIN, str(DESKTOP_DIR / "floating_widget.py")],
            cwd=str(ROOT_DIR),
            creationflags=CREATE_NO_WINDOW,
        )
        widget_proc.wait()
    finally:
        if backend_proc is not None and backend_proc.poll() is None:
            backend_proc.terminate()
            try:
                backend_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                backend_proc.kill()
        if log_fh is not None:
            log_fh.close()
        if sys.platform == "win32" and mutex:
            ctypes.windll.kernel32.CloseHandle(mutex)


if __name__ == "__main__":
    main()
