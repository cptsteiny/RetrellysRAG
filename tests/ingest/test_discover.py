"""Discovery (M1 P2 Task 14; spec 03 ING-010, ING-012, ING-013, ING-015 to ING-017, ING-020,
ING-022).

Every tree is built in `tmp_path` by the test (`tests/support/discover_fixtures.py`). Every test
runs on every system; where systems differ (symbolic links without the privilege on Windows,
junctions, names that are not valid Unicode, permission bits) the test branches on what the
system did. The tests that start `git` are marked `slow`.

The parsers installed while P2 is built differ from task to task, so most tests fix the set of
formats that have a parser (`_available_formats`); the tests of `unsupported_format` and
`needs_ocr_extra` set it themselves.
"""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from retrellysrag.ingest import discover as discover_module
from retrellysrag.ingest.discover import Discovery, discover
from retrellysrag.ingest.formats import FORMATS, IngestSettings
from retrellysrag.ingest.roots import Root
from retrellysrag.ingest.sniff import SNIFF_VERSION, SkipReason
from retrellysrag.security import gitcmd
from tests.support import discover_fixtures as fx

ALL_BUT_IMAGE = frozenset(FORMATS) - {"image"}
REAL_AVAILABLE = discover_module._available_formats


@pytest.fixture(autouse=True)
def parsers(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(discover_module, "_available_formats", lambda: ALL_BUT_IMAGE)


def folder(name: str, path: Path, **kw: object) -> Root:
    return Root(kind="folder", name=name, path=path, **kw)  # type: ignore[arg-type]


def file_root(name: str, path: Path) -> Root:
    return Root(kind="file", name=name, path=path)


def run(
    tmp_path: Path,
    roots: list[Root],
    *,
    values: dict[str, object] | None = None,
    never_walk: tuple[Path, ...] = (),
    rule: str = "exact",
    known: dict[str, object] | None = None,
) -> Discovery:
    rules = {r.name: rule for r in roots if r.kind == "folder"}
    extra: dict[str, object] = {} if known is None else {"known": known}
    return discover(
        roots,
        rules,  # type: ignore[arg-type]
        IngestSettings(values=values or {}),
        hooks_dir=tmp_path / "hooks",
        never_walk=never_walk,
        **extra,  # type: ignore[arg-type]
    )


def rels(found: Discovery, root: str | None = None) -> set[str]:
    return {f.rel_path for f in found.files if root is None or f.root == root}


@pytest.fixture
def listed(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The base names of every directory the walk lists (a spy on `os.scandir`)."""
    seen: list[str] = []
    real = os.scandir

    def spy(path: object = ".") -> object:
        seen.append(os.path.basename(os.fspath(path).rstrip("\\/")))  # type: ignore[arg-type]
        return real(path)  # type: ignore[arg-type]

    monkeypatch.setattr(os, "scandir", spy)
    return seen


def no_git(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PATH", "")


# --- ING-010 ---------------------------------------------------------------------------------


def test_include_exclude_and_excluded_dirs_not_descended__ING_010(
    tmp_path: Path, listed: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    no_git(monkeypatch)
    root = tmp_path / "root"
    for rel in ("a.md", "b.txt", "c.tmp", "skipdir/x.md", "keep/z.md", "keep/z.log"):
        fx.write(root / rel, "words\n")
    fx.write(root / "node_modules/y.md", "words\n")
    found = run(
        tmp_path,
        [folder("r", root, include=("*.md", "*.tmp"), exclude=("skipdir/", "*.tmp"))],
    )
    # include chose the .md and .tmp files; exclude, applied after it, removed the .tmp file.
    assert rels(found) == {"a.md", "keep/z.md"}
    assert {f.canonical_uri for f in found.files} == {"folder:r:a.md", "folder:r:keep/z.md"}
    # Excluded directories, by the root's pattern and by the default excludes, are not listed.
    assert "skipdir" not in listed
    assert "node_modules" not in listed
    assert "keep" in listed
    # An excluded file is not a skipped file.
    assert found.skipped == () and found.skipped_total == 0

    listed.clear()
    flat = run(tmp_path, [folder("r", root, recursive=False)])
    assert rels(flat) == {"a.md", "b.txt", "c.tmp"}  # the default excludes do not name *.tmp
    assert listed.count("keep") == 0 and listed.count("skipdir") == 0


def test_found_file_fields__ING_010(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    no_git(monkeypatch)
    root = tmp_path / "root"
    path = fx.write(root / "Sub" / "Note.TXT", "hello\n")
    found = run(tmp_path, [folder("r", root)], rule="fold")
    (only,) = found.files
    info = os.stat(path)
    assert only.root == "r"
    assert only.rel_path == "Sub/Note.TXT"
    assert only.canonical_uri == "folder:r:sub/note.txt"
    assert only.size == info.st_size and only.mtime_ns == info.st_mtime_ns
    assert only.format_id == "text"
    assert Path(only.abs_path).read_text(encoding="utf-8") == "hello\n"


def test_long_paths_on_windows__ING_010(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    no_git(monkeypatch)
    root = tmp_path / "root"
    segments = ["d" * 40 + str(i) for i in range(8)]
    deep = root.joinpath(*segments)
    target = deep / ("f" * 40 + ".txt")
    assert len(str(target)) > 260
    if sys.platform == "win32":
        os.makedirs("\\\\?\\" + str(deep))
        with open("\\\\?\\" + str(target), "w", encoding="utf-8") as out:
            out.write("deep\n")
    else:
        fx.write(target, "deep\n")
    found = run(tmp_path, [folder("r", root)])
    (only,) = found.files
    assert only.rel_path == "/".join([*segments, target.name])
    with open(only.abs_path, encoding="utf-8") as stream:  # the path discovery gives opens
        assert stream.read() == "deep\n"


# --- ING-013 ---------------------------------------------------------------------------------


def test_unavailable_root_and_missing_file_root_change_nothing__ING_013(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    no_git(monkeypatch)
    good = tmp_path / "good"
    fx.write(good / "a.txt", "a\n")
    gone_file = tmp_path / "gone.txt"
    a_file = fx.write(tmp_path / "plain.txt", "x\n")
    roots = [
        folder("missing", tmp_path / "nowhere"),
        file_root("gone", gone_file),
        folder("notdir", a_file),
        folder("good", good),
        file_root("dirfile", good),  # a file root that names a folder
    ]
    found = run(tmp_path, roots)
    assert found.unavailable_roots == ("missing", "gone", "notdir", "dirfile")
    assert rels(found) == {"a.txt"}
    assert found.skipped == () and found.unreadable == ()

    # A folder root with no case rule (it could not be probed, ING-019) is unavailable too.
    unprobed = discover(
        [folder("good", good)],
        {},
        IngestSettings(),
        hooks_dir=tmp_path / "hooks",
        never_walk=(),
    )
    assert unprobed.unavailable_roots == ("good",) and unprobed.files == ()

    # A root that cannot be listed (permission denied) is unavailable, not empty.
    locked = tmp_path / "locked"
    fx.write(locked / "b.txt", "b\n")
    if sys.platform == "win32":
        real = os.scandir

        def refuse(path: object = ".") -> object:
            if os.fspath(path).rstrip("\\/").endswith("locked"):  # type: ignore[arg-type]
                raise PermissionError(13, "Access is denied", os.fspath(path))  # type: ignore[arg-type]
            return real(path)  # type: ignore[arg-type]

        monkeypatch.setattr(os, "scandir", refuse)
    elif os.geteuid() == 0:
        pytest.skip("root reads a folder whatever its mode")
    else:
        locked.chmod(0)
    try:
        denied = run(tmp_path, [folder("locked", locked), folder("good", good)])
    finally:
        locked.chmod(stat.S_IRWXU)
    assert denied.unavailable_roots == ("locked",)
    assert rels(denied) == {"a.txt"}


def test_links_and_junctions_not_followed_unless_asked__ING_013(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    no_git(monkeypatch)
    outside = tmp_path / "outside"
    fx.write(outside / "o.txt", "o\n")
    root = tmp_path / "root"
    fx.write(root / "a.txt", "a\n")
    made = [fx.make_dir_link(root / "linked", outside)]
    expected_follow = {"a.txt", "linked/o.txt"}
    if sys.platform == "win32":
        made.append(fx.make_junction(root / "junction", outside))
        expected_follow.add("junction/o.txt")
    if fx.can_symlink(tmp_path):
        (root / "filelink.txt").symlink_to(outside / "o.txt")
        expected_follow.add("filelink.txt")
    links = len(expected_follow) - 1

    plain = run(tmp_path, [folder("r", root)])
    assert rels(plain) == {"a.txt"}
    assert plain.links_skipped == links
    assert plain.skipped_total == 0  # a link is counted as a link, not a skipped file

    followed = run(tmp_path, [folder("r", root, follow_symlinks=True)])
    # One root reaches o.txt by several paths: it is one source, at the first in sorted order
    # of the raw relative paths (ING-012).
    assert rels(followed) <= expected_follow
    assert len(followed.files) == 2
    # Two links to one folder (Windows): the second path is walked too and not counted
    # (ING-012, U11-F12).
    assert followed.links_skipped == 0
    assert sorted(rels(followed))[0] == "a.txt"
    first_path = sorted(expected_follow - {"a.txt"})[0]
    assert first_path in rels(followed)


def test_link_loop_cut_and_counted__ING_013(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    no_git(monkeypatch)
    root = tmp_path / "root"
    fx.write(root / "a" / "f.txt", "f\n")
    fx.make_dir_link(root / "a" / "up", root)  # a link to an ancestor
    found = run(tmp_path, [folder("r", root, follow_symlinks=True)])
    assert rels(found) == {"a/f.txt"}  # walked once
    assert found.links_skipped == 1  # the loop is cut and counted

    plain = run(tmp_path, [folder("r", root)])
    assert rels(plain) == {"a/f.txt"} and plain.links_skipped == 1

    if fx.can_symlink(tmp_path):
        # A link to itself: following it is a loop the system reports (ELOOP), never a crash,
        # on Python 3.12 as on 3.13.
        (root / "self").symlink_to(root / "self")
        looped = run(tmp_path, [folder("r", root, follow_symlinks=True)])
        assert rels(looped) == {"a/f.txt"}
        assert looped.links_skipped == 2
        # A root that is itself such a link cannot be resolved: unavailable.
        (tmp_path / "selfroot").symlink_to(tmp_path / "selfroot")
        assert run(tmp_path, [folder("s", tmp_path / "selfroot")]).unavailable_roots == ("s",)


def test_unreadable_subfolder_and_file_keep_their_sources__ING_013(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    no_git(monkeypatch)
    root = tmp_path / "root"
    fx.write(root / "ok.txt", "ok\n")
    fx.write(root / "shut" / "inner.txt", "x\n")
    secret = fx.write(root / "locked.txt", "locked\n")
    if sys.platform == "win32":
        import msvcrt

        real = os.scandir

        def refuse(path: object = ".") -> object:
            if os.fspath(path).rstrip("\\/").endswith("shut"):  # type: ignore[arg-type]
                raise PermissionError(13, "Access is denied", os.fspath(path))  # type: ignore[arg-type]
            return real(path)  # type: ignore[arg-type]

        monkeypatch.setattr(os, "scandir", refuse)
        holder = open(secret, "r+b")  # noqa: SIM115  # held while discovery runs
        msvcrt.locking(holder.fileno(), msvcrt.LK_NBLCK, 1 << 20)
        try:
            found = run(tmp_path, [folder("r", root)])
        finally:
            holder.seek(0)
            msvcrt.locking(holder.fileno(), msvcrt.LK_UNLCK, 1 << 20)
            holder.close()
    else:
        if os.geteuid() == 0:
            pytest.skip("root reads every file whatever its mode")
        (root / "shut").chmod(0)
        secret.chmod(0)
        try:
            found = run(tmp_path, [folder("r", root)])
        finally:
            (root / "shut").chmod(stat.S_IRWXU)
            secret.chmod(stat.S_IRUSR | stat.S_IWUSR)
    assert rels(found) == {"ok.txt"}
    assert found.unavailable_roots == ()
    gone = {(u.rel_path, u.canonical_uri, u.is_dir) for u in found.unreadable}
    assert gone == {("shut", "folder:r:shut", True), ("locked.txt", "folder:r:locked.txt", False)}
    assert found.skipped_total == 0


def _undecodable_names(root: Path) -> bool:
    """Make a file and a folder whose names are not valid Unicode, where the file system
    allows it (Linux bytes; Windows unpaired surrogates). False where it refuses (macOS)."""
    try:
        if sys.platform == "win32":
            (root / "bad\ud800.txt").write_text("x", encoding="utf-8")
            (root / "baddir\ud800").mkdir()
            (root / "baddir\ud800" / "in.txt").write_text("x", encoding="utf-8")
        else:
            with open(os.path.join(os.fsencode(root), b"bad\xe9.txt"), "wb") as out:
                out.write(b"x")
            os.mkdir(os.path.join(os.fsencode(root), b"baddir\xe9"))
            with open(os.path.join(os.fsencode(root), b"baddir\xe9", b"in.txt"), "wb") as out:
                out.write(b"x")
    except (OSError, UnicodeError):
        return False
    return True


def test_undecodable_names_skipped_and_counted__ING_013(
    tmp_path: Path, listed: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    no_git(monkeypatch)
    root = tmp_path / "root"
    fx.write(root / "good.txt", "g\n")
    if not _undecodable_names(root):  # this file system refuses them: listed entries stand in
        fx.add_entries(monkeypatch, root, [("bad\udce9.txt", False), ("baddir\udce9", True)])
    found = run(tmp_path, [folder("r", root)])
    assert rels(found) == {"good.txt"}
    undecodable = [s for s in found.skipped if s.reason == SkipReason.UNDECODABLE_NAME]
    assert len(undecodable) == 2 and found.skipped_total == 2  # in.txt is not counted
    warnings = [w for w in found.warnings if w.code == "ING_NAME_UNDECODABLE"]
    assert len(warnings) == 2
    for warning in warnings:
        warning.message.encode("utf-8")  # it encodes
        assert "\\ud" in warning.message  # each lone surrogate escaped
    assert not any(name.startswith("baddir") for name in listed)  # not descended


def test_case_collision_keeps_first_and_warns__ING_013(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    no_git(monkeypatch)
    root = tmp_path / "root"
    fx.write(root / "Note.txt", "a\n")
    try:
        with open(root / "note.txt", "x", encoding="utf-8") as out:
            out.write("b\n")
    except FileExistsError:  # a case-folding volume: the listing names the second spelling
        fx.add_entries(monkeypatch, root, [("note.txt", False)])
    found = run(tmp_path, [folder("r", root)], rule="fold")
    assert rels(found) == {"Note.txt"}  # the first in sorted order of the raw names
    collisions = [w for w in found.warnings if w.code == "ING_CASE_COLLISION"]
    assert len(collisions) == 1
    assert "kept Note.txt, skipped note.txt" in collisions[0].message
    assert found.skipped_total == 0


def test_overlapping_roots_give_one_file_owned_by_first__ING_012(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    no_git(monkeypatch)
    root = tmp_path / "root"
    fx.write(root / "sub" / "a.txt", "a\n")
    roots = [
        folder("outer", root, tags=("x",)),
        folder("inner", root / "sub", tags=("y", "x")),
    ]
    found = run(tmp_path, roots)
    (only,) = found.files
    assert (only.root, only.rel_path, only.canonical_uri) == (
        "outer",
        "sub/a.txt",
        "folder:outer:sub/a.txt",
    )
    assert only.tags == ("x", "y")
    swapped = run(tmp_path, list(reversed(roots)))
    (only,) = swapped.files
    assert (only.root, only.canonical_uri, only.tags) == ("inner", "folder:inner:a.txt", ("y", "x"))


# --- ING-015 ---------------------------------------------------------------------------------


def _git(*args: str, cwd: Path, env: dict[str, str]) -> None:
    git = gitcmd.find_git()
    assert git is not None
    subprocess.run([git, *args], cwd=cwd, env=env, check=True, capture_output=True, timeout=60)


@pytest.fixture
def git_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[dict[str, str]]:
    """A home directory in `tmp_path` whose global configuration names a global excludes file
    that ignores `*.glob`; the environment points git at it (HOME, USERPROFILE,
    XDG_CONFIG_HOME)."""
    if not gitcmd.git_available():
        pytest.skip("git is not on PATH")
    home = tmp_path / "home"
    home.mkdir()
    fx.write(home / "global_ignore", "*.glob\n")
    excludes = (home / "global_ignore").as_posix()
    fx.write(home / ".gitconfig", f'[core]\n\texcludesFile = "{excludes}"\n')
    for name in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))
    env = dict(os.environ)
    env.update({"GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0"})
    yield env


def _agree_on_case(top: Path, env: dict[str, str]) -> None:
    """Set the repository's `core.ignorecase` to the case rule `run` passes (`exact`): `git
    init` sets it true on a case-folding volume, and a repository whose setting differs from
    the root's case rule is read in-house (U11-R1)."""
    _git("config", "core.ignorecase", "false", cwd=top, env=env)


def _work_tree(tmp_path: Path, env: dict[str, str]) -> Path:
    """`top/` a git work tree; the root is `top/docs`."""
    top = tmp_path / "top"
    top.mkdir()
    _git("init", "-q", ".", cwd=top, env=env)
    _agree_on_case(top, env)
    fx.write(top / ".gitignore", "*.log\nbuild/\n")
    fx.write(top / ".git" / "info" / "exclude", "*.secret\n")
    fx.write(top / "outside.md", "o\n")
    docs = top / "docs"
    for rel in (
        "a.md",
        "b.log",
        "c.secret",
        "d.glob",
        "build/e.md",
        "f.tmp",
        "sub/x.md",
        "sub/y.txt",
    ):
        fx.write(docs / rel, "w\n")
    fx.write(docs / ".gitignore", "*.tmp\n")
    fx.write(docs / "sub" / ".retrellysignore", "*.md\n")  # ING-016 in a work tree
    nested = docs / "nested"
    nested.mkdir()
    _git("init", "-q", ".", cwd=nested, env=env)
    _agree_on_case(nested, env)
    fx.write(nested / "n.md", "n\n")
    fx.write(nested / ".gitignore", "*.txt\n")
    fx.write(nested / "skip.txt", "s\n")
    fx.write(nested / "n.glob", "g\n")  # the global excludes apply here too (U11-F7)
    _git("add", "docs/a.md", cwd=top, env=env)  # one tracked file, the rest untracked
    return docs


@pytest.mark.slow
def test_folder_in_work_tree_honours_gitignore__ING_015(
    tmp_path: Path, git_home: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    docs = _work_tree(tmp_path, git_home)
    calls: list[tuple[list[str], Path]] = []
    real_run_git = discover_module.run_git

    def spy(args: list[str], *, cwd: Path, hooks_dir: Path, timeout_s: float) -> object:
        calls.append((list(args), Path(cwd)))
        return real_run_git(args, cwd=cwd, hooks_dir=hooks_dir, timeout_s=timeout_s)

    monkeypatch.setattr(discover_module, "run_git", spy)
    common = {".gitignore", "a.md", "sub/y.txt", "sub/.retrellysignore", "nested/.gitignore"}
    common |= {"nested/n.md"}

    def listings() -> list[tuple[list[str], Path]]:
        return [call for call in calls if call[0][0] == "ls-files"]

    with_git = run(tmp_path, [folder("docs", docs)])
    # git applied the .gitignore files, .git/info/exclude and the global excludes; the root
    # limited the listing; .retrellysignore and the default excludes applied on top. On
    # Windows the in-house walk applies the same rules and asks git in each repository for the
    # files it tracks and the global excludes file (CH-109).
    assert rels(with_git) == common
    folders = [Path(os.path.realpath(docs)), Path(os.path.realpath(docs / "nested"))]
    if discover_module._WINDOWS:
        assert calls == [(args, f) for f in folders for args in (_TRACKED, _EXCLUDES)]
    else:
        # The nested repository is listed by its own call, so the global excludes apply in it.
        assert listings() == [(_FULL, f) for f in folders]
        # Each listing is followed by a read of that repository's `core.ignorecase` (U11-R1,
        # U11-S2).
        assert [c for c in calls if c[0][0] == "config"] == [(_CONFIG, f) for f in folders]
    assert not [w for w in with_git.warnings if w.code == discover_module.GIT_FALLBACK_CODE]

    # `recursive = false`: the root's own files only, as git lists them (U11-F8, P15).
    calls.clear()
    flat = run(tmp_path, [folder("docs", docs, recursive=False)])
    assert rels(flat) == {".gitignore", "a.md"}
    assert len(listings()) == 1

    # Without git the in-house matcher reads the .gitignore files from the work-tree top down
    # and .git/info/exclude, not the global excludes, and a notice says so.
    no_git(monkeypatch)
    calls.clear()
    without = run(tmp_path, [folder("docs", docs)])
    assert rels(without) == common | {"d.glob", "nested/n.glob"}
    assert calls == []
    notices = [w for w in without.warnings if w.code == discover_module.GIT_FALLBACK_CODE]
    assert len(notices) == 1 and "docs" in notices[0].message

    # A folder outside a work tree reads no .gitignore.
    loose = tmp_path / "loose"
    fx.write(loose / ".gitignore", "*.log\n")
    fx.write(loose / "kept.log", "k\n")
    outside = run(tmp_path, [folder("loose", loose)])
    assert rels(outside) == {".gitignore", "kept.log"}
    assert outside.warnings == ()


@pytest.mark.slow
def test_git_failure_falls_back_with_a_notice__ING_015(
    tmp_path: Path, git_home: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    docs = _work_tree(tmp_path, git_home)
    expected = {".gitignore", "a.md", "sub/y.txt", "sub/.retrellysignore", "nested/.gitignore"}
    expected |= {"nested/n.md", "d.glob", "nested/n.glob"}

    # A real timeout: the call is killed and the folder is read by the in-house matcher.
    monkeypatch.setattr(discover_module, "GIT_TIMEOUT_S", 0.0)
    timed_out = run(tmp_path, [folder("docs", docs)])
    assert rels(timed_out) == expected
    assert [w.code for w in timed_out.warnings] == [discover_module.GIT_FALLBACK_CODE]
    monkeypatch.setattr(discover_module, "GIT_TIMEOUT_S", 60.0)

    # git exits non-zero: a work tree whose .git holds no repository.
    broken = tmp_path / "broken"
    fx.write(broken / ".git" / "info" / "exclude", "*.secret\n")
    fx.write(broken / "a.md", "a\n")
    fx.write(broken / "b.secret", "b\n")
    failed = run(tmp_path, [folder("broken", broken)])
    assert rels(failed) == {"a.md"}
    assert [w.code for w in failed.warnings] == [discover_module.GIT_FALLBACK_CODE]

    # git that cannot start (an `OSError` other than "not found"): the same fallback (P10).
    real_run_git = discover_module.run_git

    def refused(args: list[str], *, cwd: Path, hooks_dir: Path, timeout_s: float) -> object:
        raise PermissionError(13, "Permission denied", "git")

    monkeypatch.setattr(discover_module, "run_git", refused)
    denied = run(tmp_path, [folder("docs", docs)])
    assert rels(denied) == expected
    assert [w.code for w in denied.warnings] == [discover_module.GIT_FALLBACK_CODE]
    assert "PermissionError" in denied.warnings[0].message

    # git lists the root but fails in the nested repository: only that folder falls back, with
    # its own notice (U11-F7).
    def nested_fails(args: list[str], *, cwd: Path, hooks_dir: Path, timeout_s: float) -> object:
        if Path(cwd).name == "nested":
            return gitcmd.GitResult(128, b"", b"fatal: broken\n")
        return real_run_git(args, cwd=cwd, hooks_dir=hooks_dir, timeout_s=timeout_s)

    monkeypatch.setattr(discover_module, "run_git", nested_fails)
    part = run(tmp_path, [folder("docs", docs)])
    assert rels(part) == expected - {"d.glob"}  # the outer listing applied the global excludes
    (notice,) = part.warnings
    assert notice.code == discover_module.GIT_FALLBACK_CODE and "nested" in notice.message
    monkeypatch.setattr(discover_module, "run_git", real_run_git)

    # A hooks directory that holds anything is a broken security invariant: it propagates.
    fx.write(tmp_path / "hooks" / "pre-commit", "#!/bin/sh\n")
    with pytest.raises(ValueError, match="hooks directory"):
        run(tmp_path, [folder("docs", docs)])


@pytest.mark.slow
def test_data_home_in_work_tree_not_listed__ING_017(
    tmp_path: Path, git_home: dict[str, str]
) -> None:
    docs = _work_tree(tmp_path, git_home)
    home = docs / "datahome"
    fx.write(home / "originals" / "ab" / "stored.txt", "stored\n")
    found = run(tmp_path, [folder("docs", docs)], never_walk=(home,))
    assert not any(r.startswith("datahome/") for r in rels(found))
    assert "a.md" in rels(found)
    assert found.skipped_total == 0


# --- ING-016 and ING-017 -----------------------------------------------------------------------


def test_retrellysignore_applies_below_its_folder__ING_016(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    no_git(monkeypatch)
    root = tmp_path / "root"
    for rel in ("c.md", "sub/a.md", "sub/a.txt", "sub/deep/b.md", "other/d.md", "sub/drop/k.txt"):
        fx.write(root / rel, "w\n")
    fx.write(root / "sub" / ".retrellysignore", "*.md\ndrop/\n")
    fx.write(root / ".retrellysignore", "/other/d.md\n")
    found = run(tmp_path, [folder("r", root)])
    assert rels(found) == {"c.md", "sub/a.txt", ".retrellysignore", "sub/.retrellysignore"}


def test_default_excludes_and_explicit_file_override__ING_017(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    no_git(monkeypatch)
    root = tmp_path / "root"
    excluded = (
        ".git/config",
        "node_modules/x.js",
        ".venv/lib.py",
        "venv/lib.py",
        "__pycache__/m.txt",
        ".DS_Store",
        "Thumbs.db",
        "~$draft.txt",
        ".env",
        ".env.local",
        "server.pem",
        "server.key",
        "cert.p12",
        "id_rsa",
        "id_rsa.pub",
    )
    for rel in (*excluded, "normal.txt", "sub/.env"):
        fx.write(root / rel, "w\n")
    found = run(tmp_path, [folder("r", root)])
    assert rels(found) == {"normal.txt"}
    # An explicit file root overrides them.
    explicit = run(
        tmp_path, [file_root("env", root / ".env"), file_root("pem", root / "server.pem")]
    )
    assert {(f.root, f.canonical_uri, f.rel_path) for f in explicit.files} == {
        ("env", "file:env", ".env"),
        ("pem", "file:pem", "server.pem"),
    }
    # The key's value is the list: emptied, nothing is excluded by default.
    none = run(tmp_path, [folder("r", root)], values={"ingest.ignore.default_excludes": []})
    assert ".env" in rels(none) and "node_modules/x.js" in rels(none)


def test_data_home_and_corpus_dirs_never_walked__ING_017(
    tmp_path: Path, listed: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    no_git(monkeypatch)
    root = tmp_path / "root"
    fx.write(root / "a.txt", "a\n")
    home = root / "datahome"
    fx.write(home / "originals" / "stored.txt", "stored\n")
    corpus = root / "elsewhere" / "corpusdir"
    fx.write(corpus / "text.txt", "c\n")
    fx.write(root / "elsewhere" / "b.txt", "b\n")
    # The corpus directory is named through a link, so only file identity finds it.
    named = tmp_path / "alias"
    fx.make_dir_link(named, corpus)
    found = run(tmp_path, [folder("r", root)], never_walk=(home, named, tmp_path / "absent"))
    assert rels(found) == {"a.txt", "elsewhere/b.txt"}
    assert "datahome" not in listed and "corpusdir" not in listed
    assert found.skipped == () and found.skipped_total == 0 and found.warnings == ()

    # Reached through a followed link, it is still never walked, and a file root inside it
    # finds nothing (its refusal is the caller's, ING_SOURCE_INVALID).
    fx.make_dir_link(root / "via", home)
    fx.make_dir_link(root / "deeper", home / "originals")  # into a folder inside the data home
    if fx.can_symlink(tmp_path):
        (root / "one.txt").symlink_to(home / "originals" / "stored.txt")
    listed.clear()
    followed = run(tmp_path, [folder("r", root, follow_symlinks=True)], never_walk=(home, named))
    assert rels(followed) == {"a.txt", "elsewhere/b.txt"}
    assert not {"via", "deeper", "datahome", "originals"} & set(listed)
    inside = run(tmp_path, [file_root("f", home / "originals" / "stored.txt")], never_walk=(home,))
    assert inside.files == () and inside.unavailable_roots == () and inside.skipped_total == 0
    # A root that is the data home, or lies inside it, lists nothing.
    listed.clear()
    whole = run(tmp_path, [folder("h", home / "originals")], never_walk=(home,))
    assert whole.files == () and listed == []


# --- ING-020 and ING-022 -----------------------------------------------------------------------


def test_oversize_file_skipped_too_large__ING_020(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    no_git(monkeypatch)
    root = tmp_path / "root"
    fx.write(root / "ten.txt", b"0123456789")
    big = fx.write(root / "eleven.txt", b"0123456789A")
    values = {"ingest.limits.max_file_bytes": 10}
    found = run(tmp_path, [folder("r", root)], values=values)
    assert rels(found) == {"ten.txt"}
    assert [(s.path, s.reason) for s in found.skipped] == [
        ("folder:r:eleven.txt", SkipReason.TOO_LARGE)
    ]
    # An explicit file root never bypasses the size limit.
    explicit = run(tmp_path, [file_root("big", big)], values=values)
    assert explicit.files == ()
    assert [(s.path, s.reason) for s in explicit.skipped] == [("file:big", SkipReason.TOO_LARGE)]
    # The default is 100 MiB.
    assert {f.rel_path for f in run(tmp_path, [folder("r", root)]).files} == {
        "ten.txt",
        "eleven.txt",
    }


def test_skip_reasons_and_list_cap__ING_022(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    no_git(monkeypatch)
    root = tmp_path / "root"
    fx.write(root / "song.mp3", fx.MP3)
    fx.write(root / "note.md", "# Note\n")
    fx.write(root / "old.doc", fx.cfb_bytes("WordDocument", size=1024))
    fx.write(root / "locked.pdf", fx.pdf_bytes(encrypted=True))
    fx.write(root / "bundle.zip", fx.plain_zip_bytes())
    fx.write(root / "scan.png", fx.PNG)
    fx.write(root / "blob.dat", b"\x00\x01\x02" * 10)
    fx.write(root / "huge.txt", b"x" * 5001)
    fx.write(root / "fine.txt", "fine\n")
    monkeypatch.setattr(discover_module, "_available_formats", lambda: frozenset({"text"}))
    found = run(tmp_path, [folder("r", root)], values={"ingest.limits.max_file_bytes": 5000})
    assert rels(found) == {"fine.txt"}
    got = {s.path: (s.reason, s.detail) for s in found.skipped}
    assert got == {
        "folder:r:song.mp3": (SkipReason.UNSUPPORTED_FORMAT, ".mp3"),
        "folder:r:note.md": (SkipReason.UNSUPPORTED_FORMAT, ".md"),  # no markdown parser
        "folder:r:old.doc": (SkipReason.LEGACY_OFFICE, None),
        "folder:r:locked.pdf": (SkipReason.ENCRYPTED, None),
        "folder:r:bundle.zip": (SkipReason.ARCHIVE, None),
        "folder:r:scan.png": (SkipReason.NEEDS_OCR_EXTRA, None),
        "folder:r:blob.dat": (SkipReason.BINARY, None),
        "folder:r:huge.txt": (SkipReason.TOO_LARGE, None),
    }
    assert found.skipped_total == 8
    # With a parser for images (the OCR extra) the image is found.
    monkeypatch.setattr(discover_module, "_available_formats", lambda: frozenset({"image"}))
    with_ocr = run(tmp_path, [folder("r", root)])
    assert {(f.rel_path, f.format_id) for f in with_ocr.files} == {("scan.png", "image")}

    # 1,001 skipped files: 1,000 are listed and all are counted.
    many = tmp_path / "many"
    many.mkdir()
    for i in range(1001):
        (many / f"f{i:04d}.txt").write_bytes(b"x")
    capped = run(tmp_path, [folder("m", many)], values={"ingest.limits.max_file_bytes": 0})
    assert capped.files == ()
    assert len(capped.skipped) == 1000
    assert capped.skipped_total == 1001
    assert capped.skipped[0].path == "folder:m:f0000.txt"


def test_parsers_available_from_registry_and_extras__ING_022(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(discover_module, "_available_formats", REAL_AVAILABLE)
    available = discover_module._available_formats()
    assert "text" in available  # Task 15's base parser is installed
    assert available <= frozenset(FORMATS)


def test_ignore_rule_file_that_cannot_be_read_closes_its_folder__ING_016(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    no_git(monkeypatch)
    root = tmp_path / "root"
    fx.write(root / "ok.txt", "ok\n")
    rule = fx.write(root / "sub" / ".retrellysignore", "*.md\n")
    fx.write(root / "sub" / "a.md", "a\n")
    if sys.platform == "win32" or os.geteuid() == 0:
        real_open = open

        def refuse(file: object, *args: object, **kw: object) -> object:
            if os.fspath(file).endswith(".retrellysignore"):  # type: ignore[arg-type]
                raise PermissionError(13, "Permission denied", os.fspath(file))  # type: ignore[arg-type]
            return real_open(file, *args, **kw)  # type: ignore[call-overload]

        monkeypatch.setattr("builtins.open", refuse)
        found = run(tmp_path, [folder("r", root)])
    else:
        rule.chmod(0)
        try:
            found = run(tmp_path, [folder("r", root)])
        finally:
            rule.chmod(stat.S_IRUSR | stat.S_IWUSR)
    # The folder whose rules cannot be read is not walked: its sources are kept, not removed.
    assert rels(found) == {"ok.txt"}
    assert [(u.rel_path, u.is_dir) for u in found.unreadable] == [("sub", True)]


@pytest.mark.parametrize("walk_rmtree", [False, True], ids=["platform-rmtree", "walk-rmtree"])
def test_vanished_root_between_resolve_and_walk_is_unavailable__ING_013(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, walk_rmtree: bool
) -> None:
    # `walk_rmtree`: `shutil.rmtree` lists folders by name with `os.walk`, as on Windows, where
    # it has no file-descriptor functions; the spy must not call itself through it (U11-F1).
    no_git(monkeypatch)
    if walk_rmtree:
        monkeypatch.setattr(shutil, "_use_fd_functions", False)
    root = tmp_path / "root"
    fx.write(root / "a.txt", "a\n")
    real = os.scandir
    fired: list[str] = []

    def vanish(path: object = ".") -> object:
        if not fired and isinstance(path, str) and path.rstrip("\\/").endswith("root"):
            fired.append(path)  # once: rmtree lists the root through this same function
            shutil.rmtree(root)
        return real(path)  # type: ignore[arg-type]

    monkeypatch.setattr(os, "scandir", vanish)
    found = run(tmp_path, [folder("r", root)])
    assert fired and not root.exists()
    assert found.unavailable_roots == ("r",) and found.files == ()


# --- FB-U11 ------------------------------------------------------------------------------------


def _git_repo(top: Path, env: dict[str, str]) -> Path:
    top.mkdir(parents=True, exist_ok=True)
    _git("init", "-q", ".", cwd=top, env=env)
    _agree_on_case(top, env)
    return top


def _commit(top: Path, env: dict[str, str]) -> None:
    who = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
    _git(*who, "commit", "-q", "--allow-empty", "-m", "c", cwd=top, env=env)


def _deny_listing(monkeypatch: pytest.MonkeyPatch, *folder_names: str) -> None:
    """Make `os.scandir` refuse folders named `folder_names` (Windows, where a mode bit does not
    stop a listing)."""
    real = os.scandir

    def refuse(path: object = ".") -> object:
        if isinstance(path, str) and os.path.basename(path.rstrip("\\/")) in folder_names:
            raise PermissionError(13, "Access is denied", path)
        return real(path)  # type: ignore[arg-type]

    monkeypatch.setattr(os, "scandir", refuse)


@pytest.mark.slow
def test_unreadable_untracked_folder_in_work_tree_kept__ING_013(
    tmp_path: Path, git_home: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    # U11-F3: git cannot open `sub/`, warns on its standard error, exits 0 and lists nothing
    # under it. The folder is unreadable, so sync keeps its sources; it is not gone. (On
    # Windows the in-house walk reads every folder and finds it unreadable itself, CH-109.)
    top = _git_repo(tmp_path / "top", git_home)
    fx.write(top / "a.md", "a\n")
    fx.write(top / "sub" / "x.md", "x\n")  # untracked, ingested by an earlier sync
    nested = _git_repo(top / "nested", git_home)  # listed by its own call, which warns too
    fx.write(nested / "n.md", "n\n")
    fx.write(nested / "sub2" / "y.md", "y\n")
    if sys.platform != "win32" and os.geteuid() == 0:
        pytest.skip("root reads a folder whatever its mode")

    def found_with(names: tuple[str, ...], *, follow: bool = False) -> Discovery:
        """Discover with the folders `names` shut: by their mode on POSIX; on Windows, where
        git's listing is never used (CH-109), the walk's own listing of them is refused."""
        root = folder("top", top, follow_symlinks=follow)
        if sys.platform == "win32":
            with monkeypatch.context() as patch:
                _deny_listing(patch, *names)
                return run(tmp_path, [root])
        paths = [top / "sub" if n == "sub" else nested / n for n in names]
        for path in paths:
            path.chmod(0)
        try:
            return run(tmp_path, [root])
        finally:
            for path in paths:
                path.chmod(stat.S_IRWXU)

    found = found_with(("sub", "sub2"))
    assert rels(found) == {"a.md", "nested/n.md"}
    assert sorted((u.rel_path, u.canonical_uri, u.is_dir) for u in found.unreadable) == [
        ("nested/sub2", "folder:top:nested/sub2", True),
        ("sub", "folder:top:sub", True),
    ]
    assert found.unavailable_roots == ()
    # git warned, so the root was walked in-house, with the fallback notice (U11-R1). On
    # Windows git's listing is never used, and git works: no notice (CH-109).
    if discover_module._WINDOWS:
        assert found.warnings == ()
    else:
        assert [w.code for w in found.warnings] == [discover_module.GIT_FALLBACK_CODE]
        assert found.warnings[0].message.startswith("Root top ")
    # Only the nested repository's folder shut: the root's listing has no warning, and the
    # nested repository's own call warns, so that folder alone is walked in-house.
    inner = found_with(("sub2",))
    assert rels(inner) == {"a.md", "nested/n.md", "sub/x.md"}
    assert [(u.rel_path, u.is_dir) for u in inner.unreadable] == [("nested/sub2", True)]
    if discover_module._WINDOWS:
        assert inner.warnings == ()
    else:
        assert [w.code for w in inner.warnings] == [discover_module.GIT_FALLBACK_CODE]
        assert inner.warnings[0].message.startswith("Folder nested of root top ")
    if sys.platform != "win32":
        # Followed, a link is a second path into the shut folder: it is unreadable there too,
        # and each path is listed once.
        fx.make_dir_link(top / "alias", top / "sub")
        both = found_with(("sub", "sub2"), follow=True)
        assert sorted((u.rel_path, u.is_dir) for u in both.unreadable) == [
            ("alias", True),
            ("nested/sub2", True),
            ("sub", True),
        ]


@pytest.mark.slow
def test_gitlink_folder_listed_with_and_without_git__ING_015(
    tmp_path: Path, git_home: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    # U11-F6: `ls-files --cached` lists a committed nested repository (a gitlink) as `nested`,
    # with no trailing `/`; it is a folder, and its files are found as without git.
    top = _git_repo(tmp_path / "top", git_home)
    fx.write(top / "a.md", "a\n")
    nested = _git_repo(top / "nested", git_home)
    fx.write(nested / "n.md", "n\n")
    _git("add", "n.md", cwd=nested, env=git_home)
    _commit(nested, git_home)
    _git("add", "nested", "a.md", cwd=top, env=git_home)
    with_git = run(tmp_path, [folder("top", top)])
    assert rels(with_git) == {"a.md", "nested/n.md"}
    assert with_git.warnings == ()
    no_git(monkeypatch)
    without = run(tmp_path, [folder("top", top)])
    assert rels(without) == {"a.md", "nested/n.md"}


@pytest.mark.slow
def test_links_in_work_tree_not_followed_and_data_home_cut__ING_013(
    tmp_path: Path, git_home: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    # U11-F8 (P1, P3, P21) and U11-F15: links and junctions inside a work tree, under git's
    # listing and under the in-house walk, give the same result.
    outside = tmp_path / "outside"
    fx.write(outside / "o.txt", "o\n")
    home = tmp_path / "datahome"
    fx.write(home / "originals" / "stored.txt", "stored\n")
    top = _git_repo(tmp_path / "top", git_home)
    fx.write(top / "a.md", "a\n")
    fx.write(top / "sub" / "s.md", "s\n")
    fx.make_dir_link(top / "linked", outside)
    fx.make_dir_link(top / "via", home)  # into the data home
    fx.make_dir_link(top / "deeper", home / "originals")  # into a folder inside it
    fx.make_dir_link(top / "sub" / "up", top)  # to the root: a loop
    fx.write(top / "x.md", "x\n")  # `sub/up/x.md` would sort before `x.md`
    paths_to_o = {"linked/o.txt"}
    if sys.platform == "win32":
        fx.make_junction(top / "junction", outside)  # U11-F15: a junction under git
        paths_to_o.add("junction/o.txt")
    links = 3  # `via`, `deeper` and `sub/up`
    if fx.can_symlink(tmp_path):
        (top / "filelink.txt").symlink_to(outside / "o.txt")
        paths_to_o.add("filelink.txt")
        (top / "stored.txt").symlink_to(home / "originals" / "stored.txt")
        links += 1
    links += len(paths_to_o)

    for git_on in (True, False):
        if not git_on:
            no_git(monkeypatch)
        plain = run(tmp_path, [folder("top", top)], never_walk=(home,))
        assert rels(plain) == {"a.md", "sub/s.md", "x.md"}, git_on
        assert plain.links_skipped == links, git_on
        followed = run(tmp_path, [folder("top", top, follow_symlinks=True)], never_walk=(home,))
        # One source for o.txt, at the first of its paths in sorted order (ING-012); nothing of
        # the data home; the loop to the root cut once and counted.
        assert rels(followed) == {"a.md", "sub/s.md", "x.md", min(paths_to_o)}, git_on
        assert followed.links_skipped == 1, git_on
        assert followed.warnings == () if git_on else len(followed.warnings) == 1


@pytest.mark.slow
def test_unreadable_rule_files_under_git_listing__ING_016(
    tmp_path: Path, git_home: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    # U11-F8 (P9, P22): under git's listing, a folder whose `.retrellysignore` cannot be read is
    # unreadable and not listed; the root's own makes the root unavailable, with git or without.
    top = _git_repo(tmp_path / "top", git_home)
    fx.write(top / "ok.md", "ok\n")
    sub_rule = fx.write(top / "sub" / ".retrellysignore", "*.md\n")
    fx.write(top / "sub" / "a.md", "a\n")
    fx.write(top / "sub" / "b.txt", "b\n")
    root_rule = top / ".retrellysignore"

    def locked_run(paths: list[Path], extra: Root | None = None) -> Discovery:
        roots = [folder("top", top)] + ([extra] if extra is not None else [])
        if sys.platform == "win32" or os.geteuid() == 0:
            real_open = open
            names = {os.path.normcase(str(p)) for p in paths}

            def refuse(file: object, *args: object, **kw: object) -> object:
                if os.path.normcase(plain_path(os.fspath(file))) in names:  # type: ignore[arg-type]
                    raise PermissionError(13, "Permission denied", os.fspath(file))  # type: ignore[arg-type]
                return real_open(file, *args, **kw)  # type: ignore[call-overload]

            with monkeypatch.context() as patch:
                patch.setattr("builtins.open", refuse)
                return run(tmp_path, roots)
        for path in paths:
            path.chmod(0)
        try:
            return run(tmp_path, roots)
        finally:
            for path in paths:
                path.chmod(stat.S_IRUSR | stat.S_IWUSR)

    found = locked_run([sub_rule])
    assert rels(found) == {"ok.md"}
    assert [(u.rel_path, u.is_dir) for u in found.unreadable] == [("sub", True)]

    fx.write(root_rule, "*.txt\n")
    loose = tmp_path / "loose"  # outside a work tree: the in-house walk reads it
    fx.write(loose / "l.md", "l\n")
    loose_rule = fx.write(loose / ".retrellysignore", "*.txt\n")
    for git_on in (True, False):
        if not git_on:
            no_git(monkeypatch)
        unavailable = locked_run([root_rule, loose_rule], extra=folder("loose", loose))
        assert unavailable.unavailable_roots == ("top", "loose"), git_on
        assert unavailable.files == (), git_on


def plain_path(text: str) -> str:
    return discover_module.plain_path(text)


def test_claim_time_read_error_kept_as_unreadable__ING_013(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # U11-F8 (P14): a file the walk listed whose identity `claim` cannot read (a lock, a denied
    # permission) is unreadable, so its source is kept.
    from retrellysrag.ingest import roots as roots_module

    no_git(monkeypatch)
    root = tmp_path / "root"
    fx.write(root / "ok.txt", "ok\n")
    fx.write(root / "locked.txt", "locked\n")
    real_key = roots_module._file_key

    def key(path: Path) -> tuple[object, ...]:
        if Path(path).name == "locked.txt":
            raise PermissionError(13, "Permission denied", str(path))
        return real_key(path)

    monkeypatch.setattr(roots_module, "_file_key", key)
    found = run(tmp_path, [folder("r", root)])
    assert rels(found) == {"ok.txt"}
    assert [(u.rel_path, u.canonical_uri, u.is_dir, u.error) for u in found.unreadable] == [
        ("locked.txt", "folder:r:locked.txt", False, "PermissionError")
    ]


def _without_blocking(call: object, fifos: list[Path], limit_s: float = 10.0) -> Discovery:
    """Run `call` in a thread; if it is still running after `limit_s`, open each named pipe for
    writing until it ends, so a blocked read returns, and fail."""
    import threading

    box: dict[str, object] = {}

    def target() -> None:
        try:
            box["value"] = call()  # type: ignore[operator]
        except BaseException as exc:  # noqa: BLE001  # re-raised below
            box["error"] = exc

    worker = threading.Thread(target=target, daemon=True)
    worker.start()
    worker.join(limit_s)
    blocked = worker.is_alive()
    while worker.is_alive():
        for fifo in fifos:
            try:
                os.close(os.open(fifo, os.O_WRONLY | os.O_NONBLOCK))
            except OSError:
                pass  # no reader on this one now
        worker.join(0.1)
    assert not blocked, "discovery blocked on a named pipe"
    if "error" in box:
        raise box["error"]  # type: ignore[misc]
    return box["value"]  # type: ignore[return-value]


@pytest.mark.skipif(sys.platform == "win32", reason="named pipes in a folder are POSIX only")
def test_named_pipes_neither_found_nor_blocking__ING_013(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # U11-F8 (P17, P23) and U11-F13: a named pipe is never opened, whatever its name: as a
    # file, as a `.retrellysignore`, as a `.git` file and as a git directory's `commondir`.
    no_git(monkeypatch)
    root = tmp_path / "root"
    fx.write(root / "a.txt", "a\n")
    fx.write(root / "rules" / "r.md", "r\n")
    fx.write(root / "dotgit" / "d.md", "d\n")
    fx.write(root / "common" / "c.md", "c\n")
    (root / "common" / ".git").mkdir()
    fifos = [
        root / "pipe.txt",
        root / "rules" / ".retrellysignore",
        root / "dotgit" / ".git",
        root / "common" / ".git" / "commondir",
    ]
    for fifo in fifos:
        os.mkfifo(fifo)
    found = _without_blocking(lambda: run(tmp_path, [folder("r", root)]), fifos)
    assert rels(found) == {"a.txt", "rules/r.md", "dotgit/d.md", "common/c.md"}
    assert found.unreadable == () and found.skipped_total == 0


@pytest.mark.slow
def test_linked_work_tree_reads_common_info_exclude__ING_015(
    tmp_path: Path, git_home: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    # U11-F8 (P4, P5): in a linked work tree `.git` is a file naming its git directory, whose
    # `commondir` leads to the main repository's `info/exclude`; the fallback reads both.
    main = _git_repo(tmp_path / "main", git_home)
    _commit(main, git_home)
    fx.write(main / ".git" / "info" / "exclude", "*.secret\n")
    _git("worktree", "add", "-q", str(tmp_path / "wt"), cwd=main, env=git_home)
    wt = tmp_path / "wt"
    assert (wt / ".git").is_file()
    fx.write(wt / "a.md", "a\n")
    fx.write(wt / "b.secret", "b\n")
    assert rels(run(tmp_path, [folder("wt", wt)])) == {"a.md"}
    no_git(monkeypatch)
    without = run(tmp_path, [folder("wt", wt)])
    assert rels(without) == {"a.md"}
    assert [w.code for w in without.warnings] == [discover_module.GIT_FALLBACK_CODE]


@pytest.mark.slow
def test_excluded_folder_in_work_tree_not_read__ING_010(
    tmp_path: Path, git_home: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    # U11-F11: git enumerates folders discovery excludes (the root's `exclude`, the default
    # excludes, the data home); nothing in them is read, so none is reported unreadable.
    top = _git_repo(tmp_path / "top", git_home)
    fx.write(top / "a.md", "a\n")
    for folder_name in ("skip", "node_modules", "datahome"):
        fx.write(top / folder_name / "x.md", "x\n")
        fx.write(top / folder_name / ".retrellysignore", "*.txt\n")
    real_open = open
    touched: list[str] = []
    fenced = ("skip", "node_modules", "datahome")

    def refuse(file: object, *args: object, **kw: object) -> object:
        parts = Path(plain_path(os.fspath(file))).parts  # type: ignore[arg-type]
        if any(name in parts for name in fenced):
            touched.append(os.fspath(file))  # type: ignore[arg-type]
            raise PermissionError(13, "Permission denied", os.fspath(file))  # type: ignore[arg-type]
        return real_open(file, *args, **kw)  # type: ignore[call-overload]

    monkeypatch.setattr("builtins.open", refuse)
    found = run(tmp_path, [folder("top", top, exclude=("skip/",))], never_walk=(top / "datahome",))
    assert rels(found) == {"a.md"}
    assert found.unreadable == ()
    assert touched == []


def test_two_paths_into_one_folder_first_in_sorted_order__ING_012(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # U11-F12: `a/f.txt` and `a-b/f.txt` (a followed link to `a`) are one file, at the first
    # path in sorted order of the whole relative paths (`-` sorts before `/`); the other path
    # is not counted.
    no_git(monkeypatch)
    root = tmp_path / "root"
    fx.write(root / "a" / "f.txt", "f\n")
    fx.make_dir_link(root / "a-b", root / "a")
    found = run(tmp_path, [folder("r", root, follow_symlinks=True)])
    assert rels(found) == {"a-b/f.txt"}
    assert found.links_skipped == 0
    # A link to an ancestor is still a loop: cut once and counted.
    fx.make_dir_link(root / "a" / "up", root)
    looped = run(tmp_path, [folder("r", root, follow_symlinks=True)])
    assert rels(looped) == {"a-b/f.txt"}
    assert looped.links_skipped == 1  # `up`, one entry reached by `a/up` and `a-b/up` (U11-R6)
    # One folder is walked by at most `MAX_PATHS_PER_FOLDER` paths; the rest are cut and
    # counted, so a farm of links cannot multiply the walk.
    (root / "a" / "up").unlink() if fx.can_symlink(tmp_path) else os.rmdir(root / "a" / "up")
    for i in range(4):
        fx.make_dir_link(root / f"l{i}", root / "a")
    monkeypatch.setattr(discover_module, "MAX_PATHS_PER_FOLDER", 3)
    farm = run(tmp_path, [folder("r", root, follow_symlinks=True)])
    assert rels(farm) == {"a-b/f.txt"}
    assert farm.links_skipped == 3  # six paths into `a`: three walked, three cut


def test_known_unchanged_files_not_opened__ING_031(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # U11-F9: given the stored size, `mtime_ns` and format by canonical URI, an unchanged file
    # costs its `stat`: it is not opened and its stored format is used; a changed one is
    # sniffed again.
    import builtins
    import io

    no_git(monkeypatch)
    root = tmp_path / "root"
    fx.write(root / "a.txt", "a\n")
    fx.write(root / "b.md", "# b\n")
    fx.write(root / "c.pdf", fx.pdf_bytes())
    fx.write(root / "d.docx", fx.docx_bytes())
    fx.write(root / "e.msg", fx.cfb_bytes("__properties_version1.0"))
    first = run(tmp_path, [folder("r", root)])
    assert len(first.files) == 5
    known = {
        f.canonical_uri: discover_module.KnownFile(f.size, f.mtime_ns, f.format_id, SNIFF_VERSION)
        for f in first.files
    }

    opened: list[str] = []
    real_open = builtins.open

    def spy_open(file: object, *args: object, **kw: object) -> object:
        if isinstance(file, (str, os.PathLike)):
            opened.append(plain_path(os.fspath(file)))
        return real_open(file, *args, **kw)  # type: ignore[call-overload]

    sniffed: list[str] = []
    real_detect = discover_module.detect_format

    def spy_detect(path: str, head: bytes, **kw: bool) -> str:
        sniffed.append(os.path.basename(path))
        return real_detect(path, head, **kw)

    monkeypatch.setattr(builtins, "open", spy_open)
    monkeypatch.setattr(io, "open", spy_open)
    monkeypatch.setattr(discover_module, "detect_format", spy_detect)
    under_root = os.path.normcase(os.path.realpath(root)) + os.sep

    def inside(paths: list[str]) -> list[str]:
        return [p for p in paths if os.path.normcase(os.path.realpath(p)).startswith(under_root)]

    again = run(tmp_path, [folder("r", root)], known=known)
    assert again.files == first.files
    assert inside(opened) == []
    assert sniffed == []

    # A file whose `mtime_ns` changed, and one whose size changed, are sniffed again.
    a_info = os.stat(root / "a.txt")
    os.utime(root / "a.txt", ns=(a_info.st_atime_ns, a_info.st_mtime_ns + 1_000_000_000))
    b_info = os.stat(root / "b.md")
    fx.write(root / "b.md", "# b, longer\n")
    os.utime(root / "b.md", ns=(b_info.st_atime_ns, b_info.st_mtime_ns))
    changed = run(tmp_path, [folder("r", root)], known=known)
    assert sorted(sniffed) == ["a.txt", "b.md"]
    assert {f.rel_path: f.format_id for f in changed.files}["b.md"] == "markdown"

    # The stored format still meets today's settings without a read: the size limit, the
    # parsers installed, and `unknown_text_as_plaintext` for a file found as text by content.
    sniffed.clear()
    fx.write(root / "f.cfg", "key = value\n")
    base = run(tmp_path, [folder("r", root)])
    known = {
        f.canonical_uri: discover_module.KnownFile(f.size, f.mtime_ns, f.format_id, SNIFF_VERSION)
        for f in base.files
    }
    sniffed.clear()
    opened.clear()
    monkeypatch.setattr(discover_module, "_available_formats", lambda: ALL_BUT_IMAGE - {"pdf"})
    limited = run(
        tmp_path,
        [folder("r", root)],
        known=known,
        values={"ingest.limits.max_file_bytes": 5, "ingest.unknown_text_as_plaintext": False},
    )
    assert sniffed == [] and inside(opened) == []
    reasons = {s.path: (s.reason, s.detail) for s in limited.skipped}
    assert reasons["folder:r:b.md"] == (SkipReason.TOO_LARGE, None)
    assert reasons["folder:r:c.pdf"] == (SkipReason.TOO_LARGE, None)
    assert "a.txt" in rels(limited)  # two bytes, under the limit
    small = run(
        tmp_path,
        [folder("r", root)],
        known=known,
        values={"ingest.unknown_text_as_plaintext": False},
    )
    reasons = {s.path: (s.reason, s.detail) for s in small.skipped}
    assert reasons["folder:r:c.pdf"] == (SkipReason.UNSUPPORTED_FORMAT, ".pdf")
    assert reasons["folder:r:f.cfg"] == (SkipReason.BINARY, None)
    assert "a.txt" in rels(small)  # `.txt` is text by its extension
    assert sniffed == []


@pytest.mark.slow
def test_paths_git_lists_under_a_link_follow_the_link_rules__ING_013(
    tmp_path: Path, git_home: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    # U11-F15: Git for Windows may list the files under a junction. Each folder of a listed path
    # is checked for a link, so such paths follow the link rules: not taken (and the link
    # counted once) unless `follow_symlinks`; taken when followed, except into the data home;
    # a link back to a folder above it is a loop, cut and counted. Shown here by adding such
    # paths to git's real listing.
    outside = tmp_path / "outside"
    fx.write(outside / "o.txt", "o\n")
    fx.write(outside / "p.txt", "p\n")
    home = tmp_path / "datahome"
    fx.write(home / "stored.txt", "stored\n")
    top = _git_repo(tmp_path / "top", git_home)
    fx.write(top / "a.md", "a\n")
    fx.write(top / "deep" / "d.md", "d\n")
    fx.make_dir_link(top / "linked", outside)
    fx.make_dir_link(top / "via", home)
    fx.make_dir_link(top / "deep" / "back", top / "deep")
    real_run_git = discover_module.run_git
    extra = b"linked/o.txt\0linked/p.txt\0via/stored.txt\0deep/back/d.md\0"

    def through_links(args: list[str], *, cwd: Path, hooks_dir: Path, timeout_s: float) -> object:
        got = real_run_git(args, cwd=cwd, hooks_dir=hooks_dir, timeout_s=timeout_s)
        if args[0] != "ls-files":
            return got  # the `core.ignorecase` read
        names = [p for p in got.stdout.split(b"\0") if p and p not in (b"linked", b"via")]
        names = [p for p in names if p != b"deep/back"]
        return gitcmd.GitResult(got.returncode, b"\0".join(names) + b"\0" + extra, got.stderr)

    monkeypatch.setattr(discover_module, "run_git", through_links)
    plain = run(tmp_path, [folder("top", top)], never_walk=(home,))
    assert rels(plain) == {"a.md", "deep/d.md"}
    assert plain.links_skipped == 3  # `linked` once for its two files, `via`, `deep/back`
    followed = run(tmp_path, [folder("top", top, follow_symlinks=True)], never_walk=(home,))
    assert rels(followed) == {"a.md", "deep/d.md", "linked/o.txt", "linked/p.txt"}
    assert followed.links_skipped == 1  # the loop `deep/back`


# --- FB-U11b: one set of filters, whichever way the tree was listed -------------------------------
#
# The invariant (U11-F3, U11-R1, U11-R2): under git or the fallback, every regular file under a
# root that the rules do not exclude ends a `discover` call in `files`, in `skipped`, or under an
# entry of `unreadable`; one set of filters decides what is excluded.


def _shut_or_skip() -> None:
    if not fx.can_shut():
        pytest.skip("root reads a folder whatever its mode")


def _fallbacks(found: Discovery) -> list[str]:
    return [w.message for w in found.warnings if w.code == discover_module.GIT_FALLBACK_CODE]


@pytest.mark.slow
def test_folder_git_could_not_open_is_read_in_house__ING_013(
    tmp_path: Path, git_home: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    # Case (a): git cannot open `sub/` while it lists (a share that drops for a moment, a mode
    # changed back), warns and lists nothing under it; when discovery looks, `sub/` can be
    # read. git's warning makes discovery walk the tree in-house, with the fallback notice, so
    # `sub/x.md` is found, not lost from both lists. On Windows git's listing is never used
    # (Git for Windows gives no warning there, CH-109): the walk finds `sub/x.md`, no notice.
    _shut_or_skip()
    top = _git_repo(tmp_path / "top", git_home)
    fx.write(top / "a.md", "a\n")
    fx.write(top / "sub" / "x.md", "x\n")
    real_run_git = discover_module.run_git
    calls: list[list[str]] = []

    def flaky(args: list[str], *, cwd: Path, hooks_dir: Path, timeout_s: float) -> object:
        calls.append(list(args))
        if args != _FULL:
            return real_run_git(args, cwd=cwd, hooks_dir=hooks_dir, timeout_s=timeout_s)
        with fx.shut(top / "sub"):  # shut for git's listing only
            return real_run_git(args, cwd=cwd, hooks_dir=hooks_dir, timeout_s=timeout_s)

    monkeypatch.setattr(discover_module, "run_git", flaky)
    found = run(tmp_path, [folder("top", top)])
    assert rels(found) == {"a.md", "sub/x.md"}
    assert found.unreadable == ()
    if discover_module._WINDOWS:
        assert _FULL not in calls and _fallbacks(found) == []
        return
    (message,) = _fallbacks(found)
    assert message.startswith("Root top ") and "warning" in message


@pytest.mark.slow
@pytest.mark.parametrize(
    ("rule", "ignorecase"),
    [
        ("fold", "false"),
        ("exact", "true"),
        ("fold", "true"),
        ("exact", "false"),
        ("fold", None),
        ("exact", None),
    ],
)
def test_git_case_setting_against_the_root_case_rule__ING_015(
    tmp_path: Path,
    git_home: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    rule: str,
    ignorecase: str | None,
) -> None:
    # Case (b): the root's case rule decides how `.gitignore` patterns match (ING-018), with git
    # or without. git matches them by its `core.ignorecase`; where that differs from the root's
    # rule, the repository is read in-house, with the fallback notice, so `build/` excludes
    # `Build/` under a `fold` root and not under an `exact` one, whichever way it was listed.
    # Unset (None) is false, git's default.
    top = _git_repo(tmp_path / "top", git_home)
    if ignorecase is None:
        _git("config", "--unset", "core.ignorecase", cwd=top, env=git_home)
    else:
        _git("config", "core.ignorecase", ignorecase, cwd=top, env=git_home)
    fx.write(top / ".gitignore", "build/\n")
    fx.write(top / "a.md", "a\n")
    fx.write(top / "Build" / "b.md", "b\n")
    with_git = run(tmp_path, [folder("top", top)], rule=rule)
    no_git(monkeypatch)
    without = run(tmp_path, [folder("top", top)], rule=rule)
    expected = {".gitignore", "a.md"} | (set() if rule == "fold" else {"Build/b.md"})
    assert rels(with_git) == rels(without) == expected
    agree = (rule == "fold") == (ignorecase == "true")
    if agree or discover_module._WINDOWS:  # on Windows the in-house walk reads it (CH-109)
        assert _fallbacks(with_git) == []
    else:
        (message,) = _fallbacks(with_git)
        assert f"core.ignorecase ({ignorecase or 'false'})" in message and rule in message


def _nfc(text: str) -> str:
    import unicodedata

    return unicodedata.normalize("NFC", text)


@pytest.mark.slow
@pytest.mark.parametrize("name", ["sub", "café"], ids=["plain", "decomposed"])
def test_unreadable_gitignore_in_untracked_folder_closes_it__ING_015(
    tmp_path: Path, git_home: dict[str, str], monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    # Cases (c) and (d), U11-R2 and U11-R3: git cannot read `<name>/.gitignore` (`*.secret`),
    # warns and applies none of its rules. The folder is unreadable and nothing under it is
    # found (not `k.secret`, which its rules exclude), in the root's repository and in a nested
    # one, with git and without. A decomposed (NFD) folder name, which git on macOS prints
    # composed, is closed too.
    _shut_or_skip()
    top = _git_repo(tmp_path / "top", git_home)
    fx.write(top / "a.md", "a\n")
    nested = _git_repo(top / "nested", git_home)
    fx.write(nested / "n.md", "n\n")
    rule_files = []
    for base in (top, nested):
        rule_files.append(fx.write(base / name / ".gitignore", "*.secret\n"))
        fx.write(base / name / "k.secret", "k\n")
        fx.write(base / name / "x.md", "x\n")
    composed = _nfc(name)
    for git_on in (True, False):
        if not git_on:
            no_git(monkeypatch)
        with fx.shut(*rule_files):
            found = run(tmp_path, [folder("top", top)])
        assert rels(found) == {"a.md", "nested/n.md"}, git_on
        assert (
            sorted((_nfc(u.rel_path), u.canonical_uri, u.is_dir) for u in found.unreadable)
            == [
                (f"nested/{composed}", f"folder:top:nested/{composed}", True),
                (composed, f"folder:top:{composed}", True),
            ][:: 1 if composed == "sub" else -1]
        ), git_on
        # On Windows, where git's listing is never used, git working gives no notice (CH-109).
        assert len(_fallbacks(found)) == (0 if git_on and discover_module._WINDOWS else 1), git_on


@pytest.mark.slow
def test_folder_denied_to_git_is_unreadable__ING_013(
    tmp_path: Path, git_home: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    # U11-R7 and case (e): a real denial (a deny entry in the folder's ACL on Windows, its mode
    # on POSIX) and the real `git`. git warns for the folder of the root's repository, and for
    # the folder of a committed nested repository (a submodule's gitlink) in that
    # repository's own call; each warning reaches `unreadable`, with that listing's notice. On
    # Windows git's listing is never used (Git for Windows gave no warning here, CH-109): the
    # in-house walk finds the folder unreadable itself, with no notice, or, where the account's
    # token bypasses the deny entry (`fx.listing_denied`), lists it and finds its files.
    _shut_or_skip()
    top = _git_repo(tmp_path / "top", git_home)
    fx.write(top / "a.md", "a\n")
    fx.write(top / "sub" / "x.md", "x\n")
    nested = _git_repo(top / "nested", git_home)
    fx.write(nested / "n.md", "n\n")
    _git("add", "n.md", cwd=nested, env=git_home)
    _commit(nested, git_home)
    _git("add", "nested", "a.md", cwd=top, env=git_home)
    fx.write(nested / "sub2" / "y.md", "y\n")  # untracked in the nested repository
    calls = _record_git(monkeypatch)
    log = _merge_log(monkeypatch)
    windows = discover_module._WINDOWS
    for shut, rel, base in (
        (top / "sub", "sub", "top"),
        (nested / "sub2", "nested/sub2", "nested"),
    ):
        calls.clear()
        log.clear()
        with fx.shut(shut):
            denied = fx.listing_denied(shut)
            found = run(tmp_path, [folder("top", top)])
        why = f"denied={denied} calls={calls} merge={log} unreadable={found.unreadable}"
        every = {"a.md", "nested/n.md", "sub/x.md", "nested/sub2/y.md"}
        inside = {f for f in every if f.startswith(rel + "/")}
        if windows:
            assert [c for c in calls if c[0] == _FULL] == [], why
            assert _fallbacks(found) == [], why
        else:
            assert [c[1] for c in calls if c[2]] == [base], why  # git itself warned
            where = "Root top" if base == "top" else "Folder nested of root top"
            assert [m.split(" lies ")[0] for m in _fallbacks(found)] == [where], why
        if denied:
            assert rels(found) == every - inside, why
            assert [(u.rel_path, u.is_dir) for u in found.unreadable] == [(rel, True)], why
        else:  # only where an ACL deny entry did not hold (Windows)
            assert sys.platform == "win32" and windows, why
            assert rels(found) == every and found.unreadable == (), why


@pytest.mark.slow
def test_folder_shut_after_git_listing_keeps_its_files__ING_013(
    tmp_path: Path, git_home: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    # Case (f): `sub/` is shut after git listed it. On POSIX nothing in it can be reached, so it
    # is unreadable as a folder. On Windows git's listing is never used and `sub/` is shut after
    # git's first call (the tracked files), before the walk lists it: it is unreadable where
    # the deny entry holds, and its files are found where the account's token bypasses it
    # (`fx.listing_denied`). Either way no file is lost.
    import contextlib

    _shut_or_skip()
    top = _git_repo(tmp_path / "top", git_home)
    fx.write(top / "a.md", "a\n")
    fx.write(top / "sub" / "x.md", "x\n")
    real_run_git = discover_module.run_git
    later = contextlib.ExitStack()
    denied: list[bool] = []

    def then_shut(args: list[str], *, cwd: Path, hooks_dir: Path, timeout_s: float) -> object:
        got = real_run_git(args, cwd=cwd, hooks_dir=hooks_dir, timeout_s=timeout_s)
        if args[0] == "ls-files" and not denied:
            later.enter_context(fx.shut(top / "sub"))
            denied.append(fx.listing_denied(top / "sub"))
        return got

    monkeypatch.setattr(discover_module, "run_git", then_shut)
    try:
        found = run(tmp_path, [folder("top", top)])
    finally:
        later.close()
    why = f"denied={denied} unreadable={found.unreadable}"
    assert _fallbacks(found) == [], why
    if denied == [True]:
        assert rels(found) == {"a.md"}, why
        assert [(u.rel_path, u.is_dir) for u in found.unreadable] == [("sub", True)], why
    else:  # only where an ACL deny entry did not hold (Windows)
        assert sys.platform == "win32" and denied == [False], why
        assert rels(found) == {"a.md", "sub/x.md"} and found.unreadable == (), why


def test_git_pointer_files_read_at_most_4_kib__ING_015(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # U11-R5 (U11-F13): a `.git` file, and a git directory's `commondir`, of many KiB with no
    # newline are read at most `_POINTER_BYTES` at a time and once. (Their padding is spaces,
    # which the first line's `strip` removes, so the paths they name stay valid.)
    import builtins

    no_git(monkeypatch)
    pad = b" " * (4 * discover_module._POINTER_BYTES)
    one = tmp_path / "one"
    fx.write(one / "a.md", "a\n")
    fx.write(one / ".git", b"gitdir: gd" + pad)
    two = tmp_path / "two"
    fx.write(two / "b.md", "b\n")
    fx.write(two / ".git", "gitdir: gd\n")
    fx.write(two / "gd" / "commondir", b"." + pad)
    read: dict[str, list[int]] = {}
    real_open = builtins.open

    class Counting:
        def __init__(self, inner: object, name: str) -> None:
            self.inner = inner
            self.name = name

        def __enter__(self) -> Counting:
            return self

        def __exit__(self, *exc: object) -> None:
            self.inner.close()  # type: ignore[attr-defined]

        def read(self, size: int = -1) -> bytes:
            data: bytes = self.inner.read(size)  # type: ignore[attr-defined]
            read.setdefault(self.name, []).append(len(data))
            return data

    def spy_open(file: object, *args: object, **kw: object) -> object:
        stream = real_open(file, *args, **kw)  # type: ignore[call-overload]
        name = os.path.basename(os.fspath(file)) if isinstance(file, str | os.PathLike) else ""
        return Counting(stream, name) if name in (".git", "commondir") else stream

    monkeypatch.setattr(builtins, "open", spy_open)
    found = run(tmp_path, [folder("one", one), folder("two", two, exclude=("gd/",))])
    assert rels(found) == {"a.md", "b.md"}
    assert set(read) == {".git", "commondir"}
    assert sum(read["commondir"]) <= discover_module._POINTER_BYTES
    assert max(read[".git"]) <= discover_module._POINTER_BYTES
    assert len(read[".git"]) == 2  # one read of each root's `.git`


def test_second_path_into_a_folder_gives_no_warning_or_count__ING_012(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # U11-R6: `a-b` is a followed link to `a`, so each entry of `a` is reached by two paths. An
    # undecodable name, a case collision and a loop in `a` are each one entry: one warning, at
    # the first of its paths in sorted order (`a-b/...`), and one count (ING-012).
    no_git(monkeypatch)
    root = tmp_path / "root"
    fx.write(root / "a" / "Note.txt", "n\n")
    fx.make_dir_link(root / "a-b", root / "a")
    fx.make_dir_link(root / "a" / "up", root)  # a loop
    entries = [("bad\udce9.txt", False)]
    try:
        with open(root / "a" / "note.txt", "x", encoding="utf-8") as out:
            out.write("m\n")
    except FileExistsError:  # a case-folding volume: the listing names the second spelling
        entries.append(("note.txt", False))
    fx.add_entries(monkeypatch, root / "a", entries)
    found = run(tmp_path, [folder("r", root, follow_symlinks=True)], rule="fold")
    assert rels(found) == {"a-b/Note.txt"}
    undecodable = [w.message for w in found.warnings if w.code == "ING_NAME_UNDECODABLE"]
    assert len(undecodable) == 1 and "path a-b/bad\\udce9.txt" in undecodable[0]
    assert [s.path for s in found.skipped] == ["folder:r:a-b/bad\\udce9.txt"]
    assert found.skipped_total == 1
    collisions = [w.message for w in found.warnings if w.code == "ING_CASE_COLLISION"]
    assert len(collisions) == 1 and "kept a-b/Note.txt, skipped a-b/note.txt" in collisions[0]
    assert found.links_skipped == 1  # `up`


def test_known_file_of_another_detection_version_sniffed_again__ING_031(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # U11-R4: a stored format is reused only when it was detected by today's rules
    # (`SNIFF_VERSION`); one stored by another version is sniffed again, unchanged or not.
    no_git(monkeypatch)
    root = tmp_path / "root"
    fx.write(root / "a.txt", "a\n")
    fx.write(root / "c.pdf", fx.pdf_bytes())
    first = run(tmp_path, [folder("r", root)])
    sniffed: list[str] = []
    real_detect = discover_module.detect_format

    def spy_detect(path: str, head: bytes, **kw: bool) -> str:
        sniffed.append(os.path.basename(path))
        return real_detect(path, head, **kw)

    monkeypatch.setattr(discover_module, "detect_format", spy_detect)

    def known(version: int) -> dict[str, object]:
        # stored as `markdown`, which today's rules would not give either file
        return {
            f.canonical_uri: discover_module.KnownFile(f.size, f.mtime_ns, "markdown", version)
            for f in first.files
        }

    current = run(tmp_path, [folder("r", root)], known=known(SNIFF_VERSION))
    assert sniffed == []
    assert {f.format_id for f in current.files} == {"markdown"}
    for other in (SNIFF_VERSION - 1, SNIFF_VERSION + 1):
        sniffed.clear()
        again = run(tmp_path, [folder("r", root)], known=known(other))
        assert sorted(sniffed) == ["a.txt", "c.pdf"]
        assert {f.rel_path: f.format_id for f in again.files} == {"a.txt": "text", "c.pdf": "pdf"}


# --- FB-U11c: tracked files kept when git's listing is not used; the refusal named ------------
#
# U11-S1: git's listing lists every tracked file (`--cached`), also one a `.gitignore` names
# (force-added), and the in-house walk does not. When git runs for a repository but its listing
# is not used (it warned, or its `core.ignorecase` differs from the root's case rule), the files
# git tracks there (`git ls-files --cached -z`) are added to the walk's through the listing's own
# filters except the ignore rules. U11-S2: `ls-files` runs first, so a repository git refuses
# gets the refusal as the notice's reason.

_FULL = ["ls-files", "--cached", "--others", "--exclude-standard", "-z", "--", "."]
_TRACKED = ["ls-files", "--cached", "-z", "--", "."]
_CONFIG = ["config", "--get", "--type=bool", "core.ignorecase"]


def _record_git(monkeypatch: pytest.MonkeyPatch) -> list[tuple[list[str], str, bool]]:
    """A spy on `run_git` that records each call's arguments, the base name of its folder and
    whether it wrote to its standard error."""
    calls: list[tuple[list[str], str, bool]] = []
    real_run_git = discover_module.run_git

    def spy(args: list[str], *, cwd: Path, hooks_dir: Path, timeout_s: float) -> object:
        got = real_run_git(args, cwd=cwd, hooks_dir=hooks_dir, timeout_s=timeout_s)
        calls.append((list(args), Path(cwd).name, bool(got.stderr.strip())))
        return got

    monkeypatch.setattr(discover_module, "run_git", spy)
    return calls


def _uris(found: Discovery) -> set[str]:
    return {f.canonical_uri for f in found.files}


@pytest.mark.slow
def test_tracked_ignored_files_kept_when_git_warns__ING_015(
    tmp_path: Path, git_home: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    # U11-S1, probe 1: `build/keep.md` is tracked under an ignored `build/`, and so is
    # `nested/gen/keep.md` in a committed nested repository (a gitlink). An unrelated folder is
    # shut for one sync, so git warns and the repository is walked in-house: the tracked files
    # stay in `files`, so the sync removes no source; the shut folder is `unreadable`. On
    # Windows git's listing is never used (CH-109): the in-house walk reads every sync, keeps
    # the tracked files the same way, and gives no notice; where the account's token bypasses
    # the deny entry (`fx.listing_denied`) the shut folder's files are found instead.
    _shut_or_skip()
    top = _git_repo(tmp_path / "top", git_home)
    fx.write(top / ".gitignore", "build/\n")
    fx.write(top / "a.md", "a\n")
    fx.write(top / "build" / "keep.md", "k\n")
    fx.write(top / "build" / "drop.md", "d\n")  # ignored and untracked: never found
    fx.write(top / "other" / "o.md", "o\n")
    nested = _git_repo(top / "nested", git_home)
    fx.write(nested / ".gitignore", "gen/\n")
    fx.write(nested / "gen" / "keep.md", "k\n")
    fx.write(nested / "gen" / "drop.md", "d\n")
    fx.write(nested / "other2" / "p.md", "p\n")
    _git("add", "-f", ".gitignore", "gen/keep.md", cwd=nested, env=git_home)
    _commit(nested, git_home)
    _git("add", "-f", "build/keep.md", "nested", cwd=top, env=git_home)
    calls = _record_git(monkeypatch)
    log = _merge_log(monkeypatch)
    windows = discover_module._WINDOWS

    clean = run(tmp_path, [folder("top", top)])
    assert _fallbacks(clean) == []
    assert rels(clean) == {
        ".gitignore",
        "a.md",
        "build/keep.md",
        "other/o.md",
        "nested/.gitignore",
        "nested/gen/keep.md",
        "nested/other2/p.md",
    }

    for shut, rel, base in (
        (top / "other", "other", "top"),
        (nested / "other2", "nested/other2", "nested"),
    ):
        calls.clear()
        log.clear()
        with fx.shut(shut):
            denied = fx.listing_denied(shut)
            found = run(tmp_path, [folder("top", top)])
        why = f"denied={denied} calls={calls} merge={log} unreadable={found.unreadable}"
        inside = {f for f in rels(clean) if f.startswith(rel + "/")}
        if denied:
            assert rels(found) == rels(clean) - inside, why
            assert [(u.rel_path, u.is_dir) for u in found.unreadable] == [(rel, True)], why
        else:  # only where an ACL deny entry did not hold (Windows)
            assert sys.platform == "win32" and windows, why
            assert rels(found) == rels(clean) and found.unreadable == (), why
        if windows:
            assert [c for c in calls if c[0] in (_FULL, _CONFIG)] == [], why
            assert _fallbacks(found) == [], why
            continue
        assert [c[1] for c in calls if c[2]] == [base], why  # git itself warned, in that call
        (message,) = _fallbacks(found)
        where = "Root top " if base == "top" else "Folder nested of root top "
        assert message.startswith(where) and message.endswith(f": it was read {_ALL}."), why
        if base == "top":
            # The root's tracked files and global excludes, then those of the nested repository
            # the walk met; the gitlink in the root's tracked list starts no listing of its own.
            assert [(c[0], c[1]) for c in calls] == [
                (_FULL, "top"),
                (_TRACKED, "top"),
                (_EXCLUDES, "top"),
                (_TRACKED, "nested"),
                (_EXCLUDES, "nested"),
            ]


@pytest.mark.slow
@pytest.mark.parametrize(("rule", "ignorecase"), [("exact", "true"), ("fold", "false")])
def test_tracked_ignored_files_kept_when_case_rules_differ__ING_015(
    tmp_path: Path, git_home: dict[str, str], rule: str, ignorecase: str
) -> None:
    # U11-S1, probe 2: the repository's `core.ignorecase` differs from the root's case rule, so
    # it is walked in-house; the tracked `build/keep.md` under the ignored `build/` stays found.
    # On Windows it is always walked in-house, with no notice (CH-109).
    top = _git_repo(tmp_path / "top", git_home)
    _git("config", "core.ignorecase", ignorecase, cwd=top, env=git_home)
    fx.write(top / ".gitignore", "build/\n")
    fx.write(top / "a.md", "a\n")
    fx.write(top / "build" / "keep.md", "k\n")
    fx.write(top / "build" / "drop.md", "d\n")
    _git("add", "-f", "build/keep.md", cwd=top, env=git_home)
    found = run(tmp_path, [folder("top", top)], rule=rule)
    assert rels(found) == {".gitignore", "a.md", "build/keep.md"}
    if discover_module._WINDOWS:
        assert _fallbacks(found) == []
        return
    (message,) = _fallbacks(found)
    assert f"core.ignorecase ({ignorecase})" in message and message.endswith(f"read {_ALL}.")


@pytest.mark.slow
def test_tracked_merge_applies_every_filter_but_the_ignore_rules__ING_015(
    tmp_path: Path, git_home: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    # U11-S1: the tracked files are added through the listing's own filters except the ignore
    # rules: the default excludes (a file and a folder), the root's `exclude` and `include`, a
    # `.retrellysignore`, the never-walk folders, links, the size limit; a tracked file gone
    # from disk adds nothing. So a sync that falls back (`core.ignorecase` true under an `exact`
    # root) gives what git's own listing gives (`false`) on the same tree, and so does the
    # Windows branch, which never uses git's listing (CH-109). Each branch is chosen here
    # (`_as_windows`), so all three run on every system.
    top = _git_repo(tmp_path / "top", git_home)
    fx.write(top / ".gitignore", "build/\n")
    fx.write(top / "a.md", "a\n")
    tracked = {
        "build/keep.md": "k\n",
        "build/key.pem": "p\n",
        "build/node_modules/x.md": "x\n",
        "build/x.draft": "d\n",
        "build/hidden.md": "h\n",
        "build/big.md": "b" * 64,
        "build/kept/stored.md": "s\n",
        "build/data.csv": "a,b\n",
        "build/gone.md": "g\n",
    }
    for rel, text in tracked.items():
        fx.write(top / rel, text)
    fx.write(top / "build" / ".retrellysignore", "hidden.md\n")  # on disk, untracked
    names = list(tracked)
    if sys.platform != "win32":
        (top / "build" / "link.md").symlink_to(top / "a.md")
        names.append("build/link.md")
    _git("add", "-f", *names, cwd=top, env=git_home)
    (top / "build" / "gone.md").unlink()
    root = folder("top", top, exclude=("*.draft",), include=("*.md", "*.pem", "*.draft"))

    def found_with(ignorecase: str) -> Discovery:
        _git("config", "core.ignorecase", ignorecase, cwd=top, env=git_home)
        return run(
            tmp_path,
            [root],
            values={"ingest.limits.max_file_bytes": 32},
            never_walk=(top / "build" / "kept",),
        )

    _as_windows(monkeypatch, False)
    listing = found_with("false")
    fallback = found_with("true")
    _as_windows(monkeypatch)
    windows = found_with("false")
    assert _fallbacks(listing) == [] and len(_fallbacks(fallback)) == 1
    assert _fallbacks(windows) == []
    assert rels(listing) == {"a.md", "build/keep.md"}
    assert [(s.path, s.reason) for s in listing.skipped] == [
        ("folder:top:build/big.md", SkipReason.TOO_LARGE)
    ]
    assert listing.links_skipped == (0 if sys.platform == "win32" else 1)
    for found in (listing, fallback, windows):
        assert found.unreadable == ()
    for found in (fallback, windows):
        assert rels(found) == rels(listing)
        assert found.skipped == listing.skipped
        assert found.skipped_total == listing.skipped_total
        assert found.links_skipped == listing.links_skipped


@pytest.mark.slow
def test_tracked_merge_adds_no_second_path_to_one_identifier__ING_012(
    tmp_path: Path, git_home: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    # U11-S1: a tracked path the walk gave already, by its identifier and its file, adds
    # nothing: a decomposed (NFD) folder name, which git on macOS prints composed, and a file
    # whose letter case on disk differs from the index's, on a case-folding volume. A tracked
    # path with the identifier of another file the walk gave is added, so the collision is the
    # one git's listing gives: `strasse/` (ignored, tracked) and `straße/` share an identifier
    # under `fold` where the volume keeps both. A tracked path to a file the walk gave at
    # another identifier is added too, so the file's source is at the first of its paths in
    # sorted order, as with git's listing: the hard link `0gen/z.md` (ignored, tracked) before
    # `z.md`. The fallback (`core.ignorecase` false under a `fold` root) gives what git's own
    # listing (`true`) gives, by identifier and warning, and so does the Windows branch
    # (CH-109); each branch is chosen here, so all three run on every system.
    top = _git_repo(tmp_path / "top", git_home)
    decomposed = "café"
    fx.write(top / ".gitignore", "strasse/\n0gen/\n")
    fx.write(top / decomposed / "n.md", "n\n")
    fx.write(top / "z.md", "z\n")
    (top / "0gen").mkdir()
    os.link(top / "z.md", top / "0gen" / "z.md")  # one file; the ignored path sorts first
    fx.write(top / "strasse" / "x.md", "s\n")
    fx.write(top / "straße" / "x.md", "t\n")  # the same folder where the volume folds ß
    _git("add", "-f", "strasse/x.md", f"{decomposed}/n.md", "0gen/z.md", cwd=top, env=git_home)
    fx.write(top / "readme.md", "r\n")
    if (top / "README.MD").exists():  # a case-folding volume
        _git("add", "readme.md", cwd=top, env=git_home)
        os.rename(top / "readme.md", top / "README.md")  # the index keeps `readme.md`

    def found_with(ignorecase: str) -> Discovery:
        _git("config", "core.ignorecase", ignorecase, cwd=top, env=git_home)
        return run(tmp_path, [folder("top", top)], rule="fold")

    _as_windows(monkeypatch, False)
    listing = found_with("true")
    fallback = found_with("false")
    _as_windows(monkeypatch)
    windows = found_with("true")
    assert _fallbacks(listing) == [] and len(_fallbacks(fallback)) == 1
    assert _fallbacks(windows) == []

    def collisions(found: Discovery) -> list[str]:
        return [w.message for w in found.warnings if w.code == "ING_CASE_COLLISION"]

    for found in (fallback, windows):
        assert _uris(found) == _uris(listing)
        assert {"folder:top:café/n.md", "folder:top:0gen/z.md"} <= _uris(found)
        assert "folder:top:z.md" not in _uris(found)  # one source, at the first path (ING-012)
        if (top / "README.MD").exists():
            assert "folder:top:readme.md" in _uris(found)
        assert len(found.files) == len(listing.files)
        assert len(collisions(found)) == len(collisions(listing))
        if (top / "strasse").stat().st_ino != (top / "straße").stat().st_ino:
            (message,) = collisions(found)
            assert "kept strasse/x.md, skipped straße/x.md" in message
            assert "strasse/x.md" in rels(found)
        else:
            assert collisions(found) == []


@pytest.mark.slow
@pytest.mark.parametrize(
    "windows",
    [True] if sys.platform == "win32" else [False, True],
    ids=["windows"] if sys.platform == "win32" else ["listing", "windows"],
)
def test_tracked_files_not_added_under_a_folder_the_walk_found_unreadable__ING_013(
    tmp_path: Path, git_home: dict[str, str], monkeypatch: pytest.MonkeyPatch, windows: bool
) -> None:
    # U11-S1: `sub/` can be searched but not listed (POSIX: mode 0o300; Windows: a deny entry on
    # listing, whose files still open by name), and `rules/` can be listed but its `.gitignore`
    # cannot be read. The walk records both folders unreadable, and their tracked files
    # `sub/t.md` and `rules/r.md` add nothing: each folder's entry keeps the sources under it.
    # Under git's listing git warns for `rules/.gitignore`, so the tree is walked in-house; on
    # Windows (`windows`, run here on every system) it always is, with no notice (CH-109).
    # Where the account's token bypasses the deny entry (`fx.listing_denied`), the walk lists
    # `sub/` and finds `sub/t.md` itself: the merge's diagnostics then show it added nothing.
    _shut_or_skip()
    _as_windows(monkeypatch, windows)
    top = _git_repo(tmp_path / "top", git_home)
    fx.write(top / "a.md", "a\n")
    fx.write(top / "sub" / "t.md", "t\n")
    rule_file = fx.write(top / "rules" / ".gitignore", "*.secret\n")
    fx.write(top / "rules" / "r.md", "r\n")
    _git("add", "sub/t.md", "rules/r.md", cwd=top, env=git_home)
    calls = _record_git(monkeypatch)
    log = _merge_log(monkeypatch)
    sub = top / "sub"
    if sys.platform == "win32":
        with fx.shut(sub, rule_file):
            denied = fx.listing_denied(sub)
            found = run(tmp_path, [folder("top", top)])
    else:
        sub.chmod(stat.S_IWUSR | stat.S_IXUSR)
        try:
            assert (sub / "t.md").exists()  # reachable by name
            denied = fx.listing_denied(sub)
            with fx.shut(rule_file):
                found = run(tmp_path, [folder("top", top)])
        finally:
            sub.chmod(stat.S_IRWXU)
    why = f"denied={denied} calls={calls} merge={log} unreadable={found.unreadable}"
    if sys.platform == "win32":
        why += f" sub={discover_module._identity(os.fspath(sub))}"
    assert (_TRACKED, "top", False) in calls, why
    if windows:
        assert [c for c in calls if c[0] in (_FULL, _CONFIG)] == [], why
        assert _fallbacks(found) == [], why
    else:
        assert [c[1] for c in calls if c[2]] == ["top"], why
    assert [entry["added"] for entry in log] == [[]], why  # the merge added nothing
    if denied:
        assert rels(found) == {"a.md"}, why
        assert sorted((u.rel_path, u.is_dir) for u in found.unreadable) == [
            ("rules", True),
            ("sub", True),
        ], why
    else:  # only where an ACL deny entry did not hold (Windows): the walk listed `sub/`
        assert sys.platform == "win32", why
        assert rels(found) == {"a.md", "sub/t.md"}, why
        assert [(u.rel_path, u.is_dir) for u in found.unreadable] == [("rules", True)], why


def _fake_repository(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A work tree (`top/.git`) with `a.md` and the ignored `build/keep.md`; `git` is taken as
    present, and each test answers `run_git` itself, so no process starts. The home variables
    point into `tmp_path`, where git's default global excludes file
    (`<home>/.config/git/ignore`) names `*.glob`, so no file of this machine is read."""
    top = tmp_path / "top"
    (top / ".git").mkdir(parents=True)
    fx.write(top / ".gitignore", "build/\n")
    fx.write(top / "a.md", "a\n")
    fx.write(top / "build" / "keep.md", "k\n")
    home = tmp_path / "fakehome"
    fx.write(home / ".config" / "git" / "ignore", "*.glob\n")
    for name in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(home))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    monkeypatch.setattr(discover_module, "git_available", lambda: True)
    return top


def _as_windows(monkeypatch: pytest.MonkeyPatch, on: bool = True) -> None:
    """Discovery's Windows branch (`on`: git's listing never used, ING-015, CH-109) on any
    system, or the other systems' branch on Windows."""
    monkeypatch.setattr(discover_module, "_WINDOWS", on, raising=False)


_EXCLUDES = ["config", "--get", "--type=path", "core.excludesFile"]
_UNUSABLE = "with its .gitignore files and .git/info/exclude, without the global excludes or the files git tracks"  # noqa: E501
_ALL = "with its .gitignore files, .git/info/exclude, the global excludes and the files git tracks"


@pytest.mark.parametrize("windows", [False, True], ids=["listing", "windows"])
@pytest.mark.parametrize("failure", ["exit", "stderr", "timeout", "oserror", None])
def test_tracked_listing_that_fails_keeps_the_walk__ING_015(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str | None, windows: bool
) -> None:
    # U11-S1, CH-109: the tree is walked in-house (git warned while listing it; on Windows git's
    # listing is never used). The call for the tracked files comes first. When it exits
    # non-zero, times out or cannot start, git is unusable there: neither the tracked files nor
    # the global excludes are used, and nothing more is asked. When it writes to its standard
    # error its output is not used (even a path it printed), and the global excludes are. The
    # notice says what is missing and why. `None`: both are used, and on Windows no notice.
    top = _fake_repository(tmp_path, monkeypatch)
    _as_windows(monkeypatch, windows)
    fx.write(top / "d.glob", "d\n")  # git's default global excludes file names it
    calls: list[list[str]] = []

    def answer(args: list[str], *, cwd: Path, hooks_dir: Path, timeout_s: float) -> object:
        calls.append(list(args))
        if args == _CONFIG:
            return gitcmd.GitResult(0, b"false\n", b"")  # agrees with the `exact` root
        if args == _FULL:
            return gitcmd.GitResult(0, b"a.md\0.gitignore\0", b"warning: could not open\n")
        if args == _EXCLUDES:
            return gitcmd.GitResult(1, b"", b"")  # not set: git's default file
        assert args == _TRACKED, args
        if failure == "timeout":
            raise subprocess.TimeoutExpired(args, timeout_s)
        if failure == "oserror":
            raise PermissionError(13, "Permission denied", "git")
        code = 128 if failure == "exit" else 0
        stderr = b"warning: something\n" if failure == "stderr" else b""
        return gitcmd.GitResult(code, b"build/keep.md\0a.md\0", stderr)

    monkeypatch.setattr(discover_module, "run_git", answer)
    found = run(tmp_path, [folder("top", top)])
    unusable = failure in ("exit", "timeout", "oserror")
    expected = {".gitignore", "a.md"} | ({"d.glob"} if unusable else set())
    assert rels(found) == expected | ({"build/keep.md"} if failure is None else set())
    # On the other systems the full listing first; it warned, so `core.ignorecase` is not read.
    assert calls == ([] if windows else [_FULL]) + [_TRACKED] + ([] if unusable else [_EXCLUDES])
    messages = _fallbacks(found)
    listing = "Root top lies in a git working tree and git wrote a warning while listing it"
    if failure is None:
        assert messages == ([] if windows else [f"{listing}: it was read {_ALL}."])
        return
    reason = {
        "exit": "git exited with status 128",
        "stderr": "git wrote a warning",
        "timeout": "git timed out",
        "oserror": "git could not start (PermissionError)",
    }[failure]
    if not unusable:
        how = (
            "with its .gitignore files, .git/info/exclude and the global excludes, "
            f"without the files git tracks ({reason})"
        )
        head = listing if not windows else "Root top lies in a git working tree"
        assert messages == [f"{head}: it was read {how}."]
    elif windows:
        assert messages == [
            f"Root top lies in a git working tree and {reason}: it was read {_UNUSABLE}."
        ]  # noqa: E501
    else:
        assert messages == [f"{listing}: it was read {_UNUSABLE} ({reason})."]


def test_refused_repository_notice_names_the_refusal__ING_015(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # U11-S2: git refuses a repository owned by another account (`safe.directory`): `ls-files`
    # exits 128, and `config --get` reads no repository configuration and exits 1 ("not set").
    # `ls-files` runs first, so under a `fold` root the notice names the refusal, not
    # `core.ignorecase`; nothing more is asked of a repository git refused. (The listing's
    # branch; on Windows the tracked-files call finds the refusal, as in
    # `test_windows_notice_only_where_git_cannot_give_its_part__ING_015`.)
    top = _fake_repository(tmp_path, monkeypatch)
    _as_windows(monkeypatch, False)
    calls: list[str] = []

    def refused(args: list[str], *, cwd: Path, hooks_dir: Path, timeout_s: float) -> object:
        calls.append(args[0])
        if args[0] == "config":
            return gitcmd.GitResult(1, b"", b"")
        return gitcmd.GitResult(128, b"", b"fatal: detected dubious ownership in repository\n")

    monkeypatch.setattr(discover_module, "run_git", refused)
    found = run(tmp_path, [folder("top", top)], rule="fold")
    assert rels(found) == {".gitignore", "a.md"}
    (message,) = _fallbacks(found)
    assert "git exited with status 128" in message and "ignorecase" not in message
    assert calls == ["ls-files"]


# --- FB-U11d: on Windows git's listing is never used; the global excludes in the in-house walk --
#
# CH-109: Windows CI showed a repository with an ACL deny entry on one of its folders listed by
# Git for Windows with no warning. On Windows the in-house matcher reads every work-tree folder.
# Wherever it reads a repository while git is usable (Windows always; the other systems on the
# fallback triggers where git ran) it reads the global excludes file (`core.excludesFile`, or
# git's default file) at the lowest precedence and adds the files git tracks. `_as_windows`
# runs that branch on every system; the real-`icacls` legs run on Windows in CI.


def _global_ignore(home: Path, monkeypatch: pytest.MonkeyPatch, where: str) -> None:
    """Put the global excludes (`*.glob`, `gen/`) where git looks for them: `key`, the file
    `core.excludesFile` names (`git_home`'s configuration); with the key unset, `xdg`,
    `$XDG_CONFIG_HOME/git/ignore`; `home`, `$HOME/.config/git/ignore` with `XDG_CONFIG_HOME`
    unset; `home-empty-xdg`, the same with it empty."""
    text = "*.glob\ngen/\n"
    if where == "key":
        fx.write(home / "global_ignore", text)
        return
    (home / ".gitconfig").unlink()
    if where == "xdg":
        monkeypatch.setenv("XDG_CONFIG_HOME", str(home / "xdg"))
        fx.write(home / "xdg" / "git" / "ignore", text)
        return
    if where == "home":
        monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    else:
        monkeypatch.setenv("XDG_CONFIG_HOME", "")
    fx.write(home / ".config" / "git" / "ignore", text)


def _excludes_tree(tmp_path: Path, env: dict[str, str]) -> Path:
    """`top/`, a repository: `.gitignore` re-includes `keep.glob` and `.git/info/exclude`
    re-includes `info.glob` (both outrank the global excludes); `gen/` and the other `*.glob`
    files are for the global excludes; a nested repository holds `n.glob`."""
    top = _git_repo(tmp_path / "top", env)
    fx.write(top / ".gitignore", "!keep.glob\n")
    fx.write(top / ".git" / "info" / "exclude", "!info.glob\n")
    for rel in ("a.md", "d.glob", "keep.glob", "info.glob", "gen/g.md", "sub/s.glob"):
        fx.write(top / rel, "w\n")
    nested = _git_repo(top / "nested", env)
    fx.write(nested / "n.md", "n\n")
    fx.write(nested / "n.glob", "g\n")
    return top


_GLOBAL_KEPT = {".gitignore", "a.md", "keep.glob", "info.glob", "nested/n.md"}


@pytest.mark.slow
@pytest.mark.parametrize("where", ["key", "xdg", "home", "home-empty-xdg"])
def test_global_excludes_read_by_the_in_house_walk__ING_015(
    tmp_path: Path, git_home: dict[str, str], monkeypatch: pytest.MonkeyPatch, where: str
) -> None:
    # CH-109: the in-house walk reads the global excludes file from the path git gives
    # (`config --get --type=path core.excludesFile`) or, with the key unset, git's default
    # file, with the same home variables git gets. It is matched from the work-tree top at the
    # lowest precedence (a `.gitignore` or `.git/info/exclude` `!` rule re-includes; an excluded
    # folder is not entered), in each repository it reads. The result is git's own listing's.
    _global_ignore(Path(git_home["HOME"]), monkeypatch, where)
    top = _excludes_tree(tmp_path, git_home)
    calls = _record_git(monkeypatch)
    _as_windows(monkeypatch)
    in_house = run(tmp_path, [folder("top", top)])
    assert rels(in_house) == _GLOBAL_KEPT
    assert _fallbacks(in_house) == []  # git works: no notice on Windows
    assert [(c[0], c[1]) for c in calls] == [
        (_TRACKED, "top"),
        (_EXCLUDES, "top"),
        (_TRACKED, "nested"),
        (_EXCLUDES, "nested"),
    ]
    _as_windows(monkeypatch, False)
    assert rels(run(tmp_path, [folder("top", top)])) == _GLOBAL_KEPT  # git's own listing
    # A fallback where git runs (`core.ignorecase` other than the root's rule) reads them too.
    _git("config", "core.ignorecase", "true", cwd=top, env=git_home)
    fallback = run(tmp_path, [folder("top", top)])
    assert rels(fallback) == _GLOBAL_KEPT
    (message,) = _fallbacks(fallback)
    assert message.endswith(f": it was read {_ALL}.")


@pytest.mark.slow
@pytest.mark.parametrize("state", ["missing", "unreadable"])
def test_global_excludes_file_missing_or_unreadable__ING_015(
    tmp_path: Path, git_home: dict[str, str], monkeypatch: pytest.MonkeyPatch, state: str
) -> None:
    # CH-109: a global excludes file that is not there excludes nothing and is no failure, as
    # with git. One that cannot be read leaves the result without it, with a notice in each
    # repository that names it; the tracked files are still added.
    global_file = Path(git_home["HOME"]) / "global_ignore"
    top = _excludes_tree(tmp_path, git_home)
    fx.write(top / ".gitignore", "!keep.glob\nbuild/\n")
    fx.write(top / "build" / "keep.md", "k\n")
    _git("add", "-f", "build/keep.md", cwd=top, env=git_home)
    _as_windows(monkeypatch)
    every = {".gitignore", "a.md", "d.glob", "keep.glob", "info.glob", "gen/g.md", "sub/s.glob"}
    every |= {"build/keep.md", "nested/n.md", "nested/n.glob"}
    if state == "missing":
        global_file.unlink()
        found = run(tmp_path, [folder("top", top)])
        assert rels(found) == every
        assert _fallbacks(found) == []
        return
    _shut_or_skip()
    with fx.shut(global_file):
        found = run(tmp_path, [folder("top", top)])
    assert rels(found) == every
    without = "without the global excludes (the global excludes file could not be read"
    assert [m.split(" lies ")[0] for m in _fallbacks(found)] == [
        "Root top",
        "Folder nested of root top",
    ]
    assert _fallbacks(found)[0] == (
        "Root top lies in a git working tree: it was read with its .gitignore files, "
        f".git/info/exclude and the files git tracks, {without} (PermissionError))."
    )


@pytest.mark.parametrize("failure", ["exit", "timeout", "oserror", "relative", None])
def test_global_excludes_path_from_git_config__ING_015(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str | None
) -> None:
    # CH-109: `git config --get --type=path core.excludesFile` that exits other than 0 or 1
    # ("not set"), times out or cannot start leaves the global excludes out, with the notice
    # saying so; the tracked files are still added. A relative path is read from the work-tree
    # top, as git does. `None`: unset, git's default file (`_fake_repository`) applies.
    top = _fake_repository(tmp_path, monkeypatch)
    _as_windows(monkeypatch)
    fx.write(top / "d.glob", "d\n")
    fx.write(top / "e.rel", "e\n")
    fx.write(top / "my_ignore", "*.rel\n")
    calls: list[list[str]] = []

    def answer(args: list[str], *, cwd: Path, hooks_dir: Path, timeout_s: float) -> object:
        calls.append(list(args))
        if args == _TRACKED:
            return gitcmd.GitResult(0, b"build/keep.md\0a.md\0", b"")
        assert args == _EXCLUDES, args
        if failure == "timeout":
            raise subprocess.TimeoutExpired(args, timeout_s)
        if failure == "oserror":
            raise PermissionError(13, "Permission denied", "git")
        if failure == "relative":
            return gitcmd.GitResult(0, b"my_ignore\n", b"")
        return gitcmd.GitResult(3 if failure == "exit" else 1, b"", b"")

    monkeypatch.setattr(discover_module, "run_git", answer)
    found = run(tmp_path, [folder("top", top)])
    assert calls == [_TRACKED, _EXCLUDES]
    kept = {".gitignore", "a.md", "build/keep.md", "my_ignore"}
    if failure is None:
        assert rels(found) == kept | {"e.rel"} and _fallbacks(found) == []
        return
    if failure == "relative":
        assert rels(found) == kept | {"d.glob"} and _fallbacks(found) == []
        return
    assert rels(found) == kept | {"d.glob", "e.rel"}
    reason = {
        "exit": "git exited with status 3",
        "timeout": "git timed out",
        "oserror": "git could not start (PermissionError)",
    }[failure]
    assert _fallbacks(found) == [
        "Root top lies in a git working tree: it was read with its .gitignore files, "
        f".git/info/exclude and the files git tracks, without the global excludes ({reason})."
    ]


@pytest.mark.parametrize("source", ["userprofile", "homedrive"])
def test_global_excludes_default_home_on_windows__ING_015(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: str
) -> None:
    # CH-109, SEC-093: with `HOME` unset, Git for Windows takes its home from `HOMEDRIVE` and
    # `HOMEPATH` when they name a folder, else from `USERPROFILE`; the default global excludes
    # file is read from there.
    top = _fake_repository(tmp_path, monkeypatch)
    _as_windows(monkeypatch)
    fx.write(top / "d.glob", "d\n")
    monkeypatch.delenv("HOME")
    other = tmp_path / "profile"
    fx.write(other / ".config" / "git" / "ignore", "*.glob\n")
    if source == "homedrive":
        text = str(other)
        drive, rest = os.path.splitdrive(text) if sys.platform == "win32" else (text[:1], text[1:])
        monkeypatch.setenv("HOMEDRIVE", drive)
        monkeypatch.setenv("HOMEPATH", rest)
        monkeypatch.setenv("USERPROFILE", str(tmp_path / "fakehome-unused"))
    else:
        monkeypatch.delenv("HOMEDRIVE", raising=False)
        monkeypatch.delenv("HOMEPATH", raising=False)
        monkeypatch.setenv("USERPROFILE", str(other))

    def answer(args: list[str], *, cwd: Path, hooks_dir: Path, timeout_s: float) -> object:
        if args == _TRACKED:
            return gitcmd.GitResult(0, b"a.md\0", b"")
        return gitcmd.GitResult(1, b"", b"")

    monkeypatch.setattr(discover_module, "run_git", answer)
    found = run(tmp_path, [folder("top", top)])
    assert rels(found) == {".gitignore", "a.md"} and _fallbacks(found) == []


def _merge_log(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, object]]:
    """A spy on the tracked-file merge, for a failure's message: the folders the walk found
    unreadable (with the identities it closed), and the paths the merge added."""
    log: list[dict[str, object]] = []
    real = discover_module._RootWalk.merge_tracked

    def spy(self: object, trees: object) -> object:
        before = {c.rel for c in self.candidates}  # type: ignore[attr-defined]
        out = real(self, trees)  # type: ignore[arg-type]
        log.append(
            {
                "shut": sorted(map(str, self.shut)),  # type: ignore[attr-defined]
                "unreadable": [(u.rel_path, u.error) for u in self.unreadable],  # type: ignore[attr-defined]
                "added": sorted(c.rel for c in self.candidates if c.rel not in before),  # type: ignore[attr-defined]
            }
        )
        return out

    monkeypatch.setattr(discover_module._RootWalk, "merge_tracked", spy)
    return log


@pytest.mark.slow
def test_windows_reads_a_list_denied_folder_in_house__ING_013(
    tmp_path: Path, git_home: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    # CH-109: on Windows git's listing is never used, so a folder whose listing is denied (its
    # mode on POSIX, an ACL deny entry on Windows) cannot drop out of every list: the in-house
    # walk records it `unreadable`, which keeps its sources, in the root's repository and in a
    # nested one; the tracked file under it adds nothing. git works, so there is no notice.
    # Where the account's token bypasses the deny entry (`fx.listing_denied`), the folder is
    # listed and its files are found: no file is lost either way.
    _shut_or_skip()
    top = _git_repo(tmp_path / "top", git_home)
    fx.write(top / "a.md", "a\n")
    fx.write(top / "sub" / "x.md", "x\n")
    fx.write(top / "sub" / "t.md", "t\n")
    nested = _git_repo(top / "nested", git_home)
    fx.write(nested / "n.md", "n\n")
    fx.write(nested / "sub2" / "y.md", "y\n")
    _git("add", "sub/t.md", cwd=top, env=git_home)
    _as_windows(monkeypatch)
    calls = _record_git(monkeypatch)
    log = _merge_log(monkeypatch)
    with fx.shut(top / "sub", nested / "sub2"):
        denied = (fx.listing_denied(top / "sub"), fx.listing_denied(nested / "sub2"))
        found = run(tmp_path, [folder("top", top)])
    why = f"denied={denied} calls={calls} merge={log} unreadable={found.unreadable}"
    assert {c[0][0] for c in calls} <= {"ls-files", "config"}, why
    assert [c[0] for c in calls if c[0] in (_FULL, _CONFIG)] == [], why
    assert _fallbacks(found) == [], why
    expected = {"a.md", "nested/n.md"}
    unreadable = []
    if denied[0]:
        unreadable.append(("sub", True))
    else:
        expected |= {"sub/x.md", "sub/t.md"}
    if denied[1]:
        unreadable.insert(0, ("nested/sub2", True))
    else:
        expected.add("nested/sub2/y.md")
    assert rels(found) == expected, why
    assert sorted((u.rel_path, u.is_dir) for u in found.unreadable) == unreadable, why
    if sys.platform != "win32":
        assert denied == (True, True)


def test_windows_notice_only_where_git_cannot_give_its_part__ING_015(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # CH-109: on Windows a sync where git works gives no notice. A nested repository git
    # refuses (its tracked-files call exits 128) is read without the global excludes or the
    # tracked files, with a notice for that folder, and nothing more is asked of it. Without
    # git on `PATH` the root is read without both, with one notice. A folder root outside any
    # work tree reads each repository in it the same way. When git refuses the root's
    # repository, nothing is asked in the repositories inside it.
    top = _fake_repository(tmp_path, monkeypatch)
    _as_windows(monkeypatch)
    fx.write(top / "d.glob", "d\n")
    nested = top / "nested"
    (nested / ".git").mkdir(parents=True)
    fx.write(nested / ".gitignore", "gen/\n")
    fx.write(nested / "n.md", "n\n")
    fx.write(nested / "n.glob", "g\n")
    fx.write(nested / "gen" / "keep.md", "k\n")
    plain = tmp_path / "plain"
    (plain / "repo" / ".git").mkdir(parents=True)
    fx.write(plain / "repo" / ".gitignore", "gen/\n")
    fx.write(plain / "repo" / "gen" / "keep.md", "k\n")
    fx.write(plain / "repo" / "r.glob", "r\n")
    calls: list[tuple[list[str], str]] = []

    def answer(args: list[str], *, cwd: Path, hooks_dir: Path, timeout_s: float) -> object:
        calls.append((list(args), Path(cwd).name))
        if Path(cwd).name == "nested":
            return gitcmd.GitResult(128, b"", b"fatal: detected dubious ownership\n")
        if args == _TRACKED:
            listed = {"top": b"build/keep.md\0a.md\0nested\0", "repo": b"gen/keep.md\0"}
            return gitcmd.GitResult(0, listed[Path(cwd).name], b"")
        assert args == _EXCLUDES, args
        return gitcmd.GitResult(1, b"", b"")

    monkeypatch.setattr(discover_module, "run_git", answer)
    found = run(tmp_path, [folder("top", top), folder("plain", plain)])
    assert rels(found, "top") == {".gitignore", "a.md", "build/keep.md", "nested/.gitignore"} | {
        "nested/n.md",
        "nested/n.glob",
    }
    assert rels(found, "plain") == {"repo/.gitignore", "repo/gen/keep.md"}
    assert _fallbacks(found) == [
        "Folder nested of root top lies in a git working tree and git exited with status 128: "
        f"it was read {_UNUSABLE}."
    ]
    assert calls == [
        (_TRACKED, "top"),
        (_EXCLUDES, "top"),
        (_TRACKED, "nested"),
        (_TRACKED, "repo"),
        (_EXCLUDES, "repo"),
    ]

    # git refuses the root's repository: nothing is asked in the repositories inside it, and
    # one notice names the refusal.
    refused = {"top": b"", "repo": b"gen/keep.md\0"}

    def refuse_top(args: list[str], *, cwd: Path, hooks_dir: Path, timeout_s: float) -> object:
        calls.append((list(args), Path(cwd).name))
        if Path(cwd).name == "top":
            return gitcmd.GitResult(128, b"", b"fatal: detected dubious ownership\n")
        if args == _TRACKED:
            return gitcmd.GitResult(0, refused[Path(cwd).name], b"")
        return gitcmd.GitResult(1, b"", b"")

    monkeypatch.setattr(discover_module, "run_git", refuse_top)
    calls.clear()
    found = run(tmp_path, [folder("top", top)])
    assert rels(found) == {".gitignore", "a.md", "d.glob", "nested/.gitignore"} | {
        "nested/n.md",
        "nested/n.glob",
    }
    assert _fallbacks(found) == [
        "Root top lies in a git working tree and git exited with status 128: "
        f"it was read {_UNUSABLE}."
    ]
    assert calls == [(_TRACKED, "top")]

    monkeypatch.setattr(discover_module, "git_available", lambda: False)
    calls.clear()
    found = run(tmp_path, [folder("top", top), folder("plain", plain)])
    assert rels(found, "top") == {".gitignore", "a.md", "d.glob", "nested/.gitignore"} | {
        "nested/n.md",
        "nested/n.glob",
    }
    assert rels(found, "plain") == {"repo/.gitignore", "repo/r.glob"}
    assert _fallbacks(found) == [
        f"Root top lies in a git working tree and git is not on PATH: it was read {_UNUSABLE}."
    ]
    assert calls == []


def _backup_privilege() -> str:
    """The line `whoami /priv` prints for `SeBackupPrivilege` (Windows only): a token holding it
    enabled opens a folder for listing whatever its ACL says, when the open asks for backup
    semantics."""
    system = os.environ.get("SystemRoot", "C:\\Windows")
    tool = os.path.join(system, "System32", "whoami.exe")
    out = subprocess.run([tool, "/priv"], capture_output=True, text=True, timeout=60).stdout
    line = next((ln for ln in out.splitlines() if "SeBackupPrivilege" in ln), "absent")
    return " ".join(line.split())


@pytest.mark.slow
@pytest.mark.probe
def test_folder_deny_probe__ING_013(
    tmp_path: Path,
    git_home: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    record_property: pytest.RecordProperty,
) -> None:
    # FB-U11d: what a denial of a folder's listing (`fx.shut`) does on this system, printed so
    # each CI leg's log records it: whether this account is refused the listing, whether a file
    # in it still opens by name, and whether git's own listing (SEC-093's call) lists that file
    # or warns. Windows CI run 49967128992 showed Git for Windows listing such a file with no
    # warning. Discovery on Windows never uses git's listing (CH-109). Asserted: the invariant,
    # the file is found exactly when its folder could be listed, else the folder is unreadable.
    import json

    _shut_or_skip()
    top = _git_repo(tmp_path / "top", git_home)
    fx.write(top / "a.md", "a\n")
    fx.write(top / "sub" / "x.md", "x\n")
    _as_windows(monkeypatch)
    with fx.shut(top / "sub"):
        denied = fx.listing_denied(top / "sub")
        try:
            opens = (top / "sub" / "x.md").read_bytes() == b"x\n"
        except OSError:
            opens = False
        got = gitcmd.run_git(_FULL, cwd=top, hooks_dir=tmp_path / "hooks", timeout_s=60.0)
        found = run(tmp_path, [folder("top", top)])
    names = [os.fsdecode(p) for p in got.stdout.split(b"\0") if p]
    result: dict[str, object] = {
        "platform": sys.platform,
        "listing_denied": denied,
        "opens_by_name": opens,
        "git_exit": got.returncode,
        "git_lists_file": "sub/x.md" in names,
        "git_warned": bool(got.stderr.strip()),
    }
    if sys.platform == "win32":
        result["backup_privilege"] = _backup_privilege()
    record_property("folder_deny_probe", json.dumps(result))
    print(f"folder deny probe: {json.dumps(result)}")
    unreadable = [(u.rel_path, u.is_dir) for u in found.unreadable]
    assert ("sub/x.md" in rels(found)) is (not denied), result
    assert unreadable == ([("sub", True)] if denied else []), result
    assert _fallbacks(found) == [], result
