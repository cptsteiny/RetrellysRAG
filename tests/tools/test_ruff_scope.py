"""The project's ruff run sees every tracked Python file (spec 16 RDM-225 (1)).

`extend-exclude` in `pyproject.toml` skips the research scripts of the root `docs/`
directory. An unanchored `"docs"` also skipped `tests/docs/`, so lint and format never ran
on it. The test lists the files `ruff check --show-files` visits and fails when a tracked
`*.py` file outside the root `docs/` is missing.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _tracked_python() -> set[Path]:
    out = subprocess.run(
        ["git", "ls-files", "-z", "--", "*.py"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return {(ROOT / p).resolve() for p in out.split("\0") if p and (ROOT / p).exists()}


def _ruff_files() -> set[Path]:
    out = subprocess.run(
        [sys.executable, "-m", "ruff", "check", "--show-files"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return {Path(line).resolve() for line in out.splitlines() if line.strip()}


def test_ruff_sees_every_tracked_python_file__RDM_225() -> None:
    root_docs = (ROOT / "docs").resolve()
    expected = {p for p in _tracked_python() if root_docs not in p.parents}
    assert expected, "no tracked Python file found: the test would pass for any scope"
    missing = sorted(str(p.relative_to(ROOT)) for p in expected - _ruff_files())
    assert not missing, f"ruff skips tracked files (RDM-225 (1)): {missing}"
