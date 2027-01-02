"""FastAPI v1 Router for RUDRA Job Search & Career Acceleration Suite."""
from __future__ import annotations

import sys
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

REPO_ROOT = Path(__file__).resolve().parents[4]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

router = APIRouter(prefix="/job-hunter", tags=["Job Search & Resume Studio (Remote Full-Stack & Freelance)"])


class TailorResumeRequest(BaseModel):
    company: str
    role: str
    required_skills: list[str] = []


class PrepRequest(BaseModel):
    job_id: str = ""
    company: str = ""
    role: str = ""
    required_skills: list[str] = []
    is_freelance: bool = False


@router.get("/profile")
def get_master_profile():
    from job_search_tool.profile import load_profile

    return load_profile()


@router.get("/scout")
def scout_jobs(refresh: bool = False, top_remote: int = 20, top_freelance: int = 15):
    from job_search_tool.scout.briefing import load_cached_results, run_live_job_and_freelance_scout

    if refresh:
        return run_live_job_and_freelance_scout(top_remote=top_remote, top_freelance=top_freelance)
    cached = load_cached_results()
    if not cached.get("remote", {}).get("jobs"):
        return run_live_job_and_freelance_scout(top_remote=top_remote, top_freelance=top_freelance)
    return cached


@router.post("/resume/build")
def build_resumes():
    from job_search_tool.resume.builder import build_all_resumes

    return build_all_resumes()


@router.post("/resume/tailor")
def tailor_resume(payload: TailorResumeRequest):
    from job_search_tool.resume.builder import tailor_resume_for_job

    return tailor_resume_for_job(
        role=payload.role,
        company=payload.company,
        required_skills=payload.required_skills,
    )


@router.get("/download/{doc_name}")
def download_job_document(doc_name: str):
    from job_search_tool import OUTPUT_DIR

    mapping = {
        "fullstack_resume": OUTPUT_DIR / "Ashok_Kumar_Suvvada_FullStack_Resume.pdf",
        "freelance_resume": OUTPUT_DIR / "Ashok_Kumar_Suvvada_Freelance_Resume.pdf",
        "morning_briefing": OUTPUT_DIR / "Morning_Job_And_Freelance_Briefing.pdf",
    }
    target = mapping.get(doc_name.lower())
    if not target or not target.exists():
        raise HTTPException(status_code=404, detail="Requested career PDF not found.")
    return FileResponse(str(target), media_type="application/pdf", filename=target.name)


@router.post("/prep")
def generate_prep(payload: PrepRequest):
    from job_search_tool.prep.coach import build_interview_prep_kit

    return build_interview_prep_kit(**payload.model_dump())


@router.get("/analyze-me")
def analyze_candidate():
    from job_search_tool.prep.coach import analyze_candidate_readiness

    return analyze_candidate_readiness()
