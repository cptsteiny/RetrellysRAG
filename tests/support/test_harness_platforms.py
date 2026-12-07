"""RDM-102: the harness tests run, unskipped, on the system that runs them.

CI runs the whole suite on Windows, macOS and Linux. A skip of any test under
`tests/cli`, `tests/api/conformance` or `tests/support` (a POSIX-only or Windows-only branch
written as a skip) fails the session there: the skip guard of `tests/conftest.py` records
every skipped report under those paths and sets a failing exit status naming each
(I1 plan, choice 7). The planted kinds of skip are tested in
`tests/tools/test_test_suites.py::test_skip_guard_fails_on_each_kind_of_skip__RDM_102`.
"""

from __future__ import annotations

from pathlib import Path

from tests.support.planted import plant, run_pytest

GUARD = "RDM-102 skip under a harness path: "


def test_harness_runs_unskipped_on_this_system__RDM_102(tmp_path: Path) -> None:
    """The real configuration passes a harness test that runs and fails one that skips."""
    body = (
        "import sys\n\nimport pytest\n\n\n"
        "def test_runs():\n    pass\n\n\n"
        "@pytest.mark.skipif(sys.platform != 'never', reason='planted platform skip')\n"
        "def test_platform_branch():\n    pass\n"
    )
    root = plant(tmp_path / "skips", {"tests/cli/test_branch.py": body})
    run = run_pytest(root, "-q", "-rA", "-n", "0")
    assert run.code == 1, run.out
    assert run.lines_with(GUARD) == [
        "tests/cli/test_branch.py::test_platform_branch (planted platform skip)"
    ], run.out

    clean = plant(tmp_path / "clean", {"tests/cli/test_branch.py": body.split("\n\n\n@")[0]})
    run = run_pytest(clean, "-q", "-rA", "-n", "0")
    assert run.code == 0, run.out
    assert run.passed() == ["tests/cli/test_branch.py::test_runs"], run.out
    assert GUARD not in run.out, run.out
