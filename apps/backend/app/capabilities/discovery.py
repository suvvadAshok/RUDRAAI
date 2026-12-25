"""Progressive capability discovery for planner/agent context minimization (Sprint 1 / C1.4, ADR-002)."""
from __future__ import annotations

from app.capabilities.catalog import capability_catalog
from app.capabilities.schemas import CapabilityKind, CapabilityStatus, CapabilitySummary


def discover_capabilities(
    *,
    query: str = "",
    kind: CapabilityKind | None = None,
    enabled_only: bool = True,
    limit: int = 20,
) -> list[CapabilitySummary]:
    """
    Returns compact metadata summaries without loading full SKILL.md bodies or verbose JSON schemas.
    Ranks matches by trigger/name/description relevance when `query` is provided.
    """
    manifests = capability_catalog.list_capabilities(
        kind=kind,
        status=CapabilityStatus.ENABLED if enabled_only else None,
    )
    q_tokens = [tok for tok in (query or "").lower().split() if len(tok) >= 2]

    scored: list[tuple[int, CapabilitySummary]] = []
    for mf in manifests:
        summary = CapabilitySummary(
            id=mf.id,
            kind=mf.kind,
            name=mf.name,
            description=mf.description[:220],
            version=mf.version,
            risk_tier=mf.risk_tier,
            execution_mode=mf.execution_mode,
            status=mf.status,
            trust_state=mf.trust_state,
            triggers=mf.triggers[:8],
        )
        if not q_tokens:
            scored.append((1, summary))
            continue

        haystack = f"{mf.id} {mf.name} {mf.description} {' '.join(mf.triggers)}".lower()
        score = sum(3 if t in " ".join(mf.triggers).lower() else (2 if t in mf.name.lower() else 1) for t in q_tokens if t in haystack)
        if score > 0:
            scored.append((score, summary))

    scored.sort(key=lambda item: (-item[0], item[1].id))
    return [item[1] for item in scored[: max(1, min(limit, 50))]]
