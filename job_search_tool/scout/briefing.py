"""Live Scout Runner + Separate Remote & Freelance Storage + Morning Briefing (Markdown & PDF)."""
from __future__ import annotations

import datetime
import json
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from job_search_tool import DATA_DIR, OUTPUT_DIR
from job_search_tool.profile import load_profile
from job_search_tool.scout.matcher import score_listing_for_ashok
from job_search_tool.scout.sources import CURATED_FREELANCE_CHANNELS, fetch_all_live_listings

REMOTE_CACHE_PATH = DATA_DIR / "remote_jobs.json"
FREELANCE_CACHE_PATH = DATA_DIR / "freelance_jobs.json"
BRIEFING_MD_PATH = OUTPUT_DIR / "Morning_Job_And_Freelance_Briefing.md"
BRIEFING_PDF_PATH = OUTPUT_DIR / "Morning_Job_And_Freelance_Briefing.pdf"


def run_live_job_and_freelance_scout(
    *,
    top_remote: int = 20,
    top_freelance: int = 15,
    min_score: int = 42,
) -> dict[str, Any]:
    """Surfs permitted live job feeds, separates Remote Full-Time vs Freelance/Contract, ranks & saves both."""
    prof = load_profile()
    raw = fetch_all_live_listings()

    remote_ranked: list[dict[str, Any]] = []
    freelance_ranked: list[dict[str, Any]] = []

    for item in raw["listings"]:
        ev = score_listing_for_ashok(item, prof)
        if not ev.get("eligible") or not ev["is_engineering_role"] or ev["suspicious"]:
            continue
        if ev["score"] < min_score:
            continue

        enriched = {
            **item,
            "match_score": ev["score"],
            "tier": ev["tier"],
            "role_fit": ev["role_fit"],
            "seniority_fit": ev.get("seniority_fit", ""),
            "location_fit": ev["location_fit"],
            "matched_skills": ev.get("matched_concrete_skills") or ev["matched_skills"],
            "missing_skills": ev["missing_skills"],
        }
        if item.get("category") == "freelance":
            freelance_ranked.append(enriched)
        else:
            remote_ranked.append(enriched)

    remote_ranked.sort(key=lambda x: (-x["match_score"], 0 if x.get("ats_verified_live") else 1, 0 if "INDIA" in x["location_fit"] else 1, x["company"]))
    freelance_ranked.sort(key=lambda x: (-x["match_score"], 0 if x.get("ats_verified_live") else 1, x["company"]))

    # Live-verify non-ATS URLs so archived/expired postings (like Remotive archived pages) are NEVER surfaced!
    from job_search_tool.scout.ats_sources import verify_job_url_is_live

    def _keep_live_only(items: list[dict[str, Any]], cap: int) -> list[dict[str, Any]]:
        kept: list[dict[str, Any]] = []
        for it in items:
            if len(kept) >= cap:
                break
            if it.get("ats_verified_live"):
                it["live_status"] = "DIRECT_ATS_LIVE"
                kept.append(it)
                continue
            ok, status = verify_job_url_is_live(str(it.get("source_url") or ""))
            if ok:
                it["live_status"] = status
                kept.append(it)
        return kept

    remote_top = _keep_live_only(remote_ranked, top_remote)
    freelance_top = _keep_live_only(freelance_ranked, top_freelance)

    for i, r in enumerate(remote_top, 1):
        r["id"] = f"REM-{i:02d}"
    for i, f in enumerate(freelance_top, 1):
        f["id"] = f"FRL-{i:02d}"

    now_str = datetime.datetime.now(tz=datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    remote_payload = {
        "updated_at": now_str,
        "source_counts": raw["source_counts"],
        "count": len(remote_top),
        "jobs": remote_top,
    }
    freelance_payload = {
        "updated_at": now_str,
        "source_counts": raw["source_counts"],
        "live_gig_count": len(freelance_top),
        "live_gigs": freelance_top,
        "curated_freelance_channels": CURATED_FREELANCE_CHANNELS,
    }

    REMOTE_CACHE_PATH.write_text(json.dumps(remote_payload, indent=2), encoding="utf-8")
    FREELANCE_CACHE_PATH.write_text(json.dumps(freelance_payload, indent=2), encoding="utf-8")

    md_path, pdf_path = generate_morning_briefing(remote_payload, freelance_payload)

    return {
        "success": True,
        "updated_at": now_str,
        "source_counts": raw["source_counts"],
        "remote_count": len(remote_top),
        "freelance_live_count": len(freelance_top),
        "freelance_channels_count": len(CURATED_FREELANCE_CHANNELS),
        "remote_jobs": remote_top,
        "freelance_jobs": freelance_top,
        "curated_freelance_channels": CURATED_FREELANCE_CHANNELS,
        "briefing_md": md_path,
        "briefing_pdf": pdf_path,
    }


def load_cached_results() -> dict[str, Any]:
    rem = json.loads(REMOTE_CACHE_PATH.read_text(encoding="utf-8")) if REMOTE_CACHE_PATH.exists() else {"jobs": [], "count": 0}
    frl = json.loads(FREELANCE_CACHE_PATH.read_text(encoding="utf-8")) if FREELANCE_CACHE_PATH.exists() else {
        "live_gigs": [], "live_gig_count": 0, "curated_freelance_channels": CURATED_FREELANCE_CHANNELS
    }
    return {"remote": rem, "freelance": frl}


def _esc(s: str) -> str:
    return str(s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def generate_morning_briefing(
    remote_payload: dict[str, Any],
    freelance_payload: dict[str, Any],
) -> tuple[str, str]:
    """Generates clean Markdown + PDF Morning Review Briefing separating Remote Jobs & Freelancing Jobs."""
    now_str = remote_payload.get("updated_at") or datetime.datetime.now(tz=datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    rem_jobs = remote_payload.get("jobs") or []
    frl_jobs = freelance_payload.get("live_gigs") or []
    channels = freelance_payload.get("curated_freelance_channels") or CURATED_FREELANCE_CHANNELS

    # --- 1. Markdown Briefing ---
    md = [
        "# RUDRA Morning Career Briefing — Ashok Kumar Suvvada",
        "**Target Focus:** Full-Stack Software Engineer (Next.js / React / TypeScript / Node.js / Python FastAPI / AWS / AI)",
        f"**Generated:** {now_str}  |  **Sources Surfaced:** {remote_payload.get('source_counts', {})}",
        "",
        "---",
        "",
        f"## PART 1: REMOTE FULL-STACK JOBS ({len(rem_jobs)} Ranked Matches)",
        "*Use IDs (`REM-01`, `REM-02`, ...) in the morning to tell RUDRA which ones to tailor your resume & start interview prep for!*",
        "",
        "| ID | Score | Level Fit | Role | Company | India/Remote Fit | Verified Stack Match | Apply Link |",
        "| :--- | :---: | :--- | :--- | :--- | :--- | :--- | :--- |",
    ]
    for j in rem_jobs:
        skills = ", ".join(j.get("matched_skills") or [])[:45]
        lvl = str(j.get("seniority_fit") or "Mid/Core").split("(")[0].strip()
        md.append(
            f"| **{j['id']}** | **{j['match_score']}** | {lvl} | {j['title']} | {j['company']} | {j['location_fit']} ({j['location'][:22]}) | {skills} | [Apply]({j['source_url']}) |"
        )

    md.extend([
        "",
        "---",
        "",
        f"## PART 2A: LIVE FREELANCE & CONTRACT OPPORTUNITIES ({len(frl_jobs)} Active Listings)",
        "*Separated strictly from full-time roles — contract, freelance, hourly, and B2B full-stack gigs.*",
        "",
    ])
    if frl_jobs:
        md.append("| ID | Score | Role / Contract | Company | Type | Location | Matched Skills | Link |")
        md.append("| :--- | :---: | :--- | :--- | :--- | :--- | :--- | :--- |")
        for f in frl_jobs:
            skills = ", ".join(f.get("matched_skills") or [])[:40]
            md.append(
                f"| **{f['id']}** | **{f['match_score']}** | {f['title']} | {f['company']} | {f['job_type']} | {f['location'][:22]} | {skills} | [View]({f['source_url']}) |"
            )
    else:
        md.append("*No live contract-tagged listings matched above threshold in this snapshot — see Part 2B curated active freelance pipelines below and re-run anytime.*")

    md.extend([
        "",
        "## PART 2B: HIGH-SIGNAL FREELANCING PLATFORMS & DIRECT SEARCH PIPELINES",
        "*Curated specifically for your Full-Stack + AI/MCP differentiator (TrialNest + AdManager + RUDRA + MakeACall):*",
        "",
    ])
    for idx, ch in enumerate(channels, 1):
        md.append(f"### {idx}. {ch['platform']}")
        md.append(f"- **Direct URL:** {ch['url']}")
        md.append(f"- **Best For:** {ch['best_for']}")
        md.append(f"- **Typical Rate:** {ch['typical_rate']}")
        md.append(f"- **Ashok's Winning Angle:** {ch['action_tip']}")
        md.append("")

    BRIEFING_MD_PATH.write_text("\n".join(md), encoding="utf-8")

    # --- 2. Clean PDF Briefing ---
    doc = SimpleDocTemplate(
        str(BRIEFING_PDF_PATH),
        pagesize=A4,
        leftMargin=14 * mm,
        rightMargin=14 * mm,
        topMargin=14 * mm,
        bottomMargin=14 * mm,
        title="RUDRA Morning Remote & Freelance Job Briefing",
    )
    base = getSampleStyleSheet()
    navy = colors.HexColor("#0f172a")
    blue = colors.HexColor("#1d4ed8")
    green = colors.HexColor("#15803d")
    light = colors.HexColor("#f8fafc")

    styles = {
        "title": ParagraphStyle("t", parent=base["Title"], fontName="Helvetica-Bold", fontSize=16, leading=20, textColor=colors.white, alignment=0),
        "sub": ParagraphStyle("s", parent=base["Normal"], fontName="Helvetica", fontSize=8.5, leading=12, textColor=colors.HexColor("#cbd5e1")),
        "h1": ParagraphStyle("h1", parent=base["Heading1"], fontName="Helvetica-Bold", fontSize=11.5, leading=15, textColor=navy, spaceBefore=8, spaceAfter=4),
        "cell": ParagraphStyle("c", parent=base["Normal"], fontName="Helvetica", fontSize=7.4, leading=10, textColor=navy),
        "small": ParagraphStyle("sm", parent=base["Normal"], fontName="Helvetica", fontSize=8.0, leading=11, textColor=colors.HexColor("#334155")),
    }

    story = []
    banner = Table(
        [
            [Paragraph("MORNING REMOTE & FREELANCE JOB BRIEFING", styles["title"])],
            [Paragraph(f"Prepared for Ashok Kumar Suvvada (Full-Stack & AI Engineer)  |  {now_str}", styles["sub"])],
        ],
        colWidths=[182 * mm],
    )
    banner.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), navy),
        ("LEFTPADDING", (0, 0), (-1, -1), 11),
        ("TOPPADDING", (0, 0), (-1, 0), 10),
        ("BOTTOMPADDING", (0, -1), (-1, -1), 8),
    ]))
    story.append(banner)
    story.append(Spacer(1, 4 * mm))

    # Remote Jobs Table
    story.append(Paragraph(f"PART 1: REMOTE FULL-STACK JOBS ({len(rem_jobs)} Ranked Opportunities)", styles["h1"]))
    story.append(HRFlowable(width="100%", thickness=1, color=blue, spaceAfter=3))
    r_rows = [["ID", "Score", "Role & Company", "Location / Eligibility", "Matched Skills", "Source"]]
    for j in rem_jobs[:15]:
        r_rows.append([
            Paragraph(f"<b>{j['id']}</b>", styles["cell"]),
            Paragraph(f"<b>{j['match_score']}</b>", styles["cell"]),
            Paragraph(f"<b>{_esc(j['title'][:52])}</b><br/>{_esc(j['company'][:35])}", styles["cell"]),
            Paragraph(f"{_esc(j['location_fit'])}<br/>{_esc(j['location'][:28])}", styles["cell"]),
            Paragraph(_esc(", ".join(j.get("matched_skills") or [])[:48]), styles["cell"]),
            Paragraph(_esc(j["source"][:22]), styles["cell"]),
        ])
    r_tbl = Table(r_rows, colWidths=[14 * mm, 12 * mm, 56 * mm, 38 * mm, 38 * mm, 24 * mm], repeatRows=1)
    r_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), blue),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, 0), 7.8),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, light]),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#cbd5e1")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 3.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
    ]))
    story.append(r_tbl)
    story.append(Spacer(1, 5 * mm))

    # Freelance Jobs Table
    story.append(Paragraph(f"PART 2: FREELANCE & CONTRACT GIGS ({len(frl_jobs)} Live + {len(channels)} Top Pipelines)", styles["h1"]))
    story.append(HRFlowable(width="100%", thickness=1, color=green, spaceAfter=3))
    if frl_jobs:
        f_rows = [["ID", "Score", "Contract Role & Client", "Type & Location", "Matched Skills", "Source"]]
        for f in frl_jobs[:10]:
            f_rows.append([
                Paragraph(f"<b>{f['id']}</b>", styles["cell"]),
                Paragraph(f"<b>{f['match_score']}</b>", styles["cell"]),
                Paragraph(f"<b>{_esc(f['title'][:52])}</b><br/>{_esc(f['company'][:35])}", styles["cell"]),
                Paragraph(f"{_esc(f['job_type'][:22])}<br/>{_esc(f['location'][:25])}", styles["cell"]),
                Paragraph(_esc(", ".join(f.get("matched_skills") or [])[:45]), styles["cell"]),
                Paragraph(_esc(f["source"][:22]), styles["cell"]),
            ])
        f_tbl = Table(f_rows, colWidths=[14 * mm, 12 * mm, 56 * mm, 38 * mm, 38 * mm, 24 * mm], repeatRows=1)
        f_tbl.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), green),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, 0), 7.8),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, light]),
            ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#cbd5e1")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 3.5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
        ]))
        story.append(f_tbl)
        story.append(Spacer(1, 4 * mm))

    # Freelance Platforms Table
    p_rows = [["Platform", "Target Rate", "Ashok's Winning Pitch Strategy"]]
    for ch in channels:
        p_rows.append([
            Paragraph(f"<b>{_esc(ch['platform'])}</b>", styles["cell"]),
            Paragraph(_esc(ch["typical_rate"]), styles["cell"]),
            Paragraph(_esc(ch["action_tip"]), styles["cell"]),
        ])
    p_tbl = Table(p_rows, colWidths=[46 * mm, 44 * mm, 92 * mm], repeatRows=1)
    p_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), navy),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, 0), 7.8),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, light]),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#cbd5e1")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 3.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
    ]))
    story.append(p_tbl)
    story.append(Spacer(1, 4 * mm))
    story.append(Paragraph("Full clickable apply links are saved in Morning_Job_And_Freelance_Briefing.md and RUDRA's Job Hunter tool.", styles["small"]))

    doc.build(story)
    return str(BRIEFING_MD_PATH.resolve()), str(BRIEFING_PDF_PATH.resolve())
