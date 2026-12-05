"""Build identity: the commit SHA shown on /health, /api/status and every page footer."""

from __future__ import annotations

import os
import subprocess
from functools import lru_cache
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


@lru_cache(maxsize=1)
def git_sha() -> str:
    """Return the commit SHA.

    Order: the `GIT_SHA` build argument / environment variable, the Cloud Run
    revision environment (`K_REVISION`), the local `git` checkout, else "unknown".
    """
    sha = os.environ.get("GIT_SHA", "").strip()
    if sha and sha != "unknown":
        return sha
    revision = os.environ.get("K_REVISION", "").strip()
    if revision:
        return f"revision:{revision}"
    try:
        out = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
        if out.returncode == 0 and out.stdout.strip():
            return out.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        pass
    return "unknown"


def short_sha() -> str:
    sha = git_sha()
    if len(sha) == 40 and all(c in "0123456789abcdef" for c in sha):
        return sha[:7]
    return sha
