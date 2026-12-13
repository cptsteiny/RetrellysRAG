"""The tree must be publishable (RDM-226) and carry community files and a README (RDM-227).

RDM-226 (D-111): a scan of the files tracked by git finds no local user path, no personal
email address, no file over 1 MB that is not listed here, and none of the files D-111
removes. RDM-227: `SECURITY.md`, `CONTRIBUTING.md` and `CODE_OF_CONDUCT.md` exist,
`SECURITY.md` links to the private advisory form, and the README opens with a
work-in-progress notice and a roadmap table that matches spec 16.

The scanner reports a path and a kind, never the matched text, so a failure message does not
print what it found. `scan_blob` scans one path and its bytes, so a scan of history (I1 Task 4)
can pass each blob's own bytes; `scan_tracked_files` runs it over `git ls-files`. A binary (a
NUL in the first 8 KB, which includes UTF-16 without a BOM) is checked for size and hash only.

Known limits (the scanner is a heuristic, FB-U1b-R3): a path with five or more backslashes
per separator (one to four are covered: a Windows path written plain, escaped once in JSON, or
escaped twice; escaped three times it has eight); a separator written in another encoding than
`%2F` or `%5C` (a fullwidth slash, `%252F`, `&#47;`); the dashed form of the session folder,
`-private-tmp-claude-<uid>-`; the tilde-user form `~<name>/`, which
only a shell reads and which ordinary prose (`~5/10`) would trip; an address with its "@"
written in any other encoding than `%40`; and a dashed project folder behind another prefix
than the listed ones (`-mnt-<drive>-Users-`, `-<drive>-Users-`, `-System-Volumes-Data-Users-`,
`-Volumes-<volume>-Users-`, `-var-home-`, `--wsl--<distro>-home-`,
`--wsl-localhost-<distro>-home-`), because a rule for "any prefix" reports flags such as
`--set-home-dir`.

This file never writes a real name or address: the planted names are generic and are joined
at run time so the scan of this file stays clean.
"""

import hashlib
import os
import re
import shutil
import subprocess
import time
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

# SHA-256 of the three files D-111 removes, from `docs/plans/reports/m1-i1-task-01.md`. A
# tracked file with one of these contents is reported wherever it lives.
REMOVED_HASHES = frozenset(
    {
        "22f605c509f93d8ad93ab420e9302421301b8dc1fa0dc2dab74f64df41539314",  # fed.txt
        "62d755d33afe74ffa632086d0bdd43083227a70f7124e063d1b829d0f9e3fc1f",  # docdoc.py
        "b0481e0ccd905201250ced5185ac9ddcbc07fa7b4fb2254e443e90877f6bf82f",  # b_base.py
    }
)

# Text that a file may hold although it looks like a user path: file -> strings. Each entry is
# tied to the one file that holds it and ends with its closing character. A match is allowed
# only when it lies inside one occurrence of an entry, so an entry never hides a longer name
# that begins the same way (FB-U1-R2). Records quote path forms with `<name>` and need no entry
# (FB-U1-R1).
ALLOWED_PATH_TEXT: dict[str, tuple[str, ...]] = {
    # The address of a cited survey, on a university web server, in a research note.
    "docs/research/02-conflict-resolution-and-attribution.md": (
        "khoury.northeastern.edu/home" + "/vip/",
    ),
}

# Names that stand for "some user" in a path. A path such as `/Users/someone/x` names no real
# account. A name is matched whole, so `someone2` or `xavier` is reported. Each entry says where
# the form comes from.
PLACEHOLDER_NAMES = frozenset(
    {
        "someone",  # fixture paths in tests/api and two M0 reviews: an invented user
        "x",  # a one-letter stand-in, as in "`/Users/x/`" in the pattern lists of reports
        "runner",  # the user of GitHub's hosted Linux and macOS runners
        "runneradmin",  # the user of GitHub's hosted Windows runners
    }
)

# A name that begins with one of these is a template or a variable (`<name>`, `$USER`,
# `%USERNAME%`) or an ellipsis (`/Users/...`), not an account.
PLACEHOLDER_PREFIXES = "<$%."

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
# Empty on purpose: CLAUDE.md rule 10 keeps every person's address out of the tree. An entry
# needs a comment saying whose address it is and why the file keeps it.
THIRD_PARTY_EMAILS: dict[str, frozenset[str]] = {}

# Tracked files over MAX_FILE_BYTES that stay: path -> why. Empty on purpose.
LARGE_FILES: dict[str, str] = {}

# --- the scanner --------------------------------------------------------------------------------

# A path separator: one to four backslashes (a Windows path, written plain, escaped once in
# JSON or escaped twice), or a slash, which JSON may escape (FB-U1-R3).
_SEP = r"(?:\\{1,4}|\\{0,3}/|%2F|%5C)"
# A name in a slash or backslash path runs to the next separator, white space or quote.
_PATH_NAME = r"(?:(?!%2F|%5C)[^\s/\\\"'`])+"
# `/Users/<name>`, `/home/<name>`, `C:\Users\<name>`, `\Users\<name>` and `C:/Users/<name>`,
# after any text (`/mnt/c/Users/`, `/System/Volumes/Data/Users/`, `/var/home/`,
# `file://localhost/Users/`, `\\host\c$\Users\`) and in any case (U1-F1, FB-U1-R3).
_HOME_PATH = re.compile(rf"{_SEP}(?:Users|home){_SEP}({_PATH_NAME})", re.I)
# A Claude Code project folder name: `-Users-<name>` (a macOS home, and `c--Users-<name>` on
# Windows) and `-home-<name>` (Linux). The name ends at the first character that cannot be in
# a name. A letter or digit before `-Users-` rules out `bar-Users-guide`; a letter, digit or
# dash before `-home-` rules out `my-home-page` and `--home-dir` (U1-F3, FB-U1-R3).
_DASH_NAME = r"([\w.<>$%]+)"
_DASHED_USERS = re.compile(rf"(?<![^\W_])-Users-{_DASH_NAME}", re.I)
_DASHED_HOME = re.compile(rf"(?<![^\W_]|-)-home-{_DASH_NAME}", re.I)
# The same folder names behind another prefix, each the dashed form of a slash prefix that
# `_HOME_PATH` already reports (FB-U1b-R1): `/mnt/<drive>/Users/` (WSL), `/<drive>/Users/` (Git
# Bash), `/System/Volumes/Data/Users/`, `/Volumes/<volume>/Users/`, `/var/home/` (Silverblue),
# and `\\wsl$\<distro>\home\` (`--wsl--<distro>-home-`) or `\\wsl.localhost\<distro>\home\`
# (`--wsl-localhost-<distro>-home-`) from Windows. The prefix starts the name: it follows
# neither a letter or digit nor, for `-var-home-` and the drive forms, a dash, so
# `my-var-home-page`, `--var-home-dir` and `bar-c-Users-guide` pass. The distro and
# volume parts are bounded, which keeps the scan linear.
_DASHED_PREFIXED = re.compile(
    rf"(?<![^\W_]|-)-(?:(?:mnt-)?[a-z]-Users|var-home)-{_DASH_NAME}"
    rf"|(?<![^\W_])-(?:System-)?Volumes-[\w.-]{{1,64}}?-Users-{_DASH_NAME}"
    rf"|(?<![^\W_])--wsl(?:--|-localhost-)[\w.-]{{1,64}}?-home-{_DASH_NAME}",
    re.I,
)
# A Claude Code session folder: `/tmp/claude-<uid>` (macOS and Linux) and
# `Temp/claude/<hex id>` (Windows), with any separator and in any case. It holds the account's
# numeric id or a session id. The uid ends the match wherever it ends: before a separator, a
# space, a backtick or the end of the text (U1-N2, FB-U1-R3, FB-U1b-R2).
_HARNESS_PATH = re.compile(rf"{_SEP}tmp{_SEP}claude-\d+|Temp{_SEP}claude{_SEP}[0-9a-f]{{8,}}", re.I)
# The lookbehind keeps the scan linear on a long run of name characters with no "@".
# The "@" may be written `%40` (a URL-encoded address, FB-U1b-R3).
_EMAIL = re.compile(
    r"(?<![A-Za-z0-9._%+\-])[A-Za-z0-9._%+\-]+(?:@|%40)[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*"
    r"\.[A-Za-z]{2,}"
)


def _is_placeholder(name: str) -> bool:
    return name.lower() in PLACEHOLDER_NAMES or name[:1] in PLACEHOLDER_PREFIXES


def _tracked_files(root: Path) -> list[str]:
    out = subprocess.run(
        ["git", "-C", str(root), "ls-files", "-z"], capture_output=True, check=True, timeout=60
    ).stdout
    return [p.decode("utf-8") for p in out.split(b"\0") if p]


def _email_allowed(address: str, rel: str) -> bool:
    lowered = address.lower().replace("%40", "@")
    domain = lowered.rsplit("@", 1)[1]
    return (
        domain.startswith(NOT_ADDRESS_DOMAIN_PREFIXES)
        or domain in ALLOWED_EMAIL_DOMAINS
        or lowered in ALLOWED_EMAIL_ADDRESSES
        or lowered in {a.lower() for a in THIRD_PARTY_EMAILS.get(rel, ())}
    )


def _decode(data: bytes) -> str | None:
    """The text of a file, or None for a binary. A UTF-16 file with a BOM is text (U1-F4).

    A file with a NUL in its first 8 KB and no BOM, UTF-16 without a BOM among them, is a
    binary: its size is checked and its text is not (FB-U1-R4; no tracked file or history blob
    has one).
    """
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", errors="replace")
    if b"\0" in data[:8192]:
        return None
    return data.decode("utf-8", errors="replace")


def _allowed_spans(text: str, rel: str) -> list[tuple[int, int]]:
    """Where the allow entries of `rel` occur in `text`, each occurrence as `(start, end)`."""
    spans = []
    for allowed in ALLOWED_PATH_TEXT.get(rel, ()):
        at = text.find(allowed)
        while at != -1:
            spans.append((at, at + len(allowed)))
            at = text.find(allowed, at + 1)
    return spans


# Each path pattern with the lower-case texts one of which every match contains.
_PATH_RULES: tuple[tuple[re.Pattern[str], tuple[str, ...]], ...] = (
    (_HOME_PATH, ("users", "home")),
    (_DASHED_USERS, ("-users-",)),
    (_DASHED_HOME, ("-home-",)),
    (_DASHED_PREFIXED, ("-users-", "-home-")),
)


def _path_found(text: str, rel: str) -> bool:
    """True when `text` holds a user path that no allow entry of `rel` covers whole.

    A match is allowed only when it lies inside one occurrence of an entry, so an entry hides
    exactly its own text and never a longer name that starts the same way (FB-U1-R2).
    """
    spans = _allowed_spans(text, rel)

    def covered(m: re.Match[str]) -> bool:
        return any(s <= m.start() and m.end() <= e for s, e in spans)

    lowered = text.lower()
    for pattern, needles in _PATH_RULES:
        # A pattern can only match text holding one of its needles (case-insensitive), so
        # most files skip it: the whole-tree scan stays inside the 2 s budget (RDM-224).
        if not any(needle in lowered for needle in needles):
            continue
        for m in pattern.finditer(text):
            name = next(g for g in m.groups() if g is not None)
            if not _is_placeholder(name) and not covered(m):
                return True
    return any(not covered(m) for m in _HARNESS_PATH.finditer(text))


def scan_blob(rel: str, data: bytes) -> list[tuple[str, str]]:
    """Return `(rel, kind)` for each problem in one blob: its path and its own bytes.

    Kinds: `removed-file`, `oversize`, `user-path`, `email`. The hash is taken from `data`, so
    a scan of history passes each blob's bytes (`git cat-file`) and not the working tree's
    (FB-U1-R5). The matched text is never returned.
    """
    findings: set[tuple[str, str]] = set()
    if rel in REMOVED_PATHS or hashlib.sha256(data).hexdigest() in REMOVED_HASHES:
        findings.add((rel, "removed-file"))
    if len(data) > MAX_FILE_BYTES and rel not in LARGE_FILES:
        findings.add((rel, "oversize"))
    text = _decode(data)
    if text is not None:
        if _path_found(text, rel):
            findings.add((rel, "user-path"))
        if any(not _email_allowed(m.group(0), rel) for m in _EMAIL.finditer(text)):
            findings.add((rel, "email"))
    return sorted(findings)


def scan_tracked_files(root: Path) -> list[tuple[str, str]]:
    """Return `(path, kind)` for each problem in the files git tracks under `root`.

    Each file is passed to `scan_blob`. A tracked symlink is scanned by its target text, which
    git stores as the blob, and is not followed. A tracked path missing from disk is skipped.
    """
    findings: list[tuple[str, str]] = []
    for rel in _tracked_files(root):
        path = root / rel
        if path.is_symlink():
            data = os.fsencode(os.readlink(path))
        elif path.is_file():
            data = path.read_bytes()
        else:
            if rel in REMOVED_PATHS:
                findings.append((rel, "removed-file"))
            continue
        findings.extend(scan_blob(rel, data))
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


@pytest.mark.slow  # a whole-tree scan: 0.6 s locally, 2.3 s on a hosted Linux runner (RDM-224)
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
    # U1-F1: a path segment before `/Users/` or `/home/` hides nothing.
    "wsl.txt": ("/mnt/c/Users/" + _WHO + "/proj", "user-path"),
    "gitbash.txt": ("/c/Users/" + _WHO + "/proj", "user-path"),
    "firmlink.txt": ("/System/Volumes/Data/Users/" + _WHO + "/proj", "user-path"),
    "silverblue.txt": ("/var/home/" + _WHO + "/proj", "user-path"),
    "file_url.txt": ("file://localhost/Users/" + _WHO + "/x", "user-path"),
    "https_url.txt": ("https://host.test/home/" + _WHO + "/page", "user-path"),
    # U1-F3: dashed folder names that end the segment, and the Linux form.
    "dashed_end.txt": ("~/.claude/projects/-Users-" + _WHO, "user-path"),
    "dashed_slash.txt": ("projects/-Users-" + _WHO + "/memory", "user-path"),
    "dashed_home.txt": ("projects/-home-" + _WHO + "-proj", "user-path"),
    "dashed_home_end.txt": ("projects/-home-" + _WHO, "user-path"),
    # U1-N2: a Claude Code session folder holds a user id and a session id.
    "harness_posix.txt": ("/private/tmp/claude-" + "501/s/abc/scratchpad/x", "user-path"),
    "harness_windows.txt": (
        "~/AppData/Local/Temp/claude/" + "0123456789abcdef/s/scratchpad",
        "user-path",
    ),
    # U1-F6: the allow rules are exact. A name that merely starts with a placeholder, an
    # address at a domain that merely ends with an allowed one, any other GitHub address, and
    # a Windows path in lower case are all reported.
    "prefix_x.txt": ("/Users/" + "xavier" + "/x", "user-path"),
    "prefix_someone.txt": ("/home/" + "someone" + "2/x", "user-path"),
    "prefix_runner.txt": ("/home/" + "runner" + "1/x", "user-path"),
    "prefix_char_inside.txt": ("/Users/" + _WHO + "$x/", "user-path"),
    "windows_lower.txt": ("c:\\users\\" + _WHO + "\\x", "user-path"),
    "email_suffix.txt": (_WHO + "@" + "evil" + "example.com", "email"),
    "email_noreply_suffix.txt": (_WHO + "@users.noreply.github.com." + "evil.test", "email"),
    "email_github.txt": (_WHO + "@" + "github.com", "email"),
    # FB-U1-R3 (a): any case of the home root; a forward-slash Windows path.
    "posix_lower.txt": ("/users/" + _WHO + "/x", "user-path"),
    "posix_upper_home.txt": ("/HOME/" + _WHO + "/x", "user-path"),
    "windows_forward.txt": ("C:/Users/" + _WHO + "/x", "user-path"),
    # FB-U1-R3 (b), (c): no drive letter, and one to four backslashes per separator.
    "windows_no_drive.txt": ("\\\\host\\c$\\Users\\" + _WHO + "\\x", "user-path"),
    "windows_no_drive_lower.txt": ("\\users\\" + _WHO + "\\x", "user-path"),
    "windows_three.txt": ("C:\\\\\\Users\\\\\\" + _WHO + "\\\\\\x", "user-path"),
    "windows_json4.json": ('"C:\\\\\\\\Users\\\\\\\\' + _WHO + '\\\\\\\\x"', "user-path"),
    # FB-U1-R3 (e): a dashed name ends at any character that is not part of a name.
    "dashed_eq.txt": ("-Users-" + _WHO + "=x", "user-path"),
    "dashed_hash.txt": ("-Users-" + _WHO + "#x", "user-path"),
    "dashed_pipe.txt": ("| -Users-" + _WHO + "| x", "user-path"),
    "dashed_bang.txt": ("-Users-" + _WHO + "!", "user-path"),
    "dashed_star.txt": ("--Users-" + _WHO + "*", "user-path"),
    "dashed_nonascii_dash.txt": ("-Users-" + _WHO + "\u2011proj", "user-path"),
    "dashed_nonascii_name.txt": ("-Users-" + "\u00e9" + _WHO + "-proj", "user-path"),
    "dashed_home_eq.txt": ("-home-" + _WHO + "=x", "user-path"),
    "dashed_lower.txt": ("c--users-" + _WHO + "-proj", "user-path"),
    "dashed_prefix_x.txt": ("-Users-" + "x" + "avier-proj", "user-path"),
    # FB-U1-R3 (d): the session folder escaped once or twice, and in lower case.
    "harness_json2.json": ('"Temp\\\\claude\\\\' + "0123456789abcdef" + '\\\\s"', "user-path"),
    "harness_json4.json": ('"Temp\\\\\\\\claude\\\\\\\\' + "0123456789abcdef" + '"', "user-path"),
    "harness_json_slash.json": ('"\\/tmp\\/claude-' + "501" + '\\/s"', "user-path"),
    "harness_lower.txt": ("appdata/local/temp/claude/" + "0123456789abcdef/s", "user-path"),
    # FB-U1b-R1: a Claude Code folder name is the whole working directory with every
    # character that is not a letter or digit written as a dash, so each known prefix of
    # the slash forms (`wsl`, `gitbash`, `firmlink`, `silverblue`) has a dashed form too.
    "dashed_wsl_mnt.txt": ("projects/-mnt-c-Users-" + _WHO + "-proj", "user-path"),
    "dashed_wsl_mnt_end.txt": ("projects/-mnt-d-Users-" + _WHO, "user-path"),
    "dashed_gitbash.txt": ("projects/-c-Users-" + _WHO + "-proj", "user-path"),
    "dashed_firmlink.txt": ("-System-Volumes-Data-Users-" + _WHO + "-proj", "user-path"),
    "dashed_volumes.txt": ("-Volumes-Macintosh-HD-Users-" + _WHO + "-proj", "user-path"),
    "dashed_silverblue.txt": ("projects/-var-home-" + _WHO + "-proj", "user-path"),
    "dashed_silverblue_end.txt": ("projects/-var-home-" + _WHO, "user-path"),
    "dashed_wsl_dollar.txt": ("projects/--wsl--Ubuntu-home-" + _WHO + "-proj", "user-path"),
    "dashed_wsl_localhost.txt": (
        "projects/--wsl-localhost-Ubuntu-22-04-home-" + _WHO + "-proj",
        "user-path",
    ),
    "dashed_wsl_end.txt": ("projects/--wsl--Debian-home-" + _WHO, "user-path"),
    "dashed_prefix_upper.txt": ("-MNT-C-USERS-" + _WHO + "-proj", "user-path"),
    "dashed_prefix_name_prefix_x.txt": ("-var-home-" + "x" + "avier-proj", "user-path"),
    # The slash form of the UNC path.
    "wsl_unc.txt": ("\\\\wsl.localhost\\Ubuntu\\home\\" + _WHO + "\\proj", "user-path"),
    # FB-U1b-R2: a session folder at the end of the text, before a space or a backtick.
    "harness_end.txt": ("/private/tmp/claude-" + "501", "user-path"),
    "harness_space.txt": ("in /private/tmp/claude-" + "501 here", "user-path"),
    "harness_backtick.txt": ("`/private/tmp/claude-" + "501`", "user-path"),
    "harness_one_digit.txt": ("/private/tmp/claude-" + "7/s", "user-path"),
    # FB-U1b-R3: percent-encoded separators and an encoded "@".
    "pct_users.txt": ("%2FUsers%2F" + _WHO + "%2Fnotes", "user-path"),
    "pct_home_lower.txt": ("%2fhome%2f" + _WHO, "user-path"),
    "pct_windows.txt": ("C%3A%5CUsers%5C" + _WHO + "%5Cx", "user-path"),
    "pct_file_url.txt": ("file%3A%2F%2F%2FUsers%2F" + _WHO + "%2Fx", "user-path"),
    "pct_harness.txt": ("%2Fprivate%2Ftmp%2Fclaude-" + "501%2Fs", "user-path"),
    "pct_email.txt": (_WHO + "%40" + "corp.test", "email"),
    "pct_email_github.txt": (_WHO + "%40" + "github.com", "email"),
    # FB-U1b-R4: the Linux dashed rule is case-blind too.
    "dashed_home_upper.txt": ("projects/-HOME-" + _WHO + "-proj", "user-path"),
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
            "C:\\Users\\runneradmin\\AppData and /Users/runner/work",
            "dir c--Users-someone-AIAgents and -Users-<name>- and -Users-<name>",
            "/mnt/c/Users/someone/x and /var/home/someone/x and file://localhost/Users/x/y",
            "the shapes /tmp/claude-<n>/ and Temp/claude/<id>/<session>/scratchpad are templates",
            "the flag --home-dir and the words my-home-page and bar-Users-guide",
            "1234+someone@users.noreply.github.com and noreply@github.com",
            "me@example.com me@example.org me@example.net",
            "other /Users/... hits and a source string import pytest\\n@pytest.mark.skip",
            "a path /Users/x/ and `C:\\Users\\x\\`",
            "any case or encoding: /users/someone/x, \\Users\\<name>\\x, C:/Users/<name>/x",
            "C:\\\\\\\\Users\\\\\\\\%USERNAME%\\\\x and c--users-<name>-proj and -HOME-$USER",
            "the words --Home-dir, power-users-group, Bar-USERS-guide and set-home-dir",
            "placeholders in dashed prefixes: -mnt-c-Users-someone-x, -c-Users-<name>-x",
            "-System-Volumes-Data-Users-someone, -var-home-runner-x, -Volumes-Data-Users-x-y",
            "--wsl--Ubuntu-home-someone-x and --wsl-localhost-Ubuntu-22-04-home-<name>-x",
            "words: my-var-home-page, --var-home-dir, a-mnt-c-Users-guide, x-c-Users-guide",
            "words: --wsl-home-page, my--wsl--Ubuntu-home-page, the-Volumes-Data-Users-guide",
            "placeholder names in any case: /Users/Someone/x C:\\Users\\X\\y /home/RUNNER/z",
            "encoded placeholders %2FUsers%2F<name>%2Fx and %2Fhome%2Fsomeone%2Fx "
            "and me%40example.com",
            "and the folder /tmp/claude-<n> and /tmp/claude-$UID/ and `Temp/claude/<id>`",
        ]
    )
    repo = _git_repo(tmp_path / "r", {"ok.md": text})
    assert scan_tracked_files(repo) == []


def test_a_listed_url_text_is_allowed_only_in_its_own_file__RDM_226(tmp_path, monkeypatch):
    url = "see https://survey.test/home" + "/vip/paper.pdf"
    monkeypatch.setitem(ALLOWED_PATH_TEXT, "docs/note.md", ("survey.test/home" + "/vip/",))
    files = {"docs/note.md": url, "docs/other.md": url}
    repo = _git_repo(tmp_path / "r", files)
    assert scan_tracked_files(repo) == [("docs/other.md", "user-path")]


def test_a_listed_url_text_hides_nothing_else_in_its_file__RDM_226(tmp_path, monkeypatch):
    text = "https://survey.test/home" + "/vip/paper.pdf and /home/" + _WHO + "/x"
    monkeypatch.setitem(ALLOWED_PATH_TEXT, "docs/note.md", ("survey.test/home" + "/vip/",))
    repo = _git_repo(tmp_path / "r", {"docs/note.md": text})
    assert scan_tracked_files(repo) == [("docs/note.md", "user-path")]


# FB-U1-R2: the six probe cases. An allow entry written without its closing character (the
# form FB-U1 used) must still not hide an account whose name only begins with the entry's name.
_LEGACY_ENTRIES = ("/Users/" + "user", "\\Users\\" + "user", "-Users-" + "user")
_R2_CASES = {
    "posix": "/Users/" + "user" + _WHO + "/x",
    "windows": "C:\\Users\\" + "user" + _WHO + "\\x",
    "dashed_double": "c--Users-" + "user" + _WHO + "-proj",
    "dashed_single": "-Users-" + "user" + _WHO + "-proj",
    "posix_username": "/Users/" + "user" + "name/x",
    "windows_username": "C:\\Users\\" + "user" + "name\\x",
}


@pytest.mark.parametrize(
    "rel",
    ["docs/plans/reports/m1-i1-task-01.md", "docs/plans/reviews/m1-i1-u1-publication-readiness.md"],
)
@pytest.mark.parametrize("case", sorted(_R2_CASES))
def test_an_allow_entry_does_not_hide_a_longer_name__RDM_226(tmp_path, monkeypatch, rel, case):
    monkeypatch.setitem(ALLOWED_PATH_TEXT, rel, _LEGACY_ENTRIES)
    repo = _git_repo(tmp_path / "r", {rel: "quoted " + _R2_CASES[case] + "\n"})
    assert scan_tracked_files(repo) == [(rel, "user-path")]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("see /Users/" + "user" + "/x", []),  # the exact entry, closing slash included
        ("see /Users/" + "user" + "name/x", [("docs/note.md", "user-path")]),
        ("see /Users/" + "user" + "\n", [("docs/note.md", "user-path")]),  # no closing slash
        ("see /Users/" + "user" + "/x and /home/" + _WHO, [("docs/note.md", "user-path")]),
        ("/Users/" + "user" + "/a and again /Users/" + "user" + "/b", []),  # each occurrence
        ("the folder /tmp/claude-" + "0/ is quoted", []),  # an entry covers a session folder
        ("the folder /tmp/claude-" + "01/ is not", [("docs/note.md", "user-path")]),
        ("the folder /tmp/claude-" + "1/ is not", [("docs/note.md", "user-path")]),
        ("the folder /tmp/claude-" + "0 at a space", [("docs/note.md", "user-path")]),
        ("the folder /tmp/claude-" + "0", [("docs/note.md", "user-path")]),  # entry has the "/"
    ],
)
def test_an_allow_entry_hides_only_its_exact_text__RDM_226(tmp_path, monkeypatch, text, expected):
    entries = ("/Users/" + "user" + "/", "/tmp/claude-" + "0/")
    monkeypatch.setitem(ALLOWED_PATH_TEXT, "docs/note.md", entries)
    repo = _git_repo(tmp_path / "r", {"docs/note.md": text})
    assert scan_tracked_files(repo) == expected


def test_every_allow_entry_ends_with_its_closing_character__RDM_226():
    for rel, texts in ALLOWED_PATH_TEXT.items():
        for text in texts:
            assert not re.fullmatch(r"[\w.<>$%]", text[-1]), f"an entry for {rel} ends in a name"


def test_records_quote_path_forms_as_placeholders__RDM_226():
    # FB-U1-R1: the records quote the forms with `<name>`, so only the research note keeps an
    # entry (a cited survey's address, which is a third-party URL and not a record).
    assert set(ALLOWED_PATH_TEXT) == {"docs/research/02-conflict-resolution-and-attribution.md"}


# --- FB-U1-R5: one blob's bytes ------------------------------------------------------------------


def test_scan_blob_reports_each_kind_from_the_given_bytes__RDM_226(monkeypatch):
    removed = b"stand-in for a removed file\n"
    monkeypatch.setattr(
        __import__(__name__, fromlist=["x"]),
        "REMOVED_HASHES",
        frozenset({hashlib.sha256(removed).hexdigest()}),
    )
    assert scan_blob("a/renamed.txt", removed) == [("a/renamed.txt", "removed-file")]
    assert scan_blob("a.txt", ("/Users/" + _WHO + "/x").encode()) == [("a.txt", "user-path")]
    assert scan_blob("a.txt", _MAIL.encode()) == [("a.txt", "email")]
    assert scan_blob("big.dat", b"x" * (MAX_FILE_BYTES + 1)) == [("big.dat", "oversize")]
    path = sorted(REMOVED_PATHS)[0]
    assert scan_blob(path, b"stub\n") == [(path, "removed-file")]
    assert scan_blob("a.txt", b"nothing here\n") == []


def test_scan_blob_applies_the_allow_entries_of_its_path__RDM_226(monkeypatch):
    text = ("see https://survey.test/home" + "/vip/paper.pdf").encode()
    monkeypatch.setitem(ALLOWED_PATH_TEXT, "docs/note.md", ("survey.test/home" + "/vip/",))
    assert scan_blob("docs/note.md", text) == []
    assert scan_blob("docs/other.md", text) == [("docs/other.md", "user-path")]


def test_scan_blob_hashes_a_history_blob_not_the_working_tree__RDM_226(tmp_path, monkeypatch):
    removed = b"stand-in for a removed file\n"
    monkeypatch.setattr(
        __import__(__name__, fromlist=["x"]),
        "REMOVED_HASHES",
        frozenset({hashlib.sha256(removed).hexdigest()}),
    )
    repo = _git_repo(tmp_path / "r", {"docs/kept.txt": removed})
    git = ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.com"]
    subprocess.run([*git, "commit", "-q", "-m", "c"], check=True, timeout=60)
    (repo / "docs/kept.txt").write_bytes(b"changed since\n")  # the working tree moved on
    assert scan_tracked_files(repo) == []
    blob = subprocess.run(
        [*git, "cat-file", "blob", "HEAD:docs/kept.txt"],
        capture_output=True,
        check=True,
        timeout=60,
    ).stdout
    assert scan_blob("docs/kept.txt", blob) == [("docs/kept.txt", "removed-file")]


# 1 MB inputs built to make a regular expression backtrack; each scans in under 5 s [CAL].
_ADVERSARIAL = {
    "name run": "a" * 1_000_000,
    "dashed run, bad end": "-Users-" + "a" * 1_000_000 + "\u2011",
    "dashed repeats": "-Users-" * 140_000,
    "double dashed repeats": "--Users-" * 125_000,
    "posix repeats": "/Users/" * 140_000,
    "lower posix repeats": "/users/" * 140_000,
    "backslash run": "\\" * 1_000_000,
    "windows repeats": "\\\\Users\\\\" * 90_000,
    "harness tail": "Temp/claude/" + "0" * 1_000_000,
    "harness repeats": "Temp\\\\claude\\\\" * 70_000,
    "uid digits": "/tmp/claude-" + "1" * 1_000_000,
    "home repeats": "-home-" * 160_000,
    "at signs": "a@" * 500_000,
    "wsl repeats": "--wsl--" * 140_000,
    "wsl long distro": "--wsl--" + "a" * 1_000_000,
    "volumes repeats": "-Volumes-" * 110_000,
    "volumes long name": "-Volumes-" + "a-" * 500_000,
    "mnt repeats": "-mnt-c-" * 140_000,
    "percent repeats": "%2F" * 330_000,
    "percent users repeats": "%2FUsers" * 120_000,
    "encoded at signs": "a%40" * 250_000,
    "uid then text": "/tmp/claude-" + "1" * 500_000 + "x",
}


@pytest.mark.parametrize("case", sorted(_ADVERSARIAL))
def test_scan_blob_is_fast_on_adversarial_input__RDM_226(case):
    data = _ADVERSARIAL[case].encode("utf-8")
    start = time.perf_counter()
    scan_blob("big.txt", data)
    assert time.perf_counter() - start < 5.0


def test_the_known_limits_are_named_in_the_module_docstring__RDM_226():
    # FB-U1b-R3: a form the scanner does not see is a stated limit, not a silent gap.
    doc = __doc__ or ""
    for limit in (
        "tilde-user form",
        "five or more backslashes",
        "escaped three times it has eight",
        "another encoding than",
        "dashed form of the session folder",
        "another prefix",
    ):
        assert limit in doc, f"the module docstring does not name the limit: {limit}"


def test_listed_url_texts_are_in_their_files__RDM_226():
    for rel, texts in ALLOWED_PATH_TEXT.items():
        content = (ROOT / rel).read_text(encoding="utf-8")
        for text in texts:
            assert text in content, f"{rel} no longer holds a listed text; remove the entry"


def test_placeholder_names_are_a_small_documented_set__RDM_226():
    assert "user" not in PLACEHOLDER_NAMES  # the harness account form is not a placeholder
    assert PLACEHOLDER_NAMES == {"someone", "x", "runner", "runneradmin"}
    assert set(PLACEHOLDER_PREFIXES) == set("<$%.")


def test_a_tracked_symlink_is_scanned_by_its_target_text__RDM_226(tmp_path):
    repo = tmp_path / "r"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True, timeout=60)
    try:
        # A dangling link: the scan must read the link text and not follow it.
        os.symlink("/Users/" + _WHO + "/datasets", repo / "data")
    except (OSError, NotImplementedError) as exc:  # Windows without the symlink privilege
        pytest.skip(f"cannot create a symlink here: {exc}")
    (repo / "ok.txt").write_text("fine\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True, timeout=60)
    assert scan_tracked_files(repo) == [("data", "user-path")]


@pytest.mark.parametrize("encoding", ["utf-16", "utf-16-le-bom", "utf-16-be-bom"])
def test_a_utf16_file_is_decoded_and_scanned__RDM_226(tmp_path, encoding):
    text = "log C:\\Users\\" + _WHO + "\\AppData and " + _MAIL
    if encoding == "utf-16":
        blob = text.encode("utf-16")
    elif encoding == "utf-16-le-bom":
        blob = b"\xff\xfe" + text.encode("utf-16-le")
    else:
        blob = b"\xfe\xff" + text.encode("utf-16-be")
    repo = _git_repo(tmp_path / "r", {"log.txt": blob})
    assert scan_tracked_files(repo) == [("log.txt", "email"), ("log.txt", "user-path")]


def test_a_utf16_file_with_nothing_private_passes__RDM_226(tmp_path):
    repo = _git_repo(tmp_path / "r", {"log.txt": "all fine here\n".encode("utf-16")})
    assert scan_tracked_files(repo) == []


def test_a_removed_file_is_found_under_another_name__RDM_226(tmp_path, monkeypatch):
    content = b"stand-in for a removed file\n"
    monkeypatch.setattr(
        __import__(__name__, fromlist=["x"]),
        "REMOVED_HASHES",
        frozenset({hashlib.sha256(content).hexdigest()}),
    )
    files = {"docs/elsewhere/renamed.txt": content, "docs/ok.txt": content + b"more\n"}
    repo = _git_repo(tmp_path / "r", files)
    assert scan_tracked_files(repo) == [("docs/elsewhere/renamed.txt", "removed-file")]


def test_removed_hashes_are_the_ones_the_task_1_report_records__RDM_226():
    report = (ROOT / "docs/plans/reports/m1-i1-task-01.md").read_text(encoding="utf-8")
    recorded = set(
        re.findall(
            r"\|\s*`(?:fed\.txt|docdoc\.py|b_base\.py)`\s*\|[^|]*\|\s*`([0-9a-f]{64})`", report
        )
    )
    assert len(recorded) == 3
    assert recorded == set(REMOVED_HASHES)


def test_no_third_party_address_is_listed__RDM_226():
    assert THIRD_PARTY_EMAILS == {}  # rule 10: a person's address is not kept in any file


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


def test_scan_reports_a_removed_path_missing_from_disk__RDM_226(tmp_path):
    rel = sorted(REMOVED_PATHS)[0]
    repo = _git_repo(tmp_path / "r", {rel: "stub\n"})
    (repo / rel).unlink()  # still in the index, so still published
    assert scan_tracked_files(repo) == [(rel, "removed-file")]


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
