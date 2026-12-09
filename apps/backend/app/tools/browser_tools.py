import html
import re
import urllib.parse
import webbrowser
import httpx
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
    name="play_youtube_video",
    description="Finds the top matching YouTube video/song for a query and opens its direct watch URL in the user's browser so it starts playing immediately.",
)
def play_youtube_video(query: str, browser: str = "chrome") -> dict:
    clean_query = query.strip()
    if not clean_query:
        return {"status": "error", "message": "Please tell me which song or video to play."}

    search_url = f"https://www.youtube.com/results?search_query={urllib.parse.quote_plus(clean_query)}"
    watch_url = search_url
    video_title = clean_query

    try:
        res = httpx.get(
            search_url,
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"},
            timeout=10.0,
            follow_redirects=True,
        )
        m = re.search(
            r'"videoRenderer":\{"videoId":"([a-zA-Z0-9_-]{11})".*?"title":\{"runs":\[\{"text":"([^"]+)"',
            res.text,
        )
        if m:
            video_id = m.group(1)
            raw_title = m.group(2).encode("utf-8").decode("unicode_escape", errors="ignore")
            video_title = html.unescape(raw_title)
            watch_url = f"https://www.youtube.com/watch?v={video_id}"
        else:
            fallback = re.search(r'"videoId":"([a-zA-Z0-9_-]{11})"', res.text)
            if fallback:
                watch_url = f"https://www.youtube.com/watch?v={fallback.group(1)}"
    except Exception:
        pass

    # Route through tool_registry -> open_url so cloud relay automatically opens it on the user's Windows laptop
    open_res = tool_registry.execute_tool("open_url", {"url": watch_url, "browser": browser})
    open_data = open_res.get("result") if isinstance(open_res.get("result"), dict) else {}
    if open_res.get("success") and open_data.get("status") == "success":
        return {
            "status": "success",
            "title": video_title,
            "url": watch_url,
            "message": f"Now playing '{video_title}' on YouTube.",
        }
    err_msg = open_data.get("message") or open_res.get("error") or "Could not open YouTube on your laptop."
    return {"status": "error", "message": err_msg}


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
