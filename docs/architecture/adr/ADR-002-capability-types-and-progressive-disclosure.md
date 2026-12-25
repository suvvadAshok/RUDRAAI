# ADR-002: Five Distinct Capability Types & Progressive Disclosure

- **Status:** Accepted (Sprint 0 — 2026-12-25)
- **Context:** Small local models (`qwen3:1.7b`, 2048-token context) degrade rapidly when flooded with dozens of verbose tool schemas or full `SKILL.md` files, and conflating instruction skills (`SKILL.md`) with executable tools causes unsafe auto-execution.
- **Decision:** Classify every capability explicitly into one of five types (`skill`, `mcp_tool`, `api_adapter`, `local_tool`, `workflow`) via a single Pydantic `CapabilityManifest`. Apply **progressive disclosure**: expose only concise metadata (`id`, `kind`, `description`, `risk_tier`, `triggers`) during planning, and load full `SKILL.md` text or detailed JSON schemas only on demand when a capability is selected.
- **Consequences:** Fast local prompt evaluation, clean separation between guidance (skills) and execution (tools/adapters), and uniform policy enforcement across all five types.
