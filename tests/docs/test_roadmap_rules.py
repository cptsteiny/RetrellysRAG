"""Rules of spec 16 that the repository itself must keep (RDM-003 to RDM-005, RDM-200 to RDM-210).

The snapshot `roadmap_snapshot.json` holds a SHA-256 of each milestone's "A user can"
paragraph and of each of its exit-criteria rows (RDM-201). To refresh it after the owner
agreed to a change, run `uv run python tests/docs/test_roadmap_rules.py --update-snapshot`
and say so in the commit message.
"""

import hashlib
import json
import re
import sys
from functools import cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SNAPSHOT = Path(__file__).resolve().parent / "roadmap_snapshot.json"
ROADMAP = ROOT / "docs/specs/16-roadmap.md"
sys.path.insert(0, str(ROOT / "tools"))

import spec_check  # noqa: E402
from trace_check import (  # noqa: E402
    collectable_tests,
    phase_ids,
    phase_map_problems,
    phase_totals,
    pytest_files,
)

from tests.support import repo_parse  # noqa: E402

_MILESTONE_HEADING = re.compile(r"^## (\d+)\. (M\d) - ", re.M)


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _roadmap() -> str:
    return ROADMAP.read_text(encoding="utf-8")


def _section(text: str, start: str, end: str) -> str:
    """Text from the line starting `start` up to the line starting `end`."""
    a = text.index("\n" + start) + 1
    b = text.index("\n" + end, a) + 1
    return text[a:b]


def _milestone_sections(text: str) -> dict[str, str]:
    heads = list(_MILESTONE_HEADING.finditer(text))
    sections = {}
    for h in heads:
        end = text.index("\n## ", h.end()) + 1
        sections[h[2]] = text[h.start() : end]
    return sections


def _user_can(section: str) -> str:
    lines = section.splitlines()
    start = next(i for i, ln in enumerate(lines) if ln.startswith("**A user can"))
    para = []
    for ln in lines[start:]:
        if not ln.strip():
            break
        para.append(ln)
    return "\n".join(para)


def _exit_rows(section: str) -> dict[str, str]:
    rows = {}
    for ln in section.splitlines():
        if m := re.match(r"^\| (RDM-\d{3}) \|", ln):
            rows[m[1]] = ln
    return rows


def snapshot_of(text: str) -> dict:
    out = {}
    for milestone, section in _milestone_sections(text).items():
        out[milestone] = {
            "user_can": _sha(_user_can(section)),
            "exit_criteria": {k: _sha(v) for k, v in _exit_rows(section).items()},
        }
    return out


def test_parts_rows_listed_in_section_11_2__RDM_003():
    text = _roadmap()
    item6 = _section(text, "### 11.2", "## 12.")
    single = {(m[1], int(m[2])) for m in re.finditer(r"\b([A-Z]{3})-(\d{3})\b", item6)}
    spans = [
        (m[1], int(m[2]), int(m[4]))
        for m in re.finditer(r"\b([A-Z]{3})-(\d{3}) to (?:([A-Z]{3})-)?(\d{3})\b", item6)
    ]
    rows = {
        (m[1], int(m[2]), int(m[3])) for m in re.finditer(r"`([A-Z]{3}) (\d{3})-(\d{3})`", item6)
    }

    table = _section(text, "## 11. Requirement map", "### 11.1")
    parts_rows = []
    for ln in table.splitlines():
        if m := re.match(r"^\| ([A-Z]{3}) \| (\d{3}) \| (\d{3}) \| \S+ \| (.*) \|$", ln):
            if "parts" in m[4]:
                parts_rows.append((m[1], int(m[2]), int(m[3])))
    assert len(parts_rows) >= 30
    unlisted = []
    for prefix, lo, hi in parts_rows:
        named = (
            any(p == prefix and lo <= n <= hi for p, n in single)
            or any(p == prefix and a <= hi and lo <= b for p, a, b in spans)
            or (prefix, lo, hi) in rows
        )
        if not named:
            unlisted.append(f"{prefix} {lo:03}-{hi:03}")
    assert unlisted == []


_MONTHS = (
    "january|february|march|april|may|june|july|august|september|october|november|december"
    "|jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec"
)
_NUMBER_WORDS = "one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|a few|several"
_DATE_OR_EFFORT = [
    re.compile(r"\b\d{4}-\d{2}-\d{2}\b"),
    re.compile(rf"\b(?:{_MONTHS})\.?\s+(?:\d{{1,2}}(?:st|nd|rd|th)?,?\s+)?\d{{4}}\b", re.I),
    re.compile(r"\bQ[1-4]\s*\d{4}\b", re.I),
    re.compile(r"\b(?:FY|H[12])\s*\d{2,4}\b"),
    re.compile(
        rf"\b(?:\d+|{_NUMBER_WORDS})(?:\s*-\s*\d+)?\s+(?:person-)?(?:day|week|month|sprint|hour)s?\b",
        re.I,
    ),
    re.compile(r"\b(?:person-days|weeks of work|hours of work|effort)\b", re.I),
]


def dates_and_effort(text: str) -> list[str]:
    """Every date of delivery or effort figure in `text` (RDM-004)."""
    return [m.group(0) for rx in _DATE_OR_EFFORT for m in rx.finditer(text)]


def test_roadmap_has_no_dates_or_effort__RDM_004():
    body = _section(_roadmap(), "## 3. M0", "## 11. Requirement map")
    assert dates_and_effort(body) == []


def test_date_and_effort_check_catches_planted_phrases__RDM_004():
    # R3-F18: only ISO dates and four phrases used to be caught.
    for planted in (
        "Delivered by March 2027.",
        "Ship in Q2 2027.",
        "It takes two weeks.",
        "About 3 days of work.",
        "Planned for 2027-03-01.",
        "10 person-days",
        "a 6-week effort",
        "Done by Sept 2027",
        "two sprints",
    ):
        assert dates_and_effort(planted), planted
    assert dates_and_effort("Milestone M0 comes before M1.") == []


def test_m0_plan_head_repeats_user_can__RDM_005():
    sentence = _user_can(_milestone_sections(_roadmap())["M0"])
    plans = sorted((ROOT / "docs/plans").glob("*-m0-foundation.md"))
    assert len(plans) == 1
    head = "\n".join(plans[0].read_text(encoding="utf-8").splitlines()[:20])
    assert sentence in head


def test_user_can_and_exit_criteria_match_snapshot__RDM_201():
    expected = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    assert snapshot_of(_roadmap()) == expected


DECISION_LOG = ROOT / "docs/decisions/decision-log.md"


def milestone_set_problems(headings: list[str], log_text: str) -> list[str]:
    """The roadmap's milestone headings against the set the decision log fixes (RDM-202).

    D-041 names the milestones; a milestone split, merged or added needs a later entry that
    supersedes D-041, and the newest such entry then names the set."""
    rows = [ln for ln in log_text.splitlines() if re.match(r"^\| D-\d{3} \|", ln)]
    base = next(ln for ln in rows if ln.startswith("| D-041 |"))
    later = [ln for ln in rows if re.search(r"supersedes D-041\b", ln, re.I)]
    row = (later or [base])[-1]
    named = list(dict.fromkeys(re.findall(r"\bM\d\b", row.split("|")[3])))
    if headings != named:
        return [f"the roadmap has {headings}; the decision log fixes {named}"]
    return []


def test_milestones_are_m0_to_m7__RDM_202():
    headings = [m[2] for m in _MILESTONE_HEADING.finditer(_roadmap())]
    assert len(headings) >= 2  # the scan finds the headings
    assert milestone_set_problems(headings, DECISION_LOG.read_text(encoding="utf-8")) == []


def test_milestone_set_check_finds_planted_changes__RDM_202():
    log = (
        "| D-041 | 2026-11-14 | **Roadmap approved:** M0 foundation; M1 tier 1; M2 more. "
        "| x | y |\n"
    )
    three = ["M0", "M1", "M2"]
    assert milestone_set_problems(three, log) == []
    assert milestone_set_problems(["M0", "M1"], log)  # a milestone dropped
    assert milestone_set_problems([*three, "M3"], log)  # one added, no decision for it
    assert milestone_set_problems(["M0", "M2", "M1"], log)  # reordered
    split = (
        log + "| D-120 | 2027-01-01 | **Milestones re-cut** (supersedes D-041): M0; M1; M2; M3. "
        "| x | y |\n"
    )
    assert milestone_set_problems([*three, "M3"], split) == []  # the superseding entry names it
    assert milestone_set_problems(three, split)  # and the old set no longer matches


SPECS_DIR = ROOT / "docs/specs"


def _m0_ids(root: Path) -> set[str]:
    return spec_check.milestone_ids(root, "M0")


def _m1_ids(root: Path) -> set[str]:
    return spec_check.milestone_ids(root, "M1")


def test_m0_plan_maps_exactly_the_m0_ids__RDM_203():
    plan = next((ROOT / "docs/plans").glob("*-m0-foundation.md"))
    text = plan.read_text(encoding="utf-8")
    start = text.index("\n## Requirement map")
    end = text.index("\n## ", start + 1)
    ids = set()
    for ln in text[start:end].splitlines():
        cells = [c.strip() for c in ln.strip().strip("|").split("|")]
        if len(cells) == 3 and re.fullmatch(r"[A-Z]{3}-\d{3}", cells[0]):
            assert cells[1].isdigit(), ln
            assert cells[0] not in ids, f"{cells[0]} mapped twice"
            ids.add(cells[0])
    assert ids == repo_parse.of_tree(_m0_ids, SPECS_DIR)


@cache
def _collectable(digest: str, path: str) -> tuple[tuple[str, bool], ...]:
    return tuple(collectable_tests(Path(path)))


def collectable_now(path: Path) -> list[tuple[str, bool]]:
    """`collectable_tests` of the file as it is now, parsed once per text (I1 Task 13): a map
    check meets one file many times, and a file a test rewrites is read again."""
    return list(_collectable(hashlib.sha256(path.read_bytes()).hexdigest(), str(path)))


def map_row_problems(plan_text: str, tests_root: Path) -> list[str]:
    """Rows of the plan's Requirement map whose test is not a real test carrying the row's ID."""
    collected = set(pytest_files(tests_root))  # listed once per check, never kept
    start = plan_text.index("\n## Requirement map")
    end = plan_text.index("\n## ", start + 1)
    problems = []
    for line in plan_text[start:end].splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if not (len(cells) == 3 and re.fullmatch(r"[A-Z]{3}-\d{3}", cells[0])):
            continue
        requirement, target = cells[0], cells[2]
        if "::" not in target:
            problems.append(f"{requirement}: {target!r} is not path::name")
            continue
        relative, name = target.split("::", 1)
        path = tests_root / relative
        if not path.is_file():
            problems.append(f"{requirement}: no file {relative}")
            continue
        tests = collectable_now(path) if path in collected else []
        matching = [skipped for test, skipped in tests if test == name]
        if not matching:
            problems.append(f"{requirement}: no collectable test {name} in {relative}")
        elif len(matching) > 1:
            problems.append(f"{requirement}: {name} is defined more than once in {relative}")
        elif matching[0]:
            problems.append(f"{requirement}: {name} is skipped or expected to fail")
        elif requirement.replace("-", "_") not in name:
            problems.append(f"{requirement}: {name} does not carry the ID in its name")
    return problems


def test_m0_plan_map_rows_name_real_tests_with_their_id__RDM_203():
    plan = next((ROOT / "docs/plans").glob("*-m0-foundation.md"))
    assert map_row_problems(plan.read_text(encoding="utf-8"), ROOT / "tests") == []


def test_map_row_check_finds_planted_errors__RDM_203(tmp_path):
    tests = tmp_path / "tests"
    (tests / "x").mkdir(parents=True)
    (tests / "x" / "test_a.py").write_text(
        "import pytest\n"
        "\n\n"
        "def test_a__MST_001():\n    pass\n"
        "\n\n"
        "@pytest.mark.skip(reason='x')\n"
        "def test_skipped__MST_004():\n    pass\n"
        "\n\n"
        "@pytest.mark.xfail\n"
        "def test_xfail__MST_005():\n    pass\n"
        "\n\n"
        "def test_runtime_skip__MST_006():\n    pytest.skip('x')\n"
        "\n\n"
        "def test_nests__MST_007():\n    def inner__MST_002():\n        pass\n"
        "\n\n"
        "def helper__MST_003():\n    pass\n"
        "\n\n"
        "class TestK:\n    def test_m__MST_008(self):\n        pass\n"
        "\n    def helper__MST_009(self):\n        pass\n"
        "\n\n"
        "def test_twice__MST_010():\n    pass\n"
        "\n\n"
        "def test_twice__MST_010():\n    pass\n",
        encoding="utf-8",
    )
    (tests / "x" / "test_whole.py").write_text(
        "import pytest\n\npytestmark = pytest.mark.skip\n\n\ndef test_w__MST_011():\n    pass\n",
        encoding="utf-8",
    )
    (tests / "x" / "helpers.py").write_text("def test_h__MST_012():\n    pass\n", encoding="utf-8")
    table = "\n## Requirement map\n\n| ID | Task | Test |\n|---|---|---|\n{}\n## Next\n"
    rows = {
        "ok": ("| MST-001 | 1 | x/test_a.py::test_a__MST_001 |", True),
        "no file": ("| MST-001 | 1 | x/test_b.py::test_a__MST_001 |", False),
        "no test": ("| MST-001 | 1 | x/test_a.py::test_gone__MST_001 |", False),
        "wrong id": ("| MST-002 | 1 | x/test_a.py::test_a__MST_001 |", False),
        "no separator": ("| MST-001 | 1 | something |", False),
        # FT-F5: a name must be a collectable test that is not skipped
        "skipped": ("| MST-004 | 1 | x/test_a.py::test_skipped__MST_004 |", False),
        "xfail": ("| MST-005 | 1 | x/test_a.py::test_xfail__MST_005 |", False),
        "skipped at run time": ("| MST-006 | 1 | x/test_a.py::test_runtime_skip__MST_006 |", False),
        "nested function": ("| MST-002 | 1 | x/test_a.py::inner__MST_002 |", False),
        "helper": ("| MST-003 | 1 | x/test_a.py::helper__MST_003 |", False),
        "method of a test class": ("| MST-008 | 1 | x/test_a.py::TestK::test_m__MST_008 |", True),
        "method helper": ("| MST-009 | 1 | x/test_a.py::TestK::helper__MST_009 |", False),
        "defined twice": ("| MST-010 | 1 | x/test_a.py::test_twice__MST_010 |", False),
        "module skipped": ("| MST-011 | 1 | x/test_whole.py::test_w__MST_011 |", False),
        "file pytest does not collect": ("| MST-012 | 1 | x/helpers.py::test_h__MST_012 |", False),
    }
    for label, (row, ok) in rows.items():
        assert (map_row_problems(table.format(row), tests) == []) is ok, label


def phase_plan_problems(plan_text: str, phase_ids: set[str]) -> list[str]:
    """The IDs of the plan's Requirement map against the phase's IDs, and each Task cell."""
    start = plan_text.index("\n## Requirement map")
    end = plan_text.index("\n## ", start + 1)
    seen: dict[str, int] = {}
    problems = []
    for line in plan_text[start:end].splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if not (len(cells) == 3 and re.fullmatch(r"[A-Z]{3}-\d{3}", cells[0])):
            continue
        requirement, task = cells[0], cells[1]
        seen[requirement] = seen.get(requirement, 0) + 1
        if seen[requirement] == 2:
            problems.append(f"{requirement} is mapped twice")
        if not re.fullmatch(r"\d+", task):
            problems.append(f"{requirement}: Task cell {task!r} is not one task number")
    problems += [f"{i} is missing from the map" for i in sorted(phase_ids - set(seen))]
    problems += [f"{i} is not an ID of this phase" for i in sorted(set(seen) - phase_ids)]
    return problems


def completed_plan_row_problems(plan_text: str, tests_root: Path) -> list[str]:
    """`map_row_problems` for a plan whose Status row says `complete`; a plan in progress maps
    tests that do not exist yet, so its rows wait for the phase close."""
    status = next(ln for ln in plan_text.splitlines() if ln.startswith("| Status |"))
    return map_row_problems(plan_text, tests_root) if "complete" in status.lower() else []


def _phase_map_path() -> Path:
    return next((ROOT / "docs/plans").glob("*-m1-phases.md"))


def _phase_plans() -> list[tuple[str, Path]]:
    plans = []
    for path in sorted((ROOT / "docs/plans").glob("*-m1-*-*.md")):
        if m := re.search(r"-m1-(p\d|i1)-", path.name):
            plans.append((m[1].upper(), path))
    return plans


def test_m1_phase_map_gives_every_m1_id_one_phase__RDM_203():
    text = _phase_map_path().read_text(encoding="utf-8")
    ids = repo_parse.of_tree(_m1_ids, SPECS_DIR)
    assert phase_map_problems(text, ids) == []
    assert phase_totals(text)["Total"] == len(ids)


def test_phase_plans_map_exactly_their_phase_ids__RDM_203():
    text = _phase_map_path().read_text(encoding="utf-8")
    ids = repo_parse.of_tree(_m1_ids, SPECS_DIR)
    plans = _phase_plans()
    assert plans, "no phase plan found: was a plan file renamed?"
    for phase, path in plans:
        plan = path.read_text(encoding="utf-8")
        assert phase_plan_problems(plan, phase_ids(text, ids, phase)) == [], path.name


def test_complete_phase_plans_name_real_tests__RDM_203():
    plans = _phase_plans()
    assert plans, "no phase plan found: was a plan file renamed?"
    for _phase, path in plans:
        plan = path.read_text(encoding="utf-8")
        assert completed_plan_row_problems(plan, ROOT / "tests") == [], path.name


def test_phase_plan_map_check_finds_planted_errors__RDM_203(tmp_path):
    ids = {"STO-001", "STO-002"}
    head = "# P\n\n| | |\n|---|---|\n| Status | {} |\n\n## Requirement map\n\n"
    head += "| ID | Task | Test |\n|---|---|---|\n{}\n## Next\n"
    rows = {
        "STO-001": "| STO-001 | 1 | x/test_a.py::test_a__STO_001 |\n",
        "STO-002": "| STO-002 | 2 | x/test_a.py::test_b__STO_002 |\n",
    }
    clean = "".join(rows.values())
    assert phase_plan_problems(head.format("draft", clean), ids) == []
    planted = {
        "missing": (rows["STO-001"], ["STO-002 is missing from the map"]),
        "other phase": (
            clean + "| STO-009 | 3 | x/test_a.py::test_c__STO_009 |\n",
            ["STO-009 is not an ID of this phase"],
        ),
        "twice": (clean + rows["STO-001"], ["STO-001 is mapped twice"]),
        "two tasks": (
            rows["STO-001"] + "| STO-002 | 2, 7 | x/test_a.py::test_b__STO_002 |\n",
            ["STO-002: Task cell '2, 7' is not one task number"],
        ),
    }
    for label, (body, expected) in planted.items():
        assert phase_plan_problems(head.format("draft", body), ids) == expected, label
    tests = tmp_path / "tests"
    (tests / "x").mkdir(parents=True)
    (tests / "x" / "test_a.py").write_text("def test_a__STO_001():\n    pass\n", encoding="utf-8")
    plan = head.format("complete", clean)
    assert phase_plan_problems(plan, ids) == []
    expected = ["STO-002: no collectable test test_b__STO_002 in x/test_a.py"]
    assert completed_plan_row_problems(plan, tests) == expected
    draft = head.format("draft", clean)
    assert completed_plan_row_problems(draft, tests) == []
    assert phase_plan_problems(draft, ids) == []


SPEC_STATUSES = {"not started", "draft", "in review", "approved"}


def order_of_work_problems(
    spec_readme: str, plans: dict[str, str], kickoffs: set[str]
) -> list[str]:
    """The order of D-043 (RDM-210): specs approved, then a plan written and approved, then a
    kickoff prompt, then implementation. ``plans`` maps a plan's file name to its text and
    ``kickoffs`` holds the file names under `docs/prompts/`."""
    problems = []
    statuses = dict(re.findall(r"^\| `(\d\d-[^`]+\.md)` \|.*\| (\S[^|]*?) \|$", spec_readme, re.M))
    if not statuses:
        problems.append("the spec index lists no spec file")
    for name, status in statuses.items():
        if status not in SPEC_STATUSES:
            problems.append(f"{name}: status {status!r} is not one of {sorted(SPEC_STATUSES)}")
    for name, text in plans.items():
        milestone = re.search(r"-(m\d)-", name)
        status = next((ln for ln in text.splitlines() if ln.startswith("| Status |")), "")
        if not re.search(r"approved|complete", status, re.I):
            problems.append(f"{name}: the plan is not approved ({status!r})")
        for spec, spec_status in statuses.items():
            if spec_status != "approved":
                problems.append(f"{name}: a plan exists while {spec} is {spec_status}")
        if milestone and not any(k.startswith(f"kickoff-{milestone[1]}-") for k in kickoffs):
            problems.append(f"{name}: no kickoff prompt for {milestone[1]}")
    return problems


def test_m0_order_of_work__RDM_210():
    plans_dir = ROOT / "docs/plans"
    plans = {
        p.name: p.read_text(encoding="utf-8")
        for p in sorted(plans_dir.glob("2*-m[0-9]-*.md"))
        if not p.name.endswith("-m1-phases.md")
    }
    assert plans, "no milestone plan found: was a plan file renamed?"
    kickoffs = {p.name for p in (ROOT / "docs/prompts").glob("kickoff-*.md")}
    readme = (ROOT / "docs/specs/README.md").read_text(encoding="utf-8")
    assert order_of_work_problems(readme, plans, kickoffs) == []


def test_order_of_work_check_finds_each_planted_break__RDM_210():
    readme = "| `00-a.md` | A | `MST` | approved |\n| `01-b.md` | B | `DAT` | approved |\n"
    plan = {"2026-01-01-m0-foundation.md": "| Status | approved by the owner |\n"}
    kickoff = {"kickoff-m0-foundation.md"}
    assert order_of_work_problems(readme, plan, kickoff) == []
    draft = readme.replace("| `DAT` | approved", "| `DAT` | draft")
    assert order_of_work_problems(draft, plan, kickoff)  # a plan while a spec is a draft
    assert order_of_work_problems(readme, plan, set())  # a plan with no kickoff prompt
    unapproved = {"2026-01-01-m0-foundation.md": "| Status | draft |\n"}
    assert order_of_work_problems(readme, unapproved, kickoff)
    assert order_of_work_problems(readme.replace("approved", "finished"), plan, kickoff)
    assert order_of_work_problems("", plan, kickoff)  # the scan finds the spec rows
    assert order_of_work_problems(draft, {}, kickoff) == []  # no plan yet: drafts are in order


if __name__ == "__main__":
    if sys.argv[1:] == ["--update-snapshot"]:
        SNAPSHOT.write_text(json.dumps(snapshot_of(_roadmap()), indent=2) + "\n", encoding="utf-8")
        print(f"wrote {SNAPSHOT.name}")
    else:
        sys.exit("usage: test_roadmap_rules.py --update-snapshot")
