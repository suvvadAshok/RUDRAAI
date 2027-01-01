"""Interview Prep Coach, Capability Analyzer & Freelance Outreach Templates."""
from __future__ import annotations

from job_search_tool.prep.coach import analyze_candidate_readiness, build_interview_prep_kit
from job_search_tool.prep.templates import generate_cover_note, generate_freelance_proposal

__all__ = [
    "analyze_candidate_readiness",
    "build_interview_prep_kit",
    "generate_cover_note",
    "generate_freelance_proposal",
]
