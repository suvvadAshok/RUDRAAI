"""High-Converting Cover Note & Freelance Proposal Templates Grounded Strictly in Verified Projects."""
from __future__ import annotations

from typing import Any

from job_search_tool.profile import load_profile


def generate_cover_note(
    *,
    company: str,
    role: str,
    matched_skills: list[str] | None = None,
) -> str:
    prof = load_profile()
    skills_str = ", ".join(matched_skills[:6]) if matched_skills else "Next.js, React, TypeScript, Node.js, Python (FastAPI), and AWS"
    return (
        f"Hi {company} Hiring Team,\n\n"
        f"I am applying for the {role} role. Over the past 3+ years I have built and shipped full-stack production "
        f"web platforms and AI systems using {skills_str}.\n\n"
        "A few concrete highlights from my recent work:\n"
        "• TrialNest (Advait Labs): Full-stack clinical trial discovery platform in Next.js, TypeScript, Node.js/Python, "
        "PostgreSQL, and AWS OpenSearch handling ~500,000 indexed documents with ISR and technical SEO.\n"
        "• AdManager: Multi-tenant AI Google Ads SaaS built with Next.js, Prisma, NextAuth, RBAC, AES-256-GCM credential "
        "encryption, and Gemini/OpenAI/Anthropic integrations.\n"
        "• RUDRA AI & MakeACall MCP: Python/FastAPI multi-device AI assistant and a TypeScript/Express/WebSocket MCP "
        "server for real-time voice workflows.\n\n"
        "I work comfortably in async global remote teams and enjoy owning features end-to-end from UI and API design to "
        "testing and production deployment. I would love to discuss how I can contribute to your roadmap.\n\n"
        f"Best regards,\n{prof['full_name']}\n"
        f"GitHub: https://{prof['github']} | LinkedIn: https://{prof['linkedin']} | Portfolio: https://{prof['portfolio']}"
    )


def generate_freelance_proposal(
    *,
    client_or_project: str,
    project_scope: str = "Full-Stack Web App / AI Integration",
    rate_hint: str = "$40–$55/hr (or fixed milestone)",
) -> str:
    prof = load_profile()
    return (
        f"Hi — saw your brief for {client_or_project} ({project_scope}).\n\n"
        "I am a Full-Stack & AI Software Engineer (Next.js, React, TypeScript, Node.js/Prisma, Python/FastAPI, AWS) "
        "with 3+ years of production experience shipping fast, reliable web apps and AI workflows.\n\n"
        "Relevant shipped work you can verify immediately:\n"
        "1. Production high-volume search app (TrialNest): Next.js 15 + AWS OpenSearch (~500k records) + SSR/ISR + API integrations.\n"
        "2. Multi-tenant AI SaaS (AdManager): Next.js + Prisma + RBAC + encrypted API vault + OpenAI/Gemini/Claude studio.\n"
        "3. Custom AI Voice & MCP Automation (MakeACall MCP + RUDRA AI): TypeScript Express/WebSocket MCP server + FastAPI backend.\n\n"
        "How I would execute your project:\n"
        "• Day 1: Confirm architecture, database schema, and milestone breakdown.\n"
        "• Weekly demos: Clean TypeScript/Python PRs, automated tests, and deployed preview URLs.\n"
        f"• Availability: Immediate remote start | Rate: {rate_hint}.\n\n"
        "Happy to hop on a quick 15-minute call or send a 2-minute Loom walkthrough of my relevant codebases.\n\n"
        f"Best,\n{prof['full_name']} | https://{prof['github']} | https://{prof['portfolio']}"
    )
