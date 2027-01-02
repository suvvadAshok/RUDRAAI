"""RUDRA Agent Tools bridging the standalone `job_search_tool/` suite directly into RUDRA chat & voice."""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from app.tools.registry import tool_registry

REPO_ROOT = Path(__file__).resolve().parents[4]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


@tool_registry.register(
    name="job_scout_remote_and_freelance",
    description=(
        "Surfs live permitted remote job feeds (We Work Remotely, Remotive, RemoteOK, Jobicy, Himalayas) and returns "
        "SEPARATE ranked lists for (1) Remote Full-Stack Jobs and (2) Freelance/Contract Gigs + Top Freelance Channels tailored to Ashok."
    ),
)
def job_scout_remote_and_freelance(
    refresh: bool = False,
    category: str = "both",  # both | remote | freelance
    top_n: int = 10,
) -> dict[str, Any]:
    from job_search_tool.scout.briefing import load_cached_results, run_live_job_and_freelance_scout

    cached = load_cached_results()
    if refresh or not (cached.get("remote", {}).get("jobs")):
        live = run_live_job_and_freelance_scout(top_remote=max(15, top_n), top_freelance=15)
        rem_jobs = live["remote_jobs"]
        frl_jobs = live["freelance_jobs"]
        channels = live["curated_freelance_channels"]
        updated_at = live["updated_at"]
        briefing_md = live["briefing_md"]
        briefing_pdf = live["briefing_pdf"]
    else:
        rem_jobs = cached["remote"].get("jobs") or []
        frl_jobs = cached["freelance"].get("live_gigs") or []
        channels = cached["freelance"].get("curated_freelance_channels") or []
        updated_at = cached["remote"].get("updated_at", "cached")
        briefing_md = str((REPO_ROOT / "job_search_tool" / "output" / "Morning_Job_And_Freelance_Briefing.md").resolve())
        briefing_pdf = str((REPO_ROOT / "job_search_tool" / "output" / "Morning_Job_And_Freelance_Briefing.pdf").resolve())

    cat = (category or "both").strip().lower()
    lines = [
        f"💼 **RUDRA JOB & FREELANCE SCOUT (Full-Stack Focus — Updated {updated_at})**",
        "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━",
    ]
    if cat in ("both", "remote"):
        lines.append(f"\n### 🌍 PART 1: REMOTE FULL-STACK JOBS (Top {min(top_n, len(rem_jobs))} of {len(rem_jobs)})")
        for j in rem_jobs[:top_n]:
            sk = ", ".join(j.get("matched_skills") or [])[:45]
            lines.append(
                f"• **`{j['id']}` [{j['match_score']}/100]** — **{j['title']}** @ *{j['company']}* ({j['location_fit']})\n"
                f"   Skills: `{sk}` | Source: {j['source']} | [Apply]({j['source_url']})"
            )

    if cat in ("both", "freelance"):
        lines.append(f"\n### ⚡ PART 2: FREELANCE & CONTRACT OPPORTUNITIES ({len(frl_jobs)} Live + {len(channels)} Active Pipelines)")
        for f in frl_jobs[:top_n]:
            sk = ", ".join(f.get("matched_skills") or [])[:45]
            lines.append(
                f"• **`{f['id']}` [{f['match_score']}/100]** — **{f['title']}** @ *{f['company']}* ({f['job_type']} | {f['location']})\n"
                f"   Skills: `{sk}` | [View Gig]({f['source_url']})"
            )
        lines.append("\n**Top Freelance Pipelines for Ashok's Next.js + Node/Python + AI/MCP Stack:**")
        for ch in channels[:5]:
            lines.append(f"• **{ch['platform']}** ({ch['typical_rate']}) — {ch['url']}")

    lines.append(
        f"\n📄 **Morning Briefing Files:** `{briefing_md}` | `{briefing_pdf}`\n"
        "*Ask me: `Prepare me for REM-01` or `Tailor my resume for FRL-01` anytime!*"
    )
    return {
        "success": True,
        "updated_at": updated_at,
        "remote_jobs": rem_jobs[:top_n],
        "freelance_jobs": frl_jobs[:top_n],
        "curated_freelance_channels": channels,
        "briefing_md": briefing_md,
        "briefing_pdf": briefing_pdf,
        "display_text": "\n".join(lines),
    }


@tool_registry.register(
    name="job_build_or_tailor_resume",
    description=(
        "Builds Ashok's ATS-friendly Full-Stack & Freelance Resume PDFs from verified projects (TrialNest, AdManager, "
        "RUDRA AI, MakeACall MCP) or tailors a dedicated PDF for a specific target company and role."
    ),
)
def job_build_or_tailor_resume(
    company: str = "",
    role: str = "",
    required_skills: list[str] | None = None,
) -> dict[str, Any]:
    from job_search_tool.resume.builder import build_all_resumes, tailor_resume_for_job

    if company and role:
        return tailor_resume_for_job(role=role, company=company, required_skills=required_skills)

    paths = build_all_resumes()
    return {
        "success": True,
        "paths": paths,
        "display_text": (
            "📄 **FULL-STACK & FREELANCE ATS RESUMES GENERATED (1-Page Executive PDFs):**\n"
            f"• **Full-Stack Remote PDF:** `{paths['fullstack_pdf']}`\n"
            f"• **Freelance / Contract PDF:** `{paths['freelance_pdf']}`\n"
            f"• **Editable Markdown:** `{paths['fullstack_md']}`"
        ),
    }


@tool_registry.register(
    name="job_prepare_for_role",
    description=(
        "Generates a custom 48-hour technical interview prep kit, STAR stories from Ashok's real projects, and a tailored "
        "cover note or freelance proposal for a job ID (e.g. 'REM-01', 'FRL-01') or any specified role & company."
    ),
)
def job_prepare_for_role(
    job_id: str = "",
    company: str = "",
    role: str = "",
    required_skills: list[str] | None = None,
    is_freelance: bool = False,
) -> dict[str, Any]:
    from job_search_tool.prep.coach import build_interview_prep_kit

    return build_interview_prep_kit(
        job_id=job_id,
        company=company,
        role=role,
        required_skills=required_skills,
        is_freelance=is_freelance,
    )


@tool_registry.register(
    name="job_analyze_my_fit",
    description=(
        "Analyzes Ashok's verified full-stack & AI capabilities, strongest differentiators, skill gaps to close, "
        "and morning strategy for landing high-paying remote jobs and freelance contracts."
    ),
)
def job_analyze_my_fit(target_focus: str = "Full-Stack Remote & Freelance") -> dict[str, Any]:
    from job_search_tool.prep.coach import analyze_candidate_readiness

    return analyze_candidate_readiness(target_focus=target_focus)
