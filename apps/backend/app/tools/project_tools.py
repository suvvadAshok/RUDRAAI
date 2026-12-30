"""Safe local project Git inspection & allowlisted build/test verification tools."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from app.observability.redaction import redact_secrets
from app.safety.policy import is_sensitive_path, validate_filesystem_path
from app.tools.file_tools import _resolve_approved_path
from app.tools.registry import tool_registry


def _resolve_project_dir(project_dir: str) -> tuple[bool, Path | None, str]:
    raw = (project_dir or "").strip()
    if not raw:
        return False, None, "Project folder name or path is required (e.g. 'makeacall-mcp')."
    resolved_input = _resolve_approved_path(raw, for_write=False)
    ok, path, reason = validate_filesystem_path(resolved_input)
    if not ok or path is None:
        return False, None, reason
    if not path.exists() or not path.is_dir():
        return False, None, f"Project directory not found: {project_dir}"
    return True, path, "ok"


def _run_safe_argv(argv: list[str], cwd: Path, timeout: int = 30) -> tuple[int, str, str]:
    proc = subprocess.run(
        argv,
        check=False,
        cwd=str(cwd),
        capture_output=True,
        text=True,
        timeout=timeout,
        shell=False,
    )
    return proc.returncode, redact_secrets(proc.stdout or ""), redact_secrets(proc.stderr or "")


@tool_registry.register(
    name="git_project_status",
    description=(
        "Checks read-only Git branch, modified/untracked files, and diff stats inside an approved local project folder "
        "(e.g. 'makeacall-mcp')."
    ),
)
def git_project_status(project_dir: str) -> dict[str, Any]:
    ok, path, reason = _resolve_project_dir(project_dir)
    if not ok or path is None:
        return {"status": "blocked", "error": reason}
    if not shutil.which("git"):
        return {"status": "error", "error": "Git CLI is not installed on this machine."}

    try:
        rc_b, out_b, err_b = _run_safe_argv(["git", "rev-parse", "--abbrev-ref", "HEAD"], path, timeout=10)
        if rc_b != 0:
            return {
                "status": "error",
                "project_dir": str(path),
                "error": (err_b or "This folder is not a Git repository.").strip(),
            }
        _, out_s, _ = _run_safe_argv(["git", "status", "--short"], path, timeout=15)
        _, out_d, _ = _run_safe_argv(["git", "diff", "--stat"], path, timeout=15)
        changed = [line for line in out_s.splitlines() if line.strip()]
        return {
            "status": "success",
            "project_dir": str(path),
            "branch": out_b.strip(),
            "clean": len(changed) == 0,
            "changed_count": len(changed),
            "changed_files": changed[:60],
            "diff_stat": out_d.strip()[:1200],
        }
    except subprocess.TimeoutExpired:
        return {"status": "error", "project_dir": str(path), "error": "Git status timed out."}
    except Exception as exc:
        return {"status": "error", "project_dir": str(path), "error": str(exc)}


@tool_registry.register(
    name="git_project_diff",
    description=(
        "Returns a bounded, secret-redacted unified Git diff of uncommitted local changes inside an approved project folder "
        "for user review before pushing."
    ),
)
def git_project_diff(project_dir: str, file_path: str = "", max_lines: int = 120) -> dict[str, Any]:
    ok, path, reason = _resolve_project_dir(project_dir)
    if not ok or path is None:
        return {"status": "blocked", "error": reason}
    if not shutil.which("git"):
        return {"status": "error", "error": "Git CLI is not installed on this machine."}

    argv = ["git", "diff", "--no-color"]
    clean_file = (file_path or "").strip()
    if clean_file:
        cand = (path / clean_file).resolve()
        if is_sensitive_path(cand):
            return {"status": "blocked", "error": f"Diff blocked for sensitive file '{clean_file}'."}
        try:
            cand.relative_to(path.resolve())
        except ValueError:
            return {"status": "blocked", "error": "Target file must stay inside the project folder."}
        argv.extend(["--", clean_file])

    try:
        rc, out, err = _run_safe_argv(argv, path, timeout=15)
        if rc != 0:
            return {"status": "error", "project_dir": str(path), "error": (err or "Git diff failed.").strip()}
        lines = out.splitlines()
        cap = max(20, min(int(max_lines), 250))
        clipped = "\n".join(lines[:cap])
        if len(lines) > cap:
            clipped += f"\n... ({len(lines) - cap} more diff lines)"
        return {
            "status": "success",
            "project_dir": str(path),
            "file_path": clean_file,
            "total_lines": len(lines),
            "has_diff": len(lines) > 0,
            "diff": clipped,
        }
    except subprocess.TimeoutExpired:
        return {"status": "error", "project_dir": str(path), "error": "Git diff timed out."}
    except Exception as exc:
        return {"status": "error", "project_dir": str(path), "error": str(exc)}


_ALLOWLISTED_CHECKS = ("auto", "npm_build", "npm_test", "npm_lint", "tsc", "pytest", "py_compile", "ruff")


@tool_registry.register(
    name="run_project_check",
    description=(
        "Safely runs an allowlisted build, typecheck, lint, or test verification inside an approved local project folder "
        "(choices: auto, npm_build, npm_test, npm_lint, tsc, pytest, py_compile, ruff — no arbitrary shell)."
    ),
)
def run_project_check(project_dir: str, check: str = "auto") -> dict[str, Any]:
    ok, path, reason = _resolve_project_dir(project_dir)
    if not ok or path is None:
        return {"status": "blocked", "error": reason}

    mode = (check or "auto").strip().lower()
    if mode not in _ALLOWLISTED_CHECKS:
        return {
            "status": "blocked",
            "error": f"Unsupported check '{check}'. Allowed checks: {', '.join(_ALLOWLISTED_CHECKS)}.",
        }

    pkg_json = path / "package.json"
    tsconfig = path / "tsconfig.json"
    npm_exe = shutil.which("npm.cmd" if os.name == "nt" else "npm") or shutil.which("npm")
    npx_exe = shutil.which("npx.cmd" if os.name == "nt" else "npx") or shutil.which("npx")

    argv: list[str] | None = None
    label = mode

    if mode == "auto":
        if pkg_json.exists():
            scripts: dict[str, Any] = {}
            try:
                scripts = (json.loads(pkg_json.read_text(encoding="utf-8", errors="ignore")) or {}).get("scripts") or {}
            except Exception:
                scripts = {}
            if "build" in scripts and npm_exe:
                argv = [npm_exe, "run", "build"]
                label = "npm run build"
            elif tsconfig.exists() and npx_exe:
                argv = [npx_exe, "tsc", "--noEmit"]
                label = "npx tsc --noEmit"
            elif "test" in scripts and npm_exe:
                argv = [npm_exe, "test"]
                label = "npm test"
        elif any(path.glob("*.py")) or (path / "tests").is_dir() or (path / "pyproject.toml").exists():
            if (path / "tests").is_dir():
                argv = [sys.executable, "-m", "pytest", "-q"]
                label = "pytest -q"
            else:
                argv = [sys.executable, "-m", "compileall", "-q", "."]
                label = "python -m compileall -q ."
    elif mode == "npm_build":
        if not npm_exe:
            return {"status": "error", "error": "npm is not installed on PATH."}
        argv = [npm_exe, "run", "build"]
        label = "npm run build"
    elif mode == "npm_test":
        if not npm_exe:
            return {"status": "error", "error": "npm is not installed on PATH."}
        argv = [npm_exe, "test"]
        label = "npm test"
    elif mode == "npm_lint":
        if not npm_exe:
            return {"status": "error", "error": "npm is not installed on PATH."}
        argv = [npm_exe, "run", "lint"]
        label = "npm run lint"
    elif mode == "tsc":
        if not npx_exe:
            return {"status": "error", "error": "npx is not installed on PATH."}
        argv = [npx_exe, "tsc", "--noEmit"]
        label = "npx tsc --noEmit"
    elif mode == "pytest":
        argv = [sys.executable, "-m", "pytest", "-q"]
        label = "pytest -q"
    elif mode == "py_compile":
        argv = [sys.executable, "-m", "compileall", "-q", "."]
        label = "python -m compileall -q ."
    elif mode == "ruff":
        ruff_exe = shutil.which("ruff")
        if not ruff_exe:
            return {"status": "error", "error": "ruff is not installed on PATH."}
        argv = [ruff_exe, "check", "."]
        label = "ruff check ."

    if not argv:
        return {
            "status": "error",
            "project_dir": str(path),
            "error": "Could not auto-detect a Node.js (package.json) or Python check in this folder.",
        }

    try:
        rc, out, err = _run_safe_argv(argv, path, timeout=60)
        combined = ((out.strip() + "\n" + err.strip()).strip())
        tail_lines = combined.splitlines()[-40:]
        return {
            "status": "success" if rc == 0 else "failed",
            "passed": rc == 0,
            "exit_code": rc,
            "project_dir": str(path),
            "check": label,
            "output_tail": "\n".join(tail_lines)[:2500],
        }
    except subprocess.TimeoutExpired:
        return {"status": "error", "project_dir": str(path), "check": label, "error": f"Check '{label}' timed out after 60s."}
    except Exception as exc:
        return {"status": "error", "project_dir": str(path), "check": label, "error": str(exc)}
