"""Discovery: the files each root holds, with their identity and format (spec 03 ING-010,
ING-012, ING-013, ING-015 to ING-017, ING-020 to ING-023; plan choice 14: no transaction, the
case rules are passed in).

**Roots.** A `file` root is its one file: ignore rules are bypassed, never the size limit or
the format check (spec 03 section 3.1). A `folder` root is walked from its path as declared,
each directory's entries in sorted order of their raw names. A root that cannot be resolved,
read or listed (missing, unmounted, permission denied, a link loop), a `file` root whose file is
gone or is not a file, a `folder` root that is not a directory, and a `folder` root with no case
rule in `case_rules` (it could not be probed, ING-019) are `unavailable_roots`: nothing of them
is listed, so a sync changes none of their sources (ING-013).

**Filters**, each an independent exclusion, so a `!` rule of one never re-includes what another
excludes (the default excludes keep secret files out whatever a `.gitignore` says):

1. The data home and the corpus directories (`never_walk`) are compared by file identity after
   resolution (`st_dev`, `st_ino`, or the resolved path where `st_ino` is 0; ING-012) and never
   listed; whatever lies inside them is skipped silently and not counted (ING-017). A followed
   link and the root itself are checked by their resolved ancestors.
2. `ingest.ignore.default_excludes` (ING-017), the root's `exclude` (ING-010), the git ignore
   rules where the folder is in a work tree (ING-015) and every `.retrellysignore` from the root
   down (ING-016). An excluded directory is not descended into (ING-010).
3. The root's `include` (default everything) chooses files; `exclude` applies after it.

**Git** (ING-015). A folder is in a work tree when it or an ancestor holds `.git`. With `git`
on `PATH` the files are listed by `git ls-files --cached --others --exclude-standard -z -- .`
run in the resolved root (`security.gitcmd.run_git`: SEC-093's arguments and environment), which
applies the `.gitignore` files, `.git/info/exclude` and the user's global excludes, limited to
the root. A nested repository git lists as a folder (`sub/`) is walked as below, as its own work
tree. When `git` is absent, exits non-zero or times out (`GIT_TIMEOUT_S`), the folder is walked
by the in-house matcher (`ingest.ignore`), which reads the `.gitignore` files from the work-tree
top down and `.git/info/exclude` but not the global excludes, and a notice (`GIT_FALLBACK_CODE`)
says so. A folder outside a work tree reads no `.gitignore`. Known differences of the in-house
walk: a tracked file that a `.gitignore` names is not listed (git lists it), and git's
`safe.directory` and file-system-boundary rules are not applied.

**Links** (ING-013). Symbolic links and Windows junctions are not followed unless the root's
`follow_symlinks` is true; each one met is counted in `links_skipped`. With `follow_symlinks` a
directory already walked (by `st_dev`, `st_ino`) is not walked again: a link to an ancestor is
cut there, and so is a second link to one folder; each cut is counted in `links_skipped`, as is
a followed link that leads nowhere (broken, or a loop the system reports). Links are never
resolved with `Path.resolve`, which raises `RuntimeError` for a loop on Python 3.12.

**Names** that are not valid Unicode are skipped (`undecodable_name`) with a warning
`ING_NAME_UNDECODABLE`, a folder not descended into (ING-013). Two raw names with one
identifier keep the first in sorted order and warn `ING_CASE_COLLISION` (ING-019). A file
reached by several roots, or by one root through several paths, is one file owned by the first
declared root (`roots.claim`, ING-012), its tags merged.

**Format and size.** A file over `ingest.limits.max_file_bytes` is skipped `too_large` and not
read (ING-020); otherwise its first `TEXT_SNIFF_BYTES` are read and `sniff.detect_format`
decides (ING-021 to ING-023). A format with no installed parser (the registry, or an extra's
entry point) is skipped `unsupported_format` with the file's extension, or `needs_ocr_extra` for
an image (ING-022). At most `SKIP_LIST_MAX` skipped files are listed; `skipped_total` counts all.

**Long paths.** On Windows the walk uses the extended-length form (`\\\\?\\`), so a path over
260 characters is found; `FoundFile.abs_path` keeps that form only for a path too long to open
without it (`plain_path` gives the form for display).

**Error classes.** Root: any `OSError` while resolving, reading or listing it makes the root
unavailable. A subfolder that cannot be listed, or whose `.gitignore` or `.retrellysignore`
cannot be read, and a file whose `stat` or head read fails with an `OSError` other than "gone"
(`FileNotFoundError`, `NotADirectoryError`), are listed in `unreadable` (`ING_FILE_UNREADABLE`
for the caller, retryable): the sources under them are kept, never removed. A file or folder
gone since its listing is simply not found. `git`: `FileNotFoundError` and other `OSError` at
start, a non-zero exit and `subprocess.TimeoutExpired` fall back with a notice; the
`ValueError` of a hooks directory that holds anything propagates (SEC-093's invariant is
broken). Any other exception propagates.
"""

from __future__ import annotations

import importlib.metadata
import os
import stat
import subprocess
import sys
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from retrellysrag.ingest import parsers
from retrellysrag.ingest.formats import IngestSettings
from retrellysrag.ingest.ignore import DEFAULT_EXCLUDES, CaseRule, IgnoreRules, IgnoreStack
from retrellysrag.ingest.roots import (
    COLLISION_CODE,
    UNDECODABLE_CODE,
    Root,
    assign_uris,
    canonical_uri,
    claim,
)
from retrellysrag.ingest.sniff import (
    TEXT_SNIFF_BYTES,
    SkipReason,
    detect_format,
    extension_of,
)
from retrellysrag.model.errors import MAX_MESSAGE_CHARS, lookup
from retrellysrag.model.notices import Notice
from retrellysrag.security.gitcmd import git_available, run_git

__all__ = [
    "GIT_FALLBACK_CODE",
    "GIT_TIMEOUT_S",
    "SKIP_LIST_MAX",
    "Discovery",
    "FoundFile",
    "Skipped",
    "SkipReason",
    "Unreadable",
    "discover",
    "plain_path",
]

SKIP_LIST_MAX = 1000  # ING-022 [CAL]
GIT_TIMEOUT_S = 60.0  # [CAL] one `git ls-files` call
MAX_FILE_BYTES_DEFAULT = 100 * 1024 * 1024  # ING-020 [CAL]
# The notice of ING-015's fallback (ING-352, CH-103).
GIT_FALLBACK_CODE = "ING_GIT_FALLBACK"
_RULE_FILES = (".gitignore", ".retrellysignore")
_EXTENDED = "\\\\?\\"
_WINDOWS_PLAIN_MAX = 247  # longer paths are opened in the extended-length form


@dataclass(frozen=True)
class FoundFile:
    """One file to ingest: owned by `root` (ING-012) at `rel_path` (raw, `/` between segments;
    a file root's base name), with its identity, its path as discovery reached it, its size and
    `mtime_ns` from that `stat`, its confirmed format, and the tags of every root that found it
    (in declared order)."""

    root: str
    rel_path: str
    canonical_uri: str
    abs_path: Path
    size: int
    mtime_ns: int
    format_id: str
    tags: tuple[str, ...] = ()


@dataclass(frozen=True)
class Skipped:
    """A file skipped with a reason (ING-022). `path` is its canonical URI; for a name that is
    not valid Unicode, `folder:<root>:` and the escaped path (ING-013). `detail` is the file's
    extension for `unsupported_format`."""

    path: str
    reason: SkipReason
    detail: str | None = None


@dataclass(frozen=True)
class Unreadable:
    """A file or folder that exists but could not be read now: its sources are kept and the
    caller records `ING_FILE_UNREADABLE` (retryable). For a folder, `canonical_uri` is the
    prefix of every source under it (`<uri>/`). `error` is the `OSError` class name."""

    root: str
    rel_path: str
    canonical_uri: str
    is_dir: bool
    error: str


@dataclass(frozen=True)
class Discovery:
    files: tuple[FoundFile, ...]
    skipped: tuple[Skipped, ...]
    skipped_total: int
    unavailable_roots: tuple[str, ...]
    links_skipped: int
    warnings: tuple[Notice, ...]
    unreadable: tuple[Unreadable, ...] = ()


# --- paths and identity -------------------------------------------------------------------------


def _fs(path: str) -> str:
    """`path` absolute, and on Windows in the extended-length form, so a long path opens."""
    absolute = os.path.abspath(path)
    if sys.platform != "win32" or absolute.startswith(_EXTENDED):
        return absolute
    if absolute.startswith("\\\\"):
        return _EXTENDED + "UNC\\" + absolute[2:]
    return _EXTENDED + absolute


def plain_path(path: str | os.PathLike[str]) -> str:
    """`path` without the Windows extended-length prefix (for display and origin records)."""
    text = os.fspath(path)
    if text.startswith(_EXTENDED + "UNC\\"):
        return "\\\\" + text[len(_EXTENDED) + 4 :]
    if text.startswith(_EXTENDED):
        return text[len(_EXTENDED) :]
    return text


def _openable(fs_path: str) -> Path:
    plain = plain_path(fs_path)
    return Path(fs_path if len(plain) > _WINDOWS_PLAIN_MAX else plain)


def _key(info: os.stat_result, path: str) -> tuple[object, ...]:
    """File identity (ING-012): `(st_dev, st_ino)`, or the resolved path where `st_ino` is 0."""
    if info.st_ino == 0:
        return ("path", os.path.normcase(plain_path(os.path.realpath(path))))
    return ("id", info.st_dev, info.st_ino)


def _identity(path: str) -> tuple[object, ...]:
    """The identity of the file at `path`, links followed. Raises `OSError`."""
    return _key(os.stat(path), path)


def _is_link(entry: os.DirEntry[str]) -> bool:
    return entry.is_symlink() or entry.is_junction()


def _encodes(text: str) -> bool:
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _escaped(text: str) -> str:
    return text.encode("utf-8", "backslashreplace").decode("utf-8")


def _join(rel_dir: str, name: str) -> str:
    return f"{rel_dir}/{name}" if rel_dir else name


def _available_formats() -> frozenset[str]:
    """The formats that have a parser: the registry's base parsers, and the formats an
    installed extra serves (an entry point of `parsers.ENTRY_POINT_GROUP` named by its format,
    not loaded here). An entry-point table that cannot be read gives no extra (U6-R1)."""
    available = set(parsers.registry())
    try:
        available.update(
            ep.name for ep in importlib.metadata.entry_points(group=parsers.ENTRY_POINT_GROUP)
        )
    except Exception:  # a malformed `entry_points.txt` of any installed package
        pass
    return frozenset(available)


# --- ignore rules ------------------------------------------------------------------------------


class _RulesUnreadable(Exception):
    def __init__(self, error: OSError) -> None:
        super().__init__(type(error).__name__)
        self.error = error


def _read_rules(path: str) -> str | None:
    """The text of a rule file, or None when there is none. Raises `_RulesUnreadable` when one
    is there but cannot be read: its folder is then not walked, so nothing it excludes leaks."""
    try:
        if not stat.S_ISREG(os.stat(path).st_mode):
            return None
        with open(path, "rb") as stream:
            return stream.read().decode("utf-8", "replace")
    except (FileNotFoundError, NotADirectoryError):
        return None
    except OSError as exc:
        raise _RulesUnreadable(exc) from exc


@dataclass(frozen=True)
class _GitRules:
    """The ignore rules of one work tree: `stack` holds `.git/info/exclude` and the
    `.gitignore` files read so far, matched against paths relative to the work-tree top, which
    is the root's folder `anchor` (`""` for the root itself) prefixed by `prefix`."""

    stack: IgnoreStack
    anchor: str
    prefix: str

    def path(self, rel: str) -> str:
        inner = rel[len(self.anchor) :].lstrip("/") if self.anchor else rel
        return _join(self.prefix, inner) if self.prefix else inner


def _git_dir(top: str) -> str | None:
    """The git directory of the work tree at `top` (`.git`, or the one a `.git` file names),
    or None when `top` holds no `.git`."""
    dot = os.path.join(top, ".git")
    try:
        info = os.stat(dot)
    except OSError:
        return None
    if stat.S_ISDIR(info.st_mode):
        return dot
    try:
        with open(dot, encoding="utf-8", errors="replace") as stream:
            line = stream.readline().strip()
    except OSError:
        return None
    if not line.startswith("gitdir:"):
        return None
    return os.path.join(top, line.removeprefix("gitdir:").strip())


def _info_exclude(git_dir: str) -> list[str]:
    """The `info/exclude` files of a git directory: its own, and its common directory's for a
    linked work tree."""
    found = [os.path.join(git_dir, "info", "exclude")]
    try:
        with open(os.path.join(git_dir, "commondir"), encoding="utf-8") as stream:
            common = stream.readline().strip()
    except OSError:
        return found
    if common:
        found.append(os.path.join(git_dir, common, "info", "exclude"))
    return found


def _work_tree_top(real_root: str) -> str | None:
    """The nearest folder at or above the resolved root that holds `.git`."""
    current = real_root
    while True:
        if os.path.lexists(os.path.join(current, ".git")):
            return current
        parent = os.path.dirname(current)
        if parent == current:
            return None
        current = parent


def _new_git_rules(top: str, case_rule: CaseRule) -> IgnoreStack:
    stack = IgnoreStack()
    git_dir = _git_dir(top)
    if git_dir is not None:
        for path in _info_exclude(git_dir):
            text = _read_rules(path)
            if text is not None:
                stack = stack.push(IgnoreRules.parse(text, case_rule=case_rule))
    return stack


# --- the walk ----------------------------------------------------------------------------------


@dataclass
class _Candidate:
    rel: str
    fs_path: str
    info: os.stat_result


@dataclass
class _RootWalk:
    """The state of one root's walk."""

    root: Root
    rule: CaseRule
    defaults: IgnoreStack
    exclude: IgnoreStack
    include: IgnoreStack | None
    never: frozenset[tuple[object, ...]]
    candidates: list[_Candidate] = field(default_factory=list)
    skipped: list[Skipped] = field(default_factory=list)
    unreadable: list[Unreadable] = field(default_factory=list)
    warnings: list[Notice] = field(default_factory=list)
    visited: set[tuple[object, ...]] = field(default_factory=set)
    links: int = 0

    # -- filters --

    def excluded(self, rel: str, is_dir: bool, git: _GitRules | None, local: IgnoreStack) -> bool:
        if self.defaults.ignored(rel, is_dir=is_dir) or self.exclude.ignored(rel, is_dir=is_dir):
            return True
        if git is not None and git.stack.ignored(git.path(rel), is_dir=is_dir):
            return True
        return local.ignored(rel, is_dir=is_dir)

    def chosen(self, rel: str) -> bool:
        return self.include is None or self.include.ignored(rel, is_dir=False)

    def inside_never(self, fs_path: str) -> bool:
        """Whether `fs_path`, resolved, is one of `never_walk` or lies inside one."""
        if not self.never:
            return False
        try:
            current = os.path.realpath(fs_path, strict=True)
        except OSError:
            return False
        while True:
            try:
                if _identity(current) in self.never:
                    return True
            except OSError:
                pass
            parent = os.path.dirname(current)
            if parent == current:
                return False
            current = parent

    # -- records --

    def uri(self, rel: str) -> str:
        return canonical_uri(self.root, rel, self.rule)

    def note_unreadable(self, rel: str, is_dir: bool, error: OSError) -> None:
        self.unreadable.append(
            Unreadable(self.root.name, rel, self.uri(rel), is_dir, type(error).__name__)
        )

    def note_undecodable(self, rel: str) -> None:
        escaped = _escaped(rel)
        self.skipped.append(
            Skipped(f"folder:{self.root.name}:{escaped}", SkipReason.UNDECODABLE_NAME)
        )
        self.warnings.append(
            _notice(
                UNDECODABLE_CODE,
                f"Root {self.root.name}, path {escaped}.",
                f"{self.root.name}:{escaped}",
            )
        )

    # -- the in-house walk --

    def walk(
        self, fs_dir: str, rel_dir: str, git: _GitRules | None, local: IgnoreStack, top: bool
    ) -> None:
        """Walk one folder. Raises `OSError` only for the root's own folder (`top`)."""
        try:
            key = _identity(fs_dir)
        except (FileNotFoundError, NotADirectoryError):
            if top:
                raise
            return
        except OSError as exc:
            if top:
                raise
            self.note_unreadable(rel_dir, True, exc)
            return
        if key in self.never:
            return
        if key in self.visited:
            self.links += 1  # a loop, or a second way into one folder: cut and counted
            return
        self.visited.add(key)
        try:
            with os.scandir(fs_dir) as listing:
                entries = sorted(listing, key=lambda e: e.name)
        except (FileNotFoundError, NotADirectoryError):
            if top:
                raise
            return
        except OSError as exc:
            if top:
                raise
            self.note_unreadable(rel_dir, True, exc)
            return
        try:
            git, local = self.folder_rules(fs_dir, rel_dir, git, local, entries)
        except _RulesUnreadable as exc:
            if top:
                raise exc.error from None
            self.note_unreadable(rel_dir, True, exc.error)
            return
        for entry in entries:
            self.visit(entry, _join(rel_dir, entry.name), git, local)

    def folder_rules(
        self,
        fs_dir: str,
        rel_dir: str,
        git: _GitRules | None,
        local: IgnoreStack,
        entries: list[os.DirEntry[str]],
    ) -> tuple[_GitRules | None, IgnoreStack]:
        """The rules in force below this folder: a nested work tree starts its own git rules;
        its `.gitignore` and `.retrellysignore` are pushed."""
        names = {e.name for e in entries}
        if ".git" in names and rel_dir:  # a nested work tree (the root's own is set up first)
            git = _GitRules(_new_git_rules(fs_dir, self.rule), rel_dir, "")
        if git is not None and ".gitignore" in names:
            text = _read_rules(os.path.join(fs_dir, ".gitignore"))
            if text is not None:
                base = git.path(rel_dir) if rel_dir != git.anchor else git.prefix
                rules = IgnoreRules.parse(text, base=base, case_rule=self.rule)
                git = _GitRules(git.stack.push(rules), git.anchor, git.prefix)
        if ".retrellysignore" in names:
            text = _read_rules(os.path.join(fs_dir, ".retrellysignore"))
            if text is not None:
                local = local.push(IgnoreRules.parse(text, base=rel_dir, case_rule=self.rule))
        return git, local

    def visit(
        self, entry: os.DirEntry[str], rel: str, git: _GitRules | None, local: IgnoreStack
    ) -> None:
        link = _is_link(entry)
        try:
            is_dir = entry.is_dir()
        except OSError:
            is_dir = False
        if self.excluded(rel, is_dir, git, local):
            return
        if link and not self.root.follow_symlinks:
            self.links += 1
            return
        if not _encodes(entry.name):
            self.note_undecodable(rel)
            return
        if link and self.inside_never(entry.path):
            return
        if is_dir:
            if self.root.recursive:
                self.walk(entry.path, rel, git, local, top=False)
            return
        self.file(entry.path, rel, link)

    def file(self, fs_path: str, rel: str, link: bool) -> None:
        if not self.chosen(rel):
            return
        try:
            info = os.stat(fs_path)
        except (FileNotFoundError, NotADirectoryError):
            if link:
                self.links += 1  # a followed link that leads nowhere
            return
        except OSError as exc:
            if link:  # a loop the system reports, or a target it will not show
                self.links += 1
                return
            self.note_unreadable(rel, False, exc)
            return
        if not stat.S_ISREG(info.st_mode):
            return
        self.candidates.append(_Candidate(rel, fs_path, info))

    # -- the git listing --

    def listed(self, fs_root: str, names: list[str], local0: IgnoreStack) -> None:
        """Take the paths `git ls-files` listed (relative to the root), then apply the filters
        git does not know: the default excludes, the root's patterns, `.retrellysignore`, the
        never-walk folders and links."""
        rules: dict[str, IgnoreStack | None] = {"": local0}
        never_dir: dict[str, bool] = {"": False}

        def local_for(rel_dir: str) -> IgnoreStack | None:
            if rel_dir in rules:
                return rules[rel_dir]
            parent = local_for(rel_dir.rpartition("/")[0])
            if parent is None:
                rules[rel_dir] = None
                return None
            fs_dir = os.path.join(fs_root, *rel_dir.split("/"))
            try:
                text = _read_rules(os.path.join(fs_dir, ".retrellysignore"))
            except _RulesUnreadable as exc:
                self.note_unreadable(rel_dir, True, exc.error)
                rules[rel_dir] = None
                return None
            stack = parent
            if text is not None:
                stack = parent.push(IgnoreRules.parse(text, base=rel_dir, case_rule=self.rule))
            rules[rel_dir] = stack
            return stack

        def in_never(rel_dir: str) -> bool:
            if rel_dir not in never_dir:
                fs_dir = os.path.join(fs_root, *rel_dir.split("/"))
                try:
                    here = _identity(fs_dir) in self.never
                except OSError:
                    here = False
                never_dir[rel_dir] = here or in_never(rel_dir.rpartition("/")[0])
            return never_dir[rel_dir]

        for raw in sorted(set(names)):
            is_dir = raw.endswith("/")
            rel = raw.rstrip("/")
            if not rel or (not self.root.recursive and "/" in rel):
                continue
            rel_dir = rel.rpartition("/")[0]
            if self.never and in_never(rel_dir):
                continue
            local = local_for(rel_dir)
            if local is None:
                continue
            fs_path = os.path.join(fs_root, *rel.split("/"))
            if any(not _encodes(seg) for seg in rel.split("/")):
                self.note_undecodable(rel)
                continue
            try:
                info = os.lstat(fs_path)
            except (FileNotFoundError, NotADirectoryError):
                continue  # in the index, gone from the work tree
            except OSError as exc:
                self.note_unreadable(rel, is_dir, exc)
                continue
            link = stat.S_ISLNK(info.st_mode) or getattr(info, "st_reparse_tag", 0) == _JUNCTION
            if link or is_dir:
                try:
                    is_dir = stat.S_ISDIR(os.stat(fs_path).st_mode)
                except OSError:
                    is_dir = False
            if self.excluded(rel, is_dir, None, local):
                continue
            if link and not self.root.follow_symlinks:
                self.links += 1
                continue
            if link and self.inside_never(fs_path):
                continue
            if is_dir:
                # A nested work tree git lists as a folder, or a followed link to a folder: the
                # in-house walk, which starts a nested work tree's own rules where `.git` is.
                if self.root.recursive:
                    self.walk(fs_path, rel, None, local, top=False)
                continue
            self.file(fs_path, rel, link)


_JUNCTION = 0xA0000003  # IO_REPARSE_TAG_MOUNT_POINT


def _notice(code: str, detail: str, key: str) -> Notice:
    base = lookup(code).message
    return Notice(code, f"{base} {detail}"[:MAX_MESSAGE_CHARS], key_extra=key)


# --- git ---------------------------------------------------------------------------------------


def _git_listing(fs_root: str, hooks_dir: Path) -> tuple[list[str] | None, str | None]:
    """The paths `git ls-files` lists under the root, or None and the reason git could not be
    used. The `ValueError` of a hooks directory that holds anything propagates."""
    if not git_available():
        return None, "git is not on PATH"
    try:
        result = run_git(
            ["ls-files", "--cached", "--others", "--exclude-standard", "-z", "--", "."],
            cwd=Path(plain_path(fs_root)),  # a process starts in a plain path on Windows
            hooks_dir=hooks_dir,
            timeout_s=GIT_TIMEOUT_S,
        )
    except subprocess.TimeoutExpired:
        return None, "git timed out"
    except OSError as exc:  # git vanished from PATH, or could not start
        return None, f"git could not start ({type(exc).__name__})"
    if result.returncode != 0:
        return None, f"git exited with status {result.returncode}"
    return [os.fsdecode(raw) for raw in result.stdout.split(b"\0") if raw], None


# --- discover ----------------------------------------------------------------------------------


def _stack(patterns: Sequence[str], rule: CaseRule) -> IgnoreStack:
    return IgnoreStack().push(IgnoreRules.parse("\n".join(patterns), case_rule=rule))


def _never_keys(never_walk: Collection[Path]) -> frozenset[tuple[object, ...]]:
    keys: set[tuple[object, ...]] = set()
    for path in never_walk:
        try:
            keys.add(_identity(_fs(os.fspath(path))))
        except OSError:
            continue  # not there: nothing to keep out
    return frozenset(keys)


def _walk_folder(walk: _RootWalk, hooks_dir: Path, notices: list[Notice]) -> None:
    """Fill `walk` from a folder root. Raises `OSError` when the root is unavailable."""
    fs_root = _fs(os.fspath(walk.root.path))
    real = os.path.realpath(fs_root, strict=True)
    if not stat.S_ISDIR(os.stat(real).st_mode):
        raise NotADirectoryError(f"the root {walk.root.name} is not a folder")
    if walk.inside_never(real):
        return
    top = _work_tree_top(real)
    git: _GitRules | None = None
    if top is not None:
        prefix = os.path.relpath(real, top).replace(os.sep, "/")
        prefix = "" if prefix == "." else prefix
        listing, reason = _git_listing(real, hooks_dir)
        if listing is not None:
            local = IgnoreStack()
            text = _read_rules(os.path.join(fs_root, ".retrellysignore"))
            if text is not None:
                local = local.push(IgnoreRules.parse(text, case_rule=walk.rule))
            walk.visited.add(_identity(fs_root))
            walk.listed(fs_root, listing, local)
            return
        notices.append(
            Notice(
                GIT_FALLBACK_CODE,
                (
                    f"Root {walk.root.name} lies in a git working tree and {reason}: it was "
                    "read with its .gitignore files and .git/info/exclude, without the global "
                    "excludes."
                )[:MAX_MESSAGE_CHARS],
                key_extra=walk.root.name,
            )
        )
        stack = _new_git_rules(top, walk.rule)
        # The .gitignore files above the root, from the work-tree top down.
        current, parts = top, prefix.split("/") if prefix else []
        for depth in range(len(parts)):
            text = _read_rules(os.path.join(current, ".gitignore"))
            if text is not None:
                base = "/".join(parts[:depth])
                stack = stack.push(IgnoreRules.parse(text, base=base, case_rule=walk.rule))
            current = os.path.join(current, parts[depth])
        git = _GitRules(stack, "", prefix)
    walk.walk(fs_root, "", git, IgnoreStack(), top=True)


def _file_root(walk: _RootWalk) -> None:
    """Fill `walk` from a file root. Raises `OSError` when the file is gone or not a file."""
    fs_path = _fs(os.fspath(walk.root.path))
    os.path.realpath(fs_path, strict=True)
    info = os.stat(fs_path)
    if not stat.S_ISREG(info.st_mode):
        raise IsADirectoryError(f"the root {walk.root.name} is not a file")
    if walk.inside_never(fs_path):
        return
    walk.candidates.append(_Candidate(os.path.basename(plain_path(fs_path)), fs_path, info))


def discover(
    roots: Sequence[Root],
    case_rules: Mapping[str, CaseRule],
    settings: IngestSettings,
    *,
    hooks_dir: Path,
    never_walk: Collection[Path],
) -> Discovery:
    """The files of `roots` (in declared order), each once, with the skipped files, the
    unavailable roots, the links not followed, the unreadable files and folders and the
    warnings (module docstring). Opens no transaction: `case_rules` comes from
    `roots.settle_case_rules`; `never_walk` holds the data home and every corpus directory."""
    max_bytes = _int(settings.get("ingest.limits.max_file_bytes"), MAX_FILE_BYTES_DEFAULT)
    unknown_text = settings.get("ingest.unknown_text_as_plaintext", True) is not False
    defaults = settings.get("ingest.ignore.default_excludes", list(DEFAULT_EXCLUDES))
    default_patterns = [str(p) for p in defaults] if isinstance(defaults, list) else []
    never = _never_keys(never_walk)
    available = _available_formats()

    unavailable: list[str] = []
    notices: list[Notice] = []
    walks: list[_RootWalk] = []
    for root in roots:
        rule: CaseRule = case_rules.get(root.name, "exact")
        explicit = root.kind == "file"  # bypasses every ignore rule: `_file_root` filters nothing
        walk = _RootWalk(
            root=root,
            rule=rule,
            defaults=_stack(default_patterns, rule),
            exclude=_stack(root.exclude, rule),
            include=_stack(root.include, rule) if root.include else None,
            never=never,
        )
        if root.kind == "folder" and root.name not in case_rules:
            unavailable.append(root.name)
            continue
        try:
            if explicit:
                _file_root(walk)
            else:
                _walk_folder(walk, hooks_dir, notices)
        except _RulesUnreadable:
            unavailable.append(root.name)
            continue
        except OSError:
            unavailable.append(root.name)
            continue
        walks.append(walk)

    # Identity (ING-011, ING-019) and ownership (ING-012).
    by_path: dict[tuple[str, str], tuple[_RootWalk, _Candidate, str]] = {}
    found: dict[str, list[Path]] = {}
    warnings: list[Notice] = []
    skipped: list[Skipped] = []
    unreadable: list[Unreadable] = []
    links = 0
    for walk in walks:
        warnings.extend(walk.warnings)
        skipped.extend(walk.skipped)
        unreadable.extend(walk.unreadable)
        links += walk.links
        if walk.root.kind == "file":
            uris = {c.rel: f"file:{walk.root.name}" for c in walk.candidates}
        else:
            assignment = assign_uris(walk.root, [c.rel for c in walk.candidates], walk.rule)
            uris = dict(assignment.uris)
            for collision in assignment.collisions:
                detail = (
                    f"Root {collision.root}: kept {collision.kept}, skipped {collision.skipped}."
                )
                warnings.append(
                    _notice(COLLISION_CODE, detail, f"{collision.root}:{collision.skipped}")
                )
        paths: list[Path] = []
        for candidate in walk.candidates:
            uri = uris.get(candidate.rel)
            if uri is None:
                continue
            path = Path(candidate.fs_path)
            by_path[(walk.root.name, os.fspath(path))] = (walk, candidate, uri)
            paths.append(path)
        found[walk.root.name] = paths
    claims = claim([w.root for w in walks], found)
    for gone in claims.unreadable:
        held = by_path.get((gone.root, os.fspath(gone.path)))
        if held is not None:
            walk, candidate, uri = held
            unreadable.append(Unreadable(gone.root, candidate.rel, uri, False, gone.error))

    files: list[FoundFile] = []
    for held_claim in claims.claims:
        walk, candidate, uri = by_path[(held_claim.owner.name, os.fspath(held_claim.path))]
        outcome = _classify(candidate, max_bytes, unknown_text, available)
        if isinstance(outcome, OSError):
            unreadable.append(
                Unreadable(walk.root.name, candidate.rel, uri, False, type(outcome).__name__)
            )
        elif outcome is None:
            continue  # gone since the walk
        elif isinstance(outcome, Skipped):
            skipped.append(Skipped(uri, outcome.reason, outcome.detail))
        else:
            files.append(
                FoundFile(
                    root=walk.root.name,
                    rel_path=candidate.rel,
                    canonical_uri=uri,
                    abs_path=_openable(candidate.fs_path),
                    size=candidate.info.st_size,
                    mtime_ns=candidate.info.st_mtime_ns,
                    format_id=outcome,
                    tags=held_claim.tags,
                )
            )
    order = {root.name: i for i, root in enumerate(roots)}
    files.sort(key=lambda f: (order[f.root], f.rel_path))
    return Discovery(
        files=tuple(files),
        skipped=tuple(skipped[:SKIP_LIST_MAX]),
        skipped_total=len(skipped),
        unavailable_roots=tuple(unavailable),
        links_skipped=links,
        warnings=tuple(notices + warnings),
        unreadable=tuple(unreadable),
    )


def _int(value: object, default: int) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else default


def _classify(
    candidate: _Candidate, max_bytes: int, unknown_text: bool, available: frozenset[str]
) -> str | Skipped | OSError | None:
    """A file's format, the skip it gets, the `OSError` that kept it from being read, or None
    when it is gone."""
    if candidate.info.st_size > max_bytes:
        return Skipped("", SkipReason.TOO_LARGE)
    try:
        with open(candidate.fs_path, "rb") as stream:
            head = stream.read(TEXT_SNIFF_BYTES)
        detected = detect_format(candidate.fs_path, head, unknown_text_as_plaintext=unknown_text)
    except (FileNotFoundError, NotADirectoryError):
        return None
    except OSError as exc:
        return exc
    if isinstance(detected, SkipReason):
        if detected == SkipReason.UNSUPPORTED_FORMAT:
            return Skipped("", detected, extension_of(candidate.rel) or None)
        return Skipped("", detected)
    if detected in available:
        return detected
    if detected == "image":
        return Skipped("", SkipReason.NEEDS_OCR_EXTRA)
    return Skipped("", SkipReason.UNSUPPORTED_FORMAT, extension_of(candidate.rel) or None)
