"""Tests of tools/trace_check.py: the trace check (RDM-105)."""

import sys
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = Path(__file__).resolve().parent / "fixtures"
sys.path.insert(0, str(ROOT / "tools"))

import trace_check  # noqa: E402


def _write_tests(tests_dir: Path, body: str) -> None:
    tests_dir.mkdir(parents=True, exist_ok=True)
    (tests_dir / "test_sample.py").write_text(textwrap.dedent(body), encoding="utf-8")


def test_trace_check_finds_names_docstrings_markers__RDM_105(tmp_path):
    _write_tests(
        tmp_path / "tests",
        '''
        import pytest

        # A comment naming MST-003 does not count.

        def test_a__MST_001():
            pass

        def test_b():
            """Verifies MST-002."""

        @pytest.mark.req("STO-010", "STO-011")
        def test_c():
            pass

        class TestK:
            def test_d__API_005__API_006(self):
                pass
        ''',
    )
    assert trace_check.named_ids(tmp_path / "tests") == {
        "MST-001",
        "MST-002",
        "STO-010",
        "STO-011",
        "API-005",
        "API-006",
    }


def test_trace_check_reports_missing_ids_and_exit_code__RDM_105(tmp_path, capsys):
    # specs_clean places MST-001 and MST-002 in M0.
    _write_tests(tmp_path / "tests", "def test_only__MST_001():\n    pass\n")
    args = ["--milestone", "M0", "--spec-dir", str(FIXTURES / "specs_clean")]
    args += ["--tests-dir", str(tmp_path / "tests")]
    assert trace_check.main(args) == 1
    assert capsys.readouterr().out.splitlines() == ["MST-002", "untested: 1"]

    assert trace_check.main([*args, "--report-only"]) == 0
    assert capsys.readouterr().out.splitlines() == ["MST-002", "untested: 1"]


def test_trace_check_all_named_exits_zero__RDM_105(tmp_path, capsys):
    _write_tests(
        tmp_path / "tests",
        "def test_x__MST_001__MST_002():\n    pass\n\n# MST-003 in a comment\n",
    )
    args = ["--milestone", "M0", "--spec-dir", str(FIXTURES / "specs_clean")]
    args += ["--tests-dir", str(tmp_path / "tests")]
    assert trace_check.main(args) == 0
    assert capsys.readouterr().out.splitlines() == ["untested: 0"]


def test_trace_check_lists_ids_in_sorted_order__RDM_100(tmp_path, capsys):
    (tmp_path / "tests").mkdir()
    args = ["--milestone", "M1", "--spec-dir", str(FIXTURES / "specs_clean")]
    args += ["--tests-dir", str(tmp_path / "tests")]
    assert trace_check.main(args) == 1
    assert capsys.readouterr().out.splitlines() == ["MST-003", "untested: 1"]
