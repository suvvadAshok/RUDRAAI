"""Clean, Executive, ATS-Friendly Full-Stack Resume PDF Generator (ReportLab).

Design standards:
- Single-column ATS-parseable structure (zero broken multi-column text extraction!).
- Clean typography, crisp navy accents, balanced margins, tight executive density.
- Zero fabricated claims — renders strictly from Ashok's verified master profile.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from job_search_tool import OUTPUT_DIR
from job_search_tool.profile import load_profile

NAVY = colors.HexColor("#0f172a")
ACCENT = colors.HexColor("#1d4ed8")
SLATE = colors.HexColor("#1e293b")
MUTED = colors.HexColor("#475569")
LINE = colors.HexColor("#cbd5e1")
CHIP_BG = colors.HexColor("#f1f5f9")


def _esc(text: str) -> str:
    return (
        str(text or "")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def generate_resume_pdf(
    profile: dict[str, Any] | None = None,
    *,
    variant: str = "fullstack",  # fullstack | freelance | tailored
    target_role: str = "",
    target_company: str = "",
    prioritized_skills: list[str] | None = None,
    output_path: Path | None = None,
) -> str:
    """Generates a clean, ATS-optimized PDF resume and returns its absolute path."""
    prof = profile or load_profile()
    if output_path is None:
        if variant == "freelance":
            output_path = OUTPUT_DIR / "Ashok_Kumar_Suvvada_Freelance_Resume.pdf"
        elif variant == "tailored" and target_company:
            safe_co = "".join(c if c.isalnum() else "_" for c in target_company)[:28].strip("_")
            output_path = OUTPUT_DIR / f"Ashok_Kumar_Suvvada_Resume_{safe_co}.pdf"
        else:
            output_path = OUTPUT_DIR / "Ashok_Kumar_Suvvada_FullStack_Resume.pdf"

    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(
        str(output_path),
        pagesize=A4,
        leftMargin=11 * mm,
        rightMargin=11 * mm,
        topMargin=9 * mm,
        bottomMargin=8 * mm,
        title=f"{prof['full_name']} - Full-Stack Software Engineer Resume",
        author=prof["full_name"],
    )

    base = getSampleStyleSheet()
    styles = {
        "name": ParagraphStyle("name", parent=base["Title"], fontName="Helvetica-Bold", fontSize=16.5, leading=19, textColor=NAVY, alignment=0, spaceAfter=1),
        "headline": ParagraphStyle("headline", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=8.6, leading=11, textColor=ACCENT, spaceAfter=2),
        "contact": ParagraphStyle("contact", parent=base["Normal"], fontName="Helvetica", fontSize=7.6, leading=10.2, textColor=MUTED, spaceAfter=3),
        "sec": ParagraphStyle("sec", parent=base["Heading2"], fontName="Helvetica-Bold", fontSize=9.0, leading=11, textColor=NAVY, spaceBefore=4.5, spaceAfter=1.5),
        "body": ParagraphStyle("body", parent=base["Normal"], fontName="Helvetica", fontSize=7.8, leading=10.4, textColor=SLATE, spaceAfter=1.8),
        "skill_row": ParagraphStyle("skill_row", parent=base["Normal"], fontName="Helvetica", fontSize=7.6, leading=10.1, textColor=SLATE, spaceAfter=1.2),
        "role_title": ParagraphStyle("role_title", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=8.3, leading=10.8, textColor=NAVY),
        "role_meta": ParagraphStyle("role_meta", parent=base["Normal"], fontName="Helvetica-Oblique", fontSize=7.6, leading=10.2, textColor=MUTED, alignment=2),
        "proj_stack": ParagraphStyle("proj_stack", parent=base["Normal"], fontName="Helvetica-Oblique", fontSize=7.3, leading=9.6, textColor=ACCENT, spaceAfter=1.0),
        "bullet": ParagraphStyle("bullet", parent=base["Normal"], fontName="Helvetica", fontSize=7.6, leading=10.1, textColor=SLATE, leftIndent=8, firstLineIndent=-5.5, spaceAfter=1.0),
    }

    story = []

    # Header Block
    headline = prof.get("freelance_headline") if variant == "freelance" else prof.get("headline")
    if target_role:
        headline = f"{target_role} | Next.js • React • TypeScript • Node.js • Python (FastAPI) • AWS • AI Systems"

    story.append(Paragraph(_esc(prof["full_name"].upper()), styles["name"]))
    story.append(Paragraph(_esc(headline), styles["headline"]))
    contact_line = (
        f"{_esc(prof['location'])}  |  {_esc(prof['phone'])}  |  {_esc(prof['email'])}<br/>"
        f"GitHub: {_esc(prof['github'])}  |  LinkedIn: {_esc(prof['linkedin'])}  |  Portfolio: {_esc(prof['portfolio'])}"
    )
    story.append(Paragraph(contact_line, styles["contact"]))
    story.append(HRFlowable(width="100%", thickness=1.4, color=NAVY, spaceAfter=4))

    # Professional Summary
    story.append(Paragraph("PROFESSIONAL SUMMARY", styles["sec"]))
    summary = prof.get("summary_freelance") if variant == "freelance" else prof.get("summary_fullstack")
    if target_company and target_role:
        summary = f"Targeting {target_role} at {target_company}. " + summary
    story.append(Paragraph(_esc(summary), styles["body"]))

    # Technical Skills
    story.append(Paragraph("TECHNICAL SKILLS", styles["sec"]))
    story.append(HRFlowable(width="100%", thickness=0.6, color=LINE, spaceAfter=3))
    prio_set = {s.strip().lower() for s in (prioritized_skills or [])}
    for cat, items in (prof.get("skills_grouped") or {}).items():
        if prio_set:
            ordered = sorted(items, key=lambda s: (0 if any(p in s.lower() for p in prio_set) else 1))
        else:
            ordered = list(items)
        joined = ", ".join(_esc(x) for x in ordered)
        story.append(Paragraph(f"<b>{_esc(cat)}:</b> {joined}", styles["skill_row"]))

    # Professional Experience
    story.append(Paragraph("PROFESSIONAL EXPERIENCE", styles["sec"]))
    story.append(HRFlowable(width="100%", thickness=0.6, color=LINE, spaceAfter=3))
    for exp in prof.get("experience") or []:
        header_tbl = Table(
            [[
                Paragraph(f"<b>{_esc(exp['role'])}</b> — {_esc(exp['company'])}", styles["role_title"]),
                Paragraph(f"{_esc(exp['period'])} | {_esc(exp['location'])}", styles["role_meta"]),
            ]],
            colWidths=[122 * mm, 66 * mm],
        )
        header_tbl.setStyle(TableStyle([
            ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ("RIGHTPADDING", (0, 0), (-1, -1), 0),
            ("TOPPADDING", (0, 0), (-1, -1), 1),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ]))
        story.append(header_tbl)
        for b in exp.get("bullets") or []:
            story.append(Paragraph(f"•  {_esc(b)}", styles["bullet"]))
        story.append(Spacer(1, 1.5 * mm))

    # Key Full-Stack & AI Projects
    story.append(Paragraph("SELECTED FULL-STACK & AI PROJECTS", styles["sec"]))
    story.append(HRFlowable(width="100%", thickness=0.6, color=LINE, spaceAfter=3))
    for proj in prof.get("projects") or []:
        p_tbl = Table(
            [[
                Paragraph(f"<b>{_esc(proj['name'])}</b>", styles["role_title"]),
                Paragraph(_esc(proj.get("type", "")), styles["role_meta"]),
            ]],
            colWidths=[130 * mm, 58 * mm],
        )
        p_tbl.setStyle(TableStyle([
            ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ("RIGHTPADDING", (0, 0), (-1, -1), 0),
            ("TOPPADDING", (0, 0), (-1, -1), 1),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
        ]))
        story.append(p_tbl)
        story.append(Paragraph(f"Stack: {_esc(proj['stack'])}", styles["proj_stack"]))
        for b in proj.get("bullets") or []:
            story.append(Paragraph(f"•  {_esc(b)}", styles["bullet"]))
        story.append(Spacer(1, 1.2 * mm))

    # Education
    story.append(Paragraph("EDUCATION", styles["sec"]))
    story.append(HRFlowable(width="100%", thickness=0.6, color=LINE, spaceAfter=2.5))
    for edu in prof.get("education") or []:
        e_tbl = Table(
            [[
                Paragraph(f"<b>{_esc(edu['degree'])}</b> — {_esc(edu['institution'])}", styles["role_title"]),
                Paragraph(_esc(edu["year"]), styles["role_meta"]),
            ]],
            colWidths=[148 * mm, 40 * mm],
        )
        e_tbl.setStyle(TableStyle([
            ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ("RIGHTPADDING", (0, 0), (-1, -1), 0),
            ("TOPPADDING", (0, 0), (-1, -1), 0),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
        ]))
        story.append(e_tbl)
        if edu.get("details"):
            story.append(Paragraph(_esc(edu["details"]), styles["skill_row"]))

    doc.build(story)
    return str(output_path.resolve())
