#!/usr/bin/env python3
"""
RUDRA Phase 0 Backup & Restore Drill Utility (R0.1 / Blueprint Section 11).

Creates a checksum-verified snapshot of the RUDRA SQLite database and non-secret metadata
without ever copying `.env`, raw tokens, or private key material into ordinary backup archives.
Supports `--backup`, `--verify <dir>`, and `--restore <dir> --target-db <path>` drills.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DB = ROOT_DIR / "apps" / "backend" / "data" / "rudra.db"
DEFAULT_BACKUP_ROOT = ROOT_DIR / "data" / "backups"

EXCLUDED_SECRET_FILES = frozenset({".env", ".env.local", ".env.prod", "id_rsa", "id_ed25519"})


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def check_sqlite_integrity(db_path: Path) -> tuple[bool, str]:
    conn = sqlite3.connect(str(db_path))
    try:
        row = conn.execute("PRAGMA integrity_check").fetchone()
        status = str(row[0]) if row else "unknown"
        return status.lower() == "ok", status
    finally:
        conn.close()


def create_backup(db_path: Path = DEFAULT_DB, backup_root: Path = DEFAULT_BACKUP_ROOT) -> dict[str, Any]:
    if not db_path.exists():
        raise FileNotFoundError(f"Source database not found: {db_path}")

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_dir = (backup_root / f"rudra_backup_{stamp}").resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    dest_db = out_dir / "rudra.db"
    # Use SQLite online backup API so snapshot is transactionally consistent even while running
    src_conn = sqlite3.connect(str(db_path))
    dst_conn = sqlite3.connect(str(dest_db))
    try:
        src_conn.backup(dst_conn)
    finally:
        dst_conn.close()
        src_conn.close()

    ok, integrity = check_sqlite_integrity(dest_db)
    if not ok:
        raise RuntimeError(f"Backup SQLite integrity check failed: {integrity}")

    files_meta: dict[str, str] = {"rudra.db": sha256_file(dest_db)}

    # Optionally snapshot non-secret docs/inventory.md for audit traceability
    inv = ROOT_DIR / "docs" / "inventory.md"
    if inv.exists():
        shutil.copy2(inv, out_dir / "inventory.md")
        files_meta["inventory.md"] = sha256_file(out_dir / "inventory.md")

    manifest = {
        "schema_version": "1.0",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_db": str(db_path.name),
        "secrets_excluded": sorted(EXCLUDED_SECRET_FILES),
        "sqlite_integrity": integrity,
        "checksums_sha256": files_meta,
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return {"status": "success", "backup_dir": str(out_dir), "manifest": manifest}


def verify_backup(backup_dir: Path) -> dict[str, Any]:
    manifest_path = backup_dir / "manifest.json"
    if not manifest_path.exists():
        return {"status": "error", "ok": False, "error": "manifest.json missing"}
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    checksums = manifest.get("checksums_sha256") or {}
    for fname, expected in checksums.items():
        fpath = backup_dir / fname
        if not fpath.exists():
            return {"status": "error", "ok": False, "error": f"Missing file: {fname}"}
        if fname.lower() in EXCLUDED_SECRET_FILES:
            return {"status": "error", "ok": False, "error": f"Forbidden secret file present: {fname}"}
        actual = sha256_file(fpath)
        if actual != expected:
            return {"status": "error", "ok": False, "error": f"Checksum mismatch for {fname}"}

    db_file = backup_dir / "rudra.db"
    ok, integrity = check_sqlite_integrity(db_file)
    return {
        "status": "success" if ok else "error",
        "ok": ok,
        "sqlite_integrity": integrity,
        "verified_files": sorted(checksums.keys()),
    }


def restore_backup(backup_dir: Path, target_db: Path) -> dict[str, Any]:
    ver = verify_backup(backup_dir)
    if not ver.get("ok"):
        return {"status": "error", "ok": False, "error": ver.get("error") or "Backup verification failed"}
    target_db.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(backup_dir / "rudra.db", target_db)
    ok, integrity = check_sqlite_integrity(target_db)
    return {
        "status": "success" if ok else "error",
        "ok": ok,
        "restored_db": str(target_db.resolve()),
        "sqlite_integrity": integrity,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="RUDRA safe backup, verify, and restore drill.")
    parser.add_argument("--db", default=str(DEFAULT_DB), help="Path to source SQLite DB.")
    parser.add_argument("--backup-root", default=str(DEFAULT_BACKUP_ROOT), help="Directory for snapshots.")
    parser.add_argument("--verify", default="", help="Verify an existing backup directory.")
    parser.add_argument("--restore", default="", help="Restore from a verified backup directory.")
    parser.add_argument("--target-db", default="", help="Destination SQLite path for --restore.")
    args = parser.parse_args(argv)

    if args.verify:
        res = verify_backup(Path(args.verify))
        print(json.dumps(res, indent=2))
        return 0 if res.get("ok") else 1

    if args.restore:
        if not args.target_db:
            print("Error: --target-db is required for --restore (refusing to overwrite live DB without explicit target).")
            return 2
        res = restore_backup(Path(args.restore), Path(args.target_db))
        print(json.dumps(res, indent=2))
        return 0 if res.get("ok") else 1

    res = create_backup(Path(args.db), Path(args.backup_root))
    print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
