"""Regression tests for multi-turn conversation continuity, tool selection budget, Vercel build logs, and safe local file edits."""
from __future__ import annotations

import json
import shutil
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

from app.adapters.vercel_adapter import register_vercel_capabilities, vercel_adapter
from app.capabilities.vault import credential_vault
from app.core.config import ROOT_DIR, settings
from app.services.agent_service import agent_service
from app.tools.registry import tool_registry


class _FakeVercelLogsServer:
    """Local mock Vercel REST server serving failed deployments, detail, and build event logs."""

    def __init__(self) -> None:
        self.requests: list[str] = []
        parent = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

            def _send(self, code: int, body: Any) -> None:
                raw = json.dumps(body).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self) -> None:  # noqa: N802
                parent.requests.append(self.path)
                if self.path.startswith("/v9/projects/makeacall-mcp"):
                    self._send(200, {"id": "prj_makeacall_1", "name": "makeacall-mcp"})
                    return
                if self.path.startswith("/v6/deployments"):
                    self._send(
                        200,
                        {
                            "deployments": [
                                {
                                    "uid": "dpl_err_001",
                                    "name": "makeacall-mcp",
                                    "url": "makeacall-d979c0fa1-suvvada.vercel.app",
                                    "readyState": "ERROR",
                                    "target": "production",
                                    "meta": {
                                        "githubCommitMessage": "Add makeacall-mcp source code via RUDRA",
                                        "githubCommitRef": "main",
                                    },
                                }
                            ]
                        },
                    )
                    return
                if self.path.startswith("/v13/deployments/dpl_err_001"):
                    self._send(
                        200,
                        {
                            "id": "dpl_err_001",
                            "name": "makeacall-mcp",
                            "url": "makeacall-d979c0fa1-suvvada.vercel.app",
                            "inspectorUrl": "https://vercel.com/suvvada/makeacall-mcp/dpl_err_001",
                            "readyState": "ERROR",
                            "target": "production",
                            "errorCode": "BUILD_FAILED",
                            "errorMessage": "Command 'npm run build' exited with 1",
                        },
                    )
                    return
                if self.path.startswith("/v3/deployments/dpl_err_001/events"):
                    self._send(
                        200,
                        [
                            {"created": 1001, "type": "command", "text": "Running 'npm run build'"},
                            {"created": 1002, "type": "stderr", "text": "Error: Cannot find module './missing-handler'"},
                            {"created": 1003, "type": "stderr", "text": "Token leak test: ghp_abcdefghijklmnopqrstuvwxyz123456"},
                            {"created": 1004, "type": "error", "text": "Command 'npm run build' exited with 1"},
                        ],
                    )
                    return
                self._send(404, {"error": {"message": f"Not found: {self.path}"}})

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.base_url = f"http://127.0.0.1:{self._server.server_address[1]}"
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    def __enter__(self) -> _FakeVercelLogsServer:
        self._thread.start()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self._server.shutdown()
        self._server.server_close()


def test_tool_selection_prevents_substring_collisions_and_caps_budget():
    # Previously "hang" in "changes" falsely attached diagnose_laptop_performance
    schemas_changes = agent_service._select_relevant_tools_schema(
        "Yah please make the valid changes in local",
        recent_history_text="makeacall-mcp deployment ERROR on vercel",
    )
    names_changes = [s["function"]["name"] for s in schemas_changes]
    assert "diagnose_laptop_performance" not in names_changes
    assert "get_system_status" not in names_changes
    assert "list_directory" in names_changes
    assert "read_file_content" in names_changes
    assert "write_file_content" in names_changes
    assert len(names_changes) <= 8

    # Previously "issue" + "plan" dumped 20 GitHub/Skill/Alarm tools (>2048 tokens) and wiped history!
    schemas_turn4 = agent_service._select_relevant_tools_schema(
        "Yah first tell me what is the issue and what you plan to do?",
        recent_history_text="makeacall-mcp deployment ERROR on vercel",
    )
    names_turn4 = [s["function"]["name"] for s in schemas_turn4]
    assert "set_alarm" not in names_turn4
    assert "quarantine_github_skill" not in names_turn4
    assert "github_list_issues" not in names_turn4
    assert "vercel_get_deployment_logs" in names_turn4
    assert len(names_turn4) <= 8

    # Context budget guard must trim tools before ever evicting history
    fake_messages = [{"role": "system", "content": "sys"}] + [
        {"role": "user" if i % 2 == 0 else "assistant", "content": f"turn {i} " + ("x" * 160)}
        for i in range(8)
    ]
    all_tools = tool_registry.get_ollama_tools_schema()
    fitted_msgs, fitted_tools = agent_service._fit_context_budget(
        fake_messages,
        all_tools,
        num_ctx=2048,
        reserve_reply_tokens=480,
    )
    assert len(fitted_msgs) == len(fake_messages)
    assert len(fitted_tools) < len(all_tools)
    assert settings.OLLAMA_NUM_CTX >= 4096


def test_vercel_deployment_logs_tool_and_smart_routing(monkeypatch):
    register_vercel_capabilities()
    ref = credential_vault.store_secret(
        provider="vercel",
        account_id="test_logs_user",
        secret_payload={"access_token": "vcp_test_token_12345"},
        scopes=["vercel:deployments:read", "vercel:projects:read"],
    )
    old_base = vercel_adapter._api_base
    try:
        with _FakeVercelLogsServer() as srv:
            vercel_adapter.set_api_base(srv.base_url)

            # 1. Asking for the exact Vercel deployment issue fetches REAL build error logs (and redacts secrets)
            route_err = agent_service._try_fast_intent_route(
                "the issue related to vercel deployment of makeacall-mcp, what is the exact issue?",
                "jarvis",
            )
            assert route_err is not None
            reply_err, tools_err = route_err
            assert "BUILD_FAILED" in reply_err
            assert "Cannot find module './missing-handler'" in reply_err
            assert "ghp_abcdefghijklmnopqrstuvwxyz123456" not in reply_err
            assert tools_err[0]["tool"] == "vercel_get_deployment_logs"

            # 1b. Exact phrasing with "while deploy makeacall-mcp" must diagnose logs, NEVER propose vercel_trigger_deploy
            route_while = agent_service._try_fast_intent_route(
                "can you check vercel, got deployment error while deploy makeacall-mcp",
                "jarvis",
            )
            assert route_while is not None
            assert route_while[1][0]["tool"] == "vercel_get_deployment_logs"
            assert "Cannot find module './missing-handler'" in route_while[0]

            # 2. Follow-up "what is that error?" uses thread_ctx to fetch real Vercel build logs
            thread_ctx = {
                "active_project": "makeacall-mcp",
                "has_vercel": True,
                "has_vercel_error": True,
                "recent_text": "1. **makeacall-mcp** (`ERROR` · `production`)",
            }
            route_followup = agent_service._try_fast_intent_route(
                "what is that error?",
                "jarvis",
                thread_ctx=thread_ctx,
            )
            assert route_followup is not None
            assert "Cannot find module './missing-handler'" in route_followup[0]

            # 3. Multi-step request ("check through vercel ... and resolve in local folder") is NOT hijacked by 1-line status
            route_multi = agent_service._try_fast_intent_route(
                "Are you able to make the changes in makeacall-mcp folder, got deployment issue, please check through vercel and find what is the issue, and resolve in local folder.",
                "jarvis",
            )
            assert route_multi is None
    finally:
        vercel_adapter.set_api_base(old_base)
        credential_vault.revoke_handle(ref["handle"])


def test_safe_local_file_write_tool_and_policy_boundaries(monkeypatch):
    # Use a workspace-scoped temp dir (outside AppData, which policy strictly treats as sensitive)
    sandbox_root = ROOT_DIR / "projects" / f"_test_sandbox_{uuid.uuid4().hex[:8]}"
    proj_dir = sandbox_root / "makeacall-mcp"
    proj_dir.mkdir(parents=True, exist_ok=True)
    app_file = proj_dir / "index.js"
    app_file.write_text("import handler from './missing-handler';\nconsole.log(handler);\n", encoding="utf-8")

    monkeypatch.setenv("RUDRA_APPROVED_ROOTS", str(sandbox_root))

    try:
        # Shorthand folder & file resolution works
        listed = tool_registry.execute_tool("list_directory", {"dir_path": "makeacall-mcp"})
        assert listed["success"] is True
        assert listed["result"]["status"] == "success"
        assert any(e["name"] == "index.js" for e in listed["result"]["entries"])

        read_res = tool_registry.execute_tool("read_file_content", {"file_path": "makeacall-mcp/index.js"})
        assert read_res["success"] is True
        assert "./missing-handler" in read_res["result"]["content"]

        # Safe edit returns unified diff preview and updates file on disk
        write_res = tool_registry.execute_tool(
            "write_file_content",
            {
                "file_path": "makeacall-mcp/index.js",
                "content": "import handler from './handler.js';\nconsole.log(handler);\n",
            },
        )
        assert write_res["success"] is True
        assert write_res["result"]["status"] == "success"
        assert "-import handler from './missing-handler';" in write_res["result"]["diff_preview"]
        assert "+import handler from './handler.js';" in write_res["result"]["diff_preview"]
        assert "./handler.js" in app_file.read_text(encoding="utf-8")

        # Sensitive & executable files remain strictly blocked
        env_res = tool_registry.execute_tool(
            "write_file_content",
            {"file_path": "makeacall-mcp/.env", "content": "SECRET=123"},
        )
        assert env_res["success"] is False

        exe_res = tool_registry.execute_tool(
            "write_file_content",
            {"file_path": "makeacall-mcp/run.bat", "content": "@echo off"},
        )
        assert exe_res["result"]["status"] == "blocked"
    finally:
        shutil.rmtree(sandbox_root, ignore_errors=True)


def test_multiturn_agent_keeps_context_prefetches_logs_and_edits_local_file(monkeypatch):
    sandbox_root = ROOT_DIR / "projects" / f"_test_sandbox_{uuid.uuid4().hex[:8]}"
    proj_dir = sandbox_root / "makeacall-mcp"
    proj_dir.mkdir(parents=True, exist_ok=True)
    app_file = proj_dir / "index.js"
    app_file.write_text("import handler from './missing-handler';\n", encoding="utf-8")
    monkeypatch.setenv("RUDRA_APPROVED_ROOTS", str(sandbox_root))

    register_vercel_capabilities()
    ref = credential_vault.store_secret(
        provider="vercel",
        account_id="test_e2e_user",
        secret_payload={"access_token": "vcp_test_token_e2e"},
        scopes=["vercel:deployments:read", "vercel:projects:read"],
    )

    captured_calls: list[dict[str, Any]] = []

    class _FakeOllamaClient:
        def __init__(self) -> None:
            self._step = 0

        def chat(self, **kwargs):
            captured_calls.append(kwargs)
            self._step += 1
            # First LLM turn on "make the changes": emit write_file_content tool call
            if self._step == 1:
                return {
                    "message": {
                        "role": "assistant",
                        "content": "",
                        "tool_calls": [
                            {
                                "function": {
                                    "name": "write_file_content",
                                    "arguments": {
                                        "file_path": "makeacall-mcp/index.js",
                                        "content": "import handler from './handler.js';\n",
                                    },
                                }
                            }
                        ],
                    }
                }
            return {
                "message": {
                    "role": "assistant",
                    "content": "Updated `makeacall-mcp/index.js` locally to import `./handler.js`. Ready for your review before pushing to `main`.",
                }
            }

    old_base = vercel_adapter._api_base
    old_client = agent_service.ollama.client
    try:
        with _FakeVercelLogsServer() as srv:
            vercel_adapter.set_api_base(srv.base_url)
            monkeypatch.setattr(agent_service.ollama, "get_active_model", lambda: "qwen3:1.7b")
            agent_service.ollama.client = _FakeOllamaClient()

            # Turn 1: diagnostic query fetches real error logs
            r1 = agent_service.run_agent(
                user_message="the issue related to vercel deployment of makeacall-mcp, what is the exact issue?",
                persona="jarvis",
            )
            conv_id = r1["conversation_id"]
            assert "Cannot find module './missing-handler'" in r1["response"]

            # Turn 2: follow-up "Yah please make the valid changes in local"
            r2 = agent_service.run_agent(
                user_message="Yah please make the valid changes in local",
                conversation_id=conv_id,
                persona="jarvis",
            )
            tool_names_run = [t["tool"] for t in r2["tools_executed"]]
            assert "diagnose_laptop_performance" not in tool_names_run
            assert "list_directory" in tool_names_run
            assert "write_file_content" in tool_names_run
            assert "./handler.js" in app_file.read_text(encoding="utf-8")

            # Verify ongoing-conversation prompt & active thread context anchor were sent to Ollama
            first_sys = captured_calls[0]["messages"][0]["content"]
            assert "ONGOING CONVERSATION" in first_sys
            assert "active_project/folder=makeacall-mcp" in first_sys
            sent_tool_names = [t["function"]["name"] for t in (captured_calls[0].get("tools") or [])]
            assert "diagnose_laptop_performance" not in sent_tool_names
            assert "write_file_content" in sent_tool_names
    finally:
        agent_service.ollama.client = old_client
        vercel_adapter.set_api_base(old_base)
        credential_vault.revoke_handle(ref["handle"])
        shutil.rmtree(sandbox_root, ignore_errors=True)
