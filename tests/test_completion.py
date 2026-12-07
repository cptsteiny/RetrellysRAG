"""Milestone completion checks (M0 plan Task 28). Run with `uv run pytest -m completion`."""

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.serial
@pytest.mark.completion
def test_trace_check_m0_empty__RDM_100() -> None:
    result = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "trace_check.py"), "--milestone", "M0"],
        cwd=ROOT,
        capture_output=True,
        encoding="utf-8",
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.strip().splitlines()[-1] == "untested: 0"
