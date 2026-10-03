import os
import time
from pathlib import Path
from PIL import ImageGrab
from app.tools.registry import tool_registry


@tool_registry.register(
    name="capture_screen",
    description="Captures a live screenshot of the laptop screen and saves it for visual analysis.",
)
def capture_screen(filename: str = "") -> dict:
    save_dir = Path("data/screenshots")
    save_dir.mkdir(parents=True, exist_ok=True)

    if not filename:
        filename = f"screen_{int(time.time())}.png"
    elif not filename.endswith(".png") and not filename.endswith(".jpg"):
        filename += ".png"

    full_path = save_dir / filename

    try:
        screenshot = ImageGrab.grab()
        screenshot.save(str(full_path))
        return {
            "status": "success",
            "message": "Screenshot captured successfully.",
            "file_path": str(full_path.resolve()),
            "width": screenshot.width,
            "height": screenshot.height,
        }
    except Exception as e:
        return {"status": "error", "message": f"Failed to capture screenshot: {str(e)}"}
