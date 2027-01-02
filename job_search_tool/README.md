# RUDRA Job Search & Career Acceleration Suite (`job_search_tool/`)

Built specifically for **Ashok Kumar Suvvada** — transitioning from a frontend-only resume to a sharp, ATS-ready **Full-Stack & AI Software Engineer** profile targeting **Remote Full-Time Jobs** and **Freelancing / Contract Gigs** separately.

## Modules
1. **`profile.py`** — 100% factual verified career profile covering Advait Labs (TrialNest), Technoidentity, AdManager, RUDRA AI, and MakeACall MCP.
2. **`resume/`** — Executive ATS-friendly PDF + Markdown resume generator (`FullStack` + `Freelance` variants) and one-command per-job resume tailor.
3. **`scout/`** — Live internet job scout pulling permitted feeds from **We Work Remotely**, **Remotive**, **RemoteOK**, **Jobicy**, and **Himalayas** — cleanly separating:
   - **Part 1: Remote Full-Stack Jobs** (`data/remote_jobs.json`)
   - **Part 2: Freelance / Contract Opportunities & Top Channels** (`data/freelance_jobs.json`)
   - Outputs **`output/Morning_Job_And_Freelance_Briefing.md`** and **`.pdf`** for morning review!
4. **`prep/`** — Personal capability analyzer, custom 48-hour technical interview prep kits, STAR stories, tailored cover notes, and freelance proposals.

## Quick CLI Examples
```powershell
.\apps\backend\.venv\Scripts\python.exe job_search_tool\cli.py resume
.\apps\backend\.venv\Scripts\python.exe job_search_tool\cli.py scout
.\apps\backend\.venv\Scripts\python.exe job_search_tool\cli.py prep --job-id REM-01
.\apps\backend\.venv\Scripts\python.exe job_search_tool\cli.py analyze-me
```
