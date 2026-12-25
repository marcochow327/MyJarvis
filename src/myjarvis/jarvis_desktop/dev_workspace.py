"""Read-only Git workspace data for the local Jarvis developer view."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

from myjarvis.jarvis_desktop.config import PROJECT_ROOT

_MAX_DIFF_CHARS = 30_000


def read_git_workspace(root: str | Path = PROJECT_ROOT) -> dict[str, Any]:
    repo = Path(root).resolve()

    def git(*args: str) -> str:
        result = subprocess.run(
            ["git", "--no-pager", *args],
            cwd=repo,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
            check=False,
        )
        if result.returncode:
            detail = result.stderr.strip() or f"git exited with status {result.returncode}"
            raise RuntimeError(detail)
        return result.stdout

    status = git("status", "--porcelain=v1", "--branch")
    lines = status.splitlines()
    branch = lines[0].removeprefix("## ").strip() if lines else ""
    changed = [
        {"state": line[:2], "path": line[3:].strip()}
        for line in lines[1:]
        if len(line) >= 4
    ]
    diff = git("diff", "--no-ext-diff", "--no-color", "--unified=2", "HEAD", "--")
    log = git("log", "-5", "--format=%h %s")
    return {
        "branch": branch,
        "changed": changed,
        "diff": diff[:_MAX_DIFF_CHARS],
        "diff_truncated": len(diff) > _MAX_DIFF_CHARS,
        "recent_commits": [line for line in log.splitlines() if line],
    }
