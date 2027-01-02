"""Resume Builder & Job-Specific Tailoring Engine (Markdown + PDF)."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from job_search_tool import OUTPUT_DIR
from job_search_tool.profile import load_profile
from job_search_tool.resume.pdf_generator import generate_resume_pdf


def export_resume_markdown(
    profile: dict[str, Any] | None = None,
    *,
    variant: str = "fullstack",
    output_path: Path | None = None,
) -> str:
    prof = profile or load_profile()
    headline = prof.get("freelance_headline") if variant == "freelance" else prof.get("headline")
    summary = prof.get("summary_freelance") if variant == "freelance" else prof.get("summary_fullstack")

    lines = [
        f"# {prof['full_name']}",
        f"**{headline}**",
        "",
        f"{prof['location']} | {prof['phone']} | {prof['email']}  ",
        f"GitHub: https://{prof['github']} | LinkedIn: https://{prof['linkedin']} | Portfolio: https://{prof['portfolio']}",
        "",
        "## Professional Summary",
        summary,
        "",
        "## Technical Skills",
    ]
    for cat, items in (prof.get("skills_grouped") or {}).items():
        lines.append(f"- **{cat}:** {', '.join(items)}")

    lines.append("\n## Professional Experience")
    for exp in prof.get("experience") or []:
        lines.append(f"### {exp['role']} — {exp['company']} ({exp['period']})")
        for b in exp.get("bullets") or []:
            lines.append(f"- {b}")
        lines.append("")

    lines.append("## Selected Full-Stack & AI Projects")
    for proj in prof.get("projects") or []:
        lines.append(f"### {proj['name']} *(_{proj.get('type', '')}_)*")
        lines.append(f"**Stack:** {proj['stack']}")
        for b in proj.get("bullets") or []:
            lines.append(f"- {b}")
        lines.append("")

    lines.append("## Education")
    for edu in prof.get("education") or []:
        lines.append(f"- **{edu['degree']}** — {edu['institution']} ({edu['year']}) | {edu.get('details', '')}")

    out = output_path or (OUTPUT_DIR / f"Ashok_Kumar_Suvvada_{'Freelance' if variant == 'freelance' else 'FullStack'}_Resume.md")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines), encoding="utf-8")
    return str(out.resolve())


def build_all_resumes() -> dict[str, str]:
    """Generates both Full-Stack Remote Resume (PDF + MD) and Freelance/Contract Resume (PDF + MD)."""
    prof = load_profile()
    return {
        "fullstack_pdf": generate_resume_pdf(prof, variant="fullstack"),
        "fullstack_md": export_resume_markdown(prof, variant="fullstack"),
        "freelance_pdf": generate_resume_pdf(prof, variant="freelance"),
        "freelance_md": export_resume_markdown(prof, variant="freelance"),
    }


def tailor_resume_for_job(
    *,
    role: str,
    company: str,
    required_skills: list[str] | None = None,
) -> dict[str, Any]:
    """Re-ranks Ashok's verified skills to highlight exact matches for a target role and outputs a tailored PDF."""
    prof = load_profile()
    user_skills = {s.lower() for s in prof.get("flat_skills") or []}
    req = [s.strip() for s in (required_skills or []) if s and s.strip()]
    matched = [s for s in req if s.lower() in user_skills or any(s.lower() in u for u in user_skills)]
    gaps = [s for s in req if s not in matched]

    pdf_path = generate_resume_pdf(
        prof,
        variant="tailored",
        target_role=role,
        target_company=company,
        prioritized_skills=matched,
    )
    return {
        "success": True,
        "role": role,
        "company": company,
        "matched_verified_skills": matched,
        "skill_gaps_to_prep": gaps,
        "resume_pdf_path": pdf_path,
        "display_text": (
            f"📄 **TAILORED FULL-STACK RESUME GENERATED FOR {role.upper()} @ {company.upper()}**\n"
            f"• **PDF Path:** `{pdf_path}`\n"
            f"• **Prioritized Verified Skills:** {', '.join(matched) if matched else 'Core Full-Stack Stack'}\n"
            f"• **Honest Gaps to Prep (never fabricated):** {', '.join(gaps) if gaps else 'None detected'}"
        ),
    }
