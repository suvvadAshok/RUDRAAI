#!/usr/bin/env python3
"""RUDRA Windows Agent CLI entrypoint (Phase 3 / Ticket 13)."""
from __future__ import annotations

import asyncio
import logging
import os
import sys
from pathlib import Path

AGENT_ROOT = Path(__file__).resolve().parent
REPO_ROOT = AGENT_ROOT.parent.parent
if str(AGENT_ROOT) not in sys.path:
    sys.path.insert(0, str(AGENT_ROOT))

from runtime.agent import WindowsAgentRuntime  # noqa: E402

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
)


def _load_env(path: Path) -> dict[str, str]:
    vals: dict[str, str] = {}
    if not path.exists():
        return vals
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        s = line.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        k, v = s.split("=", 1)
        vals[k.strip()] = v.strip().strip('"').strip("'")
    return vals


def main() -> int:
    env_map = _load_env(REPO_ROOT / ".env")

    def _get(k: str, default: str = "") -> str:
        return (os.environ.get(k) or env_map.get(k) or default).strip()

    ws_url = _get("RUDRA_WS_URL", "ws://127.0.0.1:8000/api/v2/ws/agent")
    device_id = _get("RUDRA_DEVICE_ID")
    device_secret = _get("RUDRA_DEVICE_SECRET")
    hf_space_token = _get("HF_SPACE_TOKEN") or _get("HF_TOKEN")
    rudra_api_token = _get("RUDRA_API_TOKEN")
    if not (device_id and device_secret):
        print("ERROR: Set RUDRA_DEVICE_ID and RUDRA_DEVICE_SECRET in .env (issue via POST /api/v2/devices/pair).")
        return 1

    runtime = WindowsAgentRuntime(
        ws_url=ws_url,
        device_id=device_id,
        device_secret=device_secret,
        hf_space_token=hf_space_token,
        rudra_api_token=rudra_api_token,
        env_file_path=REPO_ROOT / ".env",
    )
    try:
        asyncio.run(runtime.run_forever())
    except KeyboardInterrupt:
        print("Rudra Windows Agent stopped.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
