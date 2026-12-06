"""Tests of tools/doc_check.py: open items (RDM-220) and decision references (RDM-221).

Every case plants a small documentation tree under a temporary directory.
"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

import doc_check  # noqa: E402

DECISION_LOG = """# Decision log

| ID | Date | Decision | Alternatives | Why |
|---|---|---|---|---|
| D-001 | 2026-11-14 | One. | n/a | n/a |
| D-002 | 2026-11-14 | Two. | n/a | n/a |
| D-003 | 2026-11-14 | Three. | n/a | n/a |
| D-004 | 2026-11-14 | Four. | n/a | n/a |

## Working agreements

- Agreed under D-001.
"""


def _plant(root: Path, files: dict[str, str]) -> Path:
    for relative, text in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root


def _run(argv: list[str], capsys) -> tuple[int, list[str]]:
    code = doc_check.main(argv)
    return code, capsys.readouterr().out.splitlines()


def _spec(header: str, body: str) -> str:
    return (
        "# 01 - Sample\n\n| | |\n|---|---|\n| Status | approved |\n"
        f"| Implements decisions | {header} |\n\n{body}"
    )


# --- RDM-220: open items --------------------------------------------------------------------


def test_numbered_and_table_open_points_are_listed__RDM_220(tmp_path, capsys):
    _plant(
        tmp_path,
        {
            "docs/specs/01-a.md": (
                "# 01\n\n## 1. Body\n\n1. A numbered body item, not an open point.\n"
                "| X | a body row |\n\n"
                "## Open points\n\n"
                "1. **First.** Still open.\n"
                "   A continuation line.\n"
                "3. **Third.** Number 2 was removed.\n"
            ),
            "docs/plans/2026-01-01-plan.md": (
                "# Plan\n\n## 20. Open points\n\n"
                "| # | Point |\n|---|---|\n| 1 | Which batch size? |\n\n"
                "## Next\n\n2. After the section, not counted.\n"
            ),
        },
    )
    code, out = _run(["open-items", "--root", str(tmp_path)], capsys)
    assert code == 0
    assert out == [
        "docs/plans/2026-01-01-plan.md:7: open-point: | 1 | Which batch size? |",
        "docs/specs/01-a.md:10: open-point: 1. **First.** Still open.",
        "docs/specs/01-a.md:12: open-point: 3. **Third.** Number 2 was removed.",
    ]


def test_none_and_items_outside_the_heading_are_not_listed__RDM_220(tmp_path, capsys):
    _plant(
        tmp_path,
        {
            "docs/specs/01-a.md": "# 01\n\n## Open points\n\nNone.\n",
            "docs/specs/02-b.md": "# 02\n\n## Open points\n\n1. None.\n",
            "docs/specs/03-c.md": (
                "# 03\n\n## 4. Design\n\n1. **Open points** are numbered like this.\n\n"
                "### Task 1: spec 02 open points 1 and 8\n\n2. A task step.\n\n"
                "### Open points\n\n3. A level-3 heading, not counted.\n\n"
                "## Open points\n\nNone.\n\n## Afterwards\n\n1. Not an open point.\n"
            ),
        },
    )
    code, out = _run(["open-items", "--root", str(tmp_path)], capsys)
    assert code == 0
    assert out == []


def test_open_point_text_is_cut_at_100_characters__RDM_220(tmp_path, capsys):
    long_item = "1. " + "x" * 150
    _plant(tmp_path, {"docs/specs/01-a.md": f"# 01\n\n## Open points\n\n{long_item}\n"})
    code, out = _run(["open-items", "--root", str(tmp_path)], capsys)
    assert code == 0
    assert out == [f"docs/specs/01-a.md:5: open-point: {long_item[:100]}"]


def test_deferred_rows_open_and_closed__RDM_220(tmp_path, capsys):
    _plant(
        tmp_path,
        {
            "docs/prompts/kickoff-m9-sample.md": (
                "# Kickoff\n\n## State\n\n| Unit | Outcome |\n|---|---|\n| R1 | open here |\n\n"
                "### Deferred findings\n\n"
                "| Finding | Outcome |\n"
                "|---|---|\n"
                "| R1-F1: a | Fixed, abc1234 |\n"
                "| R1-F2: b | **Settled** by the owner: D-001 |\n"
                "| R1-F3: c | Closed |\n"
                "| R1-F4: d | Done, b6c79ec |\n"
                "| R1-F5: e | End of M1: fix test first |\n"
                "| R1-F6: f | **Owed** before the plan |\n"
                "| R1-F7: g | Deferred; to be Fixed later |\n"
                "\n### Session limits\n\n| R1-F8 | not in the table |\n"
            ),
            "docs/prompts/agent-brief.md": (
                "# Brief\n\n### Deferred findings\n\n| Finding | Outcome |\n|---|---|\n"
                "| X | open, but not a kickoff |\n"
            ),
        },
    )
    code, out = _run(["open-items", "--root", str(tmp_path)], capsys)
    assert code == 0
    kickoff = "docs/prompts/kickoff-m9-sample.md"
    assert out == [
        f"{kickoff}:17: deferred: | R1-F5: e | End of M1: fix test first |",
        f"{kickoff}:18: deferred: | R1-F6: f | **Owed** before the plan |",
        f"{kickoff}:19: deferred: | R1-F7: g | Deferred; to be Fixed later |",
    ]


def test_deferred_outcome_column_found_by_its_header__RDM_220(tmp_path, capsys):
    _plant(
        tmp_path,
        {
            "docs/prompts/kickoff-m9-sample.md": (
                "# Kickoff\n\n## Deferred findings\n\n"
                "| Finding | Outcome | Note |\n|---|---|---|\n"
                "| A | Fixed, 1234567 | still says open |\n"
                "| B | P3 | Fixed later |\n"
            ),
        },
    )
    code, out = _run(["open-items", "--root", str(tmp_path)], capsys)
    assert code == 0
    assert out == ["docs/prompts/kickoff-m9-sample.md:8: deferred: | B | P3 | Fixed later |"]


def test_open_items_exits_zero_on_an_empty_tree__RDM_220(tmp_path, capsys):
    (tmp_path / "docs").mkdir()
    code, out = _run(["open-items", "--root", str(tmp_path)], capsys)
    assert code == 0
    assert out == []


# --- RDM-221: decision references -----------------------------------------------------------


def test_header_naming_an_unknown_decision_fails__RDM_221(tmp_path, capsys):
    _plant(
        tmp_path,
        {
            "docs/decisions/decision-log.md": DECISION_LOG,
            "docs/specs/01-a.md": _spec("D-001, D-009 (part); observes D-002", "## 1. Body\n"),
        },
    )
    code, out = _run(["decisions", "--root", str(tmp_path)], capsys)
    assert code == 1
    assert out == ["docs/specs/01-a.md:6: header names D-009, which is not in the decision log"]


def test_header_range_names_every_number_in_it__RDM_221(tmp_path, capsys):
    _plant(
        tmp_path,
        {
            "docs/decisions/decision-log.md": DECISION_LOG,
            "docs/specs/01-a.md": _spec("D-001 to D-003", "## 1. Body\n\nAs D-002 says.\n"),
            "docs/specs/02-b.md": _spec("D-003 to D-005", "## 1. Body\n"),
        },
    )
    code, out = _run(["decisions", "--root", str(tmp_path)], capsys)
    assert code == 1
    assert out == ["docs/specs/02-b.md:6: header names D-005, which is not in the decision log"]


def test_body_citation_missing_from_header_fails__RDM_221(tmp_path, capsys):
    body = (
        "## 1. Body\n\n"
        "| STO-001 | Rule from D-001. |\n"
        "Per D-004, the cap ends a job.\n"
        "Again D-004.\n"
    )
    _plant(
        tmp_path,
        {
            "docs/decisions/decision-log.md": DECISION_LOG,
            "docs/specs/01-a.md": _spec("D-001", body),
        },
    )
    code, out = _run(["decisions", "--root", str(tmp_path)], capsys)
    assert code == 1
    assert out == ["docs/specs/01-a.md:11: body cites D-004, which the header does not name"]


def test_citations_in_header_open_points_quotes_and_code_do_not_count__RDM_221(tmp_path, capsys):
    body = (
        "## 1. Body\n\n"
        "Uses D-001.\n\n"
        "> As D-002 stood before the change.\n\n"
        "```\nD-003 in a code block\n```\n\n"
        "## Open points\n\n"
        "1. **Busy cap.** Settled by D-004.\n\n"
        "## After\n\n"
        "Text that cites D-001 again.\n"
    )
    _plant(
        tmp_path,
        {
            "docs/decisions/decision-log.md": DECISION_LOG,
            "docs/specs/01-a.md": "# 01 - Sample (see D-002)\n" + _spec("D-001", body)[14:],
        },
    )
    code, out = _run(["decisions", "--root", str(tmp_path)], capsys)
    assert code == 0
    assert out == []


def test_spec_without_a_header_row_is_a_problem__RDM_221(tmp_path, capsys):
    _plant(
        tmp_path,
        {
            "docs/decisions/decision-log.md": DECISION_LOG,
            "docs/specs/01-a.md": "# 01\n\n## 1. Body\n\nNo decisions cited.\n",
            "docs/specs/README.md": "# Specs\n\nCites D-099, but is not a numbered spec.\n",
        },
    )
    code, out = _run(["decisions", "--root", str(tmp_path)], capsys)
    assert code == 1
    assert out == ['docs/specs/01-a.md:1: no "Implements decisions" header row']


def test_decisions_clean_tree_exits_zero__RDM_221(tmp_path, capsys):
    _plant(
        tmp_path,
        {
            "docs/decisions/decision-log.md": DECISION_LOG,
            "docs/specs/01-a.md": _spec("D-001, D-002", "## 1. Body\n\nD-001 and D-002.\n"),
        },
    )
    code, out = _run(["decisions", "--root", str(tmp_path)], capsys)
    assert code == 0
    assert out == []


def test_command_line_exit_codes__RDM_220__RDM_221(tmp_path):
    _plant(
        tmp_path,
        {
            "docs/decisions/decision-log.md": DECISION_LOG,
            "docs/specs/01-a.md": _spec(
                "D-001", "## 1. Body\n\nD-002.\n\n## Open points\n\n1. X\n"
            ),
        },
    )
    script = ROOT / "tools" / "doc_check.py"

    def run(*args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(script), *args, "--root", str(tmp_path)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
            timeout=60,
        )

    items = run("open-items")
    assert items.returncode == 0
    assert items.stdout.splitlines() == ["docs/specs/01-a.md:14: open-point: 1. X"]
    problems = run("decisions")
    assert problems.returncode == 1
    assert problems.stdout.splitlines() == [
        "docs/specs/01-a.md:10: body cites D-002, which the header does not name"
    ]
    (tmp_path / "docs/specs/01-a.md").write_text(_spec("D-001", "## 1. Body\n"), encoding="utf-8")
    assert run("decisions").returncode == 0
    missing = subprocess.run(
        [sys.executable, str(script), "decisions", "--root", str(tmp_path / "nowhere")],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert missing.returncode == 2
