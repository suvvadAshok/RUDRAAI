"""Ashok Kumar Suvvada's Verified Full-Stack Software Engineer Master Profile.

100% factual & verified from Ashok's resume, Advait Labs / Technoidentity work, and real GitHub repositories:
- Advait Labs: TrialNest / Decentrialz, ReplySpark, Google Sheets Lead Integration, Web Search & SEO
- Technoidentity: TIoS internal platform, Document Q&A Chatbot
- Personal Full-Stack & AI Projects (GitHub: github.com/suvvadAshok):
  * Vidora (Next.js 15 + NestJS 11 + BullMQ + Redis + Prisma + PostgreSQL/pgvector monorepo)
  * Webora (Next.js 16 + Playwright + Gemini/OpenAI + Edge-TTS + FFmpeg automated demo video studio)
  * RUDRA AI (Python/FastAPI + SQLite/ChromaDB + Multi-LLM Router + WebSockets + Agent Tools)
  * AdManager (Next.js 16 + Prisma + NextAuth + RBAC + AES-256-GCM + Gemini/OpenAI/Anthropic)
  * MakeACall Studio & MCP Server (TypeScript + Express 5 + WebSockets + MCP SDK + Exotel Voice)
"""
from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import Any

from job_search_tool import DATA_DIR

PROFILE_PATH = DATA_DIR / "master_profile.json"

DEFAULT_MASTER_PROFILE: dict[str, Any] = {
    "full_name": "Ashok Kumar Suvvada",
    "headline": "Full-Stack Software Engineer | Next.js • React • TypeScript • Node.js / NestJS • Python (FastAPI) • AWS • AI Systems",
    "freelance_headline": "Full-Stack & AI Product Engineer | Next.js • TypeScript • Node.js / NestJS • Python (FastAPI) • SaaS MVPs & Automation",
    "location": "Hyderabad, India (Remote Worldwide / Flexible Timezone Overlap)",
    "phone": "+91 6305749515",
    "email": "suvvadashok@gmail.com",
    "linkedin": "linkedin.com/in/suvvadashok",
    "github": "github.com/suvvadAshok",
    "portfolio": "suvvada.com",
    "years_experience": "3+ years",
    "work_mode": "remote",
    "target_roles": [
        "Full-Stack Software Engineer",
        "Full Stack Developer",
        "Software Engineer (Mid-Level / SDE-2)",
        "Next.js / React + Node.js Engineer",
        "Product Engineer (TypeScript & Python)",
        "Freelance Full-Stack / SaaS MVP Developer",
    ],
    "preferred_locations": ["remote", "worldwide", "anywhere", "global", "apac", "india", "async"],
    "summary_fullstack": (
        "Full-Stack Software Engineer with 3+ years of experience building and shipping production web applications, "
        "scalable APIs, and AI-powered products using React, Next.js (App Router, SSR/ISR), TypeScript, Node.js "
        "(Express, NestJS), and Python (FastAPI). Hands-on across the complete stack—from responsive UI engineering "
        "and REST/WebSocket APIs to background queues (BullMQ/Redis), relational & vector databases (PostgreSQL, "
        "pgvector, Prisma, SQLite, ChromaDB), and AWS cloud services (Amplify, Lambda, EC2, OpenSearch)."
    ),
    "summary_freelance": (
        "Independent Full-Stack & AI Product Engineer with 3+ years of production experience shipping end-to-end "
        "SaaS web apps, AI workflows, and automated developer tools. Specialized in rapid MVP delivery combining "
        "Next.js/React/TypeScript frontends with Node.js/NestJS/Prisma or Python/FastAPI backends, Playwright/FFmpeg "
        "automation, LLM integrations, and AWS/Vercel deployment."
    ),
    "skills_grouped": {
        "Frontend & UI": [
            "React.js (18/19)", "Next.js (App Router, SSR, ISR)", "TypeScript", "JavaScript (ES6+)",
            "HTML5", "CSS3", "Tailwind CSS", "Material UI", "Framer Motion", "Zustand",
        ],
        "Backend & APIs": [
            "Node.js", "NestJS", "Express.js", "Python", "FastAPI", "REST APIs", "WebSockets",
            "BullMQ / Redis Queues", "Model Context Protocol (MCP)", "JWT / NextAuth", "RBAC",
        ],
        "Databases & Search": [
            "PostgreSQL", "pgvector", "Prisma ORM", "SQLite", "Amazon OpenSearch", "ChromaDB", "SQL", "Sanity CMS",
        ],
        "AI, Automation & Media": [
            "OpenAI / Gemini / Claude APIs", "Ollama (Local LLMs)", "AI Agents & Tool Calling",
            "Playwright Automation", "FFmpeg Video Pipeline", "Edge-TTS / Voice AI",
        ],
        "Cloud, SEO & Testing": [
            "AWS (Amplify, Lambda, EC2, OpenSearch)", "Docker", "Vercel", "Technical SEO (Sitemaps, Metadata)",
            "Jest", "Vitest", "Pytest", "Git", "GitHub / GitLab", "Jira",
        ],
    },
    "flat_skills": [
        "react", "next.js", "nextjs", "typescript", "javascript", "node.js", "nodejs", "nestjs", "express",
        "python", "fastapi", "postgresql", "postgres", "pgvector", "sql", "sqlite", "prisma", "redis", "bullmq",
        "aws", "aws lambda", "aws amplify", "ec2", "opensearch", "tailwind", "tailwind css",
        "rest api", "websockets", "mcp", "ai", "llm", "openai", "gemini", "claude", "playwright", "ffmpeg",
        "docker", "jest", "vitest", "git", "seo", "ssr", "isr", "full stack", "fullstack",
        "frontend", "backend", "saas", "material ui", "zustand", "sanity", "chromadb",
    ],
    "experience": [
        {
            "role": "Software Developer (Full-Stack & Web Platform)",
            "company": "Advait Labs",
            "location": "Hyderabad, India / Remote",
            "period": "March 2024 - Present",
            "bullets": [
                "Build and ship full-stack production web applications using React, Next.js (App Router), TypeScript, Node.js, and Python across client and internal products.",
                "TrialNest / Decentrialz: Engineered clinical-trial search, condition navigation, ISR/SSR SEO architecture, and ClinicalTrials.gov API v2 integrations over ~500,000 AWS OpenSearch documents & PostgreSQL workflows.",
                "ReplySpark: Built full-stack workflows in Next.js and PostgreSQL to automatically generate and publish contextual replies to Google Business Profile customer reviews and comments.",
                "Implemented Google Sheets API lead-capture pipelines, AWS-hosted backend components (Amplify, Lambda, EC2), Jest test suites, and reusable Figma-to-code component libraries.",
            ],
        },
        {
            "role": "Software Developer Trainee (Web & Frontend)",
            "company": "Technoidentity",
            "location": "Hyderabad, India",
            "period": "March 2023 - February 2024",
            "bullets": [
                "Developed modules for TIoS, an internal records management web platform using TypeScript, React, Material UI, Tailwind CSS, and Jest.",
                "Built a document-grounded AI Q&A Chatbot in Next.js, TypeScript, and Tailwind CSS for querying uploaded company documents.",
            ],
        },
    ],
    "projects": [
        {
            "name": "Vidora — AI Video Learning Companion (Personal Project)",
            "stack": "Next.js 15, React 19, NestJS 11, TypeScript, BullMQ, Redis, Prisma, PostgreSQL + pgvector, Zod, Docker",
            "type": "github.com/suvvadAshok/vidora",
            "bullets": [
                "Architected a pnpm monorepo modular monolith with NestJS API, BullMQ async ingestion workers, SSRF-safe URL validation, and PostgreSQL/pgvector hybrid search for timestamp-cited video Q&A & summaries.",
            ],
        },
        {
            "name": "Webora — Automated Product Demo Video Studio (Personal Project)",
            "stack": "Next.js 16, React 19, TypeScript, Playwright, Gemini / OpenAI API, Edge-TTS, FFmpeg, Tailwind CSS v4",
            "type": "github.com/suvvadAshok/webora",
            "bullets": [
                "Built an end-to-end automated pipeline that inspects live websites via Playwright Chromium, generates 6-scene storyboards, records 1080p walkthroughs, synthesizes Edge-TTS voiceovers/.srt captions, and renders 16:9 & 9:16 H.264 MP4s via FFmpeg.",
            ],
        },
        {
            "name": "RUDRA AI — Multi-Device Personal AI Assistant & Agent OS",
            "stack": "Python, FastAPI, SQLite, ChromaDB, WebSockets, Ollama + Cloud LLM Router, Telegram & Android Bridge",
            "type": "github.com/suvvadAshok/RUDRAAI",
            "bullets": [
                "Engineered a policy-gated FastAPI agent runtime with durable async job execution, encrypted credential vault, hybrid SQLite/ChromaDB memory, and live Stock Analysis & Job Scouting modules.",
            ],
        },
        {
            "name": "AdManager & MakeACall MCP — AI SaaS & Voice Agent Server",
            "stack": "Next.js 16, Prisma, NextAuth v5, AES-256-GCM, Express 5, MCP SDK, WebSockets, SQLite, Vitest",
            "type": "github.com/suvvadAshok/makeacall-mcp",
            "bullets": [
                "Built AdManager (multi-tenant AI Google Ads studio with RBAC & encrypted API vault) and MakeACall MCP (dual-transport stdio/HTTP TypeScript MCP server for AI voice calls & automated reminders).",
            ],
        },
    ],
    "education": [
        {
            "degree": "Bachelor of Technology (B.Tech) in Mechanical Engineering",
            "institution": "Yogi Vemana University (YSR Engineering College)",
            "year": "2018 - 2022",
            "details": "CGPA: 7.52 | Java 5-Star Gold & SQL Silver (HackerRank)",
        }
    ],
    "verified_highlights": [
        "3+ years shipping full-stack production apps with React, Next.js, TypeScript, Node.js/NestJS, Python (FastAPI), PostgreSQL, and AWS.",
        "Advait Labs production delivery: TrialNest (~500k AWS OpenSearch docs, Next.js SSR/ISR) and ReplySpark (Next.js + PostgreSQL Google Business Profile automated review-reply platform).",
        "Built end-to-end full-stack & AI systems: Vidora (NestJS/BullMQ/pgvector), Webora (Playwright/FFmpeg), RUDRA AI (FastAPI), AdManager, and MakeACall MCP.",
    ],
}


def load_profile(path: Path = PROFILE_PATH) -> dict[str, Any]:
    if path.exists():
        try:
            saved = json.loads(path.read_text(encoding="utf-8"))
            merged = deepcopy(DEFAULT_MASTER_PROFILE)
            merged.update(saved)
            return merged
        except Exception:
            pass
    save_profile(DEFAULT_MASTER_PROFILE, path=path)
    return deepcopy(DEFAULT_MASTER_PROFILE)


def save_profile(profile: dict[str, Any], path: Path = PROFILE_PATH) -> dict[str, Any]:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(profile, indent=2), encoding="utf-8")
    return profile


def update_profile_fields(updates: dict[str, Any], path: Path = PROFILE_PATH) -> dict[str, Any]:
    prof = load_profile(path=path)
    for k, v in updates.items():
        if v is not None:
            prof[k] = v
    return save_profile(prof, path=path)
