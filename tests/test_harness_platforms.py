"""RDM-102: the harness tests run, unskipped, on the system that runs them.

CI runs this on Windows, macOS and Linux. A test of the conformance suite or the CLI that
skips on one system (a POSIX-only or Windows-only branch written as a skip) fails here.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PATHS = ("tests/api/conformance", "tests/cli")


def run_pytest(*args: str, cwd: Path = ROOT, timeout: int = 540) -> tuple[int, str]:
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", *args, "-q", "-rs", "-p", "no:cacheprovider"],
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    return proc.returncode, proc.stdout + proc.stderr


def skipped_count(output: str) -> int:
    m = re.search(r"(\d+) skipped", output)
    return int(m.group(1)) if m else 0


@pytest.mark.slow
@pytest.mark.timeout(600)
def test_harness_runs_unskipped_on_this_system__RDM_102() -> None:
    code, out = run_pytest(*PATHS)
    assert code == 0, out[-3000:]
    assert re.search(r"\d+ passed", out), out[-1000:]
    assert skipped_count(out) == 0, out[-3000:]
    assert "SKIPPED" not in out, out[-3000:]


def test_skip_detector_sees_a_skipped_test__RDM_102(tmp_path: Path) -> None:
    (tmp_path / "test_planted.py").write_text(
        "import pytest\n\n\n"
        "def test_ok():\n    pass\n\n\n"
        "@pytest.mark.skipif(True, reason='planted')\n"
        "def test_skipped():\n    pass\n",
        encoding="utf-8",
    )
    code, out = run_pytest("test_planted.py", cwd=tmp_path, timeout=120)
    assert code == 0
    assert skipped_count(out) == 1
    assert "SKIPPED" in out
