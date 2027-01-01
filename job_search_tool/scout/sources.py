"""Permitted Live Public Job Feeds & Freelance Channel Registry.

Sources used (100% public RSS / official JSON APIs — zero scraping bypasses):
1. We Work Remotely RSS (Full-Stack, Back-End, Front-End Programming) — https://weworkremotely.com/
2. Remotive Public JSON API — https://remotive.com/api/remote-jobs
3. RemoteOK Public JSON API — https://remoteok.com/api
4. Jobicy Public JSON API — https://jobicy.com/api/v2/remote-jobs
5. Himalayas Public JSON API — https://himalayas.app/jobs/api
6. Arbeitnow Public JSON API — https://www.arbeitnow.com/api/job-board-api
"""
from __future__ import annotations

import datetime
import html
import re
import xml.etree.ElementTree as ET
from typing import Any

import httpx

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) RudraJobScout/2.0"

FREELANCE_KEYWORDS = (
    "freelance", "contract", "contractor", "part-time", "part time",
    "hourly", "consultant", "project-based", "gig", "b2b", "independent",
)

# High-signal global freelance & contract platforms matched specifically to Ashok's Next.js + Node/Python + AI/MCP stack
CURATED_FREELANCE_CHANNELS: list[dict[str, Any]] = [
    {
        "platform": "We Work Remotely — Contract & Full-Stack",
        "url": "https://weworkremotely.com/categories/remote-full-stack-programming-jobs",
        "best_for": "Global startups hiring remote full-stack engineers (full-time & contract)",
        "target_stack": ["Next.js", "React", "TypeScript", "Node.js", "Python", "AWS"],
        "typical_rate": "$30-$65/hr or $3k-$7k/mo (India-remote friendly roles)",
        "action_tip": "Filter for 'Anywhere in the World' & 'Contract' tags; apply directly with TrialNest + AdManager + MakeACall MCP links.",
    },
    {
        "platform": "Arc.dev (Remote Contract & Permanent)",
        "url": "https://arc.dev/remote-jobs/full-stack",
        "best_for": "US/EU startups hiring vetted India/global full-stack & AI engineers",
        "target_stack": ["React", "Next.js", "TypeScript", "Node.js", "Python/FastAPI"],
        "typical_rate": "$35-$75/hr contract | $50k-$95k/yr remote",
        "action_tip": "Complete developer profile highlighting production TrialNest (~500k docs) + AI/MCP builds.",
    },
    {
        "platform": "Contra (Commission-Free Freelance Projects)",
        "url": "https://contra.com/discover/projects",
        "best_for": "Zero-commission SaaS MVP, Next.js web app, and AI integration projects",
        "target_stack": ["Next.js", "Tailwind", "Prisma", "AI Integrations", "Stripe/APIs"],
        "typical_rate": "$1,500-$8,000 fixed MVP | $40-$75/hr",
        "action_tip": "Publish 3 visual case studies: AdManager (AI SaaS), TrialNest (500k Search), MakeACall MCP (AI Voice).",
    },
    {
        "platform": "Upwork — Full-Stack Next.js / FastAPI / AI Agents",
        "url": "https://www.upwork.com/nx/search/jobs/?q=next.js+python+full+stack+ai&sort=recency",
        "best_for": "Immediate weekly freelance cashflow — SaaS MVPs, AI wrappers, MCP servers, Next.js migrations",
        "target_stack": ["Next.js", "TypeScript", "Node.js", "FastAPI", "OpenAI/Gemini", "MCP"],
        "typical_rate": "$25-$55/hr starter -> $60-$85/hr after 3 reviews",
        "action_tip": "Target jobs posted <2 hrs ago with <10 proposals; send 60-second Loom + working demo of AdManager/MakeACall.",
    },
    {
        "platform": "Wellfound (Startup Remote & Contract)",
        "url": "https://wellfound.com/role/r/full-stack-engineer",
        "best_for": "Seed/Series-A AI startups looking for fast-moving full-stack engineers",
        "target_stack": ["Next.js", "React", "TypeScript", "Python", "LLMs"],
        "typical_rate": "$45k-$90k/yr remote or $35-$65/hr contract",
        "action_tip": "Message founders directly with a 4-line note referencing their product + your RUDRA/AdManager architecture.",
    },
    {
        "platform": "Lemon.io & Gun.io (Vetted Remote Contractors)",
        "url": "https://lemon.io/for-developers/",
        "best_for": "Long-term 3-12 month startup contracts with zero client hunting",
        "target_stack": ["React", "Next.js", "Node.js", "TypeScript", "Python"],
        "typical_rate": "$40-$70/hr steady monthly retainer",
        "action_tip": "Apply with 3+ years full-stack profile; emphasize end-to-end ownership from UI to AWS/DB.",
    },
    {
        "platform": "Cutshort & Weekday (India-Remote & Global GCCs)",
        "url": "https://cutshort.io/jobs/remote-full-stack-developer-jobs",
        "best_for": "Fast-response remote full-stack & contract roles specifically open to India timezone",
        "target_stack": ["React", "Next.js", "Node.js", "Python", "AWS"],
        "typical_rate": "₹14-₹28 LPA remote full-time | ₹1.5L-₹3L/mo contract",
        "action_tip": "Great parallel backup track while interviewing for USD remote roles.",
    },
]


def _clean_html(raw: str, max_len: int = 4500) -> str:
    txt = html.unescape(re.sub(r"<[^>]+>", " ", str(raw or "")))
    txt = re.sub(r"\s+", " ", txt).strip()
    return txt[:max_len]


def _is_freelance_or_contract(title: str, job_type: str, desc: str) -> bool:
    blob = f"{title} {job_type} {desc[:300]}".lower()
    return any(k in blob for k in FREELANCE_KEYWORDS)


def _fetch_weworkremotely_rss() -> list[dict[str, Any]]:
    feeds = [
        ("https://weworkremotely.com/categories/remote-full-stack-programming-jobs.rss", "Full-Stack"),
        ("https://weworkremotely.com/categories/remote-back-end-programming-jobs.rss", "Back-End"),
        ("https://weworkremotely.com/categories/remote-front-end-programming-jobs.rss", "Front-End"),
    ]
    out: list[dict[str, Any]] = []
    today = datetime.datetime.now(tz=datetime.timezone.utc).date().isoformat()
    headers = {"User-Agent": USER_AGENT}
    for url, cat in feeds:
        try:
            with httpx.Client(timeout=12.0, headers=headers, follow_redirects=True) as client:
                r = client.get(url)
                if r.status_code != 200 or not r.text.strip():
                    continue
                root = ET.fromstring(r.text)
                for item in root.findall(".//item")[:35]:
                    raw_title = (item.findtext("title") or "").strip()
                    link = (item.findtext("link") or "").strip()
                    pub = (item.findtext("pubDate") or today).strip()
                    desc = _clean_html(item.findtext("description") or "")
                    region = (item.findtext("region") or "Remote").strip()
                    jtype = (item.findtext("type") or "Full-Time").strip()

                    if ":" in raw_title:
                        company, role = [p.strip() for p in raw_title.split(":", 1)]
                    else:
                        company, role = "WeWorkRemotely Employer", raw_title

                    out.append({
                        "title": role,
                        "company": company,
                        "location": region or "Remote",
                        "job_type": jtype,
                        "category": "freelance" if _is_freelance_or_contract(role, jtype, desc) else "remote",
                        "source": f"We Work Remotely ({cat})",
                        "source_url": link,
                        "date_found": pub[:16],
                        "salary": "",
                        "tags": [cat],
                        "description": desc,
                    })
        except Exception:
            continue
    return out


def _fetch_remotive() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    headers = {"User-Agent": USER_AGENT}
    queries = ["full stack", "next.js", "freelance developer"]
    for q in queries:
        try:
            with httpx.Client(timeout=12.0, headers=headers, follow_redirects=True) as client:
                r = client.get(
                    "https://remotive.com/api/remote-jobs",
                    params={"category": "software-dev", "search": q, "limit": 25},
                )
                if r.status_code != 200:
                    continue
                for j in (r.json().get("jobs") or [])[:25]:
                    title = str(j.get("title") or "").strip()
                    jtype = str(j.get("job_type") or "full_time").replace("_", " ").title()
                    desc = _clean_html(j.get("description") or "")
                    out.append({
                        "title": title,
                        "company": str(j.get("company_name") or "").strip(),
                        "location": str(j.get("candidate_required_location") or "Worldwide"),
                        "job_type": jtype,
                        "category": "freelance" if _is_freelance_or_contract(title, jtype, desc) else "remote",
                        "source": "Remotive",
                        "source_url": str(j.get("url") or ""),
                        "date_found": str(j.get("publication_date") or "")[:10],
                        "salary": str(j.get("salary") or ""),
                        "tags": list(j.get("tags") or [])[:10],
                        "description": desc,
                    })
        except Exception:
            continue
    return out


def _fetch_remoteok() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    headers = {"User-Agent": USER_AGENT}
    try:
        with httpx.Client(timeout=12.0, headers=headers, follow_redirects=True) as client:
            r = client.get("https://remoteok.com/api")
            if r.status_code != 200:
                return out
            rows = r.json()
            if not isinstance(rows, list):
                return out
            for j in rows[1:65]:
                if not isinstance(j, dict):
                    continue
                title = str(j.get("position") or "").strip()
                if not title:
                    continue
                tags = [str(t) for t in (j.get("tags") or [])]
                desc = _clean_html(j.get("description") or "")
                jtype = "Contract / Freelance" if any(t.lower() in FREELANCE_KEYWORDS for t in tags) else "Full-Time"
                sal_min = j.get("salary_min") or 0
                sal_max = j.get("salary_max") or 0
                sal = f"${sal_min:,}-${sal_max:,}/yr" if sal_min and sal_max else ""
                out.append({
                    "title": title,
                    "company": str(j.get("company") or "").strip(),
                    "location": str(j.get("location") or "Worldwide"),
                    "job_type": jtype,
                    "category": "freelance" if _is_freelance_or_contract(title, jtype + " " + " ".join(tags), desc) else "remote",
                    "source": "RemoteOK",
                    "source_url": str(j.get("apply_url") or j.get("url") or ""),
                    "date_found": str(j.get("date") or "")[:10],
                    "salary": sal,
                    "tags": tags[:10],
                    "description": desc,
                })
    except Exception:
        pass
    return out


def _fetch_jobicy() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    headers = {"User-Agent": USER_AGENT}
    for tag in ("full-stack", "react", "python"):
        try:
            with httpx.Client(timeout=12.0, headers=headers, follow_redirects=True) as client:
                r = client.get("https://jobicy.com/api/v2/remote-jobs", params={"count": 20, "tag": tag})
                if r.status_code != 200:
                    continue
                for j in (r.json().get("jobs") or [])[:20]:
                    title = html.unescape(str(j.get("jobTitle") or "").strip())
                    jt_list = j.get("jobType") or []
                    jtype = ", ".join(jt_list) if isinstance(jt_list, list) else str(jt_list)
                    desc = _clean_html(j.get("jobExcerpt") or j.get("jobDescription") or "")
                    sal_min = j.get("annualSalaryMin")
                    sal_max = j.get("annualSalaryMax")
                    curr = j.get("salaryCurrency") or "USD"
                    sal = f"{curr} {sal_min}-{sal_max}" if sal_min and sal_max else ""
                    out.append({
                        "title": title,
                        "company": html.unescape(str(j.get("companyName") or "").strip()),
                        "location": str(j.get("jobGeo") or "Anywhere"),
                        "job_type": jtype or "Remote",
                        "category": "freelance" if _is_freelance_or_contract(title, jtype, desc) else "remote",
                        "source": "Jobicy",
                        "source_url": str(j.get("url") or ""),
                        "date_found": str(j.get("pubDate") or "")[:10],
                        "salary": sal,
                        "tags": [tag, *(j.get("jobIndustry") or [])[:4]],
                        "description": desc,
                    })
        except Exception:
            continue
    return out


def _fetch_arbeitnow() -> list[dict[str, Any]]:
    """Fetches public remote job listings from Arbeitnow API."""
    out: list[dict[str, Any]] = []
    headers = {"User-Agent": USER_AGENT}
    try:
        with httpx.Client(timeout=12.0, headers=headers, follow_redirects=True) as client:
            r = client.get("https://www.arbeitnow.com/api/job-board-api")
            if r.status_code != 200:
                return out
            for j in (r.json().get("data") or [])[:50]:
                if not j.get("remote"):
                    continue
                title = str(j.get("title") or "").strip()
                desc = _clean_html(j.get("description") or "")
                tags = [str(t) for t in (j.get("tags") or [])]
                jtypes = ", ".join(str(x) for x in (j.get("job_types") or [])) or "Remote"
                out.append({
                    "title": title,
                    "company": str(j.get("company_name") or "").strip(),
                    "location": str(j.get("location") or "Remote"),
                    "job_type": jtypes,
                    "category": "freelance" if _is_freelance_or_contract(title, jtypes + " " + " ".join(tags), desc) else "remote",
                    "source": "Arbeitnow",
                    "source_url": str(j.get("url") or ""),
                    "date_found": datetime.datetime.fromtimestamp(int(j["created_at"]), tz=datetime.timezone.utc).strftime("%Y-%m-%d") if str(j.get("created_at", "")).isdigit() else "",
                    "salary": "",
                    "tags": tags[:10],
                    "description": desc,
                })
    except Exception:
        pass
    return out


def _fetch_himalayas() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    headers = {"User-Agent": USER_AGENT}
    try:
        with httpx.Client(timeout=12.0, headers=headers, follow_redirects=True) as client:
            for offset in (0, 40):
                r = client.get("https://himalayas.app/jobs/api", params={"limit": 40, "offset": offset})
                if r.status_code != 200:
                    continue
                for j in (r.json().get("jobs") or [])[:40]:
                    title = str(j.get("title") or "").strip()
                    jtype = str(j.get("employmentType") or "Full-Time")
                    desc = _clean_html(j.get("description") or j.get("excerpt") or "")
                    locs = j.get("locationRestrictions") or []
                    loc_str = ", ".join(locs) if locs else "Worldwide"
                    out.append({
                        "title": title,
                        "company": str(j.get("companyName") or "").strip(),
                        "location": loc_str,
                        "job_type": jtype,
                        "category": "freelance" if _is_freelance_or_contract(title, jtype, desc) else "remote",
                        "source": "Himalayas",
                        "source_url": str(j.get("applicationLink") or j.get("guid") or ""),
                        "date_found": datetime.datetime.fromtimestamp(int(j["pubDate"]), tz=datetime.timezone.utc).strftime("%Y-%m-%d") if str(j.get("pubDate", "")).isdigit() else str(j.get("pubDate") or "")[:10],
                        "salary": f"{j.get('currency', 'USD')} {j.get('minSalary')}-{j.get('maxSalary')}" if j.get("minSalary") and j.get("maxSalary") else "",
                        "tags": list(j.get("categories") or [])[:8],
                        "description": desc,
                    })
    except Exception:
        pass
    return out


def fetch_all_live_listings() -> dict[str, Any]:
    """Fetches from LIVE direct company ATS APIs (Greenhouse, Ashby, Lever) + public remote feeds."""
    from job_search_tool.scout.ats_sources import fetch_live_ats_jobs

    source_counts: dict[str, int] = {}
    all_raw: list[dict[str, Any]] = []

    # 1. Direct Live Company ATS Boards first (100% live, non-archived!)
    try:
        ats_counts, ats_rows = fetch_live_ats_jobs()
        source_counts.update(ats_counts)
        all_raw.extend(ats_rows)
    except Exception:
        pass

    # 2. Public Remote RSS / JSON Boards
    for label, fn in [
        ("We Work Remotely", _fetch_weworkremotely_rss),
        ("Remotive", _fetch_remotive),
        ("RemoteOK", _fetch_remoteok),
        ("Jobicy", _fetch_jobicy),
        ("Himalayas", _fetch_himalayas),
        ("Arbeitnow", _fetch_arbeitnow),
    ]:
        rows = fn()
        source_counts[label] = len(rows)
        all_raw.extend(rows)

    deduped: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for item in all_raw:
        key = (item.get("company", "").lower().strip(), item.get("title", "").lower().strip())
        if not key[1] or key in seen:
            continue
        seen.add(key)
        deduped.append(item)

    return {
        "source_counts": source_counts,
        "total_fetched": len(all_raw),
        "total_unique": len(deduped),
        "listings": deduped,
    }
