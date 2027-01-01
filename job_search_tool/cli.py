"""Standalone CLI for RUDRA Job Search & Career Acceleration Suite."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from job_search_tool.prep.coach import analyze_candidate_readiness, build_interview_prep_kit  # noqa: E402
from job_search_tool.resume.builder import build_all_resumes, tailor_resume_for_job  # noqa: E402
from job_search_tool.scout.briefing import run_live_job_and_freelance_scout  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="RUDRA Job Search & Resume Suite (Full-Stack Remote & Freelance)")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("resume", help="Build both Full-Stack Remote and Freelance ATS Resume PDFs + Markdown")

    p_tailor = sub.add_parser("tailor", help="Tailor resume PDF for a specific role & company")
    p_tailor.add_argument("--company", required=True)
    p_tailor.add_argument("--role", required=True)
    p_tailor.add_argument("--skills", nargs="*", default=[])

    p_scout = sub.add_parser("scout", help="Surf live internet feeds for Remote Full-Stack Jobs & Freelancing separately")
    p_scout.add_argument("--top-remote", type=int, default=20)
    p_scout.add_argument("--top-freelance", type=int, default=15)

    p_prep = sub.add_parser("prep", help="Generate Interview Prep Kit & Cover Note / Proposal for a job ID")
    p_prep.add_argument("--job-id", default="")
    p_prep.add_argument("--company", default="")
    p_prep.add_argument("--role", default="")
    p_prep.add_argument("--freelance", action="store_true")

    sub.add_parser("analyze-me", help="Analyze Ashok's full-stack strengths, differentiators & interview prep gaps")

    args = parser.parse_args()

    if args.cmd == "resume":
        res = build_all_resumes()
        for k, v in res.items():
            print(f"{k}: {v}")
    elif args.cmd == "tailor":
        res = tailor_resume_for_job(role=args.role, company=args.company, required_skills=args.skills)
        print(res["display_text"])
    elif args.cmd == "scout":
        res = run_live_job_and_freelance_scout(top_remote=args.top_remote, top_freelance=args.top_freelance)
        print(f"Updated: {res['updated_at']}")
        print(f"Sources: {res['source_counts']}")
        print(f"Remote Full-Stack Matches: {res['remote_count']}")
        print(f"Live Freelance/Contract Gigs: {res['freelance_live_count']} (+ {res['freelance_channels_count']} curated channels)")
        print(f"Morning Briefing MD:  {res['briefing_md']}")
        print(f"Morning Briefing PDF: {res['briefing_pdf']}")
    elif args.cmd == "prep":
        res = build_interview_prep_kit(job_id=args.job_id, company=args.company, role=args.role, is_freelance=args.freelance)
        print(res["display_text"])
    elif args.cmd == "analyze-me":
        print(analyze_candidate_readiness()["display_text"])


if __name__ == "__main__":
    main()
