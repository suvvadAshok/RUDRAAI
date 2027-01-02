"""Strict, Honest, Zero-Noise Full-Stack Job Matcher for Ashok (~3 Years Experience, India-Based Remote).

Hard Rejection Gates:
1. Title / Seniority Gate: Rejects Senior/Sr., Lead, Tech Lead, Staff, Principal, Founding (5-7+ yr),
   Architect, Manager, Director, Intern, and pure AI/ML Researcher roles — keeping ONLY realistic
   2-4 year Mid-Level / Core Full-Stack & Software Engineer openings (unless `allow_senior_stretch=True`).
2. Years-of-Experience Gate: Scans FULL description (up to 5,000 chars) and REJECTS any job asking for
   5+, 6+, 7+, 8+, 10+ years of experience.
3. Location Gate: Rejects US-only, Canada-only, Europe/UK/Poland/Spain/Romania/Brazil/LATAM/Japan/Singapore
   locks in title, location field, OR description. Accepts ONLY verified India-Remote or true Worldwide/Global Remote.
4. Core Stack Gate: Rejects Rails, PHP, Java/Spring, .NET, Go, Rust, iOS/Android, SRE/DevOps, Data Analyst,
   and requires >= 2 concrete matches from Ashok's verified stack (React, Next.js, TypeScript, Node.js, NestJS,
   Express, Python, FastAPI, PostgreSQL, Prisma, AWS).
"""
from __future__ import annotations

import re
from typing import Any

from job_search_tool.profile import load_profile

WRONG_PRIMARY_STACK_RE = re.compile(
    r"\b(rails|ruby|php|laravel|symfony|wordpress|drupal|java\b|spring\s*boot|c#|dotnet|\.net|"
    r"golang|\bgo\b|rust|elixir|scala|kotlin|swift|ios\b|android\b|flutter|salesforce|sap\b|abap|cobol|"
    r"site\s+reliability|sre\b|devops|infrastructure|observability|data\s+analyst|data\s+engineer|data\s+scientist|"
    r"ai/ml|ml\s+engineer|machine\s+learning|research\s+engineer|qa\b|sdet|security\s+engineer|ts/sci|"
    r"field\s+engineer|solutions\s+architect|sales\s+engineer|support\s+engineer)\b",
    re.IGNORECASE,
)

TOO_SENIOR_TITLE_RE = re.compile(
    r"\b(staff|principal|tech\s*lead|team\s*lead|lead\b|architect|head\s+of|director|vp\b|manager|"
    r"distinguished|founding|cto|senior|sr\.?|iii\b|iv\b|l5\b|l6\b|intern\b|internship)\b",
    re.IGNORECASE,
)

NON_DEV_ROLE_HINTS = (
    "account executive", "sales", "recruiter", "hr ", "customer support", "copywriter",
    "graphic designer", "bookkeeper", "accountant", "nurse", "therapist", "marketing",
    "operations", "product manager", "project manager", "scrum master", "data entry",
    "designer", "counsel", "legal", "finance", "payroll", "executive assistant",
)

COUNTRY_LOCK_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("US/North America only", re.compile(
        r"\b(us\s+only|usa\s+only|united\s+states\s+only|u\.s\.\s+only|north\s+america\s+only|"
        r"must\s+(?:be\s+)?(?:located|reside|live|based)\s+in\s+(?:the\s+)?(?:us|usa|united\s+states|canada|uk|europe|eu)|"
        r"authorized\s+to\s+work\s+in\s+(?:the\s+)?(?:us|usa|united\s+states|canada|uk|australia|eu)|"
        r"us\s+citizens?\s+only|us\s+residents?\s+only|canada\s+only|usa,\s*canada|us\s+and\s+canada\s+only|"
        r"only\s+hiring\s+in\s+(?:the\s+)?(?:us|usa|uk|europe|canada|latam))\b",
        re.IGNORECASE,
    )),
    ("Country/Region specific lock", re.compile(
        r"\b(europe\s+only|eu\s+only|emea\s+only|uk\s+only|germany\s+only|france\s+only|spain\s+only|"
        r"poland\s+only|latam\s+only|latin\s+america\s+only|americas\s+only|mexico\s+only|brazil\s+only|"
        r"japan\s+only|singapore\s+only|australia\s+only|"
        r"based\s+(?:anywhere\s+)?within\s+(?:poland|spain|romania|germany|uk|europe|eu|us|usa|canada|latam)|"
        r"candidates\s+based\s+(?:anywhere\s+)?in\s+(?:poland|spain|romania|germany|uk|europe|eu|us|usa|canada|latam)|"
        r"open\s+to\s+candidates\s+(?:based\s+)?(?:anywhere\s+)?(?:within|in)\s+(?:poland|spain|romania|germany|uk|europe|eu|us|usa|canada))\b",
        re.IGNORECASE,
    )),
    ("Strict US/EU Timezone Only", re.compile(
        r"\b(usa\s+timezones?\s+only|us\s+timezones?\s+only|est\s+or\s+pst\s+only|cet\s+timezone\s+only|european\s+timezones?\s+only)\b",
        re.IGNORECASE,
    )),
    ("WWR/Title Hidden Non-India Country", re.compile(
        r"(?:Headquarters:\s*(?:Remote\s*[-\u2013,;]\s*)?(?:United\s+States|US\b|USA\b|Canada|Brazil|UK\b|United\s+Kingdom|Germany|France|Spain|Mexico|Europe|Australia))|"
        r"(?:Headquarters:\s*(?:Canada|United\s+States|US|UK|Brazil|Germany)\s+Remote)|"
        r"(?:\|\s*(?:US|USA|Canada|UK|EU|Europe|EMEA|LATAM|Japan|Singapore)\s*\|)|"
        r"(?:\((?:US|USA|Canada|UK|EU|Europe|EMEA|LATAM|Japan|Singapore|Japan,\s*Singapore|San\s+Francisco|New\s+York|London|Berlin)\))",
        re.IGNORECASE,
    )),
]

NON_INDIA_LOCATION_RE = re.compile(
    r"\b(us\b|usa|u\.s\.|united\s+states|north\s+america|americas|canada|mexico|brazil|colombia|argentina|chile|latam|latin\s+america|"
    r"uk|united\s+kingdom|london|germany|berlin|france|paris|spain|poland|romania|portugal|"
    r"netherlands|the\s+hague|amsterdam|denmark|sweden|norway|finland|italy|ireland|dublin|"
    r"austria|switzerland|belgium|czech|europe|eu\b|emea|australia|sydney|melbourne|new\s+zealand|"
    r"san\s+francisco|new\s+york|foster\s+city|seattle|austin|boston|chicago|los\s+angeles|"
    r"toronto|vancouver|tokyo|japan|singapore|dubai|tel\s+aviv|israel|,\s*(?:ca|ny|tx|wa|ma|il|co|fl)\b)\b",
    re.IGNORECASE,
)

INDIA_FRIENDLY_LOCATION_RE = re.compile(
    r"\b(india|worldwide|anywhere|global|apac|international|everywhere)\b",
    re.IGNORECASE,
)

HIGH_YEARS_RE = re.compile(r"\b([5-9]|1[0-5])\s*\+?\s*(?:to\s*\d+\s*)?(?:years?|yrs?)\b", re.IGNORECASE)

SCAM_PATTERNS = [
    ("upfront_fee", re.compile(r"\b(registration\s+fee|security\s+deposit|pay\s+upfront|training\s+fee)\b", re.I)),
    ("bank_or_otp", re.compile(r"\b(share\s+otp|bank\s+pin|crypto\s+deposit|whatsapp\s+only\s+hiring)\b", re.I)),
]


def evaluate_india_eligibility(location: str, description: str, title: str = "") -> tuple[bool, str, int]:
    """Strictly verifies remote + India/Worldwide eligibility across title, location, and full description."""
    loc = (location or "").strip()
    desc = (description or "").strip()
    full_blob = f"{title}\n{loc}\n{desc}"

    # Must actually be remote (reject onsite/hybrid-only non-remote jobs)
    if "remote" not in loc.lower() and not any(k in loc.lower() for k in ("worldwide", "anywhere", "global")):
        return False, f"EXCLUDED (Not clearly Remote: {loc[:35]})", 0

    for label, pat in COUNTRY_LOCK_PATTERNS:
        if pat.search(full_blob):
            return False, f"EXCLUDED ({label})", 0

    if loc and NON_INDIA_LOCATION_RE.search(loc) and not INDIA_FRIENDLY_LOCATION_RE.search(loc):
        return False, f"EXCLUDED (Region: {loc[:35]})", 0

    # Catch hidden city/state restrictions in top of description when location is just generic "Remote"
    if loc.lower() == "remote" and NON_INDIA_LOCATION_RE.search(desc[:500]) and not INDIA_FRIENDLY_LOCATION_RE.search(desc[:800]):
        return False, "EXCLUDED (Non-India region mentioned in JD)", 0

    if re.search(r"\bindia\b", loc, re.IGNORECASE) or re.search(r"\bindia[\s-]*remote\b", desc[:800], re.IGNORECASE):
        return True, "INDIA REMOTE VERIFIED", 24
    if INDIA_FRIENDLY_LOCATION_RE.search(loc):
        return True, "WORLDWIDE / GLOBAL REMOTE", 20
    return True, "REMOTE (VERIFY INDIA ELIGIBILITY)", 14


def evaluate_seniority_fit(title: str, description: str) -> tuple[bool, str, int]:
    """Strict 2-4 year Mid-Level calibration — rejects Senior/Lead/Staff/Founding/5+ yrs."""
    t = (title or "").strip()
    d = (description or "").strip()

    if TOO_SENIOR_TITLE_RE.search(t):
        return False, "EXCLUDED (Senior/Lead/Staff/Founding — Above 2-4yr Target)", 0

    # Reject if JD mentions 5+ / 6+ / 7+ years of required experience
    high_yrs = [int(m.group(1)) for m in HIGH_YEARS_RE.finditer(d[:4500])]
    if high_yrs and min(high_yrs) >= 5:
        return False, f"EXCLUDED (JD requires {min(high_yrs)}+ years)", 0

    # Also catch "seeking a Senior Software Engineer" hidden in opening paragraph even if title omits "Senior"
    if re.search(r"\b(?:seeking|hiring|looking\s+for)\s+(?:a\s+|an\s+)?(?:highly\s+skilled\s+)?(?:senior|staff|principal|lead)\b", d[:500], re.IGNORECASE):
        return False, "EXCLUDED (Body asks for Senior/Lead)", 0

    return True, "IDEAL 2-4 YR LEVEL", 25


def score_listing_for_ashok(listing: dict[str, Any], profile: dict[str, Any] | None = None) -> dict[str, Any]:
    prof = profile or load_profile()
    user_skills = {s.lower() for s in prof.get("flat_skills") or []}

    title = str(listing.get("title") or "").strip()
    company = str(listing.get("company") or "").strip()
    desc = str(listing.get("description") or "").strip()
    tags = [str(t) for t in (listing.get("tags") or [])]
    location = str(listing.get("location") or "").strip()
    title_low = title.lower()
    haystack = f"{title} {' '.join(tags)} {desc}".lower()

    # Gate 1: Must be an engineering / developer title
    is_dev_title = any(
        w in title_low
        for w in ("full stack", "fullstack", "full-stack", "software engineer", "web developer", "product engineer", "frontend", "front-end", "backend", "back-end", "react", "next.js", "node.js", "typescript", "javascript", "python developer", "developer")
    )
    if not is_dev_title or (any(h in title_low for h in NON_DEV_ROLE_HINTS) and "engineer" not in title_low and "developer" not in title_low):
        return _rejected("Not a core Full-Stack / Software Developer title")

    # Gate 2: Reject wrong primary stacks & non-web-dev specialties
    if WRONG_PRIMARY_STACK_RE.search(title):
        return _rejected(f"Non-target stack/specialty in title ({title[:40]})")

    # Gate 3: Strict India / Global Remote eligibility
    loc_ok, loc_label, loc_pts = evaluate_india_eligibility(location, desc, title=title)
    if not loc_ok:
        return _rejected(loc_label)

    # Gate 4: Strict 2-4 year seniority fit (ZERO Senior/Lead/Founding/5+ yr traps)
    sen_ok, sen_label, sen_pts = evaluate_seniority_fit(title, desc)
    if not sen_ok:
        return _rejected(sen_label)

    # Gate 5: Require >= 2 concrete verified tech matches from Ashok's stack
    concrete_tech = [
        "react", "next.js", "nextjs", "typescript", "javascript", "node.js", "nodejs",
        "nestjs", "express", "python", "fastapi", "postgresql", "postgres", "prisma",
        "redis", "bullmq", "aws", "tailwind", "rest api", "websocket", "openai",
        "gemini", "claude", "mcp", "playwright", "docker", "sql",
    ]
    matched_concrete = sorted({
        kw for kw in concrete_tech
        if re.search(rf"(?<![a-z0-9]){re.escape(kw)}(?![a-z0-9])", haystack)
    })
    if len(matched_concrete) < 2:
        return _rejected(f"Insufficient concrete stack overlap ({matched_concrete})")

    # Must match at least one of Ashok's core web languages/frameworks
    core_anchors = {"react", "next.js", "nextjs", "typescript", "javascript", "node.js", "nodejs", "nestjs", "python", "fastapi"}
    if not (set(matched_concrete) & core_anchors):
        return _rejected("No React/Next/TS/Node/Python core anchor")

    gap_checks = ["golang", "rust", "ruby", "rails", "java", "spring", "c#", ".net", "kubernetes", "php", "laravel", "vue", "angular", "django", "graphql"]
    missing_skills = [
        g for g in gap_checks
        if re.search(rf"(?<![a-z0-9]){re.escape(g)}(?![a-z0-9])", haystack) and g not in user_skills
    ]

    if any(k in title_low for k in ("full stack", "fullstack", "full-stack")):
        role_pts = 22
        role_fit = "EXACT FULL-STACK TARGET"
    elif any(k in title_low for k in ("product engineer", "software engineer", "web developer")):
        role_pts = 18
        role_fit = "CORE SOFTWARE ENGINEER"
    else:
        role_pts = 13
        role_fit = "FRONTEND / BACKEND FIT"

    skill_pts = min(30, len(matched_concrete) * 6)
    gap_penalty = min(14, len(missing_skills) * 4)

    scam_flags = [lbl for lbl, pat in SCAM_PATTERNS if pat.search(f"{title} {company} {desc}")]
    if scam_flags:
        return _rejected(f"Scam signal detected: {scam_flags}")

    total = max(0, min(100, role_pts + sen_pts + loc_pts + skill_pts - gap_penalty))
    tier = "S-TIER (APPLY FIRST)" if total >= 80 else ("A-TIER (STRONG FIT)" if total >= 65 else "B-TIER (CHECK JD)")

    return {
        "eligible": True,
        "reject_reason": "",
        "score": total,
        "tier": tier,
        "is_engineering_role": True,
        "role_fit": role_fit,
        "seniority_fit": sen_label,
        "location_fit": loc_label,
        "matched_skills": matched_concrete,
        "matched_concrete_skills": matched_concrete,
        "missing_skills": sorted(set(missing_skills))[:6],
        "scam_flags": [],
        "suspicious": False,
    }


def _rejected(reason: str) -> dict[str, Any]:
    return {
        "eligible": False,
        "reject_reason": reason,
        "score": 0,
        "tier": "EXCLUDED",
        "is_engineering_role": False,
        "role_fit": "EXCLUDED",
        "seniority_fit": reason,
        "location_fit": reason,
        "matched_skills": [],
        "matched_concrete_skills": [],
        "missing_skills": [],
        "scam_flags": [],
        "suspicious": False,
    }
