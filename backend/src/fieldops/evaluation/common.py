"""Helpers shared by the evaluation runners."""

import math
import subprocess
from collections.abc import Sequence
from pathlib import Path
from typing import Final

REPO_ROOT: Final = Path(__file__).resolve().parents[4]
REPORTS_DIR: Final = REPO_ROOT / "evals" / "reports"


def _git(*args: str) -> str | None:
    try:
        out = subprocess.run(  # noqa: S603
            ["git", *args],  # noqa: S607 - fixed git subcommands, no user input
            capture_output=True,
            text=True,
            check=True,
            cwd=REPO_ROOT,
        )
    except OSError, subprocess.CalledProcessError:
        return None
    return out.stdout.strip()


def git_sha() -> str:
    return _git("rev-parse", "--short", "HEAD") or "unknown"


def git_dirty() -> bool | None:
    """True when the working tree has uncommitted changes (the report then says so)."""
    status = _git("status", "--porcelain")
    return None if status is None else bool(status)


def percentile(values: Sequence[float], q: float) -> float | None:
    """Nearest-rank percentile (q in 0..100); None for an empty sample."""
    if not values:
        return None
    ordered = sorted(values)
    rank = max(1, math.ceil(q / 100 * len(ordered)))
    return float(ordered[rank - 1])
