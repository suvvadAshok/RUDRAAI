"""
Silent one-click launcher for the RUDRA AI Desktop Floating Widget.

Default Mode (Cloud / Lightweight — ~25 MB RAM on laptop):
  1. Prevents duplicate floating widgets via a Windows named mutex.
  2. Ensures the lightweight Windows Laptop Agent (`scripts/laptop_agent.py`) is running
     so the 24/7 cloud server can execute laptop actions (apps, volume, files, screenshots).
  3. Launches the Floating Arc-Reactor Widget (`apps/desktop/floating_widget.py`) connected
     directly to your Hugging Face Space cloud server (no local Ollama / no local uvicorn).

Optional Local Mode (`RUDRA_WIDGET_MODE=local` in `.env`):
  Starts local Ollama + local FastAPI backend on port 8000 alongside the widget.
"""
import ctypes
import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT_DIR / ".env"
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


def _load_env_mode() -> str:
    mode = os.environ.get("RUDRA_WIDGET_MODE", "").strip().lower()
    if mode:
        return mode
    if ENV_FILE.exists():
        for raw in ENV_FILE.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            if k.strip() == "RUDRA_WIDGET_MODE":
                return v.strip().strip('"').strip("'").lower()
    return "cloud"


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


def _is_laptop_agent_running() -> bool:
    try:
        import psutil
        for proc in psutil.process_iter(["cmdline"]):
            cmd = " ".join(proc.info.get("cmdline") or []).lower()
            if "laptop_agent.py" in cmd:
                return True
    except Exception:
        pass
    return False


def _ensure_laptop_agent_running() -> None:
    if _is_laptop_agent_running():
        return
    agent_script = ROOT_DIR / "scripts" / "laptop_agent.py"
    if not agent_script.exists():
        return
    try:
        subprocess.Popen(
            [PYTHONW_BIN, str(agent_script)],
            cwd=str(ROOT_DIR),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=CREATE_NO_WINDOW,
        )
    except OSError:
        pass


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

    mode = _load_env_mode()
    backend_proc = None
    log_fh = None

    try:
        if mode == "local":
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            _ensure_ollama_running()
            if not _is_port_open("127.0.0.1", 8000):
                log_fh = open(LOG_FILE, "a", encoding="utf-8")
                log_fh.write(f"\n=== RUDRA Local Launch ({time.strftime('%Y-%m-%d %H:%M:%S')}) ===\n")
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
                for _ in range(15):
                    if _is_port_open("127.0.0.1", 8000, timeout=0.2):
                        break
                    time.sleep(0.2)
        else:
            # Cloud Mode: ensure lightweight Windows Laptop Agent is online for remote laptop control
            _ensure_laptop_agent_running()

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
