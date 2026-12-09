"""Project-level checks of the skeleton (Task 1)."""

import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_managed_python_312_or_313__MST_051():
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert pyproject["project"]["requires-python"] == ">=3.12,<3.14"
    uv = pyproject["tool"]["uv"]
    assert uv["python-preference"] == "only-managed"
    # The cutoff is the lock refresh date less 7 days: `tests/tools/test_lock_checks.py` checks it
    # (SEC-303); this test does not repeat it.
    assert uv["no-build"] is True
    assert sys.version_info[:2] in {(3, 12), (3, 13)}
