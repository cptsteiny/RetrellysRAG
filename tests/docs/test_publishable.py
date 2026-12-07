"""The tree must be publishable (RDM-226) and carry community files and a README (RDM-227).

RDM-226 (D-111): a scan of the files tracked by git finds no local user path, no personal
email address, no file over 1 MB that is not listed here, and none of the files D-111
removes. RDM-227: `SECURITY.md`, `CONTRIBUTING.md` and `CODE_OF_CONDUCT.md` exist,
`SECURITY.md` links to the private advisory form, and the README opens with a
work-in-progress notice and a roadmap table that matches spec 16.

The scanner reports a path and a kind, never the matched text, so a failure message does not
print what it found. This file never writes a real name or address: the planted names are
generic and are joined at run time so the scan of this file stays clean.
"""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
ROADMAP = ROOT / "docs/specs/16-roadmap.md"

# --- RDM-226 allow-lists ---------------------------------------------------------------------

# The notice of RDM-227 is required until M1's release build replaces it (SEC-306); that
# task sets this to False.
README_NOTICE_REQUIRED = True

# Largest tracked file, in bytes: 1 MB [CAL] (RDM-226 (3)).
MAX_FILE_BYTES = 1_000_000

# Files D-111 removes from the repository (copyrighted text and copies of Docling code).
REMOVED_PATHS = frozenset(
    {
        "docs/research/benchmarks/fed.txt",
        "docs/research/benchmarks/docdoc.py",
        "docs/research/benchmarks/b_base.py",
    }
)

# Names that stand for "some user" in a path. A path such as `/Users/someone/x` names no real
# account. Each entry says where the form comes from.
PLACEHOLDER_NAMES = frozenset(
    {
        "someone",  # fixture paths in tests/api: an invented user
        "user",  # the redacted form used in the research notes
        "username",  # generic spelling
        "name",  # the literal `<name>` written without brackets
        "you",  # "/home/<you>/" in instructions
        "me",  # first-person form in instructions
        "x",  # a one-letter stand-in, as in "`/Users/x/`" in the pattern lists of reports
        "example",  # documentation examples
        "runner",  # the user of GitHub's hosted Linux and macOS runners
        "runneradmin",  # the user of GitHub's hosted Windows runners
    }
)

# A name that begins with one of these is a template or a variable (`<name>`, `{user}`,
# `$USER`, `%USERNAME%`, `*`, `~`) or an ellipsis (`/Users/...`), not an account.
PLACEHOLDER_PREFIXES = "<{$%*[~."

# Email domains that identify no person (RDM-226 (2)).
ALLOWED_EMAIL_DOMAINS = frozenset(
    {
        "users.noreply.github.com",  # GitHub noreply address: `<id>+<account>@...`
        "example.com",
        "example.org",
        "example.net",
    }
)

# A decorator written after an escaped newline in source text (`\\n@pytest.mark.skip`, or the
# `n@pytest.mark.skip` of a report that dropped the backslash) reads as an address; these
# domains are not addresses.
NOT_ADDRESS_DOMAIN_PREFIXES = ("pytest.mark.",)

# Whole addresses allowed anywhere: GitHub's own noreply sender.
ALLOWED_EMAIL_ADDRESSES = frozenset({"noreply@github.com"})

# Named third-party addresses, each tied to the one file that holds it: path -> addresses.
# Each entry needs a comment saying whose address it is and why the file keeps it.
THIRD_PARTY_EMAILS: dict[str, frozenset[str]] = {
    # An author of a cited paper, quoted in the audit as the evidence for removing `fed.txt`.
    # Joined here so that this file does not hold the address itself.
    "docs/plans/reports/public-readiness-audit.md": frozenset({"milads" + "@" + "microsoft.com"}),
}

# Tracked files over MAX_FILE_BYTES that stay: path -> why. Empty on purpose.
LARGE_FILES: dict[str, str] = {}

# --- the scanner --------------------------------------------------------------------------------

_TEMPLATE_NAME = r"[^\s/\\\"'`]+"
_POSIX_PATH = re.compile(rf"(?<![\w.\-])/(?:Users|home)/({_TEMPLATE_NAME})")
_WINDOWS_PATH = re.compile(rf"[A-Za-z]:\\{{1,2}}Users\\{{1,2}}({_TEMPLATE_NAME})", re.I)
_DASHED_PATH = re.compile(r"(?:(?<![A-Za-z0-9])-|--)Users-([A-Za-z0-9_.<>{}$%]+)-")
# The lookbehind keeps the scan linear on a long run of name characters with no "@".
_EMAIL = re.compile(
    r"(?<![A-Za-z0-9._%+\-])[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}"
)


def _is_placeholder(name: str) -> bool:
    return name.lower() in PLACEHOLDER_NAMES or name[:1] in PLACEHOLDER_PREFIXES


def _tracked_files(root: Path) -> list[str]:
    out = subprocess.run(
        ["git", "-C", str(root), "ls-files", "-z"], capture_output=True, check=True, timeout=60
    ).stdout
    return [p.decode("utf-8") for p in out.split(b"\0") if p]


def _email_allowed(address: str, rel: str) -> bool:
    lowered = address.lower()
    domain = lowered.rsplit("@", 1)[1]
    return (
        domain.startswith(NOT_ADDRESS_DOMAIN_PREFIXES)
        or domain in ALLOWED_EMAIL_DOMAINS
        or lowered in ALLOWED_EMAIL_ADDRESSES
        or lowered in {a.lower() for a in THIRD_PARTY_EMAILS.get(rel, ())}
    )


def scan_tracked_files(root: Path) -> list[tuple[str, str]]:
    """Return `(path, kind)` for each problem in the files git tracks under `root`.

    Kinds: `removed-file`, `oversize`, `user-path`, `email`. The matched text is never
    returned.
    """
    findings: set[tuple[str, str]] = set()
    for rel in _tracked_files(root):
        if rel in REMOVED_PATHS:
            findings.add((rel, "removed-file"))
        path = root / rel
        if not path.is_file():
            continue
        data = path.read_bytes()
        if len(data) > MAX_FILE_BYTES and rel not in LARGE_FILES:
            findings.add((rel, "oversize"))
        if b"\0" in data[:8192]:
            continue  # binary: size is checked, text patterns are not
        text = data.decode("utf-8", errors="replace")
        for pattern in (_POSIX_PATH, _WINDOWS_PATH, _DASHED_PATH):
            if any(not _is_placeholder(m.group(1)) for m in pattern.finditer(text)):
                findings.add((rel, "user-path"))
        if any(not _email_allowed(m.group(0), rel) for m in _EMAIL.finditer(text)):
            findings.add((rel, "email"))
    return sorted(findings)


# --- planted trees -------------------------------------------------------------------------------

# Invented, generic names, joined at run time so no pattern appears in this file's text.
_WHO = "pat" + "ricia"
_MAIL = _WHO + "@" + "corp.test"


def _git_repo(path: Path, files: dict[str, bytes | str]) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", str(path)], check=True, timeout=60)
    for rel, content in files.items():
        target = path / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))
    subprocess.run(["git", "-C", str(path), "add", "-A"], check=True, timeout=60)
    return path


# --- RDM-226 -----------------------------------------------------------------------------------


def test_tracked_files_are_publishable__RDM_226():
    findings = scan_tracked_files(ROOT)
    assert findings == [], "not publishable (path, kind): " + "; ".join(
        f"{p} [{k}]" for p, k in findings
    )


_PLANTED = {
    "posix_users.txt": ("/Users/" + _WHO + "/notes", "user-path"),
    "posix_home.txt": ("see /home/" + _WHO + "/work/x", "user-path"),
    "windows.txt": ("C:\\Users\\" + _WHO + "\\AppData", "user-path"),
    "windows_escaped.json": ('"C:\\\\Users\\\\' + _WHO + '\\\\x"', "user-path"),
    "dashed_single.txt": ("dir -Users-" + _WHO + "-proj", "user-path"),
    "dashed_double.txt": ("c--Users-" + _WHO + "-proj", "user-path"),
    "email.txt": ("contact " + _MAIL, "email"),
}


@pytest.mark.parametrize("name", sorted(_PLANTED))
def test_publishable_scan_reports_each_planted_kind__RDM_226(tmp_path, name):
    content, kind = _PLANTED[name]
    repo = _git_repo(tmp_path / "r", {name: content, "clean.txt": "nothing here\n"})
    assert scan_tracked_files(repo) == [(name, kind)]


def test_publishable_scan_reports_a_2_mb_file__RDM_226(tmp_path):
    repo = _git_repo(tmp_path / "r", {"big.dat": b"x" * (2 * 1024 * 1024)})
    assert scan_tracked_files(repo) == [("big.dat", "oversize")]


def test_publishable_scan_size_limit_is_one_megabyte__RDM_226(tmp_path):
    files = {"at.dat": b"x" * MAX_FILE_BYTES, "over.dat": b"x" * (MAX_FILE_BYTES + 1)}
    repo = _git_repo(tmp_path / "r", files)
    assert scan_tracked_files(repo) == [("over.dat", "oversize")]


def test_publishable_scan_allows_a_listed_large_file__RDM_226(tmp_path, monkeypatch):
    repo = _git_repo(tmp_path / "r", {"big.dat": b"x" * (MAX_FILE_BYTES + 1)})
    monkeypatch.setitem(LARGE_FILES, "big.dat", "a test of the list")
    assert scan_tracked_files(repo) == []


def test_publishable_scan_reports_each_removed_path__RDM_226(tmp_path):
    repo = _git_repo(tmp_path / "r", {p: "stub\n" for p in sorted(REMOVED_PATHS)})
    assert scan_tracked_files(repo) == sorted((p, "removed-file") for p in REMOVED_PATHS)


def test_removed_paths_are_the_ones_d111_names__RDM_226():
    assert {Path(p).name for p in REMOVED_PATHS} == {"fed.txt", "docdoc.py", "b_base.py"}
    assert {str(Path(p).parent.as_posix()) for p in REMOVED_PATHS} == {"docs/research/benchmarks"}


def test_publishable_scan_allows_placeholders_and_safe_addresses__RDM_226(tmp_path):
    text = "\n".join(
        [
            "/Users/<name>/Documents and /home/<user>/x",
            "/Users/someone/Private/notes and C:\\Users\\someone\\notes.txt",
            "C:\\\\Users\\\\%USERNAME%\\\\x and /home/$USER/y and /home/runner/work",
            "dir c--Users-<user>-AIAgents and -Users-<name>-",
            "https://example.com/home/<dir>/teach and docs/home/x/y",
            "1234+someone@users.noreply.github.com and noreply@github.com",
            "me@example.com me@example.org me@example.net",
            "other /Users/... hits and a source string import pytest\\n@pytest.mark.skip",
            "a path /Users/x/ and `C:\\Users\\x\\`",
        ]
    )
    repo = _git_repo(tmp_path / "r", {"ok.md": text})
    assert scan_tracked_files(repo) == []


def test_publishable_scan_ignores_binary_content_but_not_its_size__RDM_226(tmp_path):
    # Decoded as text, these bytes would hold a personal address; a binary is not scanned.
    blob = b"\0\1\2" + _MAIL.encode()
    repo = _git_repo(tmp_path / "r", {"a.bin": blob})
    assert scan_tracked_files(repo) == []


def test_third_party_address_is_tied_to_its_file__RDM_226(tmp_path, monkeypatch):
    other = "pkg" + "@" + "vendor.test"
    files = {"third_party/NOTICE.txt": "author " + other, "docs/other.md": "author " + other}
    repo = _git_repo(tmp_path / "r", files)
    monkeypatch.setitem(THIRD_PARTY_EMAILS, "third_party/NOTICE.txt", frozenset({other}))
    assert scan_tracked_files(repo) == [("docs/other.md", "email")]


def test_a_finding_does_not_carry_the_matched_text__RDM_226(tmp_path):
    repo = _git_repo(tmp_path / "r", {"a.txt": "/Users/" + _WHO + "/x " + _MAIL})
    flat = repr(scan_tracked_files(repo))
    assert _WHO not in flat and _MAIL not in flat


def test_scan_skips_a_tracked_file_missing_from_disk__RDM_226(tmp_path):
    repo = _git_repo(tmp_path / "r", {"gone.txt": "x", "kept.txt": "y"})
    (repo / "gone.txt").unlink()
    assert scan_tracked_files(repo) == []


# --- RDM-227 -----------------------------------------------------------------------------------

_COMMUNITY = ("SECURITY.md", "CONTRIBUTING.md", "CODE_OF_CONDUCT.md", "README.md")
_HEADER = ["Milestone", "Name", "What a user can do", "Status"]


def _expected_milestones(roadmap: str) -> list[tuple[str, str, str]]:
    """`(id, name, status)` for each milestone of sections 3 to 10 of spec 16, in order."""
    heads = list(re.finditer(r"^## (\d+)\. (M\d+) - (.+?)\s*$", roadmap, re.M))
    rows = []
    first_open_seen = False
    for i, h in enumerate(heads):
        if not 3 <= int(h[1]) <= 10:
            continue
        end = heads[i + 1].start() if i + 1 < len(heads) else len(roadmap)
        body = roadmap[h.end() : end]
        if re.search(r"^\*\*Status\.\*\* Complete", body, re.M):
            status = "complete"
        elif not first_open_seen:
            status, first_open_seen = "in progress", True
        else:
            status = "planned"
        rows.append((h[2], h[3], status))
    return rows


def _table_cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def community_problems(root: Path, roadmap: str) -> list[str]:
    """Return what is wrong with the community files and README under `root` (RDM-227)."""
    problems = []
    for name in _COMMUNITY:
        if not (root / name).is_file():
            problems.append(f"{name} is missing")
    security = root / "SECURITY.md"
    if security.is_file() and not re.search(
        r"https://github\.com/[^/\s)]+/RetrellysRAG/security/advisories/new",
        security.read_text(encoding="utf-8"),
    ):
        problems.append("SECURITY.md does not link to the repository's /security/advisories/new")
    readme = root / "README.md"
    if not readme.is_file():
        return problems
    lines = readme.read_text(encoding="utf-8").splitlines()
    title = next((i for i, ln in enumerate(lines) if ln.startswith("# ")), None)
    if title is None:
        return [*problems, "README.md has no title line"]
    rest = lines[title + 1 :]
    while rest and not rest[0].strip():
        rest = rest[1:]
    first = []
    for ln in rest:
        if not ln.strip():
            break
        first.append(ln)
    paragraph = " ".join(first)
    if README_NOTICE_REQUIRED:
        if "Work in progress" not in paragraph:
            problems.append("the first paragraph after the title lacks 'Work in progress'")
        if "no release yet" not in paragraph.lower():
            problems.append("the first paragraph after the title does not say there is no release")
    start = next((i for i, ln in enumerate(lines) if ln.strip() == "## Roadmap"), None)
    if start is None:
        return [*problems, "README.md has no '## Roadmap' section"]
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    table = [ln for ln in lines[start:end] if ln.lstrip().startswith("|")]
    if not table or _table_cells(table[0]) != _HEADER:
        return [*problems, f"the roadmap table header is not {_HEADER}"]
    rows = [_table_cells(ln) for ln in table[2:]]
    expected = _expected_milestones(roadmap)
    got = [(r[0], r[1], r[3] if len(r) > 3 else "") for r in rows]
    if got != expected:
        problems.append(f"roadmap rows (id, name, status) are {got}, expected {expected}")
    for r in rows:
        if len(r) != 4 or not r[2]:
            problems.append(f"roadmap row {r[0] if r else '?'} has no summary or is malformed")
    return problems


def _copy_community(dest: Path) -> Path:
    dest.mkdir(parents=True)
    for name in _COMMUNITY:
        if (ROOT / name).is_file():
            shutil.copy(ROOT / name, dest / name)
    return dest


def _roadmap_text() -> str:
    return ROADMAP.read_text(encoding="utf-8")


def test_community_files_and_readme__RDM_227(tmp_path):
    copy = _copy_community(tmp_path / "c")
    assert community_problems(copy, _roadmap_text()) == []
    assert community_problems(ROOT, _roadmap_text()) == []


def test_expected_milestones_follow_the_roadmap__RDM_227():
    rows = _expected_milestones(_roadmap_text())
    assert [r[0] for r in rows] == [f"M{i}" for i in range(8)]
    assert rows[0] == ("M0", "Foundation", "complete")
    assert [r[2] for r in rows[1:]] == ["in progress"] + ["planned"] * 6


def test_expected_milestones_derive_status_from_the_status_line__RDM_227():
    text = (
        "## 3. M0 - A\n\n**Status.** Complete (x).\n\n"
        "## 4. M1 - B\n\nbody\n\n"
        "## 5. M2 - C\n\nbody\n\n"
        "## 11. M8 - D\n\n**Status.** Complete\n"
    )
    assert _expected_milestones(text) == [
        ("M0", "A", "complete"),
        ("M1", "B", "in progress"),
        ("M2", "C", "planned"),
    ]


def _edit(copy: Path, name: str, old: str, new: str) -> None:
    path = copy / name
    text = path.read_text(encoding="utf-8")
    assert old in text, f"planted edit not applicable: {old!r} not in {name}"
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def _rewrite_rows(copy: Path, fn) -> None:
    path = copy / "README.md"
    lines = path.read_text(encoding="utf-8").splitlines()
    start = next(i for i, ln in enumerate(lines) if ln.strip() == "## Roadmap")
    rows = [i for i in range(start, len(lines)) if re.match(r"\| M\d ", lines[i])]
    new = fn([lines[i] for i in rows])
    lines[rows[0] : rows[-1] + 1] = new
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _mutate_status(rows: list[str]) -> list[str]:
    assert rows[2].rstrip().endswith("planned |")
    return [*rows[:2], rows[2].replace("planned |", "complete |"), *rows[3:]]


_FAULTS = {
    "missing SECURITY.md": (lambda c: (c / "SECURITY.md").unlink(), "SECURITY.md is missing"),
    "missing CONTRIBUTING.md": (
        lambda c: (c / "CONTRIBUTING.md").unlink(),
        "CONTRIBUTING.md is missing",
    ),
    "missing CODE_OF_CONDUCT.md": (
        lambda c: (c / "CODE_OF_CONDUCT.md").unlink(),
        "CODE_OF_CONDUCT.md is missing",
    ),
    "security without the link": (
        lambda c: (c / "SECURITY.md").write_text("Report to us.\n", encoding="utf-8"),
        "/security/advisories/new",
    ),
    "security link to another path": (
        lambda c: _edit(c, "SECURITY.md", "/security/advisories/new", "/issues/new"),
        "/security/advisories/new",
    ),
    "notice without the words": (
        lambda c: _edit(c, "README.md", "**Work in progress.**", "**Note.**"),
        "Work in progress",
    ),
    "notice without 'no release yet'": (
        lambda c: _edit(c, "README.md", "no release yet", "a release soon"),
        "no release",
    ),
    "notice moved below the roadmap": (
        lambda c: _move_notice_below_roadmap(c),
        "Work in progress",
    ),
    "missing milestone row": (
        lambda c: _rewrite_rows(c, lambda rows: rows[:3] + rows[4:]),
        "roadmap rows",
    ),
    "extra milestone row": (
        lambda c: _rewrite_rows(c, lambda rows: [*rows, rows[-1].replace("M7", "M8")]),
        "roadmap rows",
    ),
    "reordered milestone rows": (
        lambda c: _rewrite_rows(c, lambda rows: [rows[1], rows[0], *rows[2:]]),
        "roadmap rows",
    ),
    "renamed milestone": (
        lambda c: _edit(c, "README.md", "| Foundation |", "| Base |"),
        "roadmap rows",
    ),
    "wrong status": (lambda c: _rewrite_rows(c, _mutate_status), "roadmap rows"),
    "empty summary": (
        lambda c: _rewrite_rows(
            c, lambda rows: [re.sub(r"^(\| M0 \| [^|]+\|)[^|]*\|", r"\1  |", rows[0]), *rows[1:]]
        ),
        "no summary",
    ),
    "no roadmap heading": (
        lambda c: _edit(c, "README.md", "## Roadmap", "## Plans"),
        "Roadmap",
    ),
}


def _move_notice_below_roadmap(copy: Path) -> None:
    path = copy / "README.md"
    lines = path.read_text(encoding="utf-8").splitlines()
    title = next(i for i, ln in enumerate(lines) if ln.startswith("# "))
    first = next(i for i in range(title + 1, len(lines)) if lines[i].strip())
    last = first
    while last + 1 < len(lines) and lines[last + 1].strip():
        last += 1
    notice = lines[first : last + 1]
    del lines[first : last + 2]
    lines.extend(["", *notice, ""])
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


@pytest.mark.parametrize("fault", sorted(_FAULTS))
def test_readme_and_community_checks_find_planted_faults__RDM_227(tmp_path, fault):
    plant, expect = _FAULTS[fault]
    copy = _copy_community(tmp_path / "c")
    assert community_problems(copy, _roadmap_text()) == []  # the plant is the only change
    plant(copy)
    problems = community_problems(copy, _roadmap_text())
    assert problems, f"no problem found for: {fault}"
    assert any(expect in p for p in problems), (fault, problems)


def test_notice_check_sits_behind_the_named_constant__RDM_227(tmp_path, monkeypatch):
    copy = _copy_community(tmp_path / "c")
    _edit(copy, "README.md", "**Work in progress.**", "**Note.**")
    _edit(copy, "README.md", "no release yet", "a release soon")
    assert community_problems(copy, _roadmap_text())
    monkeypatch.setattr(__import__(__name__, fromlist=["x"]), "README_NOTICE_REQUIRED", False)
    assert community_problems(copy, _roadmap_text()) == []


def test_a_roadmap_status_change_is_caught__RDM_227(tmp_path):
    copy = _copy_community(tmp_path / "c")
    roadmap = _roadmap_text().replace("**Status.** Complete", "**Status.** Open", 1)
    problems = community_problems(copy, roadmap)
    assert any("roadmap rows" in p for p in problems), problems
