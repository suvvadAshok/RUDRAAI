import pytest
from app.tools.registry import tool_registry


def test_registered_tools_count():
    tools = tool_registry.get_all_tools()
    assert len(tools) >= 14


def test_system_status_tool():
    result = tool_registry.execute_tool("get_system_status", {})
    assert result["success"] is True
    assert "cpu_usage_percent" in result["result"]
    assert "ram_percent" in result["result"]
    assert "disk_percent" in result["result"]


def test_search_files_tool():
    result = tool_registry.execute_tool("search_files", {"query": "README"})
    assert result["success"] is True
    assert "results" in result["result"]


def test_blocked_command_safety():
    result = tool_registry.execute_tool("run_command", {"command": "rmdir /s /q c:\\"})
    assert result["success"] is False
    assert result["blocked"] is True
    assert result["result"]["status"] == "blocked"
