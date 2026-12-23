#!/usr/bin/env python3
"""
RUDRA AI — Reproducible Environment Doctor (Phase 0 / Ticket 01)
Validates Python, dependencies, config keys (without printing secret values),
FastAPI app boot, Ollama availability, and Phase 2/3 companion tooling.
"""
from __future__ import annotations

import argparse
import contextlib
import importlib.util
import io
import json
import os
import shutil
import sys
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "apps" / "backend"
ENV_FILE = ROOT_DIR / ".env"

if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

REQUIRED_PACKAGES = [
    "fastapi",
    "uvicorn",
    "pydantic",
    "pydantic_settings",
    "sqlalchemy",
    "httpx",
    "ollama",
    "psutil",
    "pytest",
]

OPTIONAL_PACKAGES = [
    "chromadb",
    "faster_whisper",
    "pyttsx3",
    "PIL",
]

ENV_KEYS_TO_REPORT = [
    "APP_NAME",
    "API_V1_PREFIX",
    "DATABASE_URL",
    "OLLAMA_HOST",
    "OLLAMA_TEXT_MODEL",
    "OLLAMA_VISION_MODEL",
    "LAPTOP_BRIDGE_SECRET",
    "ENABLE_TELEGRAM",
    "TELEGRAM_BOT_TOKEN",
    "GMAIL_EMAIL",
    "HF_SPACE_URL",
]


def _parse_env_keys(path: Path) -> set[str]:
    """Returns only the non-empty key names from a .env file; never reads or exposes values."""
    keys: set[str] = set()
    if not path.exists():
        return keys
    for raw in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        if k.strip() and v.strip():
            keys.add(k.strip())
    return keys


def run_environment_checks(*, check_ollama: bool = True, check_app_boot: bool = True) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []

    def record(name: str, status: str, detail: str, required: bool = True) -> None:
        checks.append({
            "name": name,
            "status": status,  # "pass" | "warn" | "fail"
            "required": required,
            "detail": detail,
        })

    # 1. Python version
    py_ver = sys.version_info
    if (py_ver.major, py_ver.minor) >= (3, 10):
        record("python_version", "pass", f"Python {py_ver.major}.{py_ver.minor}.{py_ver.micro} ({sys.executable})")
    else:
        record("python_version", "fail", f"Python >=3.10 required, found {py_ver.major}.{py_ver.minor}.{py_ver.micro}")

    # 2. Required Python packages
    missing_req = [pkg for pkg in REQUIRED_PACKAGES if importlib.util.find_spec(pkg) is None]
    if not missing_req:
        record("required_packages", "pass", f"All {len(REQUIRED_PACKAGES)} required packages installed")
    else:
        record("required_packages", "fail", f"Missing required packages: {', '.join(missing_req)}")

    # 3. Optional Python packages
    missing_opt = [pkg for pkg in OPTIONAL_PACKAGES if importlib.util.find_spec(pkg) is None]
    if not missing_opt:
        record("optional_packages", "pass", f"All {len(OPTIONAL_PACKAGES)} optional AI/voice packages installed", required=False)
    else:
        record("optional_packages", "warn", f"Missing optional packages: {', '.join(missing_opt)}", required=False)

    # 4. Configuration presence (names only, zero secret values)
    file_keys = _parse_env_keys(ENV_FILE)
    present_keys = [k for k in ENV_KEYS_TO_REPORT if k in file_keys or bool(os.environ.get(k))]
    if ENV_FILE.exists():
        record("env_file", "pass", f".env found ({len(present_keys)}/{len(ENV_KEYS_TO_REPORT)} tracked keys set)", required=False)
    else:
        record("env_file", "warn", ".env not found (copy .env.example to .env to customize local config)", required=False)

    # 5. FastAPI app factory boot check
    if check_app_boot:
        try:
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                from app.factory import create_app
                from app.tools.registry import tool_registry

                test_app = create_app(enable_lifespan=False)
                paths = test_app.openapi().get("paths", {})
                endpoint_count = sum(len(v) for v in paths.values())
                tool_count = len(tool_registry.get_all_tools())
            record(
                "fastapi_boot",
                "pass",
                f"App factory initialized ({len(paths)} paths, {endpoint_count} endpoints, {tool_count} tools)",
            )
        except Exception as exc:
            record("fastapi_boot", "fail", f"Failed to initialize FastAPI app: {type(exc).__name__}: {exc}")

    # 6. Ollama binary & local daemon check
    ollama_bin = shutil.which("ollama")
    if ollama_bin:
        record("ollama_binary", "pass", f"Found at {ollama_bin}", required=False)
    else:
        record("ollama_binary", "warn", "ollama CLI not found on PATH", required=False)

    if check_ollama:
        try:
            import httpx

            from app.core.config import settings

            resp = httpx.get(f"{settings.OLLAMA_HOST.rstrip('/')}/api/tags", timeout=2.0)
            if resp.status_code == 200:
                models = [m.get("name") for m in resp.json().get("models", []) if isinstance(m, dict)]
                record("ollama_service", "pass", f"Reachable at {settings.OLLAMA_HOST} ({len(models)} model(s))", required=False)
            else:
                record("ollama_service", "warn", f"Ollama returned HTTP {resp.status_code}", required=False)
        except Exception:
            record("ollama_service", "warn", "Local Ollama daemon not reachable (start with `ollama serve`)", required=False)

    # 7. Companion ecosystem tooling (informational for Phases 2 & 3)
    rustdesk_installed = (
        shutil.which("rustdesk") is not None
        or Path(r"C:\Program Files\RustDesk\rustdesk.exe").exists()
    )
    companion_tools = {
        "tailscale": shutil.which("tailscale") is not None,
        "rustdesk": rustdesk_installed,
        "java": shutil.which("java") is not None,
        "adb": shutil.which("adb") is not None,
    }
    present = [k for k, ok in companion_tools.items() if ok]
    missing = [k for k, ok in companion_tools.items() if not ok]
    record(
        "companion_tooling",
        "pass" if not missing else "warn",
        f"Present: {present or ['none']}; Missing (needed in Phases 2-3): {missing or ['none']}",
        required=False,
    )

    failed_required = [c for c in checks if c["required"] and c["status"] == "fail"]
    return {
        "ok": len(failed_required) == 0,
        "checks": checks,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="RUDRA AI local environment validation script.")
    parser.add_argument("--json", action="store_true", help="Output machine-readable JSON.")
    parser.add_argument("--skip-ollama", action="store_true", help="Skip live HTTP check to Ollama daemon.")
    parser.add_argument("--skip-boot", action="store_true", help="Skip FastAPI app factory boot check.")
    args = parser.parse_args()

    report = run_environment_checks(
        check_ollama=not args.skip_ollama,
        check_app_boot=not args.skip_boot,
    )

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print("=" * 64)
        print(" RUDRA AI — Environment Doctor")
        print("=" * 64)
        for item in report["checks"]:
            tag = item["status"].upper().ljust(4)
            req = "REQ" if item["required"] else "OPT"
            print(f"[{tag}] ({req}) {item['name']}: {item['detail']}")
        print("-" * 64)
        print("RESULT:", "PASS" if report["ok"] else "FAIL")

    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
