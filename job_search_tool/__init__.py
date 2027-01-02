"""RUDRA Job Search & Career Acceleration Suite.

Modules:
- profile: Verified Full-Stack Engineer master profile (100% factual, zero fabrication).
- resume: ATS-friendly Full-Stack Resume Builder, Job Tailor & crisp PDF generator.
- scout: Live internet job & freelance scout separating Remote Full-Time vs Freelance/Contract roles.
- prep: Morning briefing generator, custom interview prep coach & freelance proposal templates.
"""
from __future__ import annotations

from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parent
DATA_DIR = PACKAGE_ROOT / "data"
OUTPUT_DIR = PACKAGE_ROOT / "output"

DATA_DIR.mkdir(parents=True, exist_ok=True)
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
