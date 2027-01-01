"""Direct Live ATS Job Board Scout (Greenhouse, Ashby, Lever) — 100% Real-Time, Non-Archived Direct Company Jobs.

Why Direct ATS APIs beat generic job aggregators:
- Public RSS boards (Remotive/WWR/RemoteOK) frequently serve archived jobs, hidden country locks, or 7+ yr Senior/Lead roles.
- Direct Greenhouse, Ashby, and Lever company JSON APIs return ONLY currently active open roles straight from the company's
  careers portal with full job descriptions, exact locations, and direct application URLs.
"""
from __future__ import annotations

import asyncio
import datetime
import html
import re
from typing import Any

import httpx

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) RudraLiveATS/3.0"

# Active remote-first & India-hiring engineering companies with public ATS APIs
GREENHOUSE_BOARDS: list[str] = [
    "particle41", "postman", "razorpay", "browserstack", "hasura", "gitlab",
    "automattic", "supabase", "vercel", "strapi", "appsmith", "chatwoot", "tooljet",
    "wingify", "chargebee", "freshworks", "clevertap", "groww", "meesho", "plivo",
    "testsigma", "hevo", "lambdatest", "rocketlane", "sprinto", "zolve", "setu",
    "smallcase", "deel", "oyster", "doist", "zapier", "buffer", "canonical",
    "cloudflare", "mongodb", "elastic", "twilio", "sentry", "datadog", "hubspot",
    "shopify", "stripe", "coinbase", "airbnb", "figma", "notion", "airtable",
    "webflow", "retool", "algolia", "contentful", "sanity", "prisma", "neon",
    "planetscale", "checkr", "gusto", "rippling", "brex", "mercury", "ramp",
    "remotecom", "turing", "andela", "xteam", "toptal", "bairesdev",
]

ASHBY_BOARDS: list[str] = [
    "cal", "supabase", "posthog", "resend", "linear", "vercel", "replit", "elevenlabs",
    "langchain", "composio", "mintlify", "trigger", "dub", "infisical", "twenty",
    "documenso", "plane", "hoppscotch", "firecrawl", "exa", "cursor", "clickhouse",
    "render", "neon", "railway", "turso", "clerk", "convex", "vapi", "livekit",
    "browserbase", "e2b", "mastra", "langfuse", "helicone", "upstash", "unkey",
    "knock", "inngest", "temporal", "raycast", "zed", "coder", "dagger", "bjak",
]

LEVER_BOARDS: list[str] = [
    "paytm", "cred", "zomato", "swiggy", "phonepe", "zepto", "fynd", "khatabook",
    "niyo", "jupiter", "darwinbox", "highradius", "innovaccer", "gupshup", "yellowai",
    "leadsquared", "moengage", "webengage", "whatfix", "mindtickle", "druva",
    "plaid", "palantir", "spotify", "netflix", "atlassian", "canva", "miro",
    "outreach", "gong", "klaviyo", "wework", "coda", "loom", "roam",
]


def _clean_html(raw: str, max_len: int = 5000) -> str:
    txt = html.unescape(re.sub(r"<[^>]+>", " ", str(raw or "")))
    return re.sub(r"\s+", " ", txt).strip()[:max_len]


async def _fetch_greenhouse_board(client: httpx.AsyncClient, slug: str) -> list[dict[str, Any]]:
    try:
        r = await client.get(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true")
        if r.status_code != 200:
            return []
        jobs = r.json().get("jobs") or []
        out: list[dict[str, Any]] = []
        for j in jobs:
            loc = (j.get("location") or {}).get("name") or ""
            updated = str(j.get("updated_at") or "")[:10]
            out.append({
                "title": str(j.get("title") or "").strip(),
                "company": slug.replace("-", " ").title(),
                "location": loc,
                "job_type": "Full-Time",
                "category": "remote",
                "source": f"Greenhouse ({slug})",
                "source_url": str(j.get("absolute_url") or ""),
                "date_found": updated or datetime.datetime.now(tz=datetime.timezone.utc).date().isoformat(),
                "salary": "",
                "tags": [],
                "description": _clean_html(j.get("content") or ""),
                "ats_verified_live": True,
            })
        return out
    except Exception:
        return []


async def _fetch_ashby_board(client: httpx.AsyncClient, slug: str) -> list[dict[str, Any]]:
    try:
        r = await client.get(f"https://api.ashbyhq.com/posting-api/job-board/{slug}")
        if r.status_code != 200:
            return []
        jobs = r.json().get("jobs") or []
        out: list[dict[str, Any]] = []
        for j in jobs:
            if not j.get("isListed", True):
                continue
            loc = str(j.get("location") or "")
            is_rem = bool(j.get("isRemote")) or ("remote" in loc.lower())
            if is_rem and "remote" not in loc.lower():
                loc = f"Remote - {loc}" if loc else "Remote"
            emp = str(j.get("employmentType") or "FullTime")
            cat = "freelance" if "contract" in emp.lower() or "part" in emp.lower() else "remote"
            out.append({
                "title": str(j.get("title") or "").strip(),
                "company": slug.replace("-", " ").title(),
                "location": loc,
                "job_type": emp,
                "category": cat,
                "source": f"Ashby ({slug})",
                "source_url": str(j.get("jobUrl") or j.get("applyUrl") or ""),
                "date_found": str(j.get("publishedAt") or datetime.datetime.now(tz=datetime.timezone.utc).date().isoformat())[:10],
                "salary": "",
                "tags": [],
                "description": _clean_html(j.get("descriptionHtml") or j.get("descriptionPlain") or ""),
                "ats_verified_live": True,
            })
        return out
    except Exception:
        return []


async def _fetch_lever_board(client: httpx.AsyncClient, slug: str) -> list[dict[str, Any]]:
    try:
        r = await client.get(f"https://api.lever.co/v0/postings/{slug}?mode=json")
        if r.status_code != 200:
            return []
        rows = r.json()
        if not isinstance(rows, list):
            return []
        out: list[dict[str, Any]] = []
        for j in rows:
            cats = j.get("categories") or {}
            loc = str(cats.get("location") or "")
            wp = str(j.get("workplaceType") or "")
            if wp.lower() == "remote" and "remote" not in loc.lower():
                loc = f"Remote - {loc}" if loc else "Remote"
            comm = str(cats.get("commitment") or "Full-Time")
            cat = "freelance" if any(k in comm.lower() for k in ("contract", "freelance", "part")) else "remote"
            body = (j.get("descriptionPlain") or "") + " " + " ".join(x.get("content", "") for x in (j.get("lists") or []))
            created = j.get("createdAt")
            dt = (
                datetime.datetime.fromtimestamp(int(created) / 1000.0, tz=datetime.timezone.utc).strftime("%Y-%m-%d")
                if isinstance(created, (int, float))
                else datetime.datetime.now(tz=datetime.timezone.utc).date().isoformat()
            )
            out.append({
                "title": str(j.get("text") or "").strip(),
                "company": slug.replace("-", " ").title(),
                "location": loc,
                "job_type": comm,
                "category": cat,
                "source": f"Lever ({slug})",
                "source_url": str(j.get("hostedUrl") or ""),
                "date_found": dt,
                "salary": "",
                "tags": [],
                "description": _clean_html(body),
                "ats_verified_live": True,
            })
        return out
    except Exception:
        return []


async def _gather_all_ats() -> tuple[dict[str, int], list[dict[str, Any]]]:
    limits = httpx.Limits(max_connections=35, max_keepalive_connections=20)
    async with httpx.AsyncClient(timeout=6.0, limits=limits, follow_redirects=True, headers={"User-Agent": USER_AGENT}) as client:
        gh_tasks = [_fetch_greenhouse_board(client, s) for s in GREENHOUSE_BOARDS]
        ash_tasks = [_fetch_ashby_board(client, s) for s in ASHBY_BOARDS]
        lev_tasks = [_fetch_lever_board(client, s) for s in LEVER_BOARDS]

        gh_res, ash_res, lev_res = await asyncio.gather(
            asyncio.gather(*gh_tasks),
            asyncio.gather(*ash_tasks),
            asyncio.gather(*lev_tasks),
        )
    gh_flat = [j for sub in gh_res for j in sub]
    ash_flat = [j for sub in ash_res for j in sub]
    lev_flat = [j for sub in lev_res for j in sub]
    counts = {
        "Greenhouse Live ATS": len(gh_flat),
        "Ashby Live ATS": len(ash_flat),
        "Lever Live ATS": len(lev_flat),
    }
    return counts, gh_flat + ash_flat + lev_flat


def fetch_live_ats_jobs() -> tuple[dict[str, int], list[dict[str, Any]]]:
    """Synchronously runs concurrent live ATS board fetch (~3-5 seconds for 140+ companies)."""
    return asyncio.run(_gather_all_ats())


def verify_job_url_is_live(url: str) -> tuple[bool, str]:
    """Checks an external job URL to reject 404s, archived listings, or closed postings."""
    if not url or not url.startswith(("http://", "https://")):
        return False, "Missing URL"
    try:
        with httpx.Client(timeout=6.0, follow_redirects=True, headers={"User-Agent": USER_AGENT}) as client:
            r = client.get(url)
            if r.status_code >= 400:
                return False, f"HTTP {r.status_code}"
            body_low = r.text[:12000].lower()
            for dead in (
                "this job is archived",
                "job has been archived",
                "no longer accepting applications",
                "position has been filled",
                "this job has expired",
                "job posting is closed",
                "job not found",
                "archived job",
            ):
                if dead in body_low:
                    return False, f"Closed/Archived ({dead})"
            return True, "LIVE_VERIFIED"
    except Exception as e:
        return False, f"Unreachable ({type(e).__name__})"
