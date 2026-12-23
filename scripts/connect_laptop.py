#!/usr/bin/env python3
"""
One-command Windows Laptop pairing & WebSocket agent launcher.
Pairs this Windows laptop once with your RUDRA Cloud Space (or local backend),
saves RUDRA_WS_URL / RUDRA_DEVICE_ID / RUDRA_DEVICE_SECRET into .env, and starts apps/windows-agent/main.py.
"""
from __future__ import annotations

import getpass
import subprocess
import sys
from pathlib import Path

import httpx

ROOT_DIR = Path(__file__).resolve().parent.parent
ENV_PATH = ROOT_DIR / ".env"
DEFAULT_CLOUD_BASE = "https://suvvada1403-rudra-ai.hf.space"


def _read_env(path: Path) -> dict[str, str]:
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


def _upsert_env(path: Path, updates: dict[str, str]) -> None:
    lines = path.read_text(encoding="utf-8", errors="ignore").splitlines() if path.exists() else []
    remaining = dict(updates)
    out: list[str] = []
    for line in lines:
        s = line.strip()
        if s and not s.startswith("#") and "=" in s:
            k = s.split("=", 1)[0].strip()
            if k in remaining:
                out.append(f"{k}={remaining.pop(k)}")
                continue
        out.append(line)
    for k, v in remaining.items():
        out.append(f"{k}={v}")
    path.write_text("\n".join(out) + "\n", encoding="utf-8")


def main() -> int:
    env_map = _read_env(ENV_PATH)
    dev_id = env_map.get("RUDRA_DEVICE_ID", "").strip()
    dev_secret = env_map.get("RUDRA_DEVICE_SECRET", "").strip()
    ws_url = env_map.get("RUDRA_WS_URL", "").strip()

    if not (dev_id and dev_secret and ws_url):
        print("=== RUDRA Windows Laptop First-Time Pairing ===")
        base_url = (input(f"Cloud/Backend URL [{DEFAULT_CLOUD_BASE}]: ").strip() or DEFAULT_CLOUD_BASE).rstrip("/")
        label = input("Laptop label [My Windows Laptop]: ").strip() or "My Windows Laptop"
        rudra_token = env_map.get("RUDRA_API_TOKEN", "").strip() or getpass.getpass("Enter RUDRA_API_TOKEN: ").strip()
        hf_token = env_map.get("HF_SPACE_TOKEN", "").strip() or getpass.getpass("Enter HF Read Token (press Enter if Space is Public): ").strip()

        headers = {"X-Rudra-Token": rudra_token}
        if hf_token and ".hf.space" in base_url.lower():
            headers["Authorization"] = f"Bearer {hf_token}"
        else:
            headers["Authorization"] = f"Bearer {rudra_token}"

        resp = httpx.post(
            f"{base_url}/api/v2/devices/pair",
            headers=headers,
            json={"label": label, "device_type": "windows_agent"},
            timeout=20.0,
        )
        if resp.status_code != 200:
            print(f"Pairing failed (HTTP {resp.status_code}): {resp.text[:300]}")
            return 1

        data = resp.json()
        dev_id = data["device"]["id"]
        dev_secret = data["device_secret"]
        ws_scheme = "wss://" if base_url.startswith("https://") else "ws://"
        host_part = base_url.split("://", 1)[1]
        ws_url = f"{ws_scheme}{host_part}/api/v2/ws/agent"

        updates = {
            "RUDRA_WS_URL": ws_url,
            "RUDRA_DEVICE_ID": dev_id,
            "RUDRA_DEVICE_SECRET": dev_secret,
            "RUDRA_API_TOKEN": rudra_token,
        }
        if hf_token:
            updates["HF_SPACE_TOKEN"] = hf_token
        _upsert_env(ENV_PATH, updates)
        print(f"Paired Windows laptop cleanly as device {dev_id[:8]}! Saved credentials to .env.")

    print(f"Starting RUDRA Windows Agent -> {ws_url} ...")
    return subprocess.call([sys.executable, str(ROOT_DIR / "apps" / "windows-agent" / "main.py")], cwd=str(ROOT_DIR))


if __name__ == "__main__":
    raise SystemExit(main())
