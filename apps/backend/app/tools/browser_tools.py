import urllib.parse
import webbrowser
from app.tools.registry import tool_registry


@tool_registry.register(
    name="open_url",
    description="Opens a URL or website in the user's web browser (optionally in a specific browser like 'chrome' or 'edge').",
)
def open_url(url: str, browser: str = "") -> dict:
    clean_url = url.strip()
    if not clean_url.startswith(("http://", "https://", "chrome://", "edge://")):
        clean_url = f"https://{clean_url}"

    try:
        webbrowser.open(clean_url)
        return {"status": "success", "message": f"Opened '{clean_url}' in browser."}
    except Exception as e:
        return {"status": "error", "message": f"Failed to open URL: {str(e)}"}


@tool_registry.register(
    name="search_web",
    description="Searches the web for a query on Google or YouTube and opens the results in the browser.",
)
def search_web(query: str, platform: str = "google") -> dict:
    encoded = urllib.parse.quote(query.strip())
    
    if platform.lower() == "youtube":
        url = f"https://www.youtube.com/results?search_query={encoded}"
    else:
        url = f"https://www.google.com/search?q={encoded}"

    try:
        webbrowser.open(url)
        return {"status": "success", "message": f"Searched for '{query}' on {platform}."}
    except Exception as e:
        return {"status": "error", "message": f"Failed to search web: {str(e)}"}
