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
    # Five untested IDs, defined in no sorted order and across three prefixes, so output in
    # definition order, reverse order or set order differs from the sorted list.
    specs = tmp_path / "specs"
    specs.mkdir()
    ids = ["STO-020", "MST-300", "API-007", "MST-020", "STO-003"]
    rows = "".join(f"| {i} | text |\n" for i in ids)
    (specs / "01-a.md").write_text("# 01\n\n| ID | Requirement |\n|---|---|\n" + rows)
    ranges = "".join(f"| {p} | 001 | 999 | M1 | x |\n" for p in ("API", "MST", "STO"))
    (specs / "16-roadmap.md").write_text(
        "# 16\n\n| Prefix | From | To | Milestone | What |\n|---|---|---|---|---|\n" + ranges
    )
    (tmp_path / "tests").mkdir()
    args = ["--milestone", "M1", "--spec-dir", str(specs), "--tests-dir", str(tmp_path / "tests")]
    assert trace_check.main(args) == 1
    assert capsys.readouterr().out.splitlines() == [*sorted(ids), "untested: 5"]
    assert sorted(ids) != ids and sorted(ids) != ids[::-1]  # the planted order is not sorted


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


# --- phase tooling (RDM-105, RDM-203) ----------------------------------------------------------

import pytest  # noqa: E402

_SPEC_01 = "# 01\n\n| ID | Requirement |\n|---|---|\n" + "".join(
    f"| {i} | text |\n"
    for i in [*(f"MST-{n:03}" for n in range(3, 9)), *(f"DAT-{n:03}" for n in range(1, 5))]
)
_ROADMAP = (
    "# 16\n\n| Prefix | From | To | Milestone | What |\n|---|---|---|---|---|\n"
    "| MST | 001 | 002 | M0 | a |\n| MST | 003 | 999 | M1 | b |\n| DAT | 001 | 004 | M1 | c |\n"
)
_CLEAN_ROWS = [
    ("P1", "MST", "003", "005", "3"),
    ("P2", "MST", "006", "008", "3"),
    ("P2", "DAT", "001", "002", "2"),
    ("P2", "DAT", "003", "004", "2"),
]


def _spec_tree(root: Path) -> Path:
    specs = root / "specs"
    specs.mkdir(parents=True, exist_ok=True)
    (specs / "01-a.md").write_text(_SPEC_01, encoding="utf-8")
    (specs / "16-roadmap.md").write_text(_ROADMAP, encoding="utf-8")
    return specs


def _phase_map(rows=_CLEAN_ROWS, totals=None, total="10") -> str:
    sums: dict[str, int] = {**{f"P{k}": 0 for k in range(1, 8)}, "I1": 0}
    for phase, _p, _a, _b, count in rows:
        if phase in sums:
            sums[phase] += int(count.replace(",", ""))
    sums.update(totals or {})
    lines = ["# Phases", "", "## 4. Assignment", "", "Text.", ""]
    lines += ["| Phase | Prefix | From | To | IDs |", "|---|---|---|---|---|"]
    lines += [f"| {' | '.join(row)} |" for row in rows]
    lines += ["", "| Phase | IDs |", "|---|---|"]
    lines += [f"| {phase} | {count} |" for phase, count in sums.items()]
    lines += [f"| Total | {total} |", "", "## 5. Next", ""]
    return "\n".join(lines) + "\n"


def _phase_args(tmp_path: Path, map_text: str, *extra: str) -> list[str]:
    specs = _spec_tree(tmp_path)
    map_path = tmp_path / "phases.md"
    map_path.write_text(map_text, encoding="utf-8")
    (tmp_path / "tests").mkdir(exist_ok=True)
    return [
        "--milestone", "M1", "--spec-dir", str(specs), "--tests-dir", str(tmp_path / "tests"),
        "--phase-map", str(map_path), *extra,
    ]  # fmt: skip


def test_trace_check_lists_a_phases_untested_ids__RDM_105(tmp_path, capsys):
    args = _phase_args(tmp_path, _phase_map(), "--phase", "P1")
    _write_tests(tmp_path / "tests", "def test_x__MST_003():\n    pass\n")
    assert trace_check.main(args) == 1
    assert capsys.readouterr().out.splitlines() == ["MST-004", "MST-005", "untested: 2"]

    assert trace_check.main([*args, "--report-only"]) == 0
    assert capsys.readouterr().out.splitlines() == ["MST-004", "MST-005", "untested: 2"]

    args = [*args[: args.index("--phase")], "--phase", "P2"]
    assert trace_check.main(args) == 1
    out = capsys.readouterr().out.splitlines()
    assert out == [
        *(f"DAT-{n:03}" for n in range(1, 5)),
        *(f"MST-{n:03}" for n in range(6, 9)),
        "untested: 7",
    ]


def test_phase_option_needs_the_phase_map__RDM_105(tmp_path):
    base = ["--milestone", "M1", "--spec-dir", str(_spec_tree(tmp_path))]
    for extra in (["--phase", "P1"], ["--phase-map", "x"]):
        with pytest.raises(SystemExit) as stop:
            trace_check.main([*base, *extra])
        assert stop.value.code == 2
    with pytest.raises(SystemExit) as stop:
        trace_check.main([*base, "--phase-map", "x", "--phase", "P9"])
    assert stop.value.code == 2


def test_broken_phase_map_fails_the_phase_trace__RDM_105(tmp_path, capsys):
    broken = _phase_map(rows=[_CLEAN_ROWS[0], ("P2", "MST", "007", "008", "2"), *_CLEAN_ROWS[2:]])
    args = _phase_args(tmp_path, broken, "--phase", "P1")
    _write_tests(tmp_path / "tests", "def test_x__MST_003__MST_004__MST_005():\n    pass\n")
    for extra in ([], ["--report-only"]):
        assert trace_check.main([*args, *extra]) == 1
        out = capsys.readouterr().out
        assert "MST-006 is in no phase" in out.splitlines()
        assert "untested" not in out


def _planted(**changes):
    """The clean map with one change: `rows` replaces the rows, `totals` and `total` override."""
    return _phase_map(**changes)


def _problems(map_text: str) -> list[str]:
    ids = trace_check.milestone_ids(_spec_tree(_PLANT_DIR[0]), "M1")
    return trace_check.phase_map_problems(map_text, ids)


_PLANT_DIR: list[Path] = []


@pytest.fixture(autouse=False)
def _plant_dir(tmp_path):
    _PLANT_DIR[:] = [tmp_path]
    yield
    _PLANT_DIR.clear()


def test_phase_map_check_finds_planted_errors__RDM_203(_plant_dir):
    assert _problems(_planted()) == []
    r = _CLEAN_ROWS
    cases = {
        "left out": (
            _planted(rows=[("P1", "MST", "003", "004", "2"), *r[1:]]),
            ["MST-005 is in no phase"],
        ),
        "overlap": (
            _planted(rows=[r[0], ("P2", "MST", "005", "008", "4"), *r[2:]]),
            ["MST-005 is in more than one row"],
        ),
        "from above to": (
            _planted(rows=[*r, ("P1", "DAT", "004", "003", "0")]),
            ["P1 DAT 004-003: From is above To"],
        ),
        "count": (
            _planted(rows=[*r[:2], ("P2", "DAT", "001", "002", "3"), r[3]]),
            ["P2 DAT 001-002: count is 3, the row covers 2"],
        ),
        "no M1 ID": (
            _planted(rows=[*r, ("P1", "MST", "001", "002", "2")]),
            ["P1 MST 001-002: covers no M1 ID"],
        ),
        "phase P8": (
            _planted(rows=[r[0], ("P8", "MST", "006", "008", "3"), *r[2:]]),
            ["P8 MST 006-008: the phase is not P1 to P7 or I1"],
        ),
        "totals row": (_planted(totals={"P1": 4}), ["totals P1: 4, the rows sum to 3"]),
        "total": (_planted(total="11"), ["Total: 11, M1 has 10 IDs"]),
    }
    for label, (text, expected) in cases.items():
        assert _problems(text) == expected, label


def test_interim_phase_i1_is_a_phase__RDM_203(_plant_dir, tmp_path, capsys):
    rows = [_CLEAN_ROWS[0], ("I1", "MST", "006", "008", "3"), *_CLEAN_ROWS[2:]]
    text = _planted(rows=rows)
    assert _problems(text) == []
    ids = trace_check.milestone_ids(_spec_tree(_PLANT_DIR[0]), "M1")
    assert trace_check.phase_ids(text, ids, "I1") == {"MST-006", "MST-007", "MST-008"}
    assert _problems(_planted(rows=rows, totals={"I1": 2})) == ["totals I1: 2, the rows sum to 3"]
    args = _phase_args(tmp_path, text, "--phase", "I1", "--report-only")
    assert trace_check.main(args) == 0
    assert "MST-006" in capsys.readouterr().out


def test_phase_tables_read_commas__RDM_203():
    text = _phase_map(rows=[("P1", "MST", "003", "005", "1,0")], total="1,009")
    assert [row.count for row in trace_check.phase_rows(text)] == [10]
    assert trace_check.phase_totals(text)["Total"] == 1009
    assert trace_check.phase_rows(text)[0] == trace_check.PhaseRow("P1", "MST", 3, 5, 10)


def test_phase_ids_filter_by_prefix_and_range__RDM_203():
    ids = {"MST-003", "MST-004", "MST-009", "DAT-004", "STO-004"}
    row = trace_check.PhaseRow("P1", "MST", 3, 5, 2)
    assert trace_check.row_ids(row, ids) == {"MST-003", "MST-004"}
    text = _phase_map(rows=[("P1", "MST", "003", "005", "2"), ("P2", "DAT", "001", "009", "1")])
    assert trace_check.phase_ids(text, ids, "P1") == {"MST-003", "MST-004"}
    assert trace_check.phase_ids(text, ids, "P2") == {"DAT-004"}


# --- only the files pytest collects count (U2-F8; RDM-100, RDM-222, CH-014) -------------------


def test_trace_check_ignores_files_pytest_does_not_collect__RDM_100(tmp_path):
    """A reviewer probe under `tests/_review_*` and a file in a directory the suite table of
    `tests/conftest.py` does not name are not collected by pytest, so they name no ID."""
    tests_dir = tmp_path / "tests"
    files = {
        "conftest.py": 'SUITE_TABLE = {\n    "tests": "docs",\n    "tests/config": "config",\n}\n',
        "test_root.py": "def test_a__MST_001():\n    pass\n",
        "config/test_listed.py": "def test_b__MST_002():\n    pass\n",
        "_review_u9/test_probe.py": "def test_c__MST_003():\n    pass\n",
        "config/_review_u9/test_probe.py": "def test_d__MST_004():\n    pass\n",
        "newdir/test_unlisted.py": "def test_e__MST_005():\n    pass\n",
        "config/sub/test_nested.py": "def test_f__MST_006():\n    pass\n",
    }
    for rel, body in files.items():
        path = tests_dir / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")
    assert trace_check.named_ids(tests_dir) == {"MST-001", "MST-002"}
    assert [p.relative_to(tests_dir).as_posix() for p in trace_check.pytest_files(tests_dir)] == [
        "config/test_listed.py",
        "test_root.py",
    ]

    # An annotated table is read the same way (U2B-F3).
    (tests_dir / "conftest.py").write_text(
        'SUITE_TABLE: dict[str, str] = {\n    "tests": "docs",\n    "tests/config": "config",\n}\n',
        encoding="utf-8",
    )
    assert trace_check.named_ids(tests_dir) == {"MST-001", "MST-002"}

    # Without a suite table (a tests directory of another layout) only the probes drop out.
    (tests_dir / "conftest.py").unlink()
    assert trace_check.named_ids(tests_dir) == {"MST-001", "MST-002", "MST-005", "MST-006"}
