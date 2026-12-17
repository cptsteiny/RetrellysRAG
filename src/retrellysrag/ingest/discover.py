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

**Git** (ING-015). A folder is in a work tree when it or an ancestor holds `.git`. On Windows
git's listing is never used: Git for Windows lists a repository with no warning when an ACL
denies one of its folders (CH-109), so the in-house matcher (`ingest.ignore`) reads every
work-tree folder there (below). On macOS and Linux, with `git` on `PATH`, the files are listed
by `git ls-files --cached --others --exclude-standard -z -- .` run in the resolved root
(`security.gitcmd.run_git`: SEC-093's arguments and environment), which applies the
`.gitignore` files, `.git/info/exclude` and the user's global excludes, limited to the root.
Each listed path's folders are checked from the root down before anything in them is read: a
folder the default excludes, the root's `exclude` or a `.retrellysignore` excludes, one of
`never_walk`, a link or junction not followed, and a folder whose `.retrellysignore` cannot be
read close everything under them (ING-010, ING-017; U11-F11). git itself still enumerates such
folders: SEC-093's argument list has no way to prune them (literal pathspecs only), so a data
home or `node_modules` that the repository does not ignore costs git's listing time at each
sync. A nested repository (an untracked one git lists as `sub/`, or a submodule it lists as
`sub`) is listed by its own `git ls-files` call in its folder, so the global excludes apply
there too (U11-F6, U11-F7).

One set of filters decides what is excluded, whichever way a repository is listed (U11-R1).
On macOS and Linux git's listing is used only when it agrees with the in-house walk, so the
folder (the root, or the nested repository) is walked in-house instead, with a notice
(`GIT_FALLBACK_CODE`) giving the reason, when:

- `git` is absent, cannot start, times out (`GIT_TIMEOUT_S`), or its `ls-files` exits non-zero
  (a repository git refuses, `safe.directory`, exits 128);
- git writes to its standard error while listing. It warns, in the user's language, and still
  exits 0, for a folder it cannot open and for a `.gitignore` it cannot read; it then lists
  nothing under that folder, or applies none of that file's rules. The in-house walk lists the
  tree as it is when it looks: a folder it cannot list, or whose rule files it cannot read, is
  `unreadable` and nothing under it is taken (U11-F3, U11-R1, U11-R2);
- the repository's `core.ignorecase` differs from the root's case rule. It is read by
  `git config --get` after `ls-files` exited 0 with nothing on its standard error (unset is
  false, git's default); a repository git refuses reads no repository configuration, so it is
  read only once git has accepted the repository (U11-S2). `git config --get` exiting other
  than 0 or 1 ("not set"), timing out or failing to start is a fallback as git being unusable.
  The root's rule governs: ING-018 makes it the rule of `.gitignore` matching, ING-019 the rule
  of identity, and it is the only rule the walk without git can know.

**The in-house walk** reads the `.gitignore` files from the work-tree top down and
`.git/info/exclude` (with a linked work tree's common one). Wherever it reads a repository
while git is usable (on Windows whenever `git` is on `PATH`; on macOS and Linux after the last
two triggers, where `ls-files` exited 0), git is asked two things in that repository's folder,
for the folder read and for each nested work tree the walk enters (U11-S1, CH-109):

1. The tracked files, `git ls-files --cached -z -- .` (the index only: it opens no folder and
   matches no pattern), asked first. git's listing gives every tracked file, also one a
   `.gitignore` names (force-added); the in-house matcher drops it. After the walk each tracked
   path is taken through the listing's filters except the ignore rules: the default excludes,
   the root's `exclude` and `include`, `.retrellysignore`, the never-walk folders, links; then
   format and size as for every file. A tracked path that is gone, that is a folder (a gitlink,
   a link to a folder: the walk handled it), or that lies under a folder the walk found
   unreadable adds nothing; one whose identifier and file the walk gave already adds nothing.
   Nothing the walk found is removed. When this call exits non-zero, times out or cannot
   start, git is unusable in that repository: neither part is used and nothing more is asked.
   When it writes to its standard error its output is not used.
2. The global excludes: the file `git config --get --type=path core.excludesFile` names (a
   relative path read from the work-tree top, as git does), or, with the key unset, git's
   default file, `$XDG_CONFIG_HOME/git/ignore`, or `$HOME/.config/git/ignore` when
   `XDG_CONFIG_HOME` is unset or empty, read from the environment git is given (SEC-093; on
   Windows, with `HOME` unset, Git for Windows' home: `HOMEDRIVE` and `HOMEPATH` when they name
   a folder, else `USERPROFILE`). It is matched from the work-tree top at the lowest
   precedence, below `.git/info/exclude` and the `.gitignore` files. A missing file excludes
   nothing, as with git. A call that exits other than 0 or 1, times out or cannot start, or a
   file that cannot be read, leaves the global excludes out.

With git unusable, neither part is used. The notice names what is missing and why; on Windows,
where git's listing is never used, a sync where git gives both parts has no notice. A folder
root outside any work tree reads no `.gitignore`; on Windows the walk asks git in each
repository it meets inside it, as above. Known differences of the in-house walk without git (or
with a `git` that cannot be used in the repository): a tracked file that a `.gitignore` names
is not listed, the global excludes are not applied, and git's `safe.directory` and
file-system-boundary rules are not applied. In a work tree it skips each `.git` entry, as git
does.

**Links** (ING-013). Symbolic links and Windows junctions are not followed unless the root's
`follow_symlinks` is true; each one met is counted in `links_skipped`. With `follow_symlinks` a
link back to a folder on the current path (a loop) is cut there and counted; a second path into
a folder already walked (two links to one folder) is walked too and not counted, so `claim`
names each file at the first of its paths in sorted order of the raw relative paths (ING-012,
U11-F12). One folder is walked at most `MAX_PATHS_PER_FOLDER` times; a path beyond that is cut
and counted. A followed link that leads nowhere (broken, or a loop the system reports) is
counted. A link is counted once per entry (the folder that holds it and its name), however
many paths reach it (U11-R6). Links are never resolved with `Path.resolve`, which raises
`RuntimeError` for a loop on Python 3.12.

**Names** that are not valid Unicode are skipped (`undecodable_name`) with a warning
`ING_NAME_UNDECODABLE`, a folder not descended into (ING-013). Two raw names with one
identifier keep the first in sorted order and warn `ING_CASE_COLLISION` (ING-019). Each such
entry is counted and warned once, at the first of its paths in sorted order, however many paths
reach its folder (ING-012, U11-R6). A file reached by several roots, or by one root through
several paths, is one file owned by the first declared root (`roots.claim`, ING-012), its tags
merged.

**Format and size.** A file over `ingest.limits.max_file_bytes` is skipped `too_large` and not
read (ING-020). A file in `known` (by canonical URI) whose size and `mtime_ns` equal the stored
ones, and whose stored format was detected by today's rules (`sniff.SNIFF_VERSION`), is not
opened: its stored `format_id` is used (ING-031; CH-104; U11-R4). Otherwise its first
`TEXT_SNIFF_BYTES` are read and `sniff.detect_format` decides (ING-021 to ING-023). A format with
no installed parser (the registry, or an extra's entry point) is skipped `unsupported_format`
with the file's extension, or `needs_ocr_extra` for an image (ING-022); a stored `text` format
found by content alone is `binary` when `ingest.unknown_text_as_plaintext` is false. At most
`SKIP_LIST_MAX` skipped files are listed; `skipped_total` counts all.

**Long paths.** On Windows the walk uses the extended-length form (`\\\\?\\`), so a path over
260 characters is found; `FoundFile.abs_path` keeps that form only for a path too long to open
without it (`plain_path` gives the form for display).

**Error classes.** Root: any `OSError` while resolving, reading or listing it makes the root
unavailable. A subfolder that cannot be listed, or whose `.gitignore` or `.retrellysignore`
cannot be read, and a file whose `stat` (in the walk or in `claim`) or head read fails with an
`OSError` other than "gone" (`FileNotFoundError`, `NotADirectoryError`), are listed in
`unreadable` (`ING_FILE_UNREADABLE` for the caller, retryable): the sources under them are kept,
never removed. A file or folder gone since its listing is simply not found. `git` (macOS and
Linux listing): `FileNotFoundError` and other `OSError` at start, a non-zero exit (of
`ls-files`, or of `config --get` other than 1 for "not set"), `subprocess.TimeoutExpired`,
output on the listing's standard error and a `core.ignorecase` that differs from the root's
case rule fall back with a notice. `git` in an in-house walk: the tracked-files call's `OSError`,
`TimeoutExpired` or non-zero exit make git unusable in that repository (neither part); its
standard-error output drops the tracked files; the excludes call's `OSError`, `TimeoutExpired`
or exit other than 0 or 1, and an `OSError` reading the global excludes file other than "not
there", drop the global excludes; each is named in the notice and the walk's result stands. The
`ValueError` of a hooks directory that holds anything propagates from any call (SEC-093's
invariant is broken). Named pipes and other files that are not regular
are never opened: as candidates, rule files, `.git` files or a git directory's `commondir`
(U11-F13). Any other exception propagates.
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
from types import MappingProxyType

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
    SNIFF_VERSION,
    TEXT_SNIFF_BYTES,
    SkipReason,
    detect_format,
    extension_of,
    format_by_extension,
)
from retrellysrag.model.errors import MAX_MESSAGE_CHARS, lookup
from retrellysrag.model.notices import Notice
from retrellysrag.security.gitcmd import git_available, git_env, run_git

__all__ = [
    "GIT_FALLBACK_CODE",
    "GIT_TIMEOUT_S",
    "MAX_PATHS_PER_FOLDER",
    "SKIP_LIST_MAX",
    "Discovery",
    "FoundFile",
    "KnownFile",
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
MAX_PATHS_PER_FOLDER = 8  # [CAL] the paths one folder is walked by (ING-012, U11-F12)
_POINTER_BYTES = 4096  # the most read of a `.git` file or a `commondir` file
_EXTENDED = "\\\\?\\"
# Windows' rules: git's listing is never used (ING-015, CH-109) and the default global excludes
# file is found as Git for Windows finds it. A module flag, so tests run this branch anywhere.
_WINDOWS = sys.platform == "win32"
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
class KnownFile:
    """What the caller holds of a file found before, by its canonical URI: its size and
    `mtime_ns` then, the `format_id` it was ingested with, and the `sniff.SNIFF_VERSION` that
    format was detected by (ING-031; CH-104; U11-R4)."""

    size: int
    mtime_ns: int
    format_id: str
    sniff_version: int


_NO_KNOWN: Mapping[str, KnownFile] = MappingProxyType({})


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


def _info_is_link(info: os.stat_result) -> bool:
    return stat.S_ISLNK(info.st_mode) or getattr(info, "st_reparse_tag", 0) == _JUNCTION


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


def _read_pointer(path: str) -> str | None:
    """The first line of the small regular file at `path` (a `.git` file, a `commondir`), or
    None when there is none or it is not a regular file: a named pipe is never opened, and at
    most `_POINTER_BYTES` are read (U11-F13)."""
    try:
        if not stat.S_ISREG(os.stat(path).st_mode):
            return None
        with open(path, "rb") as stream:
            data = stream.read(_POINTER_BYTES)
    except OSError:
        return None
    return data.decode("utf-8", "replace").splitlines()[0].strip() if data else ""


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
    line = _read_pointer(dot)
    if line is None or not line.startswith("gitdir:"):
        return None
    return os.path.join(top, line.removeprefix("gitdir:").strip())


def _info_exclude(git_dir: str) -> list[str]:
    """The `info/exclude` files of a git directory: its own, and its common directory's for a
    linked work tree."""
    found = [os.path.join(git_dir, "info", "exclude")]
    common = _read_pointer(os.path.join(git_dir, "commondir"))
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


def _fallback_git_rules(
    top: str, real_root: str, rule: CaseRule, excludes: IgnoreRules | None
) -> _GitRules:
    """The in-house git rules in force at the root: the global `excludes` (if any),
    `.git/info/exclude` and the `.gitignore` files above the root, from the work-tree top
    down."""
    prefix = os.path.relpath(real_root, top).replace(os.sep, "/")
    prefix = "" if prefix == "." else prefix
    stack = _new_git_rules(top, rule, excludes)
    current, parts = top, prefix.split("/") if prefix else []
    for depth in range(len(parts)):
        text = _read_rules(os.path.join(current, ".gitignore"))
        if text is not None:
            base = "/".join(parts[:depth])
            stack = stack.push(IgnoreRules.parse(text, base=base, case_rule=rule))
        current = os.path.join(current, parts[depth])
    return _GitRules(stack, "", prefix)


def _new_git_rules(top: str, case_rule: CaseRule, excludes: IgnoreRules | None) -> IgnoreStack:
    """A work tree's rules before its `.gitignore` files: the global `excludes` at the lowest
    precedence, then `.git/info/exclude` (ING-015, CH-109)."""
    stack = IgnoreStack() if excludes is None else IgnoreStack().push(excludes)
    git_dir = _git_dir(top)
    if git_dir is not None:
        for path in _info_exclude(git_dir):
            text = _read_rules(path)
            if text is not None:
                stack = stack.push(IgnoreRules.parse(text, case_rule=case_rule))
    return stack


# --- the walk ----------------------------------------------------------------------------------


_Key = tuple[object, ...]
# One entry of one folder, whatever path reached it: the folder's identity and the entry's raw
# name (ING-012, U11-R6). A file root's file has none.
_Entry = tuple[_Key | None, str]


@dataclass(frozen=True)
class _Tree:
    """A work-tree folder `fs_dir` (`rel_dir` in the root), the rules of the root in force in
    it (`local`, its own `.retrellysignore` pushed), the identities of the folders from the
    root down to it (`chain`), and what git gave for it when it was read in-house while git
    was usable (`extras`; None when git was not asked)."""

    fs_dir: str
    rel_dir: str
    local: IgnoreStack
    chain: tuple[_Key, ...]
    extras: _Extras | None = None


@dataclass
class _Candidate:
    rel: str
    fs_path: str
    info: os.stat_result
    entry: _Entry | None = None


@dataclass
class _RootWalk:
    """The state of one root's walk. Links counted and names that are not valid Unicode are
    kept by entry (`_Entry`), so an entry reached by several paths is counted and warned once,
    at the first of its paths in sorted order (ING-012, U11-R6)."""

    root: Root
    rule: CaseRule
    defaults: IgnoreStack
    exclude: IgnoreStack
    include: IgnoreStack | None
    never: frozenset[_Key]
    hooks_dir: Path
    candidates: list[_Candidate] = field(default_factory=list)
    unreadable: list[Unreadable] = field(default_factory=list)
    notices: list[Notice] = field(default_factory=list)
    walked: dict[_Key, int] = field(default_factory=dict)
    chain: list[_Key] = field(default_factory=list)
    link_entries: set[_Entry] = field(default_factory=set)
    undecodable: dict[_Entry, str] = field(default_factory=dict)
    # Folders the in-house walk could not list, or whose rule files it could not read, by
    # identity: the tracked files under them add nothing (U11-S1).
    shut: set[_Key] = field(default_factory=set)
    # The nested work trees the in-house walk entered, as `_Tree`s (U11-S1).
    work_trees: list[_Tree] = field(default_factory=list)
    # Whether the in-house walk asks git, in each nested work tree it enters, for the global
    # excludes and the tracked files: git is usable for the folder being read (CH-109).
    ask_git: bool = False

    @property
    def links(self) -> int:
        return len(self.link_entries)

    def parent(self) -> _Key | None:
        """The folder being listed by the in-house walk."""
        return self.chain[-1] if self.chain else None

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

    def note_link(self, parent: _Key | None, rel: str) -> None:
        """A link skipped, cut or leading nowhere: counted once per entry (U11-R6)."""
        self.link_entries.add((parent, rel.rpartition("/")[2]))

    def note_undecodable(self, parent: _Key | None, rel: str) -> None:
        """A name that is not valid Unicode: one skip and one warning per entry, at the first
        of its paths in sorted order (ING-012, U11-R6)."""
        entry = (parent, rel.rpartition("/")[2])
        held = self.undecodable.get(entry)
        if held is None or rel < held:
            self.undecodable[entry] = rel

    def undecodable_records(self) -> tuple[list[Skipped], list[Notice]]:
        skipped: list[Skipped] = []
        warnings: list[Notice] = []
        for rel in self.undecodable.values():
            escaped = _escaped(rel)
            skipped.append(
                Skipped(f"folder:{self.root.name}:{escaped}", SkipReason.UNDECODABLE_NAME)
            )
            warnings.append(
                _notice(
                    UNDECODABLE_CODE,
                    f"Root {self.root.name}, path {escaped}.",
                    f"{self.root.name}:{escaped}",
                )
            )
        return skipped, warnings

    def note_fallback(self, rel: str, reason: str | None, extras: _Extras | None) -> None:
        """The notice of a work-tree folder read in-house: `reason` why git's listing was not
        used (None on Windows, where it never is), and what git gave (`extras`; None when it
        was not asked, git being unusable)."""
        where = f"Root {self.root.name}" if not rel else f"Folder {rel} of root {self.root.name}"
        rules = "its .gitignore files and .git/info/exclude"
        if extras is None or extras.unusable is not None:
            how = f"with {rules}, without the global excludes or the files git tracks"
            if extras is not None and reason is None:
                reason = extras.unusable
            elif extras is not None:
                how += f" ({extras.unusable})"
        else:
            have = ["its .gitignore files", ".git/info/exclude"]
            lack: list[str] = []
            for part, failure in (
                ("the global excludes", extras.excludes_failure),
                ("the files git tracks", extras.tracked_failure),
            ):
                if failure is None:
                    have.append(part)
                else:
                    lack.append(f"{part} ({failure})")
            how = "with " + ", ".join(have[:-1]) + " and " + have[-1]
            if lack:
                how += ", without " + " or ".join(lack)
        lies = "lies in a git working tree" + ("" if reason is None else f" and {reason}")
        self.notices.append(
            Notice(
                GIT_FALLBACK_CODE,
                f"{where} {lies}: it was read {how}."[:MAX_MESSAGE_CHARS],
                key_extra=self.root.name if not rel else f"{self.root.name}:{rel}",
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
        if key in self.chain:
            self.note_link(self.parent(), rel_dir)  # a loop: a way back to a folder on this path
            return
        paths = self.walked.get(key, 0)
        if paths >= MAX_PATHS_PER_FOLDER:
            self.note_link(self.parent(), rel_dir)
            return
        self.walked[key] = paths + 1  # a second path into one folder is walked too (ING-012)
        self.chain.append(key)
        try:
            self.walk_listing(fs_dir, rel_dir, git, local, top)
        finally:
            self.chain.pop()

    def walk_listing(
        self, fs_dir: str, rel_dir: str, git: _GitRules | None, local: IgnoreStack, top: bool
    ) -> None:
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
            self.shut.add(self.chain[-1])
            return
        try:
            git, local = self.folder_rules(fs_dir, rel_dir, git, local, entries)
        except _RulesUnreadable as exc:
            if top:
                raise exc.error from None
            self.note_unreadable(rel_dir, True, exc.error)
            self.shut.add(self.chain[-1])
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
        nested = ".git" in names and bool(rel_dir)
        extras = None
        if nested:  # a nested work tree (the root's own is set up first)
            if self.ask_git:
                real = os.path.realpath(fs_dir)
                extras = _git_extras(real, real, self.hooks_dir, self.rule)
            excludes = None if extras is None else extras.excludes
            git = _GitRules(_new_git_rules(fs_dir, self.rule, excludes), rel_dir, "")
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
        if nested:
            self.work_trees.append(_Tree(fs_dir, rel_dir, local, tuple(self.chain), extras))
        return git, local

    def visit(
        self, entry: os.DirEntry[str], rel: str, git: _GitRules | None, local: IgnoreStack
    ) -> None:
        if git is not None and entry.name == ".git":
            return  # git's own entry, which git never lists
        link = _is_link(entry)
        try:
            is_dir = entry.is_dir()
        except OSError:
            is_dir = False
        if self.excluded(rel, is_dir, git, local):
            return
        if link and not self.root.follow_symlinks:
            self.note_link(self.parent(), rel)
            return
        if not _encodes(entry.name):
            self.note_undecodable(self.parent(), rel)
            return
        if link and self.inside_never(entry.path):
            return
        if is_dir:
            if self.root.recursive:
                self.walk(entry.path, rel, git, local, top=False)
            return
        self.file(entry.path, rel, link, self.parent())

    def file(self, fs_path: str, rel: str, link: bool, parent: _Key | None) -> None:
        """A file entry of the folder `parent` (its identity)."""
        if not self.chosen(rel):
            return
        try:
            info = os.stat(fs_path)
        except (FileNotFoundError, NotADirectoryError):
            if link:
                self.note_link(parent, rel)  # a followed link that leads nowhere
            return
        except OSError as exc:
            if link:  # a loop the system reports, or a target it will not show
                self.note_link(parent, rel)
                return
            self.note_unreadable(rel, False, exc)
            return
        if not stat.S_ISREG(info.st_mode):
            return
        entry = (parent, rel.rpartition("/")[2])
        self.candidates.append(_Candidate(rel, fs_path, info, entry))

    # -- the git listing --

    def git_tree(
        self, fs_dir: str, rel_dir: str, local: IgnoreStack, chain: list[_Key]
    ) -> _Fallback | None:
        """List the work-tree folder `fs_dir` (`rel_dir` in the root; its own rules `local`) by
        `git ls-files`, or return why git's listing is not used: the caller then walks the
        folder in-house, with the fallback notice. `chain` holds the identities of the folders
        from the root down to it."""
        listing = _git_listing(os.path.realpath(fs_dir), self.hooks_dir, self.rule)
        if isinstance(listing, _Fallback):
            return listing
        self.listed(fs_dir, rel_dir, listing, local, chain)
        return None

    def merge_tracked(self, trees: Sequence[_Tree]) -> None:
        """Add to the in-house walk the files git tracks in each work tree of `trees` (the
        folder read in-house, then the nested work trees the walk entered in it), as git gave
        them before the walk (U11-S1, CH-109). The walk drops a tracked file that a
        `.gitignore` names; git's listing gives it. Each tracked path passes the listing's
        filters except the ignore rules (`listed`, `tracked`); a path whose identifier and file
        the walk gave already adds nothing. Nothing the walk found is removed."""
        held = {self.same(c) for c in self.candidates}
        for tree in trees:
            if tree.extras is None or not tree.extras.tracked:
                continue
            before = len(self.candidates)
            paths = tree.extras.tracked
            self.listed(tree.fs_dir, tree.rel_dir, paths, tree.local, [*tree.chain], tracked=True)
            added = [c for c in self.candidates[before:] if self.same(c) not in held]
            del self.candidates[before:]
            self.candidates.extend(added)
            held.update(self.same(c) for c in added)

    def finish(self, rel: str | None, reason: str | None, trees: Sequence[_Tree]) -> None:
        """After an in-house walk: merge the tracked files of `trees`, then write the notices,
        one for the folder `rel` read in place of git's listing when there is a `reason` or git
        could not give all its part, and one for each other work tree where git could not
        (CH-109). On Windows, where git works, there is none."""
        self.merge_tracked(trees)
        head = None if rel is None else next((t for t in trees if t.rel_dir == rel), None)
        if rel is not None:
            extras = None if head is None else head.extras
            if reason is not None or extras is None or not extras.complete:
                self.note_fallback(rel, reason, extras)
        for tree in trees:
            if tree is not head and tree.extras is not None and not tree.extras.complete:
                self.note_fallback(tree.rel_dir, None, tree.extras)

    def same(self, candidate: _Candidate) -> tuple[object, ...]:
        """A candidate's identifier and file identity: two paths of one identifier and one file
        (a decomposed name git prints composed, another letter case) are one (U11-S1)."""
        return (self.uri(candidate.rel), _key(candidate.info, candidate.fs_path))

    def listed(
        self,
        fs_base: str,
        base_rel: str,
        names: Sequence[str],
        base_local: IgnoreStack,
        chain: list[_Key],
        *,
        tracked: bool = False,
    ) -> None:
        """Take the paths `git ls-files` listed in `fs_base` (`base_rel` in the root), then apply
        the filters git does not know: each folder from the base down first (the default
        excludes, the root's patterns, `.retrellysignore`, the never-walk folders, links), then
        each file (U11-F11). `tracked`: the files git tracks, merged with an in-house walk
        (U11-S1): a folder entry (a gitlink, a link to a folder) adds nothing, the walk having
        handled it, and nothing is taken under a folder the walk found unreadable."""
        states: dict[str, tuple[IgnoreStack, _Key] | None] = {base_rel: (base_local, chain[-1])}

        def fs_of(rel: str) -> str:
            inner = rel[len(base_rel) :].lstrip("/") if base_rel else rel
            return os.path.join(fs_base, *inner.split("/")) if inner else fs_base

        def state(rel_dir: str) -> tuple[IgnoreStack, _Key] | None:
            if rel_dir not in states:
                parent = state(rel_dir.rpartition("/")[0])
                above = rel_dir.rpartition("/")[0]
                states[rel_dir] = (
                    None
                    if parent is None
                    else self.enter(
                        fs_of(rel_dir), rel_dir, parent[0], ancestors(above), tracked=tracked
                    )
                )
            return states[rel_dir]

        def ancestors(rel_dir: str) -> list[_Key]:
            keys: list[_Key] = []
            current = rel_dir
            while current != base_rel:
                held = states[current]
                if held is not None:
                    keys.append(held[1])
                current = current.rpartition("/")[0]
            return chain + keys[::-1]

        for raw in sorted(set(names)):
            inner = raw.rstrip("/")
            if not inner or (not self.root.recursive and ("/" in inner or base_rel)):
                continue
            rel = _join(base_rel, inner)
            rel_dir = rel.rpartition("/")[0]
            held = state(rel_dir)
            if held is None:
                continue
            local = held[0]
            fs_path = fs_of(rel)
            try:
                info = os.lstat(fs_path)
            except (FileNotFoundError, NotADirectoryError):
                continue  # in the index, gone from the work tree
            except OSError as exc:
                self.note_unreadable(rel, raw.endswith("/"), exc)
                continue
            link = _info_is_link(info)
            is_dir = stat.S_ISDIR(info.st_mode)  # a submodule is listed with no `/` (U11-F6)
            if link:
                try:
                    is_dir = stat.S_ISDIR(os.stat(fs_path).st_mode)
                except OSError:
                    is_dir = False
            if self.excluded(rel, is_dir, None, local):
                continue
            if link and not self.root.follow_symlinks:
                self.note_link(held[1], rel)
                continue
            if not _encodes(rel.rpartition("/")[2]):
                self.note_undecodable(held[1], rel)
                continue
            if link and self.inside_never(fs_path):
                continue
            if is_dir:
                if tracked:
                    continue
                if self.root.recursive:
                    self.folder_in_listing(fs_path, rel, local, ancestors(rel_dir), link)
                continue
            self.file(fs_path, rel, link, held[1])

    def enter(
        self,
        fs_dir: str,
        rel_dir: str,
        local: IgnoreStack,
        above: list[_Key],
        *,
        tracked: bool = False,
    ) -> tuple[IgnoreStack, _Key] | None:
        """A folder of git's listing, checked before anything in it is read: its rules and its
        identity, or None when nothing under it is taken (U11-F11, U11-F15). `above` holds the
        identities of the folders from the root down to its parent. `tracked`: a folder of the
        tracked files merged with a walk, which takes nothing under a folder that walk found
        unreadable (U11-S1)."""
        if self.excluded(rel_dir, True, None, local):
            return None
        try:
            info = os.lstat(fs_dir)
        except (FileNotFoundError, NotADirectoryError):
            return None
        except OSError as exc:
            self.note_unreadable(rel_dir, True, exc)
            return None
        parent = above[-1] if above else None
        if _info_is_link(info):  # git listed paths under a link or junction
            if not self.root.follow_symlinks:
                self.note_link(parent, rel_dir)
                return None
            if self.inside_never(fs_dir):
                return None
            try:
                key = _identity(fs_dir)
            except OSError:
                self.note_link(parent, rel_dir)  # it leads nowhere
                return None
            if key in above:
                self.note_link(parent, rel_dir)  # a loop, as in the walk
                return None
        else:
            key = _key(info, fs_dir)
        if not _encodes(rel_dir.rpartition("/")[2]):
            self.note_undecodable(parent, rel_dir)
            return None
        if key in self.never:
            return None
        if tracked and key in self.shut:
            return None  # the walk's entry for this folder keeps the sources under it
        try:
            text = _read_rules(os.path.join(fs_dir, ".retrellysignore"))
        except _RulesUnreadable as exc:
            self.note_unreadable(rel_dir, True, exc.error)
            return None
        if text is not None:
            local = local.push(IgnoreRules.parse(text, base=rel_dir, case_rule=self.rule))
        return local, key

    def folder_in_listing(
        self, fs_path: str, rel: str, local: IgnoreStack, chain: list[_Key], link: bool
    ) -> None:
        """A folder git listed as one entry: a followed link to a folder, walked in-house; a
        nested repository, listed by its own `git ls-files` call (U11-F7); another folder
        (a submodule not checked out), walked in-house."""
        saved, self.chain = self.chain, list(chain)
        try:
            if link or not os.path.lexists(os.path.join(fs_path, ".git")):
                self.walk(fs_path, rel, None, local, top=False)
                return
            held = self.enter(fs_path, rel, local, self.chain)
            if held is None:
                return
            own, key = held
            fallback = self.git_tree(fs_path, rel, own, [*self.chain, key])
            if fallback is not None:
                mark = len(self.work_trees)
                asked, self.ask_git = self.ask_git, fallback.tracks
                try:
                    self.walk(fs_path, rel, None, local, top=False)  # records this work tree too
                finally:
                    self.ask_git = asked
                self.finish(rel, fallback.reason, self.work_trees[mark:])
        finally:
            self.chain = saved


_JUNCTION = 0xA0000003  # IO_REPARSE_TAG_MOUNT_POINT


def _notice(code: str, detail: str, key: str) -> Notice:
    base = lookup(code).message
    return Notice(code, f"{base} {detail}"[:MAX_MESSAGE_CHARS], key_extra=key)


# --- git ---------------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Fallback:
    """Why git's listing of a work tree is not used. `tracks`: git ran there (`ls-files` exited
    0), so the in-house walk is merged with the files git tracks (U11-S1)."""

    reason: str
    tracks: bool


def _git_listing(fs_root: str, hooks_dir: Path, rule: CaseRule) -> list[str] | _Fallback:
    """The paths `git ls-files` lists under the folder, or why its listing is not used: git
    cannot be used (absent, cannot start, times out, `ls-files` exits non-zero); it wrote to
    its standard error, as it does for a folder or a rule file it cannot read, so its listing
    may lack files (U11-R1); or its `core.ignorecase` (false when unset, git's default) differs
    from the root's case rule, so its `.gitignore` matching would differ from the in-house
    matcher's (ING-018). `ls-files` runs first and `core.ignorecase` is read only after it
    exited 0 with nothing on its standard error: a repository git refuses (`safe.directory`)
    reads no repository configuration and would seem to have the setting unset (U11-S2). The
    `ValueError` of a hooks directory that holds anything propagates."""
    if not git_available():
        return _Fallback("git is not on PATH", tracks=False)
    cwd = Path(plain_path(fs_root))  # a process starts in a plain path on Windows
    try:
        result = run_git(
            ["ls-files", "--cached", "--others", "--exclude-standard", "-z", "--", "."],
            cwd=cwd,
            hooks_dir=hooks_dir,
            timeout_s=GIT_TIMEOUT_S,
        )
        if result.returncode != 0:
            return _Fallback(f"git exited with status {result.returncode}", tracks=False)
        if result.stderr.strip():
            return _Fallback("git wrote a warning while listing it", tracks=True)
        config = run_git(
            ["config", "--get", "--type=bool", "core.ignorecase"],
            cwd=cwd,
            hooks_dir=hooks_dir,
            timeout_s=GIT_TIMEOUT_S,
        )
    except subprocess.TimeoutExpired:
        return _Fallback("git timed out", tracks=False)
    except OSError as exc:  # git vanished from PATH, or could not start
        return _Fallback(f"git could not start ({type(exc).__name__})", tracks=False)
    if config.returncode not in (0, 1):  # 1: not set
        return _Fallback(f"git exited with status {config.returncode}", tracks=False)
    ignorecase = config.returncode == 0 and config.stdout.strip() == b"true"
    if ignorecase != (rule == "fold"):
        setting = "true" if ignorecase else "false"
        return _Fallback(
            f"git's core.ignorecase ({setting}) differs from the root's case rule ({rule})",
            tracks=True,
        )
    return [os.fsdecode(raw) for raw in result.stdout.split(b"\0") if raw]


@dataclass(frozen=True)
class _Extras:
    """What git gave for one work tree read in-house while git is usable (U11-S1, CH-109):
    the tracked paths (`git ls-files --cached -z`) and the global excludes, each with why it
    could not be had. `unusable`: the tracked-files call exited non-zero, timed out or could
    not start, so git is unusable there and neither is used."""

    tracked: tuple[str, ...] = ()
    tracked_failure: str | None = None
    excludes: IgnoreRules | None = None
    excludes_failure: str | None = None
    unusable: str | None = None

    @property
    def complete(self) -> bool:
        return (self.unusable, self.tracked_failure, self.excludes_failure) == (None, None, None)


def _git_extras(fs_dir: str, top: str, hooks_dir: Path, rule: CaseRule) -> _Extras:
    """Ask git, in the work-tree folder `fs_dir` (its work tree's top is `top`), for the files
    it tracks and then for the global excludes (CH-109). The tracked-files call comes first:
    when it exits non-zero (a repository git refuses exits 128), times out or cannot start,
    git is unusable there and nothing more is asked; when it writes to its standard error, its
    output is not used. The `ValueError` of a hooks directory that holds anything propagates."""
    cwd = Path(plain_path(fs_dir))
    try:
        result = run_git(
            ["ls-files", "--cached", "-z", "--", "."],
            cwd=cwd,
            hooks_dir=hooks_dir,
            timeout_s=GIT_TIMEOUT_S,
        )
    except subprocess.TimeoutExpired:
        return _Extras(unusable="git timed out")
    except OSError as exc:
        return _Extras(unusable=f"git could not start ({type(exc).__name__})")
    if result.returncode != 0:
        return _Extras(unusable=f"git exited with status {result.returncode}")
    tracked: tuple[str, ...] = ()
    tracked_failure = None
    if result.stderr.strip():
        tracked_failure = "git wrote a warning"
    else:
        tracked = tuple(os.fsdecode(raw) for raw in result.stdout.split(b"\0") if raw)
    excludes = _global_excludes(cwd, top, hooks_dir, rule)
    if isinstance(excludes, str):
        return _Extras(tracked, tracked_failure, None, excludes)
    return _Extras(tracked, tracked_failure, excludes)


def _global_excludes(
    cwd: Path, top: str, hooks_dir: Path, rule: CaseRule
) -> IgnoreRules | str | None:
    """The global excludes of the work tree at `top`, matched from its top (ING-015, CH-109):
    the file `git config --get --type=path core.excludesFile` names (a relative path is read
    from the work-tree top, as git does), or with the key unset git's default file. None when
    there is no such file, as git reads none; why they could not be had when the call exits
    other than 0 or 1 ("not set"), times out or cannot start, or the file cannot be read."""
    try:
        result = run_git(
            ["config", "--get", "--type=path", "core.excludesFile"],
            cwd=cwd,
            hooks_dir=hooks_dir,
            timeout_s=GIT_TIMEOUT_S,
        )
    except subprocess.TimeoutExpired:
        return "git timed out"
    except OSError as exc:
        return f"git could not start ({type(exc).__name__})"
    if result.returncode == 1:
        path = _default_excludes_file()
    elif result.returncode != 0:
        return f"git exited with status {result.returncode}"
    else:  # an empty value names the work-tree folder, which is no file: none is read
        path = os.path.join(plain_path(top), os.fsdecode(result.stdout).rstrip("\r\n"))
    if path is None:
        return None
    try:
        text = _read_rules(_fs(path))
    except _RulesUnreadable as exc:
        return f"the global excludes file could not be read ({type(exc.error).__name__})"
    return None if text is None else IgnoreRules.parse(text, case_rule=rule)


def _default_excludes_file() -> str | None:
    """git's global excludes file when `core.excludesFile` is unset: `$XDG_CONFIG_HOME/git/ignore`,
    or `$HOME/.config/git/ignore` when `XDG_CONFIG_HOME` is unset or empty, read from the
    environment git is given (SEC-093). On Windows, with `HOME` unset, Git for Windows takes
    `HOMEDRIVE` and `HOMEPATH` when they name a folder, else `USERPROFILE`. None when there is
    no home."""
    env = git_env(dict(os.environ), windows=_WINDOWS)

    def get(name: str) -> str | None:
        return next((v for k, v in env.items() if (k.upper() if _WINDOWS else k) == name), None)

    xdg = get("XDG_CONFIG_HOME")
    if xdg:
        return f"{xdg}/git/ignore"
    home = get("HOME")
    if home is None and _WINDOWS:
        drive, path = get("HOMEDRIVE"), get("HOMEPATH")
        if drive and path and os.path.isdir(drive + path):
            home = drive + path
        else:
            home = get("USERPROFILE")
    return None if home is None else f"{home}/.config/git/ignore"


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


def _walk_folder(walk: _RootWalk) -> None:
    """Fill `walk` from a folder root. Raises `OSError` when the root is unavailable."""
    fs_root = _fs(os.fspath(walk.root.path))
    real = os.path.realpath(fs_root, strict=True)
    if not stat.S_ISDIR(os.stat(real).st_mode):
        raise NotADirectoryError(f"the root {walk.root.name} is not a folder")
    if walk.inside_never(real):
        return
    top = _work_tree_top(real)
    if top is None:  # a folder outside any work tree; on Windows git helps in each one in it
        walk.ask_git = _WINDOWS and git_available()
        walk.walk(fs_root, "", None, IgnoreStack(), top=True)
        walk.finish(None, None, walk.work_trees)
        return
    local = IgnoreStack()
    text = _read_rules(os.path.join(fs_root, ".retrellysignore"))
    if text is not None:
        local = local.push(IgnoreRules.parse(text, case_rule=walk.rule))
    chain = (_identity(fs_root),)
    reason: str | None = None
    if _WINDOWS:  # git's listing is never used (CH-109)
        usable = git_available()
        reason = None if usable else "git is not on PATH"
    else:
        fallback = walk.git_tree(fs_root, "", local, [*chain])
        if fallback is None:
            return
        reason, usable = fallback.reason, fallback.tracks
    extras = _git_extras(real, top, walk.hooks_dir, walk.rule) if usable else None
    walk.ask_git = extras is not None and extras.unusable is None
    excludes = None if extras is None else extras.excludes
    rules = _fallback_git_rules(top, real, walk.rule, excludes)
    walk.walk(fs_root, "", rules, IgnoreStack(), top=True)
    walk.finish("", reason, [_Tree(fs_root, "", local, chain, extras), *walk.work_trees])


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
    known: Mapping[str, KnownFile] = _NO_KNOWN,
) -> Discovery:
    """The files of `roots` (in declared order), each once, with the skipped files, the
    unavailable roots, the links not followed, the unreadable files and folders and the
    warnings (module docstring). Opens no transaction: `case_rules` comes from
    `roots.settle_case_rules`; `never_walk` holds the data home and every corpus directory;
    `known` the stored size, `mtime_ns` and format of the files found before, by canonical URI,
    so an unchanged file is not opened (ING-031; CH-104)."""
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
            hooks_dir=hooks_dir,
        )
        if root.kind == "folder" and root.name not in case_rules:
            unavailable.append(root.name)
            continue
        try:
            if explicit:
                _file_root(walk)
            else:
                _walk_folder(walk)
        except _RulesUnreadable:
            unavailable.append(root.name)
            continue
        except OSError:
            unavailable.append(root.name)
            continue
        notices.extend(walk.notices)
        walks.append(walk)

    # Identity (ING-011, ING-019) and ownership (ING-012).
    by_path: dict[tuple[str, str], tuple[_RootWalk, _Candidate, str]] = {}
    found: dict[str, list[Path]] = {}
    warnings: list[Notice] = []
    skipped: list[Skipped] = []
    unreadable: list[Unreadable] = []
    links = 0
    for walk in walks:
        walk_skipped, walk_warnings = walk.undecodable_records()
        warnings.extend(walk_warnings)
        skipped.extend(walk_skipped)
        unreadable.extend(dict.fromkeys(walk.unreadable))
        links += walk.links
        if walk.root.kind == "file":
            uris = {c.rel: f"file:{walk.root.name}" for c in walk.candidates}
        else:
            assignment = assign_uris(walk.root, [c.rel for c in walk.candidates], walk.rule)
            uris = dict(assignment.uris)
            # One warning per skipped entry, at its first path in sorted order: collisions come
            # sorted, so the first met is kept (ING-012, U11-R6).
            entry_of = {c.rel: c.entry for c in walk.candidates}
            warned: set[object] = set()
            for collision in assignment.collisions:
                entry = entry_of.get(collision.skipped) or collision.skipped
                if entry in warned:
                    continue
                warned.add(entry)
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
        outcome = _classify(candidate, max_bytes, unknown_text, available, known.get(uri))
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
    candidate: _Candidate,
    max_bytes: int,
    unknown_text: bool,
    available: frozenset[str],
    held: KnownFile | None,
) -> str | Skipped | OSError | None:
    """A file's format, the skip it gets, the `OSError` that kept it from being read, or None
    when it is gone. A file `held` with this size and `mtime_ns`, its format detected by this
    `SNIFF_VERSION`, is not opened (ING-031)."""
    info = candidate.info
    if info.st_size > max_bytes:
        return Skipped("", SkipReason.TOO_LARGE)
    if (
        held is not None
        and held.sniff_version == SNIFF_VERSION  # detected by today's rules (U11-R4)
        and (held.size, held.mtime_ns) == (info.st_size, info.st_mtime_ns)
    ):
        detected: str = held.format_id
        if detected == "text" and not unknown_text and format_by_extension(candidate.rel) != "text":
            return Skipped("", SkipReason.BINARY)  # text by its content alone (ING-023)
    else:
        try:
            with open(candidate.fs_path, "rb") as stream:
                head = stream.read(TEXT_SNIFF_BYTES)
            detected = detect_format(
                candidate.fs_path, head, unknown_text_as_plaintext=unknown_text
            )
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
