"""The parse cache of `tests/support/repo_parse.py` (I1 plan Task 13; RDM-224, RDM-100)."""

from __future__ import annotations

import ast
import os
from pathlib import Path

from tests.support import repo_parse, spec_tables

SUPPORT = Path(__file__).resolve().parent


def test_a_rewritten_file_is_parsed_again__RDM_224(tmp_path: Path) -> None:
    """A cache keyed on content serves the new text after a rewrite, also when the rewrite
    keeps the file's size and its modification time (a coarse clock, or `os.utime`)."""
    path = tmp_path / "mod.py"
    path.write_text("VALUE = 1\n", encoding="utf-8")
    stamp = path.stat().st_mtime_ns
    first = repo_parse.parsed(path)
    assert repo_parse.parsed(path) is first  # served from the cache while nothing changed

    path.write_text("VALUE = 2\n", encoding="utf-8")  # same size
    os.utime(path, ns=(stamp, stamp))  # and the same modification time
    second = repo_parse.parsed(path)
    assert second is not first
    assert ast.literal_eval(second.body[0].value) == 2  # type: ignore[attr-defined]

    path.write_text("VALUE = 1\n", encoding="utf-8")  # back to the first text: no stale mix-up
    assert ast.literal_eval(repo_parse.parsed(path).body[0].value) == 1  # type: ignore[attr-defined]


def test_a_file_written_during_the_session_is_listed_and_parsed__RDM_224(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text("A = 1\n", encoding="utf-8")
    assert [p.name for p in repo_parse.python_files(tmp_path)] == ["a.py"]
    assert list(repo_parse.src_trees(tmp_path)) == [tmp_path / "a.py"]
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "b.py").write_text("B = 2\n", encoding="utf-8")  # written after a listing
    trees = repo_parse.src_trees(tmp_path)
    assert sorted(p.name for p in trees) == ["a.py", "b.py"]
    assert ast.literal_eval(trees[tmp_path / "sub" / "b.py"].body[0].value) == 2  # type: ignore[attr-defined]


def test_the_package_is_parsed_once_for_every_caller__RDM_224() -> None:
    trees = repo_parse.src_trees()
    assert len(trees) > 40  # the whole package, not a prefix of it
    again = repo_parse.src_trees()
    assert all(again[path] is tree for path, tree in trees.items())


def test_a_rewritten_spec_is_cut_again__RDM_224(tmp_path: Path) -> None:
    spec = tmp_path / "spec.md"
    spec.write_text("## 1. A\n\nold line\n\n## 2. B\n", encoding="utf-8")
    assert spec_tables.section_lines(spec, "## 1. ") == ["", "old line", ""]
    spec.write_text("## 1. A\n\nnew line\n\n## 2. B\n", encoding="utf-8")
    assert spec_tables.section_lines(spec, "## 1. ") == ["", "new line", ""]
    cut = spec_tables.section_lines(spec, "## 1. ")
    cut.append("changed by a caller")  # a caller's change does not reach the cache
    assert spec_tables.section_lines(spec, "## 1. ") == ["", "new line", ""]


def test_support_modules_named_like_tests_hold_tests__RDM_100() -> None:
    """pytest and the trace check walk every `test_*.py`; a helper with that name was taken for
    a test file until `key_fixtures.py` was renamed."""
    empty = []
    for path in sorted(SUPPORT.glob("test_*.py")):
        names = [
            n.name
            for n in repo_parse.parsed(path).body
            if isinstance(n, ast.FunctionDef) and n.name.startswith("test_")
        ]
        if not names:
            empty.append(path.name)
    assert empty == []


def _count_lines(root: Path) -> int:
    _CALLS.append(root)
    return sum(len(p.read_text(encoding="utf-8").splitlines()) for p in root.rglob("*.md"))


_CALLS: list[Path] = []


def test_a_tree_result_follows_the_files_under_it__RDM_224(tmp_path: Path) -> None:
    (tmp_path / "a.md").write_text("one\n", encoding="utf-8")
    _CALLS.clear()
    assert repo_parse.of_tree(_count_lines, tmp_path) == 1
    assert repo_parse.of_tree(_count_lines, tmp_path) == 1
    assert len(_CALLS) == 1  # the second call came from the cache
    (tmp_path / "b.md").write_text("two\nthree\n", encoding="utf-8")  # a file written later
    assert repo_parse.of_tree(_count_lines, tmp_path) == 3
    (tmp_path / "a.md").write_text("ONE\n", encoding="utf-8")  # same size, same name
    assert repo_parse.of_tree(_count_lines, tmp_path) == 3 and len(_CALLS) == 3
    (tmp_path / "b.md").unlink()  # a file removed
    assert repo_parse.of_tree(_count_lines, tmp_path) == 1


def test_a_function_cached_on_a_file_runs_again_when_the_file_changes__RDM_224(
    tmp_path: Path,
) -> None:
    source = tmp_path / "table.md"
    source.write_text("| a |\n", encoding="utf-8")
    runs: list[int] = []

    @repo_parse.cached_on(source)
    def rows() -> list[str]:
        runs.append(1)
        return source.read_text(encoding="utf-8").splitlines()

    assert rows() == ["| a |"] and rows() == ["| a |"] and len(runs) == 1
    source.write_text("| b |\n", encoding="utf-8")  # same size
    assert rows() == ["| b |"] and len(runs) == 2
