"""Managed quarantine & pinned skill store with approval gate, version diff, and rollback (Sprint 3 / S3.4-S3.7)."""
from __future__ import annotations

import difflib
import json
import re
import shutil
import uuid
from pathlib import Path
from typing import Any

from app.capabilities.catalog import capability_catalog
from app.capabilities.schemas import (
    CapabilityEffect,
    CapabilityExecutionMode,
    CapabilityKind,
    CapabilityManifest,
    CapabilityRiskTier,
    CapabilitySource,
    CapabilityStatus,
    TrustState,
)
from app.core.config import ROOT_DIR
from app.safety.audit import audit_service
from app.skills.inspector import compute_bundle_checksum, inspect_local_bundle, inspect_skill_source

DEFAULT_STORE_ROOT = ROOT_DIR / "capability_store"


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9._-]+", "_", (name or "skill").strip().lower()).strip("._-")
    return slug or "skill"


class ManagedSkillStore:
    """Isolated skill store separating untrusted quarantine from approved, SHA-pinned skills."""

    def __init__(self, store_root: Path | None = None) -> None:
        self.root = (store_root or DEFAULT_STORE_ROOT).resolve()
        self.quarantine_dir = self.root / "quarantine"
        self.skills_dir = self.root / "skills"
        self.manifests_dir = self.root / "manifests"

    def _ensure_dirs(self) -> None:
        self.quarantine_dir.mkdir(parents=True, exist_ok=True)
        self.skills_dir.mkdir(parents=True, exist_ok=True)
        self.manifests_dir.mkdir(parents=True, exist_ok=True)

    def quarantine_from_source(
        self,
        source: str,
        *,
        subpath: str = "",
        skill_id_override: str = "",
        version_override: str = "",
        caller_id: str = "api",
    ) -> dict[str, Any]:
        """Inspects source statically and copies files into isolated quarantine (never auto-executes scripts)."""
        self._ensure_dirs()
        report = inspect_skill_source(source, subpath=subpath)
        import_id = f"q_{uuid.uuid4().hex[:12]}"
        q_bundle = self.quarantine_dir / import_id
        q_files_dir = q_bundle / "files"
        q_files_dir.mkdir(parents=True, exist_ok=True)

        src_path = Path(source.strip())
        if src_path.exists() and src_path.is_dir():
            root_copy = (src_path / subpath).resolve() if subpath else src_path.resolve()
            for child in sorted(root_copy.rglob("*")):
                if child.is_dir() or any(p in (".git", "__pycache__", "node_modules", ".venv") for p in child.parts):
                    continue
                rel = child.relative_to(root_copy)
                dest = q_files_dir / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(child, dest)
        else:
            fetched = report.pop("fetched_files_text", {}) or {}
            for rel, content in fetched.items():
                dest = q_files_dir / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(content, encoding="utf-8")

        # Re-inspect quarantined copy so checksum matches the exact stored files
        q_report = inspect_local_bundle(
            q_files_dir,
            source_url=str(report.get("source_url") or source),
            commit_sha=str(report.get("commit_sha") or ""),
        )
        # Preserve GitHub API license & description metadata if repo had a license recognized via GitHub API
        if q_report.get("license") == "UNKNOWN" and report.get("license") and report.get("license") != "UNKNOWN":
            q_report["license"] = str(report["license"])
            q_report["license_ok"] = bool(report.get("license_ok", False))
        if report.get("subpath"):
            q_report["subpath"] = str(report["subpath"])
        if report.get("discovered_skills"):
            q_report["discovered_skills"] = list(report["discovered_skills"])
        skill_id = skill_id_override.strip().lower() or f"skill.{_slugify(q_report['skill_name'])}"
        version = version_override.strip() or str(q_report.get("version") or "1.0.0")
        if not re.match(r"^[0-9]+\.[0-9]+\.[0-9]+", version):
            version = "1.0.0"

        meta = {
            "import_id": import_id,
            "skill_id": skill_id,
            "version": version,
            "report": q_report,
        }
        (q_bundle / "review.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")

        # Register in CapabilityCatalog as QUARANTINED / UNREVIEWED
        manifest = CapabilityManifest(
            id=skill_id,
            kind=CapabilityKind.SKILL,
            name=str(q_report["skill_name"]),
            description=str(q_report["description"])[:950],
            version=version,
            source=CapabilitySource(
                type=str(q_report["source_type"]),
                url=str(q_report["source_url"]),
                commit_sha=str(q_report["commit_sha"]),
                checksum=str(q_report["checksum_sha256"]),
                license=str(q_report["license"]),
            ),
            effects=[CapabilityEffect.READ],
            required_scopes=[],
            risk_tier=CapabilityRiskTier.T1,
            execution_mode=CapabilityExecutionMode.INSTRUCTION,
            status=CapabilityStatus.QUARANTINED,
            trust_state=TrustState.UNREVIEWED,
            triggers=list(q_report.get("triggers") or []),
            metadata={"import_id": import_id, "quarantine_path": str(q_files_dir), "risk_level": q_report["risk_level"]},
        )
        capability_catalog.register(manifest, overwrite=True, caller_id=caller_id)

        audit_service.record_event(
            tool_name=f"skill.quarantine:{skill_id}",
            risk_tier="R1",
            scope="skills:import",
            decision="quarantined",
            caller_id=caller_id,
            summary=f"Quarantined '{skill_id}@{version}' (import_id={import_id}, risk={q_report['risk_level']}, license={q_report['license']}).",
        )
        return {
            "import_id": import_id,
            "skill_id": skill_id,
            "version": version,
            "status": "quarantined",
            "report": q_report,
            "manifest": manifest.model_dump(mode="json"),
        }

    def approve_and_install(
        self,
        import_id: str,
        *,
        allow_unknown_license: bool = False,
        allow_high_risk: bool = False,
        caller_id: str = "user",
    ) -> dict[str, Any]:
        """Promotes a reviewed quarantine bundle into the pinned managed skill store after checksum & policy gates."""
        q_bundle = self.quarantine_dir / import_id
        review_file = q_bundle / "review.json"
        q_files_dir = q_bundle / "files"
        if not review_file.exists() or not q_files_dir.exists():
            raise FileNotFoundError(f"Quarantine import '{import_id}' not found.")

        meta = json.loads(review_file.read_text(encoding="utf-8"))
        report = meta["report"]
        skill_id = str(meta["skill_id"])
        version = str(meta["version"])

        # 1. Verify bundle checksum has not changed since review
        files_bytes = {
            p.relative_to(q_files_dir).as_posix(): p.read_bytes()
            for p in sorted(q_files_dir.rglob("*"))
            if p.is_file()
        }
        actual_checksum = compute_bundle_checksum(files_bytes)
        if actual_checksum != report.get("checksum_sha256"):
            raise PermissionError("Quarantine bundle checksum mismatch; install aborted.")

        # 2. License gate (GH-05)
        if not report.get("license_ok") and not allow_unknown_license:
            raise PermissionError(
                f"License gate blocked install: license '{report.get('license')}' requires explicit manual license override."
            )

        # 3. Critical/high risk scanner gate
        risk_level = str(report.get("risk_level") or "low")
        if risk_level == "critical":
            raise PermissionError("Critical security finding detected in skill bundle; installation is blocked.")
        if risk_level == "high" and not allow_high_risk:
            raise PermissionError("High-risk findings require explicit manual risk acknowledgement before install.")

        # 4. Copy into immutable versioned skill directory
        installed_dir = self.skills_dir / _slugify(skill_id) / version
        if installed_dir.exists():
            shutil.rmtree(installed_dir)
        shutil.copytree(q_files_dir, installed_dir)

        # Disable any older enabled versions so the newly approved version is active
        for existing in capability_catalog.list_capabilities(kind=CapabilityKind.SKILL):
            if existing.id == skill_id and existing.version != version and existing.status == CapabilityStatus.ENABLED:
                capability_catalog.disable(skill_id, version=existing.version, caller_id=caller_id)

        manifest = CapabilityManifest(
            id=skill_id,
            kind=CapabilityKind.SKILL,
            name=str(report["skill_name"]),
            description=str(report["description"])[:950],
            version=version,
            source=CapabilitySource(
                type=str(report["source_type"]),
                url=str(report["source_url"]),
                commit_sha=str(report["commit_sha"]),
                checksum=actual_checksum,
                license=str(report["license"]),
            ),
            effects=[CapabilityEffect.READ],
            required_scopes=[],
            risk_tier=CapabilityRiskTier.T1,
            execution_mode=CapabilityExecutionMode.INSTRUCTION,
            status=CapabilityStatus.ENABLED,
            trust_state=TrustState.APPROVED,
            triggers=list(report.get("triggers") or []),
            metadata={
                "import_id": import_id,
                "installed_path": str(installed_dir),
                "risk_level": risk_level,
            },
        )
        capability_catalog.register(manifest, overwrite=True, caller_id=caller_id)
        (self.manifests_dir / f"{_slugify(skill_id)}_{version}.json").write_text(
            manifest.model_dump_json(indent=2) + "\n",
            encoding="utf-8",
        )

        audit_service.record_event(
            tool_name=f"skill.approve:{skill_id}",
            risk_tier="R2",
            scope="skills:approve",
            decision="installed_and_enabled",
            caller_id=caller_id,
            summary=f"Approved & pinned '{skill_id}@{version}' (sha={actual_checksum[:12]}).",
        )
        return {
            "status": "installed",
            "skill_id": skill_id,
            "version": version,
            "installed_path": str(installed_dir),
            "checksum_sha256": actual_checksum,
            "manifest": manifest.model_dump(mode="json"),
        }

    def diff_versions(self, skill_id: str, old_version: str, new_version: str) -> dict[str, Any]:
        """Generates a unified diff of SKILL.md between two installed versions for update review (S3.7)."""
        base = self.skills_dir / _slugify(skill_id)
        old_md = base / old_version / "SKILL.md"
        new_md = base / new_version / "SKILL.md"
        old_lines = old_md.read_text(encoding="utf-8", errors="ignore").splitlines() if old_md.exists() else []
        new_lines = new_md.read_text(encoding="utf-8", errors="ignore").splitlines() if new_md.exists() else []
        diff_lines = list(
            difflib.unified_diff(
                old_lines,
                new_lines,
                fromfile=f"{skill_id}@{old_version}/SKILL.md",
                tofile=f"{skill_id}@{new_version}/SKILL.md",
                lineterm="",
            )
        )
        return {
            "skill_id": skill_id,
            "old_version": old_version,
            "new_version": new_version,
            "changed": len(diff_lines) > 0,
            "diff": "\n".join(diff_lines[:200]),
        }

    def rollback(self, skill_id: str, target_version: str, *, caller_id: str = "user") -> dict[str, Any]:
        """Disables newer versions and re-enables a previously approved pinned version (S3.7)."""
        target = capability_catalog.get(skill_id, version=target_version)
        if target is None:
            raise KeyError(f"Skill '{skill_id}@{target_version}' is not installed.")
        if target.trust_state != TrustState.APPROVED:
            raise PermissionError(f"Cannot rollback to unapproved version '{target_version}'.")

        for existing in capability_catalog.list_capabilities(kind=CapabilityKind.SKILL):
            if existing.id == skill_id and existing.version != target_version and existing.status == CapabilityStatus.ENABLED:
                capability_catalog.disable(skill_id, version=existing.version, caller_id=caller_id)

        restored = capability_catalog.enable(skill_id, version=target_version, caller_id=caller_id)
        audit_service.record_event(
            tool_name=f"skill.rollback:{skill_id}",
            risk_tier="R2",
            scope="skills:admin",
            decision="rolled_back",
            caller_id=caller_id,
            summary=f"Rolled back '{skill_id}' to pinned version '{target_version}'.",
        )
        return {"status": "rolled_back", "skill_id": skill_id, "active_version": restored.version}

    def list_pending_quarantines(self) -> list[dict[str, Any]]:
        """Lists quarantined skill imports currently waiting for explicit user confirmation."""
        pending: list[dict[str, Any]] = []
        if not self.quarantine_dir.exists():
            return pending
        items = sorted(self.quarantine_dir.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True)
        for q_dir in items:
            review_file = q_dir / "review.json"
            if not review_file.exists():
                continue
            try:
                meta = json.loads(review_file.read_text(encoding="utf-8"))
                skill_id = str(meta.get("skill_id") or "")
                version = str(meta.get("version") or "1.0.0")
                mf = capability_catalog.get(skill_id, version=version)
                if mf is not None and mf.status == CapabilityStatus.ENABLED and mf.trust_state == TrustState.APPROVED:
                    continue
                rep = meta.get("report") or {}
                pending.append(
                    {
                        "import_id": str(meta.get("import_id") or q_dir.name),
                        "skill_id": skill_id,
                        "skill_name": str(rep.get("skill_name") or skill_id),
                        "version": version,
                        "source_url": str(rep.get("source_url") or ""),
                        "subpath": str(rep.get("subpath") or ""),
                        "license": str(rep.get("license") or "UNKNOWN"),
                        "license_ok": bool(rep.get("license_ok", False)),
                        "risk_level": str(rep.get("risk_level") or "low"),
                        "security_findings": list(rep.get("security_findings") or []),
                        "files_count": int(rep.get("files_count") or 0),
                    }
                )
            except Exception:
                continue
        return pending

    def reject_quarantine(self, import_id: str, *, caller_id: str = "user") -> dict[str, Any]:
        """Discards a pending quarantined skill import without installing it."""
        q_bundle = self.quarantine_dir / import_id
        if not q_bundle.exists():
            raise FileNotFoundError(f"Quarantine import '{import_id}' not found.")
        review_file = q_bundle / "review.json"
        skill_id = import_id
        version = None
        if review_file.exists():
            try:
                meta = json.loads(review_file.read_text(encoding="utf-8"))
                skill_id = str(meta.get("skill_id") or import_id)
                version = str(meta.get("version") or "") or None
            except Exception:
                pass
        shutil.rmtree(q_bundle, ignore_errors=True)
        if skill_id.startswith("skill."):
            try:
                capability_catalog.revoke(skill_id, version=version, caller_id=caller_id)
            except Exception:
                pass
        audit_service.record_event(
            tool_name=f"skill.reject:{skill_id}",
            risk_tier="R1",
            scope="skills:admin",
            decision="rejected",
            caller_id=caller_id,
            summary=f"Rejected and removed quarantined skill import '{import_id}' ({skill_id}).",
        )
        return {"status": "rejected", "import_id": import_id, "skill_id": skill_id}


skill_store = ManagedSkillStore()
