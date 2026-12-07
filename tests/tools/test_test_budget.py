"""The test-time budget tool (RDM-224 (2) to (4)): `tools/test_budget.py`."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from tests.support.planted import REPO_ROOT, plant, run_pytest

TOOL = REPO_ROOT / "tools" / "test_budget.py"


def budget(*args: str | Path) -> tuple[int, str]:
    proc = subprocess.run(
        [sys.executable, str(TOOL), *map(str, args)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
        check=False,
    )
    return proc.returncode, proc.stdout + proc.stderr


def case(name: str, seconds: float, suite: str, markers: str = "", module: str = "m") -> str:
    return (
        f'<testcase classname="tests.{module}" name="{name}" time="{seconds}">'
        f'<properties><property name="suite" value="{suite}"/>'
        f'<property name="markers" value="{markers}"/></properties></testcase>'
    )


def junit(path: Path, wall: float, *cases: str) -> Path:
    path.write_text(
        '<?xml version="1.0" encoding="utf-8"?><testsuites>'
        f'<testsuite name="pytest" errors="0" failures="0" skipped="0" tests="{len(cases)}" '
        f'time="{wall}">{"".join(cases)}</testsuite></testsuites>',
        encoding="utf-8",
    )
    return path


def test_budget_flags_unmarked_slow_tests__RDM_224(tmp_path: Path) -> None:
    fast = case("test_fast", 0.4, "docs")
    unmarked = case("test_unmarked_slow", 3.0, "storage-core", "req")
    marked = case("test_marked_slow", 3.0, "storage-process", "process,slow")

    code, out = budget(junit(tmp_path / "ok.xml", 50.0, fast, marked))
    assert code == 0, out
    assert "test_marked_slow" in out  # listed among the slowest, not flagged

    code, out = budget(junit(tmp_path / "bad.xml", 50.0, fast, unmarked, marked))
    assert code == 1, out
    flagged = [line for line in out.splitlines() if line.startswith("OVER BUDGET ")]
    assert len(flagged) == 1 and "tests.m::test_unmarked_slow" in flagged[0], out

    # The wall-time limit: checked only when given, and only on the first file.
    parallel = junit(tmp_path / "parallel.xml", 310.0, fast, marked)
    serial = junit(tmp_path / "serial.xml", 900.0, case("test_serial", 0.1, "interfaces"))
    code, out = budget(parallel)
    assert code == 0, out
    code, out = budget(parallel, "--total-limit", "300")
    assert code == 1, out
    assert "WALL TIME 310.0 s over the limit of 300.0 s" in out, out
    small = junit(tmp_path / "small.xml", 100.0, fast)
    code, out = budget(small, serial, "--total-limit", "300")
    assert code == 0, out
    assert "test_serial" in out  # the second file is read
    code, out = budget(small, junit(tmp_path / "s2.xml", 1.0, unmarked), "--total-limit", "300")
    assert code == 1, out  # the per-test budget applies to the second file too
    assert any("test_unmarked_slow" in line for line in out.splitlines() if "OVER BUDGET" in line)

    # A missing or unreadable file is exit 2 with the reason.
    code, out = budget(tmp_path / "missing.xml")
    assert code == 2 and "missing.xml" in out, out
    broken = tmp_path / "broken.xml"
    broken.write_text("<testsuites><testsuite", encoding="utf-8")
    code, out = budget(broken)
    assert code == 2 and "broken.xml" in out, out
    code, out = budget(small, tmp_path / "missing.xml")
    assert code == 2, out


def test_budget_prints_suite_totals__RDM_224(tmp_path: Path) -> None:
    cases = [case(f"test_d{i:02}", float(i) / 10, "docs") for i in range(15)]
    cases += [case("test_c", 1.5, "config"), case("test_c2", 0.5, "config")]
    code, out = budget(junit(tmp_path / "j.xml", 30.0, *cases))
    assert code == 0, out
    lines = out.splitlines()
    totals = {line.split()[1]: line for line in lines if line.startswith("SUITE ")}
    assert set(totals) == {"docs", "config"}, out
    assert "10.5 s" in totals["docs"] and "15 tests" in totals["docs"], out
    assert "2.0 s" in totals["config"] and "2 tests" in totals["config"], out
    docs = [line for line in lines if line.startswith("SLOW docs ")]
    assert [line.split("::")[-1] for line in docs] == [f"test_d{i:02}" for i in range(14, 4, -1)]
    config = [line for line in lines if line.startswith("SLOW config ")]
    assert [line.split("::")[-1] for line in config] == ["test_c", "test_c2"]


@pytest.mark.slow  # its planted tests sleep past the budget on purpose
def test_budget_counts_the_call_phase__RDM_224(tmp_path: Path) -> None:
    root = plant(
        tmp_path / "p",
        {
            "tests/docs/test_phases.py": """
                import time

                import pytest


                @pytest.fixture
                def slow_setup():
                    time.sleep(2.2)


                def test_slow_fixture_fast_body(slow_setup):
                    pass


                def test_slow_body():
                    time.sleep(2.2)
                """
        },
    )
    xml = tmp_path / "junit.xml"
    run = run_pytest(root, "-q", "-n", "2", f"--junitxml={xml}")
    assert run.code == 0, run.out
    code, out = budget(xml)
    assert code == 1, out
    flagged = [line for line in out.splitlines() if line.startswith("OVER BUDGET ")]
    assert len(flagged) == 1 and flagged[0].endswith("::test_slow_body (docs)"), out
