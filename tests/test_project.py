"""Project-level checks of the skeleton (Task 1)."""

import datetime
import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_managed_python_312_or_313__MST_051():
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert pyproject["project"]["requires-python"] == ">=3.12,<3.14"
    uv = pyproject["tool"]["uv"]
    assert uv["python-preference"] == "only-managed"
    # The cutoff is the lock refresh date less 7 days (SEC-303); lock_checks.py enforces it.
    readme = (ROOT / "supply-chain" / "README.md").read_text(encoding="utf-8")
    refreshed = re.search(r"^Lock refresh date:\s*(\d{4}-\d{2}-\d{2})\s*$", readme, re.M)
    assert refreshed is not None
    cutoff = datetime.date.fromisoformat(refreshed.group(1)) - datetime.timedelta(days=7)
    assert uv["exclude-newer"] == f"{cutoff.isoformat()}T00:00:00Z"
    assert uv["no-build"] is True
    assert sys.version_info[:2] in {(3, 12), (3, 13)}
