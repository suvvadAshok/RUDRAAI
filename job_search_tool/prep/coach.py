"""Interview Prep Coach & Personal Capability Analyzer for Ashok."""
from __future__ import annotations

from typing import Any

from job_search_tool.prep.templates import generate_cover_note, generate_freelance_proposal
from job_search_tool.profile import load_profile
from job_search_tool.scout.briefing import load_cached_results


def _find_job_by_id(job_id: str) -> dict[str, Any] | None:
    cid = (job_id or "").strip().upper()
    if not cid:
        return None
    cached = load_cached_results()
    for j in cached.get("remote", {}).get("jobs") or []:
        if str(j.get("id", "")).upper() == cid:
            return j
    for f in cached.get("freelance", {}).get("live_gigs") or []:
        if str(f.get("id", "")).upper() == cid:
            return f
    return None


def analyze_candidate_readiness(target_focus: str = "Full-Stack Remote & Freelance") -> dict[str, Any]:
    """Objective self-analysis of Ashok's strengths, differentiators, and high-ROI prep areas."""
    prof = load_profile()
    strengths = [
        "Production Next.js + React + TypeScript depth (App Router, SSR/ISR, SEO, ~500k OpenSearch docs at TrialNest).",
        "Real Full-Stack versatility across TWO ecosystems: Node.js/Express/Prisma AND Python/FastAPI/SQLite/PostgreSQL.",
        "Rare AI Engineering edge for 2026: Built multi-LLM SaaS (AdManager), a complete FastAPI Agent OS (RUDRA), and a TypeScript MCP Server (MakeACall) — massive differentiator over generic CRUD devs!",
        "Cloud & Delivery maturity: AWS (Amplify, Lambda, EC2, OpenSearch), Jest/Vitest/Pytest, Git workflows.",
    ]
    gaps_to_close = [
        "System Design at scale: Practice 3 crisp whiteboard designs (Multi-tenant SaaS, Search + Caching Pipeline, AI Job Queue / WebSockets) so senior remote interviews feel effortless.",
        "Backend SQL & PostgreSQL depth: Be ready to write window functions, indexing strategies, query optimization (EXPLAIN ANALYZE), and Prisma/SQLAlchemy transactions live.",
        "DSA / Live Coding warm-up: Keep 25 core Medium patterns sharp (HashMaps, Sliding Window, Trees/Graphs, Async JS promises, React performance & custom hooks).",
        "Portfolio Presentation: Deploy live demos / 90-second Loom videos of AdManager, RUDRA AI, and MakeACall MCP so remote recruiters & freelance clients see proof in 30 seconds.",
    ]
    lines = [
        f"🧭 **RUDRA CAPABILITY & CAREER ANALYSIS — {prof['full_name'].upper()}**",
        "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━",
        f"**Target Track:** {target_focus} | **Experience:** {prof['years_experience']}",
        "",
        "**💪 Verified Unfair Advantages (Lead With These):**",
        *[f"• {s}" for s in strengths],
        "",
        "**🎯 High-ROI Prep Areas (Highest Interview & Rate Impact):**",
        *[f"• {g}" for g in gaps_to_close],
        "",
        "**⚡ Recommended Morning Action Plan:**",
        "1. Review `Morning_Job_And_Freelance_Briefing.md` (Part 1 Remote vs Part 2 Freelance).",
        "2. Pick top 3 Remote IDs (`REM-01`...) and top 2 Freelance targets.",
        "3. Ask RUDRA: `Prepare me for REM-01` to generate tailored resume PDF + cover note + 48-hour prep sheet.",
    ]
    return {
        "success": True,
        "strengths": strengths,
        "gaps_to_close": gaps_to_close,
        "display_text": "\n".join(lines),
    }


def build_interview_prep_kit(
    *,
    job_id: str = "",
    role: str = "",
    company: str = "",
    required_skills: list[str] | None = None,
    is_freelance: bool = False,
) -> dict[str, Any]:
    """Generates a targeted interview prep sheet, STAR project stories, and cover note / freelance pitch."""
    found = _find_job_by_id(job_id) if job_id else None
    if found:
        role = role or found.get("title", "Full-Stack Engineer")
        company = company or found.get("company", "Target Company")
        required_skills = required_skills or list(found.get("matched_skills") or []) + list(found.get("missing_skills") or [])
        is_freelance = is_freelance or (found.get("category") == "freelance")

    role = role or "Full-Stack Software Engineer"
    company = company or "Target Company"
    skills = [s for s in (required_skills or []) if s]

    star_stories = [
        {
            "project": "TrialNest (Advait Labs)",
            "question_fit": "Scaling search, SEO/SSR performance, production ownership",
            "story": "Owned Next.js SSR/ISR discovery workflows over ~500,000 clinical trials indexed in AWS OpenSearch + ClinicalTrials.gov API v2, improving crawlability, metadata/sitemap architecture, and search responsiveness.",
        },
        {
            "project": "AdManager (Full-Stack AI SaaS)",
            "question_fit": "Full-stack architecture, security, multi-tenancy, database modeling",
            "story": "Designed multi-org Prisma/SQLite schema, RBAC permission tiers, AES-256-GCM encrypted API credential storage, and a multi-model AI campaign audit engine with fallback reliability.",
        },
        {
            "project": "RUDRA AI & MakeACall MCP",
            "question_fit": "Backend engineering, Python/FastAPI, WebSockets, AI Agents & MCP",
            "story": "Built a policy-gated FastAPI agent runtime with durable async jobs & vector memory, plus a TypeScript Express/WebSocket MCP server streaming real-time bidirectional voice audio with Vitest tests.",
        },
    ]

    prep_topics = [
        "Next.js App Router: Server vs Client Components, ISR vs SSR, caching/revalidation, hydration & bundle optimization.",
        "TypeScript & React 19: Generics, discriminated unions, state architecture (Zustand/hooks), rendering optimization.",
        "Backend API & DB Design: REST idempotency, JWT/session security, Prisma/SQL indexing, N+1 query fixes, rate limiting.",
        "Python/FastAPI & Node.js: Async I/O event loop, background workers, WebSocket lifecycle, structured error handling.",
        "System Design & AWS: Lambda cold starts, OpenSearch indexing/filtering, CDN caching, secrets/encryption (AES-256).",
    ]
    missing = found.get("missing_skills") if found else []
    if missing:
        prep_topics.append(f"Rapid 48-Hour Bridge Topics for this JD: {', '.join(missing)} (learn core syntax/concepts so you speak accurately without exaggerating).")

    pitch = (
        generate_freelance_proposal(client_or_project=f"{company} — {role}")
        if is_freelance
        else generate_cover_note(company=company, role=role, matched_skills=skills)
    )

    lines = [
        f"🚀 **INTERVIEW & APPLICATION PREP KIT: {role} @ {company}**",
        "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━",
        f"• **Track:** {'Freelance / Contract' if is_freelance else 'Remote Full-Time'}" + (f" | **Job ID:** `{job_id}`" if job_id else ""),
        f"• **Key Skills Focus:** {', '.join(skills) if skills else 'Full-Stack (Next.js, React, TS, Node.js, Python, AWS)'}",
        "",
        "**📚 Technical Prep Checklist (48-Hour Sprint):**",
        *[f"• {t}" for t in prep_topics],
        "",
        "**⭐ Your 3 Ready-to-Tell STAR Project Stories:**",
        *[f"• **{s['project']}** *({s['question_fit']})*: {s['story']}" for s in star_stories],
        "",
        f"**✉️ Ready-to-Send {'Freelance Proposal' if is_freelance else 'Tailored Cover Note'}:**",
        f"```\n{pitch}\n```",
    ]

    return {
        "success": True,
        "job_id": job_id,
        "role": role,
        "company": company,
        "prep_topics": prep_topics,
        "star_stories": star_stories,
        "pitch_or_cover_note": pitch,
        "display_text": "\n".join(lines),
    }
