"""Job Search Agent Connector — Verified Career Profile, Permitted Feeds, Explainable Matcher & Tracker (Phase 7 — Order #7).

Strict Blueprint Section 9.2 / Phase 5 guarantees:
- NEVER fabricates resume skills, years of experience, or claims not in the user's verified career profile.
- Uses ONLY permitted public APIs/feeds or user-provided alerts (no scraping protected portals or bypassing anti-bot controls).
- Stores source URL & date found, deduplicates listings, and flags suspicious/scam postings.
- Exposes explainable scoring factors (matched skills, missing skills, role/location fit) instead of opaque numbers.
- Application submission (`T3`) requires explicit fresh human approval showing exact employer, role, and verified facts.
"""
from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timezone
from typing import Any

import httpx

from app.capabilities.catalog import capability_catalog
from app.capabilities.schemas import (
    CapabilityEffect,
    CapabilityExecutionMode,
    CapabilityKind,
    CapabilityManifest,
    CapabilityRiskTier,
    CapabilitySource,
    CapabilityStatus,
    ToolResult,
    TrustState,
)
from app.db.models.capability import CareerProfileRecord, JobApplicationRecord
from app.db.session import SessionLocal
from app.workers.execution_broker import WorkerJobEnvelope, execution_broker

_SCAM_SIGNALS: list[tuple[str, re.Pattern[str]]] = [
    ("upfront_fee", re.compile(r"\b(registration\s+fee|security\s+deposit|pay\s+upfront|training\s+fee)\b", re.IGNORECASE)),
    ("bank_or_otp", re.compile(r"\b(share\s+otp|bank\s+pin|send\s+money|crypto\s+deposit)\b", re.IGNORECASE)),
    ("unrealistic_claim", re.compile(r"\b(earn\s+\$?10000\s+daily|no\s+interview\s+guaranteed\s+job|whatsapp\s+only\s+hiring)\b", re.IGNORECASE)),
]

JOB_CAPABILITY_SPECS: list[dict[str, Any]] = [
    {
        "id": "jobs.search_permitted_feeds",
        "name": "Job Search Permitted Feeds",
        "description": "Searches permitted public job feeds or user alerts, deduplicates, checks scam signals, and scores against verified profile (T0).",
        "risk_tier": CapabilityRiskTier.T0,
        "effects": [CapabilityEffect.READ],
        "scopes": ["jobs:read"],
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "maxLength": 160},
                "profile_id": {"type": "string"},
                "limit": {"type": "integer"},
                "listings_override": {"type": "array"},
            },
        },
        "triggers": ["find jobs", "search jobs", "job matches"],
    },
    {
        "id": "jobs.draft_application",
        "name": "Job Application Draft (Verified Facts Only)",
        "description": "Generates a tailored cover note grounded strictly in verified career profile facts and saves it to the tracker (T1).",
        "risk_tier": CapabilityRiskTier.T1,
        "effects": [CapabilityEffect.WRITE],
        "scopes": ["jobs:draft"],
        "input_schema": {
            "type": "object",
            "properties": {
                "profile_id": {"type": "string"},
                "company": {"type": "string"},
                "role": {"type": "string"},
                "location": {"type": "string"},
                "source_url": {"type": "string"},
                "required_skills": {"type": "array"},
            },
            "required": ["company", "role"],
        },
        "triggers": ["draft job application", "tailor cover letter"],
    },
    {
        "id": "jobs.record_submission",
        "name": "Job Submit / Record Application",
        "description": "Records/submits a job application ONLY after explicit T3 human approval of employer, role, and verified draft.",
        "risk_tier": CapabilityRiskTier.T3,
        "effects": [CapabilityEffect.SEND],
        "scopes": ["jobs:apply"],
        "input_schema": {
            "type": "object",
            "properties": {
                "application_id": {"type": "string"},
                "company": {"type": "string"},
                "role": {"type": "string"},
                "follow_up_date": {"type": "string"},
            },
            "required": ["application_id", "company", "role"],
        },
        "triggers": ["submit job application", "apply to job"],
    },
]


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def detect_scam_signals(title: str, company: str, description: str, source_url: str) -> list[str]:
    flags: list[str] = []
    blob = f"{title} {company} {description}"
    for label, pat in _SCAM_SIGNALS:
        if pat.search(blob):
            flags.append(label)
    if not (company or "").strip():
        flags.append("missing_company")
    if not (source_url or "").strip().startswith(("https://", "http://")):
        flags.append("missing_source_url")
    return flags


def score_job_against_profile(profile: dict[str, Any], job: dict[str, Any]) -> dict[str, Any]:
    """Explainable match scorer exposing exact matched/missing skills and factors (no opaque score)."""
    user_skills = {s.strip().lower() for s in (profile.get("skills") or []) if s and s.strip()}
    target_roles = [r.strip().lower() for r in (profile.get("target_roles") or []) if r and r.strip()]
    pref_locs = [loc.strip().lower() for loc in (profile.get("preferred_locations") or []) if loc and loc.strip()]
    pref_mode = str(profile.get("work_mode") or "remote").strip().lower()

    title = str(job.get("title") or "")
    desc = str(job.get("description") or "")
    loc = str(job.get("location") or "")
    req_skills = [str(s).strip().lower() for s in (job.get("required_skills") or []) if str(s).strip()]

    haystack = f"{title} {desc}".lower()
    if req_skills:
        matched = sorted(s for s in req_skills if s in user_skills)
        missing = sorted(s for s in req_skills if s not in user_skills)
        skill_ratio = len(matched) / max(1, len(req_skills))
    else:
        matched = sorted(s for s in user_skills if re.search(rf"\b{re.escape(s)}\b", haystack))
        missing = []
        skill_ratio = min(1.0, len(matched) / max(1, min(4, len(user_skills) or 1)))

    skill_pts = round(skill_ratio * 55)
    role_hit = any(r in title.lower() for r in target_roles) if target_roles else False
    role_pts = 25 if role_hit else 8
    loc_low = f"{loc} {job.get('work_mode', '')}".lower()
    loc_hit = (pref_mode in loc_low) or any(p in loc_low for p in pref_locs)
    loc_pts = 20 if loc_hit else 6

    scam_flags = detect_scam_signals(title, str(job.get("company") or ""), desc, str(job.get("source_url") or ""))
    penalty = 40 if scam_flags else 0
    total = max(0, min(100, skill_pts + role_pts + loc_pts - penalty))

    return {
        "score": total,
        "factors": {
            "skill_points": skill_pts,
            "role_points": role_pts,
            "location_points": loc_pts,
            "scam_penalty": penalty,
        },
        "matched_skills": matched,
        "missing_skills": missing,
        "role_match": role_hit,
        "location_match": loc_hit,
        "scam_flags": scam_flags,
        "suspicious": len(scam_flags) > 0,
    }


class JobSearchAgentAdapter:
    """Manages verified career profile, permitted job search, explainable scoring, and approval-gated tracking."""

    def upsert_career_profile(
        self,
        *,
        profile_id: str = "default",
        full_name: str,
        headline: str = "",
        years_experience: str = "",
        skills: list[str] | None = None,
        target_roles: list[str] | None = None,
        preferred_locations: list[str] | None = None,
        work_mode: str = "remote",
        verified_highlights: list[str] | None = None,
    ) -> dict[str, Any]:
        pid = (profile_id or "default").strip().lower()
        clean_skills = sorted({s.strip() for s in (skills or []) if s and s.strip()})
        clean_roles = [r.strip() for r in (target_roles or []) if r and r.strip()]
        clean_locs = [loc.strip() for loc in (preferred_locations or []) if loc and loc.strip()]
        clean_hl = [h.strip() for h in (verified_highlights or []) if h and h.strip()][:10]

        with SessionLocal() as db:
            rec = db.get(CareerProfileRecord, pid)
            if rec is None:
                rec = CareerProfileRecord(
                    profile_id=pid,
                    full_name=full_name.strip(),
                    headline=headline.strip()[:240],
                    years_experience=years_experience.strip()[:32],
                    skills_json=json.dumps(clean_skills),
                    target_roles_json=json.dumps(clean_roles),
                    preferred_locations_json=json.dumps(clean_locs),
                    work_mode=work_mode.strip().lower(),
                    verified_highlights_json=json.dumps(clean_hl),
                )
                db.add(rec)
            else:
                rec.full_name = full_name.strip()
                rec.headline = headline.strip()[:240]
                rec.years_experience = years_experience.strip()[:32]
                rec.skills_json = json.dumps(clean_skills)
                rec.target_roles_json = json.dumps(clean_roles)
                rec.preferred_locations_json = json.dumps(clean_locs)
                rec.work_mode = work_mode.strip().lower()
                rec.verified_highlights_json = json.dumps(clean_hl)
                rec.updated_at = _utcnow()
            db.commit()
            db.refresh(rec)
            return self._profile_to_dict(rec)

    @staticmethod
    def _profile_to_dict(rec: CareerProfileRecord) -> dict[str, Any]:
        return {
            "profile_id": rec.profile_id,
            "full_name": rec.full_name,
            "headline": rec.headline,
            "years_experience": rec.years_experience,
            "skills": json.loads(rec.skills_json or "[]"),
            "target_roles": json.loads(rec.target_roles_json or "[]"),
            "preferred_locations": json.loads(rec.preferred_locations_json or "[]"),
            "work_mode": rec.work_mode,
            "verified_highlights": json.loads(rec.verified_highlights_json or "[]"),
            "updated_at": rec.updated_at.isoformat(),
        }

    def get_career_profile(self, profile_id: str = "default") -> dict[str, Any] | None:
        with SessionLocal() as db:
            rec = db.get(CareerProfileRecord, (profile_id or "default").strip().lower())
            return self._profile_to_dict(rec) if rec else None

    def list_applications(self, profile_id: str = "default", limit: int = 30) -> list[dict[str, Any]]:
        with SessionLocal() as db:
            rows = (
                db.query(JobApplicationRecord)
                .filter(JobApplicationRecord.profile_id == (profile_id or "default").strip().lower())
                .order_by(JobApplicationRecord.updated_at.desc())
                .limit(max(1, min(limit, 100)))
                .all()
            )
            return [self._app_to_dict(r) for r in rows]

    @staticmethod
    def _app_to_dict(rec: JobApplicationRecord) -> dict[str, Any]:
        return {
            "application_id": rec.id,
            "profile_id": rec.profile_id,
            "company": rec.company,
            "role": rec.role,
            "location": rec.location,
            "source": rec.source,
            "source_url": rec.source_url,
            "date_found": rec.date_found,
            "match_score": rec.match_score,
            "match_explanation": json.loads(rec.match_explanation_json or "{}"),
            "draft_cover_note": rec.draft_cover_note,
            "status": rec.status,
            "approval_id": rec.approval_id,
            "follow_up_date": rec.follow_up_date,
            "updated_at": rec.updated_at.isoformat(),
        }

    def _fetch_remotive_public_feed(self, query: str, limit: int) -> list[dict[str, Any]]:
        """Fetches permitted public Remotive JSON job feed (no scraping, no login bypass)."""
        r = httpx.get(
            "https://remotive.com/api/remote-jobs",
            params={"search": query, "limit": limit},
            headers={"User-Agent": "RudraJobScout/1.0"},
            timeout=10.0,
        )
        r.raise_for_status()
        raw = r.json().get("jobs") or []
        today = _utcnow().strftime("%Y-%m-%d")
        return [
            {
                "title": str(j.get("title") or ""),
                "company": str(j.get("company_name") or ""),
                "location": str(j.get("candidate_required_location") or "Remote"),
                "work_mode": "remote",
                "source": "remotive_public_api",
                "source_url": str(j.get("url") or ""),
                "date_found": str(j.get("publication_date") or today)[:10],
                "description": re.sub(r"<[^>]+>", " ", str(j.get("description") or ""))[:1500],
                "required_skills": list(j.get("tags") or [])[:10],
            }
            for j in raw[:limit]
        ]

    def dispatch(self, capability_id: str, arguments: dict[str, Any], envelope: WorkerJobEnvelope) -> dict[str, Any]:
        pid = str(arguments.get("profile_id") or "default").strip().lower()
        profile = self.get_career_profile(pid) or {
            "profile_id": pid,
            "full_name": "Candidate",
            "headline": "",
            "years_experience": "",
            "skills": [],
            "target_roles": [],
            "preferred_locations": [],
            "work_mode": "remote",
            "verified_highlights": [],
        }

        if capability_id == "jobs.search_permitted_feeds":
            query = str(arguments.get("query") or "python").strip()[:160]
            limit = max(1, min(int(arguments.get("limit") or 10), 25))
            override = arguments.get("listings_override")
            raw_listings = list(override) if isinstance(override, list) else self._fetch_remotive_public_feed(query, limit)

            seen_keys: set[tuple[str, str]] = set()
            ranked: list[dict[str, Any]] = []
            duplicates_removed = 0
            for item in raw_listings:
                company = str(item.get("company") or "").strip()
                title = str(item.get("title") or "").strip()
                dedup_key = (company.lower(), title.lower())
                if dedup_key in seen_keys:
                    duplicates_removed += 1
                    continue
                seen_keys.add(dedup_key)
                explanation = score_job_against_profile(profile, item)
                ranked.append(
                    {
                        "title": title,
                        "company": company,
                        "location": str(item.get("location") or ""),
                        "work_mode": str(item.get("work_mode") or ""),
                        "source": str(item.get("source") or "permitted_feed"),
                        "source_url": str(item.get("source_url") or ""),
                        "date_found": str(item.get("date_found") or _utcnow().strftime("%Y-%m-%d")),
                        "match_score": explanation["score"],
                        "explanation": explanation,
                    }
                )
            ranked.sort(key=lambda x: (-int(x["match_score"]), x["company"]))
            return {
                "query": query,
                "profile_id": pid,
                "duplicates_removed": duplicates_removed,
                "count": len(ranked[:limit]),
                "matches": ranked[:limit],
            }

        if capability_id == "jobs.draft_application":
            company = str(arguments["company"]).strip()[:160]
            role = str(arguments["role"]).strip()[:200]
            location = str(arguments.get("location") or "").strip()[:140]
            source_url = str(arguments.get("source_url") or "").strip()
            req_skills = [str(s).strip() for s in (arguments.get("required_skills") or []) if str(s).strip()]

            explanation = score_job_against_profile(
                profile,
                {"title": role, "company": company, "location": location, "source_url": source_url, "required_skills": req_skills},
            )
            verified_matched = explanation["matched_skills"]
            verified_highlights = profile.get("verified_highlights") or []
            exp_phrase = f" with {profile['years_experience']} of verified experience" if profile.get("years_experience") else ""
            skills_line = (
                f"Verified matching skills: {', '.join(verified_matched)}."
                if verified_matched
                else f"Verified skills: {', '.join(profile.get('skills') or ['see attached resume'])}."
            )
            hl_lines = "\n".join(f"- {h}" for h in verified_highlights[:3])
            draft = (
                f"Dear {company} Hiring Team,\n\n"
                f"I am writing to express my interest in the {role} position. "
                f"I am {profile['full_name']}{exp_phrase}.\n\n"
                f"{skills_line}\n"
                + (f"\nVerified Highlights:\n{hl_lines}\n" if hl_lines else "")
                + "\nBest regards,\n"
                f"{profile['full_name']}"
            )

            app_id = f"jobapp_{uuid.uuid4().hex[:10]}"
            with SessionLocal() as db:
                rec = JobApplicationRecord(
                    id=app_id,
                    profile_id=pid,
                    company=company,
                    role=role,
                    location=location,
                    source="permitted_feed",
                    source_url=source_url,
                    date_found=_utcnow().strftime("%Y-%m-%d"),
                    match_score=int(explanation["score"]),
                    match_explanation_json=json.dumps(explanation),
                    draft_cover_note=draft,
                    status="drafted",
                )
                db.add(rec)
                db.commit()
                db.refresh(rec)
                return self._app_to_dict(rec)

        if capability_id == "jobs.record_submission":
            app_id = str(arguments["application_id"]).strip()
            follow_up = str(arguments.get("follow_up_date") or "").strip() or None
            with SessionLocal() as db:
                rec = db.get(JobApplicationRecord, app_id)
                if rec is None:
                    raise KeyError(f"Job application '{app_id}' not found.")
                if rec.company.lower() != str(arguments["company"]).strip().lower() or rec.role.lower() != str(arguments["role"]).strip().lower():
                    raise PermissionError("Application employer/role mismatch; submission aborted.")
                rec.status = "submitted"
                rec.approval_id = envelope.approval_id
                rec.follow_up_date = follow_up
                rec.updated_at = _utcnow()
                db.commit()
                db.refresh(rec)
                out = self._app_to_dict(rec)
                out["provider_object_id"] = rec.id
                return out

        raise KeyError(f"Unsupported Job Search capability '{capability_id}'.")

    def invoke(
        self,
        capability_id: str,
        arguments: dict[str, Any],
        *,
        account_id: str = "default",
        approval_id: str | None = None,
        actor: str = "api",
    ) -> ToolResult:
        spec = next((s for s in JOB_CAPABILITY_SPECS if s["id"] == capability_id), None)
        scopes = list(spec["scopes"]) if spec else ["jobs:read"]
        return execution_broker.invoke(
            WorkerJobEnvelope(
                capability_id=capability_id,
                arguments=arguments,
                actor=actor,
                account_id=account_id,
                granted_scopes=scopes,
                approval_id=approval_id,
            )
        )


job_search_adapter = JobSearchAgentAdapter()


def register_job_search_capabilities(*, caller_id: str = "system") -> list[CapabilityManifest]:
    out: list[CapabilityManifest] = []
    for spec in JOB_CAPABILITY_SPECS:
        cid = str(spec["id"])
        mf = CapabilityManifest(
            id=cid,
            kind=CapabilityKind.API_ADAPTER,
            name=str(spec["name"]),
            description=str(spec["description"]),
            version="1.0.0",
            source=CapabilitySource(type="builtin", url="https://remotive.com/api/remote-jobs", license="MIT"),
            input_schema=dict(spec["input_schema"]),
            effects=list(spec["effects"]),
            required_scopes=list(spec["scopes"]),
            risk_tier=spec["risk_tier"],
            execution_mode=CapabilityExecutionMode.HTTP,
            status=CapabilityStatus.ENABLED,
            trust_state=TrustState.APPROVED,
            triggers=list(spec["triggers"]),
            metadata={"provider": "jobs"},
        )
        capability_catalog.register(mf, overwrite=True, caller_id=caller_id)

        def _make_handler(cap_id: str):
            return lambda args, env: job_search_adapter.dispatch(cap_id, args, env)

        execution_broker.register_handler(cid, _make_handler(cid))
        out.append(mf)
    return out
