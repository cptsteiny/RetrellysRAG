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


# --- what counts as a passing test that names an ID (R4-F8, R3-F9; RDM-100, RDM-105) -----------


def _named(tmp_path: Path, body: str, filename: str = "test_sample.py") -> set[str]:
    tests_dir = tmp_path / "tests"
    tests_dir.mkdir(parents=True, exist_ok=True)
    (tests_dir / filename).write_text(textwrap.dedent(body), encoding="utf-8")
    return trace_check.named_ids(tests_dir)


def test_trace_check_ignores_module_docstring_helpers_and_nested_functions__RDM_105(tmp_path):
    body = '''
        """Covers STO-190 to STO-196 and SEC-300."""

        def helper__SEC_304():
            pass

        def _fixture__SEC_305():
            pass

        def test_real__MST_001():
            def inner__MST_002():
                pass

        class Helper:
            """Mentions API-001."""

            def test_x__API_002(self):
                pass

        class TestK:
            """Verifies API-003."""

            def helper__API_004(self):
                pass

            def test_y__API_005(self):
                pass
        '''
    assert _named(tmp_path, body) == {"MST-001", "API-003", "API-005"}


def test_trace_check_counts_only_test_files__RDM_105(tmp_path):
    body = "def test_a__MST_001():\n    pass\n"
    assert _named(tmp_path, body, "helpers.py") == set()
    assert _named(tmp_path, body, "conftest.py") == set()
    assert _named(tmp_path, body, "test_ok.py") == {"MST-001"}
    assert _named(tmp_path, body, "mod_test.py") == {"MST-001"}


def test_trace_check_does_not_count_skipped_or_xfail_tests__RDM_100(tmp_path):
    body = '''
        import pytest
        from pytest import mark

        @pytest.mark.skip(reason="later")
        def test_a__SEC_302():
            pass

        @pytest.mark.skip
        def test_b__SEC_303():
            pass

        @pytest.mark.xfail
        def test_c__SEC_304():
            pass

        @pytest.mark.xfail(reason="broken")
        def test_d__SEC_305():
            pass

        @pytest.mark.xfail(True, reason="always")
        def test_e__SEC_306():
            pass

        def test_f__SEC_307():
            pytest.skip("not now")

        def test_g__SEC_308():
            """Docstring."""
            pytest.skip("not now")

        @pytest.mark.skip(reason="x")
        class TestSkipped:
            def test_h__SEC_309(self):
                pass

        @pytest.mark.skipif(True, reason="a guard that is a condition")
        def test_i__SEC_310():
            pass

        @pytest.mark.xfail(sys.platform == "win32", reason="only there")
        def test_j__SEC_311():
            pass

        @mark.req("SEC-312")
        def test_k():
            pass

        @mark.req("SEC-313")
        @pytest.mark.skip
        def test_l():
            pass
        '''
    found = _named(tmp_path, body)
    assert found == {"SEC-310", "SEC-311", "SEC-312"}, found


def test_trace_check_does_not_count_a_skipped_module__RDM_100(tmp_path):
    body = """
        import pytest

        pytestmark = pytest.mark.skip(reason="all of it")

        def test_a__SEC_302():
            pass
        """
    assert _named(tmp_path, body) == set()
    body_ok = body.replace("pytest.mark.skip(", "pytest.mark.slow(")
    assert _named(tmp_path, body_ok) == {"SEC-302"}


def test_trace_check_names_ids_that_only_skipped_tests_carry__RDM_105(tmp_path, capsys):
    tests = tmp_path / "tests"
    tests.mkdir()
    (tests / "test_sample.py").write_text(
        "import pytest\n\n@pytest.mark.skip\ndef test_only__MST_002():\n    pass\n\n"
        "def test_a__MST_001():\n    pass\n",
        encoding="utf-8",
    )
    args = ["--milestone", "M0", "--spec-dir", str(FIXTURES / "specs_clean")]
    args += ["--tests-dir", str(tests)]
    assert trace_check.main(args) == 1
    lines = capsys.readouterr().out.splitlines()
    assert lines == ["MST-002", "named only by skipped tests: MST-002", "untested: 1"]
