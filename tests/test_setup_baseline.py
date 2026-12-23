import json
import subprocess
import sys
from pathlib import Path

from app.factory import create_app
from app.services.briefing_service import briefing_service
from app.services.memory_service import memory_service

ROOT_DIR = Path(__file__).resolve().parent.parent


def test_app_factory_local_mode_mounts_expected_routes():
    app = create_app(enable_lifespan=False)
    paths = app.openapi()["paths"]
    assert "/" in paths
    assert "/api/v1/health" in paths
    assert "/api/v1/agent/chat" in paths
    assert "/api/v1/voice/status" in paths
    assert "/api/v1/telegram/status" in paths


def test_app_factory_cloud_mode_excludes_local_only_routers():
    app = create_app(
        include_voice=False,
        include_telegram=False,
        include_root=False,
        enable_lifespan=False,
    )
    paths = app.openapi()["paths"]
    assert "/" not in paths
    assert "/api/v1/health" in paths
    assert "/api/v1/voice/status" not in paths
    assert "/api/v1/telegram/status" not in paths


def test_briefing_service_reuses_memory_singleton():
    assert briefing_service.memory_service is memory_service


def test_check_env_script_passes_without_leaking_secrets():
    script = ROOT_DIR / "scripts" / "check_env.py"
    proc = subprocess.run(
        [sys.executable, str(script), "--json", "--skip-ollama"],
        check=False,
        cwd=str(ROOT_DIR),
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert proc.returncode == 0, f"check_env failed: {proc.stderr}\n{proc.stdout}"
    payload = json.loads(proc.stdout)
    assert payload["ok"] is True
    names = {c["name"]: c["status"] for c in payload["checks"]}
    assert names["python_version"] == "pass"
    assert names["required_packages"] == "pass"
    assert names["fastapi_boot"] == "pass"

    # Verify secret values from .env (if present) are never emitted
    env_file = ROOT_DIR / ".env"
    if env_file.exists():
        for raw_line in env_file.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if any(s in key.upper() for s in ("TOKEN", "PASSWORD", "SECRET")) and len(val) >= 6:
                assert val not in proc.stdout
                assert val not in proc.stderr
