"""Isolated child-process sandbox worker (Sprint 2 / E2.2-E2.6).

Runs with:
- Stripped environment (ZERO ambient .env secrets / API tokens).
- Isolated temporary working directory (no host home directory or repo root).
- Explicit handler allowlist (never executes arbitrary shell or eval).
- Bounded JSON stdin/stdout protocol with structured error envelopes.
"""
from __future__ import annotations

import json
import os
import sys
from typing import Any


def _dispatch_sandboxed(capability_id: str, arguments: dict[str, Any]) -> dict[str, Any]:
    if capability_id == "mock.echo_read":
        msg = str(arguments.get("message") or "").strip()[:500]
        return {"echo": msg, "length": len(msg), "sandbox_pid": os.getpid()}

    if capability_id == "mock.external_write":
        channel = str(arguments.get("channel") or "linkedin_mock").strip()
        content = str(arguments.get("content") or "").strip()[:3000]
        return {
            "published": True,
            "channel": channel,
            "content_preview": content[:140],
            "sandbox_pid": os.getpid(),
        }

    # Built-in security test probe handlers (used by E2.6 adversarial tests)
    if capability_id == "sandbox.probe_env":
        # Returns sorted environment variable keys visible inside the sandbox (must NOT contain secrets!)
        return {"env_keys": sorted(os.environ.keys()), "cwd": os.getcwd()}

    if capability_id == "sandbox.probe_oversized":
        size = max(1024, min(int(arguments.get("bytes", 200000)), 500000))
        return {"blob": "X" * size}

    if capability_id == "sandbox.probe_crash":
        raise RuntimeError("Simulated worker crash inside sandbox")

    if capability_id == "sandbox.probe_sleep":
        import time

        time.sleep(min(float(arguments.get("seconds", 5.0)), 10.0))
        return {"slept": True}

    raise KeyError(f"Capability '{capability_id}' is not allowlisted in sandbox_runner.")


def main() -> int:
    try:
        raw = sys.stdin.read()
        envelope = json.loads(raw or "{}")
        cap_id = str(envelope.get("capability_id") or "").strip()
        args = envelope.get("arguments") or {}
        if not isinstance(args, dict):
            raise ValueError("arguments must be a JSON object")
        output = _dispatch_sandboxed(cap_id, args)
        sys.stdout.write(json.dumps({"ok": True, "output": output}))
        return 0
    except Exception as exc:
        sys.stdout.write(json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
