"""Tests of tools/spec_check.py: the spec map check (RDM-001, RDM-002, RDM-006, RDM-200)."""

import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = Path(__file__).resolve().parent / "fixtures"
sys.path.insert(0, str(ROOT / "tools"))

import spec_check  # noqa: E402

from tests.support import repo_parse  # noqa: E402

SPECS = ROOT / "docs/specs"


def _report(spec_dir: Path) -> spec_check.SpecReport:
    """`spec_check.check(spec_dir)`, computed once for the content of the directory (I1 Task 13):
    the repository's specs are 1.4 MB, and five tests read their report. Callers do not change
    it."""
    return repo_parse.of_tree(spec_check.check, spec_dir)


def _reference_script() -> str:
    """The script of spec 16 section 11.1, extracted from the spec itself."""
    text = (ROOT / "docs/specs/16-roadmap.md").read_text(encoding="utf-8")
    section = text.split("### 11.1 The check", 1)[1]
    return re.search(r"```python\n(.*?)\n```", section, re.S).group(1)


def _run_reference(spec_dir: Path, workdir: Path) -> tuple[int, str]:
    """Run the spec's own script over `spec_dir`. The script reads `docs/specs` under its working
    directory, so a fixture is copied to `<workdir>/docs/specs`; the repository's own specs are
    read in place (the script only reads)."""
    script = workdir / "reference_check.py"
    script.write_text(_reference_script(), encoding="utf-8")
    if spec_dir == SPECS:
        cwd = ROOT
    else:
        cwd = workdir
        shutil.copytree(spec_dir, workdir / "docs" / "specs")
    done = subprocess.run(
        [sys.executable, str(script)], cwd=cwd, capture_output=True, text=True, check=False
    )
    return done.returncode, done.stdout


def test_spec_check_passes_on_repository__RDM_001():
    report = _report(SPECS)
    assert report.duplicates == []
    assert report.undefined == []
    assert report.problems == []
    assert report.per_milestone["M0"] == len(spec_check.milestone_ids(SPECS, "M0"))


def test_every_prefix_partitions_001_to_999__RDM_002():
    report = _report(SPECS)
    prefixes = {r.prefix for r in report.ranges}
    assert len(prefixes) == 17
    for prefix in prefixes:
        group = sorted((r for r in report.ranges if r.prefix == prefix), key=lambda r: r.lo)
        assert group[0].lo == 1, prefix
        assert group[-1].hi == 999, prefix
        for before, after in zip(group, group[1:], strict=False):
            assert after.lo == before.hi + 1, (prefix, after.lo)
    # A gap names the number it stops before.
    assert "MST has a gap before 051" in _report(FIXTURES / "specs_gap").problems
    assert "MST has a gap before 010" in _report(FIXTURES / "specs_reversed").problems


@pytest.mark.parametrize(
    ("fixture", "line"),
    [
        ("specs_duplicate", "Defined: 1; duplicates: MST-001; undefined: 0"),
        ("specs_undefined", "01-a.md:6 STO-999"),
        ("specs_reversed", "MST 010-005 is reversed"),
        ("specs_overlap", "MST overlaps at 005"),
        ("specs_gap", "MST has a gap before 051"),
    ],
)
def test_spec_check_reports_each_problem_kind__RDM_006(fixture, line, capsys):
    assert spec_check.main([str(FIXTURES / fixture)]) == 1
    assert line in capsys.readouterr().out.splitlines()


def test_spec_check_clean_fixture_exits_zero__RDM_006(capsys):
    assert spec_check.main([str(FIXTURES / "specs_clean")]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "Defined: 3; duplicates: ; undefined: 0",
        "Ranges: 2; problems: 0",
        "M0: 2",
        "M1: 1",
    ]


@pytest.mark.parametrize(
    "fixture",
    [
        "specs_clean",
        "specs_duplicate",
        "specs_undefined",
        "specs_reversed",
        "specs_overlap",
        "specs_gap",
    ],
)
def test_output_identical_to_spec_script__RDM_006(fixture, tmp_path, capsys):
    code, expected = _run_reference(FIXTURES / fixture, tmp_path)
    assert spec_check.main([str(FIXTURES / fixture)]) == code
    assert capsys.readouterr().out == expected


def test_output_identical_to_spec_script_on_repository__RDM_006(tmp_path, capsys):
    code, expected = _run_reference(ROOT / "docs/specs", tmp_path)
    assert spec_check.main([str(ROOT / "docs/specs")]) == code == 0
    assert capsys.readouterr().out == expected


def test_missing_spec_dir_stops_with_message__RDM_006(tmp_path):
    with pytest.raises(SystemExit) as stop:
        spec_check.main([str(tmp_path)])
    assert "Run from the repository root" in str(stop.value)


def test_every_defined_id_is_placed__RDM_200():
    report = _report(SPECS)
    assert not [p for p in report.problems if p.endswith("is in 0 ranges")]
    # The check does notice an ID that no range holds.
    gap = _report(FIXTURES / "specs_gap")
    assert "MST-050 is in 0 ranges" in gap.problems
