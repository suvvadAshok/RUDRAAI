import urllib.parse
import xml.etree.ElementTree as ET
from typing import Any
import httpx

from app.core.logger import logger


class NewsService:
    """Fetches live news and current affairs headlines from Google News RSS & tech feeds without requiring API keys."""

    TOPIC_QUERIES = {
        "top": "",
        "general": "",
        "india": "India current affairs",
        "world": "World news geopolitics",
        "technology": "Artificial Intelligence AND Technology",
        "tech": "Artificial Intelligence AND Software Technology",
        "business": "Business Economy Finance India",
        "science": "Science Space ISRO NASA",
    }

    def fetch_news(
        self,
        category: str = "top",
        query: str | None = None,
        max_items: int = 6,
    ) -> dict[str, Any]:
        """Fetches top headlines by category or search query and builds display + spoken summaries."""
        cat_key = (category or "top").lower().strip()
        search_term = query.strip() if query else self.TOPIC_QUERIES.get(cat_key, cat_key if cat_key != "top" else "")

        if search_term:
            encoded = urllib.parse.quote(search_term)
            rss_url = f"https://news.google.com/rss/search?q={encoded}&hl=en-IN&gl=IN&ceid=IN:en"
            topic_label = f"Current Affairs: {query or category.title()}"
        else:
            rss_url = "https://news.google.com/rss?hl=en-IN&gl=IN&ceid=IN:en"
            topic_label = "Top Headlines & Current Affairs"

        headlines = self._parse_rss_feed(rss_url, max_items=max_items)

        # Fallback to BBC World RSS if Google News RSS fails
        if not headlines:
            fallback_url = "http://feeds.bbci.co.uk/news/world/rss.xml"
            headlines = self._parse_rss_feed(fallback_url, max_items=max_items)

        if not headlines:
            return {
                "success": False,
                "topic": topic_label,
                "count": 0,
                "headlines": [],
                "display_text": "📰 **News Feed Unavailable:** Could not reach live news servers right now. Check your internet connection.",
                "spoken_summary": "I could not reach the live news feed right now. Please check your internet connection.",
            }

        # Build formatted markdown display card
        lines = [f"📰 **{topic_label.upper()}**\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"]
        spoken_items = []

        for idx, item in enumerate(headlines, 1):
            title = item["title"]
            source = item.get("source") or "News Wire"
            pub = item.get("published", "")
            pub_short = f" • {pub[:16]}" if pub else ""
            lines.append(f"**{idx}. {title}**\n   *Source:* {source}{pub_short}")
            if idx <= 4:
                spoken_items.append(f"Number {idx}: {title}, reported by {source}.")

        display_text = "\n\n".join(lines)
        spoken_summary = (
            f"Here are today's top {len(spoken_items)} headlines for {topic_label}. "
            + " ".join(spoken_items)
        )

        return {
            "success": True,
            "topic": topic_label,
            "count": len(headlines),
            "headlines": headlines,
            "display_text": display_text,
            "spoken_summary": spoken_summary,
        }

    def _parse_rss_feed(self, url: str, max_items: int = 6) -> list[dict[str, str]]:
        items_list: list[dict[str, str]] = []
        try:
            headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) RudraAI/1.0"
            }
            with httpx.Client(timeout=8.0, follow_redirects=True, headers=headers) as client:
                res = client.get(url)
                if res.status_code != 200:
                    return []

                root = ET.fromstring(res.text)
                channel = root.find("channel")
                if channel is None:
                    return []

                for item in channel.findall("item")[:max_items]:
                    raw_title = (item.findtext("title") or "").strip()
                    link = (item.findtext("link") or "").strip()
                    pub_date = (item.findtext("pubDate") or "").strip()
                    source_el = item.find("source")
                    source = source_el.text.strip() if source_el is not None and source_el.text else ""

                    # Google News titles often end with " - Source Name"
                    if " - " in raw_title and not source:
                        parts = raw_title.rsplit(" - ", 1)
                        raw_title = parts[0].strip()
                        source = parts[1].strip()
                    elif " - " in raw_title and raw_title.endswith(f" - {source}"):
                        raw_title = raw_title[: -len(f" - {source}")].strip()

                    if raw_title:
                        items_list.append({
                            "title": raw_title,
                            "source": source or "Global Wire",
                            "published": pub_date,
                            "link": link,
                        })
        except Exception as e:
            logger.warning(f"News RSS parse warning for {url}: {e}")

        return items_list

    def analyze_news_deep(
        self,
        category: str = "business",
        query: str | None = None,
        max_items: int = 6,
    ) -> dict[str, Any]:
        """Fetches live news and performs sentiment, sector impact, and market/trading intelligence analysis."""
        raw = self.fetch_news(category=category, query=query, max_items=max_items)
        headlines = raw.get("headlines", [])
        if not headlines:
            return raw

        bull_words = {"surge", "jump", "gain", "rally", "record", "growth", "profit", "beat", "deal", "launch", "boost", "rise", "up", "bull", "expand", "approve", "win"}
        bear_words = {"fall", "drop", "crash", "loss", "down", "cut", "layoff", "ban", "fine", "warn", "inflation", "war", "tariff", "decline", "miss", "risk", "probe"}

        analyzed_lines = [
            f"🧠 **RUDRA // DEEP NEWS & MARKET IMPACT ANALYSIS ({(query or category).upper()})**",
            "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━",
        ]
        bull_count = 0
        bear_count = 0

        for idx, h in enumerate(headlines, 1):
            title = h["title"]
            low = title.lower()
            b_hits = sum(1 for w in bull_words if w in low)
            r_hits = sum(1 for w in bear_words if w in low)
            if b_hits > r_hits:
                tag = "🟢 **BULLISH / POSITIVE**"
                bull_count += 1
            elif r_hits > b_hits:
                tag = "🔴 **BEARISH / RISK**"
                bear_count += 1
            else:
                tag = "🟡 **NEUTRAL / WATCH**"

            analyzed_lines.append(f"**{idx}. {title}**\n   • *Signal:* {tag} | *Source:* {h.get('source', 'Wire')}")

        overall = (
            "🟢 **RISK-ON / BULLISH BIAS**" if bull_count > bear_count
            else "🔴 **CAUTIOUS / DEFENSIVE BIAS**" if bear_count > bull_count
            else "⚖️ **BALANCED / MIXED SENTIMENT**"
        )
        analyzed_lines.append(
            f"\n**📊 Executive Intelligence Synthesis:**\n"
            f"• **Macro Sentiment:** {overall} *(Positive: {bull_count} | Risk: {bear_count})*\n"
            f"• **Actionable Takeaway:** Monitor momentum leaders via `📈 US Stocks` / `🇮🇳 India Stocks` before sizing new entries."
        )

        # Optional AI summary enrichment if Ollama is online
        try:
            from app.services.ollama_service import ollama_service
            if ollama_service.is_connected():
                titles_blob = "\n".join([f"- {h['title']}" for h in headlines[:5]])
                ai_resp = ollama_service.chat(
                    messages=[{
                        "role": "user",
                        "content": f"Summarize the market and strategic impact of these headlines in 3 crisp bullet points:\n{titles_blob}",
                    }],
                    num_predict=180,
                )
                ai_text = (ai_resp.get("response") or "").strip()
                if len(ai_text) > 25:
                    analyzed_lines.append(f"\n**🤖 AI Chief-of-Staff Brief:**\n{ai_text}")
        except Exception:
            pass

        return {
            "success": True,
            "topic": raw.get("topic"),
            "sentiment": overall,
            "headlines": headlines,
            "display_text": "\n\n".join(analyzed_lines),
        }


news_service = NewsService()

