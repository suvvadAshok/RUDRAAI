#!/usr/bin/env python3
"""Cross-platform installer for the Obscura lightweight Rust headless browser engine (h4ckf0r0day/obscura).

Downloads the official release archive matching the current OS/architecture, verifies its SHA-256
checksum against the release SHA256SUMS file, and extracts `obscura` into a local user directory:
  - Windows: %LOCALAPPDATA%\\Programs\\Obscura\\obscura.exe
  - macOS / Linux: ~/.local/bin/obscura
"""
from __future__ import annotations

import argparse
import hashlib
import os
import platform
import shutil
import stat
import tarfile
import tempfile
import zipfile
from pathlib import Path

import httpx

REPO = "h4ckf0r0day/obscura"
RELEASES_API = f"https://api.github.com/repos/{REPO}/releases/latest"


def default_install_dir() -> Path:
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "Programs" / "Obscura"
    return Path.home() / ".local" / "bin"


def detect_asset_name(no_render: bool = False) -> str:
    sys_name = platform.system().lower()
    machine = platform.machine().lower()

    if machine in ("x86_64", "amd64"):
        arch = "x86_64"
    elif machine in ("arm64", "aarch64"):
        arch = "aarch64"
    else:
        raise RuntimeError(f"Unsupported CPU architecture: {machine}")

    suffix = "-no-render" if no_render else ""
    if sys_name == "windows":
        return f"obscura-{arch}-windows{suffix}.zip"
    if sys_name == "darwin":
        return f"obscura-{arch}-macos{suffix}.tar.gz"
    if sys_name == "linux":
        return f"obscura-{arch}-linux{suffix}.tar.gz"
    raise RuntimeError(f"Unsupported OS: {sys_name}")


def verify_sha256(file_path: Path, expected_hex: str) -> None:
    h = hashlib.sha256()
    with file_path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    actual = h.hexdigest().lower()
    if actual != expected_hex.lower():
        raise RuntimeError(f"SHA-256 mismatch for {file_path.name}: expected {expected_hex}, got {actual}")


def install_obscura(dest_dir: Path | None = None, *, no_render: bool = False) -> Path:
    target_dir = dest_dir or default_install_dir()
    target_dir.mkdir(parents=True, exist_ok=True)
    asset_name = detect_asset_name(no_render=no_render)

    headers = {"User-Agent": "RUDRA-Obscura-Installer/1.0"}
    with httpx.Client(timeout=120.0, follow_redirects=True, headers=headers) as client:
        rel = client.get(RELEASES_API)
        rel.raise_for_status()
        release_data = rel.json()
        tag = release_data.get("tag_name", "latest")
        assets = {a["name"]: a["browser_download_url"] for a in release_data.get("assets", [])}
        if asset_name not in assets:
            raise RuntimeError(f"Asset '{asset_name}' not found in release {tag}. Available: {sorted(assets)}")

        expected_sha = ""
        if "SHA256SUMS" in assets:
            sums_text = client.get(assets["SHA256SUMS"]).text
            for line in sums_text.splitlines():
                parts = line.strip().split()
                if len(parts) >= 2 and parts[-1].lstrip("*") == asset_name:
                    expected_sha = parts[0]
                    break

        print(f"Downloading Obscura {tag} ({asset_name})...")
        with tempfile.TemporaryDirectory() as tmp:
            archive_path = Path(tmp) / asset_name
            with client.stream("GET", assets[asset_name]) as resp:
                resp.raise_for_status()
                with archive_path.open("wb") as out:
                    for chunk in resp.iter_bytes(chunk_size=1024 * 256):
                        out.write(chunk)

            if expected_sha:
                verify_sha256(archive_path, expected_sha)
                print(f"SHA-256 verified: {expected_sha[:16]}...")

            extract_dir = Path(tmp) / "extracted"
            extract_dir.mkdir(parents=True, exist_ok=True)
            if asset_name.endswith(".zip"):
                with zipfile.ZipFile(archive_path) as zf:
                    zf.extractall(extract_dir)
            else:
                with tarfile.open(archive_path, "r:gz") as tf:
                    tf.extractall(extract_dir)

            bin_name = "obscura.exe" if os.name == "nt" else "obscura"
            matches = list(extract_dir.rglob(bin_name))
            if not matches:
                raise RuntimeError(f"Could not find '{bin_name}' inside {asset_name}.")

            src_dir = matches[0].parent
            for item in src_dir.iterdir():
                if item.is_file():
                    dst = target_dir / item.name
                    shutil.copy2(item, dst)
                    if os.name != "nt" and item.name in ("obscura", "obscura-worker"):
                        dst.chmod(dst.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

            final_path = target_dir / bin_name
            print(f"Installed Obscura to: {final_path}")
            return final_path


def main() -> int:
    parser = argparse.ArgumentParser(description="Install Obscura lightweight Rust headless browser for RUDRA.")
    parser.add_argument("--dest", type=Path, default=None, help="Destination directory for the obscura binary.")
    parser.add_argument("--no-render", action="store_true", help="Install the smaller no-render build (HTML/JS only).")
    args = parser.parse_args()
    install_obscura(dest_dir=args.dest, no_render=args.no_render)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
