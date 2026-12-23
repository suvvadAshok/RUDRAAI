import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT_DIR / "scripts"))

import generate_inventory  # noqa: E402


def test_every_endpoint_and_tool_is_classified():
    result = generate_inventory.validate_inventory()
    assert result["unclassified_endpoints"] == [], f"Unclassified endpoints: {result['unclassified_endpoints']}"
    assert result["stale_endpoints"] == [], f"Stale endpoints: {result['stale_endpoints']}"
    assert result["unclassified_tools"] == [], f"Unclassified tools: {result['unclassified_tools']}"
    assert result["stale_tools"] == [], f"Stale tools: {result['stale_tools']}"
    assert result["ok"] is True


def test_inventory_doc_exists():
    doc = ROOT_DIR / "docs" / "inventory.md"
    assert doc.exists()
    content = doc.read_text(encoding="utf-8")
    assert "HTTP Endpoints Matrix" in content
    assert "Registered Agent Tools Matrix" in content
