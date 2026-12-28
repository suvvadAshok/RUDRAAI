"""End-to-end tests for RUDRA full-assistant upgrades:
- Pro coding tools (grep_in_files, patch_file_content, git_project_status, git_project_diff, run_project_check)
- Local document reader (DOCX, XLSX, CSV, Markdown)
- In-chat web research (research_web)
- Wired Phase 7 connectors (Calendar, Gmail, WhatsApp, Social, Jobs, Vidora, Vercel env) + unified confirmation
- Persistent cross-session project tasks + MCP status + auto-memory + structured HUD metadata (pending_approval & file_diffs)
"""
from __future__ import annotations

import json
import shutil
import subprocess
import threading
import uuid
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from app.adapters import calendar_adapter, register_all_phase7_connectors
from app.capabilities.vault import credential_vault
from app.core.config import ROOT_DIR
from app.services.agent_service import agent_service
from app.tools.registry import tool_registry


def _make_sandbox() -> Path:
    root = ROOT_DIR / "projects" / f"_test_full_{uuid.uuid4().hex[:8]}"
    root.mkdir(parents=True, exist_ok=True)
    return root


def test_code_grep_patch_git_diff_and_project_check(monkeypatch):
    sandbox = _make_sandbox()
    proj = sandbox / "sample-app"
    proj.mkdir(parents=True, exist_ok=True)
    py_file = proj / "server.py"
    py_file.write_text("def greet(name):\n    return f'Hello {name}'\n", encoding="utf-8")
    monkeypatch.setenv("RUDRA_APPROVED_ROOTS", str(sandbox))

    try:
        # Init local git repo for git_project_status & git_project_diff
        subprocess.run(["git", "init"], cwd=str(proj), capture_output=True, check=True)
        subprocess.run(["git", "config", "user.email", "test@rudra.local"], cwd=str(proj), capture_output=True, check=True)
        subprocess.run(["git", "config", "user.name", "Rudra Test"], cwd=str(proj), capture_output=True, check=True)
        subprocess.run(["git", "add", "."], cwd=str(proj), capture_output=True, check=True)
        subprocess.run(["git", "commit", "-m", "initial"], cwd=str(proj), capture_output=True, check=True)

        # 1. grep_in_files finds exact line
        grep_res = tool_registry.execute_tool("grep_in_files", {"pattern": "def greet", "dir_path": "sample-app"})
        assert grep_res["success"] is True
        assert grep_res["result"]["count"] == 1
        assert grep_res["result"]["matches"][0]["file"] == "server.py"

        # 2. patch_file_content edits surgically and returns unified diff
        patch_res = tool_registry.execute_tool(
            "patch_file_content",
            {
                "file_path": "sample-app/server.py",
                "target": "return f'Hello {name}'",
                "replacement": "return f'Hi {name}!'",
            },
        )
        assert patch_res["success"] is True
        assert patch_res["result"]["status"] == "success"
        assert "+    return f'Hi {name}!'" in patch_res["result"]["diff_preview"]

        # 3. git_project_status & git_project_diff reflect the edit
        st_res = tool_registry.execute_tool("git_project_status", {"project_dir": "sample-app"})
        assert st_res["success"] is True
        assert st_res["result"]["clean"] is False

        diff_res = tool_registry.execute_tool("git_project_diff", {"project_dir": "sample-app"})
        assert diff_res["success"] is True
        assert diff_res["result"]["has_diff"] is True
        assert "+    return f'Hi {name}!'" in diff_res["result"]["diff"]

        # 4. run_project_check runs safe allowlisted py_compile and blocks arbitrary checks
        chk_ok = tool_registry.execute_tool("run_project_check", {"project_dir": "sample-app", "check": "py_compile"})
        assert chk_ok["success"] is True
        assert chk_ok["result"]["passed"] is True

        chk_bad = tool_registry.execute_tool("run_project_check", {"project_dir": "sample-app", "check": "rm -rf /"})
        assert chk_bad["result"]["status"] == "blocked"
    finally:
        shutil.rmtree(sandbox, ignore_errors=True)


def test_local_document_reader_docx_xlsx_csv_and_security(monkeypatch):
    sandbox = _make_sandbox()
    monkeypatch.setenv("RUDRA_APPROVED_ROOTS", str(sandbox))

    try:
        # 1. CSV
        csv_p = sandbox / "budget.csv"
        csv_p.write_text("Item,Cost\nCloud,100\nDomain,15\n", encoding="utf-8")
        r_csv = tool_registry.execute_tool("read_document", {"file_path": str(csv_p)})
        assert r_csv["success"] is True
        assert r_csv["result"]["format"] == "csv"
        assert "Cloud | 100" in r_csv["result"]["content"]

        # 2. Minimal valid DOCX archive
        docx_p = sandbox / "notes.docx"
        with zipfile.ZipFile(docx_p, "w") as zf:
            zf.writestr(
                "word/document.xml",
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                "<w:body><w:p><w:r><w:t>RUDRA Morning Architecture Plan</w:t></w:r></w:p></w:body></w:document>",
            )
        r_docx = tool_registry.execute_tool("read_document", {"file_path": str(docx_p)})
        assert r_docx["success"] is True
        assert r_docx["result"]["format"] == "docx"
        assert "RUDRA Morning Architecture Plan" in r_docx["result"]["content"]

        # 3. Minimal valid XLSX archive
        xlsx_p = sandbox / "sheet.xlsx"
        with zipfile.ZipFile(xlsx_p, "w") as zf:
            zf.writestr(
                "xl/sharedStrings.xml",
                '<?xml version="1.0"?><sst><si><t>Metric</t></si><si><t>Ready</t></si></sst>',
            )
            zf.writestr(
                "xl/worksheets/sheet1.xml",
                '<?xml version="1.0"?><worksheet><sheetData>'
                '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c></row>'
                "</sheetData></worksheet>",
            )
        r_xlsx = tool_registry.execute_tool("read_document", {"file_path": str(xlsx_p)})
        assert r_xlsx["success"] is True
        assert r_xlsx["result"]["format"] == "xlsx"
        assert "Metric | Ready" in r_xlsx["result"]["content"]

        # 4. Sensitive file blocked
        env_p = sandbox / ".env"
        env_p.write_text("API_KEY=secret", encoding="utf-8")
        r_env = tool_registry.execute_tool("read_document", {"file_path": str(env_p)})
        assert r_env["success"] is False
    finally:
        shutil.rmtree(sandbox, ignore_errors=True)


def test_in_chat_web_research_tool(monkeypatch):
    import app.tools.browser_tools as bt

    class _FakeResp:
        status_code = 200
        text = (
            '<a class="result__a" href="https://example.com/guide">Vercel Build Debugging Guide</a>'
            '<div class="result__snippet">How to diagnose Next.js and Node build errors cleanly.</div>'
        )

    monkeypatch.setattr(bt.httpx, "get", lambda *a, **kw: _FakeResp())
    res = tool_registry.execute_tool("research_web", {"query": "vercel build error", "limit": 3})
    assert res["success"] is True
    data = res["result"]
    assert data["status"] == "success"
    assert data["count"] == 1
    assert data["results"][0]["title"] == "Vercel Build Debugging Guide"
    assert data["results"][0]["url"] == "https://example.com/guide"


def test_wired_calendar_connector_approval_and_confirmation():
    register_all_phase7_connectors()

    class _Handler(BaseHTTPRequestHandler):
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
            self._send(
                200,
                {
                    "items": [
                        {
                            "id": "evt_1",
                            "summary": "Morning RUDRA Review",
                            "start": {"dateTime": "2026-12-29T09:00:00+05:30"},
                            "end": {"dateTime": "2026-12-29T09:30:00+05:30"},
                        }
                    ]
                },
            )

        def do_POST(self) -> None:  # noqa: N802
            self._send(200, {"id": "evt_created_99", "htmlLink": "https://calendar.google.com/event?eid=99"})

    srv = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()

    ref = credential_vault.store_secret(
        provider="calendar",
        account_id="cal_test_user",
        secret_payload={"access_token": "ya29.test_cal_token"},
        scopes=["calendar:read", "calendar:write"],
    )
    old_base = calendar_adapter._api_base
    try:
        calendar_adapter.set_api_base(f"http://127.0.0.1:{srv.server_address[1]}")

        # 1. Read events via chat tool & fast route
        fast = agent_service._try_fast_intent_route("check my calendar events", "jarvis")
        assert fast is not None
        assert "Morning RUDRA Review" in fast[0]

        # 2. Create event requires exact approval, then confirms cleanly via bare "confirm"
        prop = tool_registry.execute_tool(
            "calendar_create_event",
            {
                "summary": "Deploy makeacall-mcp",
                "start_iso": "2026-12-29T10:00:00+05:30",
                "end_iso": "2026-12-29T10:30:00+05:30",
            },
        )
        assert prop["success"] is True
        assert prop["result"]["status"] == "approval_required"
        aid = prop["result"]["approval_id"]

        conf = agent_service._try_fast_intent_route("confirm", "jarvis")
        assert conf is not None
        assert "calendar.create_event" in conf[0]
        assert aid in conf[0]
    finally:
        calendar_adapter.set_api_base(old_base)
        credential_vault.revoke_handle(ref["handle"])
        srv.shutdown()
        srv.server_close()


def test_project_tasks_mcp_status_and_hud_metadata():
    tag = f"proj-{uuid.uuid4().hex[:6]}"
    r_add = agent_service._try_fast_intent_route(f"add task fix build in {tag}", "jarvis")
    assert r_add is not None
    assert "Project Task Saved" in r_add[0]

    r_list = agent_service._try_fast_intent_route("list my project tasks", "jarvis")
    assert r_list is not None
    assert f"fix build in {tag}" in r_list[0]

    r_done = agent_service._try_fast_intent_route(f"mark done task fix build in {tag}", "jarvis")
    assert r_done is not None
    assert "Marked task" in r_done[0]

    r_mcp = agent_service._try_fast_intent_route("mcp status", "jarvis")
    assert r_mcp is not None
    assert "RUDRA MCP Bridge Status" in r_mcp[0]

    # Verify structured pending_approval and file_diffs metadata for Dashboard HUD
    apr, diffs = agent_service._extract_response_metadata(
        "🚀 **Vercel Deployment Ready for Confirmation (`cap_apr_1234abcd`)**\nReply `confirm vercel cap_apr_1234abcd`.",
        [
            {
                "tool": "patch_file_content",
                "arguments": {"file_path": "makeacall-mcp/index.js"},
                "result": {
                    "status": "success",
                    "action": "patched",
                    "file_path": "makeacall-mcp/index.js",
                    "diff_preview": "--- a/index.js\n+++ b/index.js\n-old\n+new",
                },
            }
        ],
    )
    assert apr is not None
    assert apr["approval_id"] == "cap_apr_1234abcd"
    assert apr["approve_command"] == "confirm vercel cap_apr_1234abcd"
    assert len(diffs) == 1
    assert "+new" in diffs[0]["diff"]
