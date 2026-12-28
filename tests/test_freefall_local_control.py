"""Tests for Freefall-inspired 100% local voice & Windows system control upgrades."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
AGENT_DIR = ROOT_DIR / "apps" / "windows-agent"
SCRIPTS_DIR = ROOT_DIR / "scripts"
if str(AGENT_DIR) not in sys.path:
    sys.path.insert(0, str(AGENT_DIR))
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from app.safety.policy import TOOL_POLICY_MAP, RiskTier  # noqa: E402
from app.services.agent_service import AgentService  # noqa: E402
from app.services.laptop_bridge_service import LAPTOP_REMOTE_TOOLS  # noqa: E402
from app.tools.registry import tool_registry  # noqa: E402

NEW_LOCAL_CONTROL_TOOLS = (
    "list_open_windows",
    "switch_to_window",
    "manage_window",
    "set_clipboard_text",
    "get_clipboard_text",
    "adjust_volume",
    "get_network_status",
    "sleep_laptop",
    "switch_browser_tab",
    "close_browser_tab",
    "find_large_files",
)


def test_all_10_new_tools_registered_across_backend_policy_bridge_and_agent():
    from runtime.agent import ALLOWLISTED_TOOL_DISPATCH

    registered_names = {t.name for t in tool_registry.get_all_tools()}
    for name in NEW_LOCAL_CONTROL_TOOLS:
        assert name in registered_names, f"Missing from tool_registry: {name}"
        assert name in TOOL_POLICY_MAP, f"Missing from TOOL_POLICY_MAP: {name}"
        assert name in LAPTOP_REMOTE_TOOLS, f"Missing from LAPTOP_REMOTE_TOOLS: {name}"
        assert name in ALLOWLISTED_TOOL_DISPATCH, f"Missing from WindowsAgentRuntime allowlist: {name}"

    # Verify risk tiers match approved safety boundaries
    assert TOOL_POLICY_MAP["list_open_windows"].risk_tier == RiskTier.R0
    assert TOOL_POLICY_MAP["get_network_status"].risk_tier == RiskTier.R0
    assert TOOL_POLICY_MAP["switch_to_window"].risk_tier == RiskTier.R1
    assert TOOL_POLICY_MAP["manage_window"].risk_tier == RiskTier.R1
    assert TOOL_POLICY_MAP["adjust_volume"].risk_tier == RiskTier.R1
    assert TOOL_POLICY_MAP["set_clipboard_text"].risk_tier == RiskTier.R1
    assert TOOL_POLICY_MAP["switch_browser_tab"].risk_tier == RiskTier.R1
    assert TOOL_POLICY_MAP["get_clipboard_text"].risk_tier == RiskTier.R2
    assert TOOL_POLICY_MAP["close_browser_tab"].risk_tier == RiskTier.R2
    assert TOOL_POLICY_MAP["sleep_laptop"].risk_tier == RiskTier.R2


def test_win_input_tagged_dry_run_unicode_and_escape_interrupt(monkeypatch):
    from desktop import win_input

    assert win_input.OUR_TAG == 0x52554452

    monkeypatch.setattr(win_input, "is_escape_pressed", lambda: False)
    click_res = win_input.send_click(320, 240, button="left", clicks=2, dry_run=True)
    assert click_res["status"] == "success"
    assert click_res["simulated"] is True
    assert click_res["clicks"] == 2
    assert click_res["tag"] == hex(win_input.OUR_TAG)

    bad_btn = win_input.send_click(10, 10, button="invalid", dry_run=True)
    assert bad_btn["status"] == "error"

    drag_res = win_input.send_drag(10, 20, 200, 300, dry_run=True)
    assert drag_res["status"] == "success"
    assert drag_res["from"] == [10, 20]
    assert drag_res["to"] == [200, 300]

    scroll_res = win_input.send_scroll("down", 5, dry_run=True)
    assert scroll_res["status"] == "success"
    assert scroll_res["direction"] == "down"

    # Supports both English & Telugu Unicode typing
    uni_res = win_input.send_unicode_text("Hello Rudra హలో రుద్ర", dry_run=True)
    assert uni_res["status"] == "success"
    assert uni_res["chars_typed"] == len("Hello Rudra హలో రుద్ర")

    # Human takeover: pressing Esc immediately aborts automation
    monkeypatch.setattr(win_input, "is_escape_pressed", lambda: True)
    assert win_input.send_click(10, 10, dry_run=True)["status"] == "interrupted"
    assert win_input.send_drag(0, 0, 10, 10, dry_run=True)["status"] == "interrupted"
    assert win_input.send_scroll("up", 2, dry_run=True)["status"] == "interrupted"
    assert win_input.send_unicode_text("abc", dry_run=True)["status"] == "interrupted"


def test_desktop_numbered_uia_observation_masks_sensitive_and_clicks_by_index(monkeypatch):
    from desktop import adapter as desktop_adapter
    from desktop import win_input

    monkeypatch.setattr(win_input, "is_escape_pressed", lambda: False)
    monkeypatch.setattr(
        desktop_adapter,
        "get_active_window",
        lambda: {"status": "success", "desktop_session": "Default", "active_window": "Visual Studio Code", "redacted": False},
    )

    obs_res = desktop_adapter.observe_desktop_state(
        elements_override=[
            {"name": "Run Tests", "role": "Button", "x": 450, "y": 120},
            {"name": "Master Password Field", "role": "Edit", "x": 500, "y": 200},
            {"name": "Explorer", "role": "Button", "x": 40, "y": 90},
        ]
    )
    assert obs_res["status"] == "success"
    obs = obs_res["observation"]
    names = [el["name"] for el in obs["elements"]]
    assert "Run Tests" in names
    assert "Explorer" in names
    assert "Master Password Field" not in names  # Sensitive element stripped

    first_idx = obs["elements"][0]["index"]
    click_res = desktop_adapter.click_element_by_index(
        observation_id=obs["observation_id"],
        element_index=first_idx,
        dry_run=True,
    )
    assert click_res["status"] == "success"
    assert click_res["element"]["name"] == "Run Tests"

    missing = desktop_adapter.click_element_by_index(
        observation_id=obs["observation_id"],
        element_index=999,
        dry_run=True,
    )
    assert missing["status"] == "blocked"

    # Window title redaction & invalid window management action guard
    safe_title, is_redacted = desktop_adapter._sanitize_title("1Password Vault — Incognito")
    assert is_redacted is True
    assert safe_title == "<REDACTED_SENSITIVE_WINDOW>"
    assert desktop_adapter.manage_window(action="destroy_all")["status"] == "blocked"


def test_system_and_browser_adapters_safety_guards():
    from browser import adapter as browser_adapter
    from system import adapter as sys_adapter

    # Sleep requires explicit confirmation
    sleep_unconfirmed = sys_adapter.sleep_laptop(confirmed=False)
    assert sleep_unconfirmed["status"] == "approval_required"

    # Clipboard rejects empty text
    assert sys_adapter.set_clipboard_text("")["status"] == "error"

    # Clipboard secret redaction pattern
    redacted_sample = sys_adapter._CLIPBOARD_SECRET_RE.sub(
        "<REDACTED>",
        "token Bearer abcdef1234567890 and hf_ABCDEFGHIJKLMN123",
    )
    assert "abcdef1234567890" not in redacted_sample
    assert "hf_ABCDEFGHIJKLMN123" not in redacted_sample

    # Network status returns structured schema on both Windows and Linux
    net = sys_adapter.get_network_status()
    assert net["status"] == "success"
    assert "wifi_ssid" in net
    assert isinstance(net["interfaces"], dict)
    assert isinstance(net["tailscale_installed"], bool)

    # Browser tab switching/closing guards
    assert browser_adapter.switch_browser_tab(query="")["status"] == "error"
    assert browser_adapter.close_browser_tab(query="")["status"] == "blocked"
    assert browser_adapter.switch_browser_tab(query="docs", browser="opera")["status"] == "blocked"


def test_agent_fast_intent_routes_for_freefall_local_commands(monkeypatch):
    executed_calls: list[tuple[str, dict]] = []

    def fake_execute(tool_name: str, arguments: dict | None = None):
        args = arguments or {}
        executed_calls.append((tool_name, args))
        if tool_name == "adjust_volume":
            return {"success": True, "result": {"status": "success", "message": f"Adjusted volume ({args.get('delta'):+d}%)."}}
        if tool_name == "get_network_status":
            return {"success": True, "result": {"status": "success", "wifi_ssid": "HomeFiber-5G", "interfaces": {"Wi-Fi": ["192.168.1.42"]}, "tailscale_installed": True}}
        if tool_name == "list_open_windows":
            return {"success": True, "result": {"status": "success", "count": 2, "windows": [{"title": "VS Code"}, {"title": "Chrome"}]}}
        if tool_name == "manage_window":
            return {"success": True, "result": {"status": "success", "message": f"Applied '{args.get('action')}'."}}
        if tool_name == "set_clipboard_text":
            return {"success": True, "result": {"status": "success", "message": "Copied to clipboard."}}
        if tool_name == "switch_browser_tab":
            return {"success": True, "result": {"status": "success", "tab": "YouTube", "message": "Switched to tab 'YouTube'."}}
        if tool_name == "close_browser_tab":
            return {"success": True, "result": {"status": "success", "closed_tab": "GitHub", "message": "Closed tab 'GitHub'."}}
        return {"success": True, "result": {"status": "success"}}

    monkeypatch.setattr(tool_registry, "execute_tool", fake_execute)
    svc = AgentService()

    r_vol = svc._try_fast_intent_route("decrease volume by 20", "jarvis")
    assert r_vol is not None and r_vol[1][0]["tool"] == "adjust_volume"
    assert r_vol[1][0]["arguments"]["delta"] == -20

    r_net = svc._try_fast_intent_route("check wifi status", "jarvis")
    assert r_net is not None and "HomeFiber-5G" in r_net[0]

    r_win = svc._try_fast_intent_route("list open windows", "jarvis")
    assert r_win is not None and "VS Code" in r_win[0]

    r_snap = svc._try_fast_intent_route("snap left window", "jarvis")
    assert r_snap is not None and r_snap[1][0]["tool"] == "manage_window"
    assert r_snap[1][0]["arguments"]["action"] == "snap_left"

    r_clip = svc._try_fast_intent_route("copy hello rudra to clipboard", "jarvis")
    assert r_clip is not None and r_clip[1][0]["tool"] == "set_clipboard_text"

    r_sw_tab = svc._try_fast_intent_route("switch to youtube tab", "jarvis")
    assert r_sw_tab is not None and r_sw_tab[1][0]["tool"] == "switch_browser_tab"

    r_cl_tab = svc._try_fast_intent_route("close github tab", "jarvis")
    assert r_cl_tab is not None and r_cl_tab[1][0]["tool"] == "close_browser_tab"


def test_local_voice_controller_cli_normalization_barge_in_and_r2_confirmation(monkeypatch):
    import rudra_voice_control as rvc

    # 1. --help exits 0 cleanly
    proc = subprocess.run(
        [sys.executable, str(SCRIPTS_DIR / "rudra_voice_control.py"), "--help"],
        check=False,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert proc.returncode == 0
    assert "RUDRA 100% Local Voice" in proc.stdout

    # 2. Telugu-English normalization & barge-in
    t_vol = rvc.prepare_utterance("Rudra volume thagginchu")
    assert "volume down" in t_vol["command"].lower()
    assert t_vol["barge_in"] is False

    t_stop = rvc.prepare_utterance("Aapu Rudra stop cheyyi")
    assert t_stop["barge_in"] is True

    # 3. R2 sensitive command detection
    assert rvc.detect_sensitive_command("put laptop to sleep")[0] == "sleep_laptop"
    assert rvc.detect_sensitive_command("lock my laptop")[0] == "lock_laptop"
    assert rvc.detect_sensitive_command("read my clipboard")[0] == "get_clipboard_text"
    assert rvc.detect_sensitive_command("check wifi status") is None

    # 4. Client barge-in & confirmation cancellation (offline deterministic)
    client = rvc.LocalRudraClient(base_url="http://127.0.0.1:8000", api_token="test-tok")
    monkeypatch.setattr(client, "send_interrupt", lambda reason="": {"status": "interrupted", "reason": reason})
    barge_out = client.send_command("Aapu Rudra")
    assert barge_out["status"] == "interrupted"

    monkeypatch.setattr("builtins.input", lambda _prompt="": "no")
    cancel_out = client.send_command("put laptop to sleep", auto_confirm=False)
    assert cancel_out["status"] == "cancelled"


def test_find_large_files_ranks_approved_files_and_skips_secrets(monkeypatch):
    import shutil
    import uuid

    from app.tools.file_tools import find_large_files

    sandbox = ROOT_DIR / "data" / f"test_large_files_{uuid.uuid4().hex[:8]}"
    sandbox.mkdir(parents=True, exist_ok=True)
    try:
        (sandbox / "small.txt").write_bytes(b"a" * 512)
        (sandbox / "bigger.bin").write_bytes(b"b" * 4096)
        (sandbox / "largest.bin").write_bytes(b"c" * 12288)
        (sandbox / ".env").write_bytes(b"SECRET=" + b"x" * 20000)

        res = find_large_files(min_size_mb=0.0, limit=5, root_dir=str(sandbox))
        assert res["status"] == "success"
        names = [f["name"] for f in res["files"]]
        assert names[0] == "largest.bin"
        assert names[1] == "bigger.bin"
        assert ".env" not in names

        # Fast deterministic route handles exact spoken query ("Can you list down the larger files in my laptop?")
        monkeypatch.setattr(
            tool_registry,
            "execute_tool",
            lambda tool_name, arguments=None: {"success": True, "result": res} if tool_name == "find_large_files" else {"success": False},
        )
        svc = AgentService()
        routed = svc._try_fast_intent_route("Can you list down the larger files in my laptop?", "jarvis")
        assert routed is not None
        assert routed[1][0]["tool"] == "find_large_files"
        assert "largest.bin" in routed[0]
    finally:
        shutil.rmtree(sandbox, ignore_errors=True)


def test_visual_hud_ui_endpoint_serves_html_without_secrets():
    from fastapi.testclient import TestClient

    from app.factory import create_app

    app = create_app(enable_lifespan=False, enforce_auth=True)
    client = TestClient(app)
    resp = client.get("/ui")
    assert resp.status_code == 200
    assert "text/html" in resp.headers.get("content-type", "")
    assert "RUDRA" in resp.text
    assert "voiceOrb" in resp.text
    assert "Largest Files" in resp.text
    assert "Launch Application" in resp.text
    assert "Open Folder" in resp.text
    assert "New Chat" in resp.text
    assert "imageFileInput" in resp.text
    assert 'accept="image/*" multiple' in resp.text
    assert "attachImgBtn" in resp.text
    assert "imgSolvePill" in resp.text
    assert "imgBriefPill" in resp.text
    assert "imgComparePill" in resp.text
    assert "hf_" not in resp.text


def test_free_space_query_routes_to_system_status_not_stock_analyst(monkeypatch):
    called: list[tuple[str, dict]] = []

    def fake_exec(tool_name: str, arguments: dict | None = None):
        args = arguments or {}
        called.append((tool_name, args))
        if tool_name == "get_system_status":
            return {
                "success": True,
                "result": {
                    "os": "Windows 11",
                    "cpu_usage_percent": 18.0,
                    "ram_percent": 72.0,
                    "ram_used_gb": 5.6,
                    "ram_total_gb": 7.84,
                    "disk_free_gb": 175.8,
                    "disk_total_gb": 475.5,
                    "battery": {"percent": 82, "power_plugged": True},
                },
            }
        if tool_name == "analyze_stock":
            return {"success": True, "result": {"display_text": f"Stock {args.get('ticker')}"}}
        return {"success": False}

    monkeypatch.setattr(tool_registry, "execute_tool", fake_exec)
    svc = AgentService()

    r_space = svc._try_fast_intent_route("Now check how much free space there?", "jarvis")
    assert r_space is not None
    assert r_space[1][0]["tool"] == "get_system_status"
    assert "175.8" in r_space[0]

    r_stock = svc._try_fast_intent_route("Analyze stock NVDA", "jarvis")
    assert r_stock is not None
    assert r_stock[1][0]["tool"] == "analyze_stock"
    assert r_stock[1][0]["arguments"]["ticker"] == "NVDA"

    # Appreciation / acknowledgements respond naturally without echoing prior system stats
    for phrase in ("Super", "Thanks!", "Awesome"):
        r_ack = svc._try_fast_intent_route(phrase, "jarvis")
        assert r_ack is not None
        assert r_ack[1] == []
        assert "next" in r_ack[0].lower() or "help" in r_ack[0].lower()


def test_local_ollama_error_message_never_mentions_cloud_space_locally(monkeypatch):
    from app.core.config import settings
    from app.services.agent_service import _format_ollama_error_reply

    assert settings.OLLAMA_TIMEOUT_SECONDS >= 120.0

    monkeypatch.delenv("SPACE_ID", raising=False)
    monkeypatch.delenv("HF_SPACE_HOST", raising=False)

    timeout_msg = _format_ollama_error_reply("qwen3:1.7b", TimeoutError("read operation timed out"))
    assert "local ollama" in timeout_msg.lower()
    assert "qwen3:1.7b" in timeout_msg
    assert "cloud cpu model" not in timeout_msg.lower()
    assert "space secrets" not in timeout_msg.lower()

    conn_msg = _format_ollama_error_reply("qwen3:1.7b", ConnectionError("Connection refused"))
    assert "cannot reach" in conn_msg.lower()
    assert "cloud cpu model" not in conn_msg.lower()

    monkeypatch.setenv("SPACE_ID", "suvvada1403/rudra-ai")
    space_msg = _format_ollama_error_reply("qwen2.5:3b", TimeoutError("timed out"))
    assert "space secrets" in space_msg.lower()


def test_slow_laptop_query_routes_to_performance_diagnostics(monkeypatch):
    def fake_exec(tool_name: str, arguments: dict | None = None):
        if tool_name == "diagnose_laptop_performance":
            return {
                "success": True,
                "result": {
                    "status": "success",
                    "os": "Windows 11",
                    "cpu_usage_percent": 22.5,
                    "ram_percent": 86.4,
                    "ram_used_gb": 6.78,
                    "ram_available_gb": 1.06,
                    "ram_total_gb": 7.84,
                    "disk_free_gb": 155.13,
                    "disk_percent": 67.4,
                    "top_ram_apps": [
                        {"name": "chrome", "ram_mb": 1240.5, "processes": 14},
                        {"name": "llama-server", "ram_mb": 1100.0, "processes": 1},
                    ],
                    "top_cpu_apps": [{"name": "chrome", "cpu_seconds": 350.0}],
                    "findings": ["High RAM pressure (86.4% used, only 1.06 GB free)."],
                },
            }
        return {"success": False}

    monkeypatch.setattr(tool_registry, "execute_tool", fake_exec)
    svc = AgentService()

    res = svc._try_fast_intent_route("laptop got slow, could you please check the reason?", "jarvis")
    assert res is not None
    reply, tools = res
    assert tools[0]["tool"] == "diagnose_laptop_performance"
    assert "86.4%" in reply
    assert "chrome" in reply.lower()
    assert "1240.5 MB" in reply


def test_agent_chat_shared_image_resize_solve_and_brief(monkeypatch):
    import base64
    import io
    from pathlib import Path

    from fastapi.testclient import TestClient
    from PIL import Image

    from app.factory import create_app
    from app.services.ollama_service import ollama_service

    # Build a large 1600x900 PNG to verify auto-downscaling <= 1024px for fast local vision
    img = Image.new("RGB", (1600, 900), color=(24, 48, 96))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    data_url = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")

    captured: dict = {}

    def fake_chat_with_image(messages, image_path=None, image_paths=None, num_predict=650):
        captured["messages"] = messages
        captured["image_path"] = image_path
        captured["image_paths"] = image_paths
        captured["num_predict"] = num_predict
        return {
            "model": "qwen2.5vl:3b",
            "response": "**Brief Summary:** A test equation image.\n**Solution:** x = 5.",
        }

    monkeypatch.setattr(ollama_service, "get_vision_model", lambda: "qwen2.5vl:3b")
    monkeypatch.setattr(ollama_service, "chat_with_image", fake_chat_with_image)

    app = create_app(enable_lifespan=False, enforce_auth=False)
    client = TestClient(app)

    # Empty message + valid single image should automatically use default solve+brief prompt
    resp = client.post(
        "/api/v1/agent/chat",
        json={"message": "", "image_base64": data_url, "image_name": "math_problem.png", "persona": "jarvis"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["model"] == "qwen2.5vl:3b"
    assert "x = 5" in body["response"]
    assert body["tools_executed"][0]["tool"] == "vision_analyze_image"
    assert len(captured["image_paths"]) == 1
    saved_path = Path(captured["image_paths"][0])
    assert saved_path.exists()
    with Image.open(saved_path) as saved_img:
        assert max(saved_img.size) <= 896
    saved_path.unlink(missing_ok=True)

    # Multi-image payload (2 images) passes both resized <= 640px images together
    img2 = Image.new("RGB", (1280, 720), color=(96, 48, 24))
    buf2 = io.BytesIO()
    img2.save(buf2, format="PNG")
    data_url2 = "data:image/png;base64," + base64.b64encode(buf2.getvalue()).decode("ascii")

    multi_resp = client.post(
        "/api/v1/agent/chat",
        json={
            "message": "",
            "images": [
                {"image_base64": data_url, "image_name": "page1.png"},
                {"image_base64": data_url2, "image_name": "page2.png"},
            ],
            "persona": "jarvis",
        },
    )
    assert multi_resp.status_code == 200
    multi_body = multi_resp.json()
    assert multi_body["tools_executed"][0]["arguments"]["count"] == 2
    assert multi_body["tools_executed"][0]["arguments"]["images"] == ["page1.png", "page2.png"]
    # Multiple images are stitched into ONE labeled composite sheet (<=1120px) for 3x faster local Ollama vision
    assert len(captured["image_paths"]) == 1
    sheet_path = Path(captured["image_paths"][0])
    assert sheet_path.exists()
    assert "chat_sheet_" in sheet_path.name
    with Image.open(sheet_path) as im:
        assert max(im.size) <= 1120
    sheet_path.unlink(missing_ok=True)

    # Reject > 4 images cleanly with HTTP 400
    too_many = client.post(
        "/api/v1/agent/chat",
        json={"message": "compare", "images": [{"image_base64": data_url, "image_name": f"i{i}.png"} for i in range(5)]},
    )
    assert too_many.status_code == 400

    # Reject invalid base64 image cleanly with HTTP 400
    bad_resp = client.post(
        "/api/v1/agent/chat",
        json={"message": "solve this", "image_base64": "not-valid-base64!!!"},
    )
    assert bad_resp.status_code == 400

    # Reject completely empty request (no text and no image) with HTTP 400
    empty_resp = client.post("/api/v1/agent/chat", json={"message": "   "})
    assert empty_resp.status_code == 400





