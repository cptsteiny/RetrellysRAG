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
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SNAPSHOT = Path(__file__).resolve().parent / "roadmap_snapshot.json"
ROADMAP = ROOT / "docs/specs/16-roadmap.md"
sys.path.insert(0, str(ROOT / "tools"))

import spec_check  # noqa: E402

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


def test_parts_rows_listed_in_open_points__RDM_003():
    text = _roadmap()
    open_points = text[text.index("\n## Open points") :]
    item6 = re.search(r"^6\. (.*?)(?=^7\. )", open_points, re.S | re.M).group(1)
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


def test_roadmap_has_no_dates_or_effort__RDM_004():
    body = _section(_roadmap(), "## 3. M0", "## 11. Requirement map")
    assert not re.search(r"\b\d{4}-\d{2}-\d{2}\b", body)
    for unit in ("person-days", "weeks of work", "hours of work", "effort"):
        assert unit not in body.lower(), unit


def test_m0_plan_head_repeats_user_can__RDM_005():
    sentence = _user_can(_milestone_sections(_roadmap())["M0"])
    plans = sorted((ROOT / "docs/plans").glob("*-m0-foundation.md"))
    assert len(plans) == 1
    head = "\n".join(plans[0].read_text(encoding="utf-8").splitlines()[:20])
    assert sentence in head


def test_user_can_and_exit_criteria_match_snapshot__RDM_201():
    expected = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    assert snapshot_of(_roadmap()) == expected


def test_milestones_are_m0_to_m7__RDM_202():
    headings = [m[2] for m in _MILESTONE_HEADING.finditer(_roadmap())]
    assert headings == [f"M{i}" for i in range(8)]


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
            assert "::" in cells[2] or cells[2], ln
            assert cells[0] not in ids, f"{cells[0]} mapped twice"
            ids.add(cells[0])
    assert ids == spec_check.milestone_ids(ROOT / "docs/specs", "M0")


def test_m0_order_of_work__RDM_210():
    readme = (ROOT / "docs/specs/README.md").read_text(encoding="utf-8")
    statuses = re.findall(r"^\| `\d\d-[^`]+\.md` \|.*\| (\S[^|]*?) \|$", readme, re.M)
    assert len(statuses) == 17
    assert set(statuses) == {"approved"}
    plan = next((ROOT / "docs/plans").glob("*-m0-foundation.md"))
    header = "\n".join(plan.read_text(encoding="utf-8").splitlines()[:12])
    assert re.search(r"\| Status \| approved", header)
    assert (ROOT / "docs/prompts/kickoff-m0-foundation.md").is_file()


if __name__ == "__main__":
    if sys.argv[1:] == ["--update-snapshot"]:
        SNAPSHOT.write_text(json.dumps(snapshot_of(_roadmap()), indent=2) + "\n", encoding="utf-8")
        print(f"wrote {SNAPSHOT.name}")
    else:
        sys.exit("usage: test_roadmap_rules.py --update-snapshot")
