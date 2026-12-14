"""Source roots and source identity (spec 03 section 3.1; ING-011, ING-012, ING-014, ING-019;
D-075, D-077).

* `parse_roots` reads `ingest.sources` (a list of tables; spec 10 section 12.4 lists the keys)
  into `Root`s. M1 has `folder` and `file` roots; `url` and `git` roots wait for M7 (spec 03
  section 21) and are refused with `ING_SOURCE_INVALID`, as is any malformed declaration. A
  root without a `name` gets `default_name`: the slug of the path's base name, taken after the
  path is made absolute and normalized without following links (the slug form of master
  section 5), with no suffix, so a name depends on nothing but its own path. Two roots of the
  list with one name, explicit or default, are refused with `ING_SOURCE_INVALID`, which asks for
  an explicit `name` (U8-F2); so is a `path` that is not valid Unicode (ING-013).
* Identity: `folder:<name>:<posix relative path>` and `file:<name>` (ING-011, D-075). Each path
  segment is NFC-normalized; under a `fold` root it is then case-folded with `str.casefold` and
  normalized to NFC again, since a full case fold can decompose (D-077, U8-F6). The identifier
  is `model.ids.source_id(corpus_uid, canonical_uri)` (D-101). A name that is not valid Unicode
  (a surrogate: Linux bytes under surrogateescape, an unpaired UTF-16 surrogate on Windows) has
  no identifier: `canonical_uri` raises `UndecodableName` (U8-F7).
* `assign_uris` gives every raw relative path of one root its URI. Two raw names that map to
  one URI (case folding under `fold`, NFC under either rule) keep the first in sorted order of
  the raw names; the others are returned as `Collision`s, code `ING_CASE_COLLISION`, a
  run-report warning (ING-019). A name that is not valid Unicode is returned as an
  `Undecodable`, code `ING_NAME_UNDECODABLE`, with each lone surrogate escaped and every other
  character kept (ING-013), and gets no URI.
* The case rule (ING-019): `probe_case_rule` tests the root's own directory first. It takes
  the root's first entry (sorted raw names, links and junctions passed over) whose name has a
  letter to swap, and looks the swapped name up in the root. With no such entry it looks up the
  root's own name, swapped, in its parent, but only when the root is on its parent's device
  (`st_dev`): the parent of a mount point is another file system (U8-F1). The rule is `fold`
  when the swapped name is the same file by `lstat`, so a link at the swapped name is its own
  file (U8-F3), and `exact` when the directory lists both names (U8-R6). A letter is swapped
  only when its swap is one character that swaps back and folds alike (`ı`, `ſ`, `ς` are
  kept), and only ASCII letters are swapped when the name has one (U8-F8). With nothing to
  test the rule is the system default (`fold` on Windows and macOS, `exact` elsewhere) and
  `probed` is false. `settle_case_rules` reads the records in one
  read transaction, probes outside any transaction the folder roots that have none and those
  whose rule is assumed while they have no sources, and writes the answers in one short write
  (a successful probe replaces an assumed rule, CH-093); a probed rule, or an assumed one whose
  root has sources, is final and not probed. With `record=False` (a dry run, ING-032) it
  writes nothing. Plan choice 14.
* File identity (ING-012, ING-017): `(st_dev, st_ino)` after resolution, or the resolved
  absolute path where the system reports `st_ino` as 0 (CH-057). `claim` groups what each
  root's walk found by file identity: the first declared root that found a file owns it and
  the tags of all of them merge, so a file reached through a followed link belongs to the
  first declared root that reached it (U8-F4). A file one root reaches by several paths is
  named by the first in sorted order of the raw relative paths (CH-093).
* `check_rename` refuses a new name for a root that has sources (`ING_ROOT_NAME_FIXED`,
  ING-014); a path change keeps the name and so every identifier.

Error classes. `probe_case_rule` raises `OSError` when the root cannot be resolved, read or
listed; `settle_case_rules` then leaves that root out of the rules and lists it in
`unavailable`, records nothing for it (an assumed rule recorded now would fix a wrong answer
for good), and goes on with the other roots: discovery reports the root `unavailable`
(ING-013). A root whose rule is recorded keeps it when it cannot be probed again. A swapped
name that does not exist, or a path component that is not a directory, means "not the same
file". A parent that cannot be read counts as another device. Any other exception propagates.
A database error propagates unchanged; the caller's job maps it. `claim` lists a found path
that is gone (`FileNotFoundError`, `NotADirectoryError`) as `vanished` and one that cannot be
read for another `OSError` as `unreadable` (`ING_FILE_UNREADABLE`, retryable: the caller keeps
its source); `owner_of` raises such an error, since the owner cannot be told.
"""

from __future__ import annotations

import os
import re
import stat
import sys
import unicodedata
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from retrellysrag.ingest.ignore import CaseRule, IgnoreRules
from retrellysrag.model.errors import raise_error
from retrellysrag.model.timefmt import utc_now
from retrellysrag.storage.corpus import ReadTxn, WriteTxn
from retrellysrag.storage.documents import DocumentRepo
from retrellysrag.storage.ingest_records import RootIdentities, RootIdentity

__all__ = [
    "COLLISION_CODE",
    "UNDECODABLE_CODE",
    "CaseRule",
    "CaseRules",
    "Claim",
    "Claims",
    "Collision",
    "Root",
    "RootKind",
    "Unclaimed",
    "Undecodable",
    "UndecodableName",
    "UriAssignment",
    "assign_uris",
    "canonical_uri",
    "check_rename",
    "claim",
    "default_case_rule",
    "default_name",
    "fold_segment",
    "owner_of",
    "parse_roots",
    "probe_case_rule",
    "settle_case_rules",
]

RootKind = Literal["folder", "file"]
COLLISION_CODE = "ING_CASE_COLLISION"
UNDECODABLE_CODE = "ING_NAME_UNDECODABLE"
_JUNCTION_TAG = 0xA0000003  # IO_REPARSE_TAG_MOUNT_POINT: a Windows junction
SLUG_MAX = 48  # the slug form of master section 5: [a-z0-9][a-z0-9-]{0,47}
_SLUG = re.compile(r"[a-z0-9][a-z0-9-]{0,47}")
_FOLDER_KEYS = frozenset(
    {"kind", "path", "name", "include", "exclude", "recursive", "follow_symlinks", "tags"}
)
_FILE_KEYS = frozenset({"kind", "path", "name", "tags"})
_LATER_KINDS = frozenset({"url", "git"})  # M7 (spec 03 section 21)


@dataclass(frozen=True)
class Root:
    """One declared root (spec 03 section 3.1). `path` is as declared; identity never holds it."""

    kind: RootKind
    name: str
    path: Path
    include: tuple[str, ...] = ()
    exclude: tuple[str, ...] = ()
    recursive: bool = True
    follow_symlinks: bool = False
    tags: tuple[str, ...] = ()


@dataclass(frozen=True)
class Collision:
    """Two raw names of one root that map to one identifier (ING-019): `kept` holds it, the
    file at `skipped` is skipped with warning `ING_CASE_COLLISION`."""

    root: str
    canonical_uri: str
    kept: str
    skipped: str
    code: str = COLLISION_CODE


@dataclass(frozen=True)
class Undecodable:
    """A file whose raw relative path is not valid Unicode: it has no identifier and is skipped
    with warning `ING_NAME_UNDECODABLE`. `path` is escaped (`\\udce9`), so it encodes."""

    root: str
    path: str
    code: str = UNDECODABLE_CODE


class UndecodableName(ValueError):
    """A relative path that is not valid Unicode, so it has no canonical URI."""


@dataclass(frozen=True)
class UriAssignment:
    """`uris` maps each kept raw relative path to its canonical URI."""

    uris: Mapping[str, str]
    collisions: tuple[Collision, ...]
    undecodable: tuple[Undecodable, ...] = ()


@dataclass(frozen=True)
class CaseRules:
    """The case rule of each folder root that has one; `unavailable` names the folder roots
    with no record that could not be probed this time (nothing recorded for them)."""

    rules: Mapping[str, CaseRule]
    unavailable: tuple[str, ...]


@dataclass(frozen=True)
class Claim:
    """The roots whose walk found one file, in declared order: the first owns it, and `path` is
    the owner's path to it (ING-012)."""

    owner: Root
    roots: tuple[Root, ...]
    tags: tuple[str, ...]
    path: Path


@dataclass(frozen=True)
class Unclaimed:
    """A found path that no claim holds: `error` is the `OSError` class that `stat` raised
    (`FileNotFoundError` for a vanished path, `PermissionError` for an unreadable one)."""

    root: str
    path: Path
    error: str
    errno: int | None


@dataclass(frozen=True)
class Claims:
    """What `claim` made of the found paths: every path is in a claim, in `unreadable` (it
    exists but cannot be read: `ING_FILE_UNREADABLE`, the source kept) or in `vanished` (gone
    since the walk)."""

    claims: tuple[Claim, ...]
    unreadable: tuple[Unclaimed, ...] = ()
    vanished: tuple[Unclaimed, ...] = ()


# --- declarations ---------------------------------------------------------------------------------


def _invalid(index: int, reason: str) -> None:
    raise_error("ING_SOURCE_INVALID", detail={"source": index, "reason": reason})


def _str_list(value: object, index: int, key: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        _invalid(index, f"{key} is a list of strings")
    return tuple(value)  # type: ignore[arg-type]


def _patterns(value: object, index: int, key: str) -> tuple[str, ...]:
    patterns = _str_list(value, index, key)
    for pattern in patterns:
        if "\n" in pattern or "\r" in pattern or IgnoreRules.parse(pattern).invalid:
            _invalid(index, f"{key} holds a pattern that is not valid")
    return patterns


def _bool(value: object, index: int, key: str) -> bool:
    if not isinstance(value, bool):
        _invalid(index, f"{key} is true or false")
    return bool(value)


def parse_roots(value: object) -> list[Root]:
    """The roots of `ingest.sources`, in declared order (ING-012's order). Refuses a malformed
    declaration with `ING_SOURCE_INVALID`; its `detail` names the entry and the reason."""
    if not isinstance(value, list):
        raise_error("ING_SOURCE_INVALID", detail={"reason": "ingest.sources is a list"})
    tables: list[Mapping[str, object]] = []
    explicit: set[str] = set()
    for index, table in enumerate(value):
        if not isinstance(table, Mapping) or not all(isinstance(k, str) for k in table):
            _invalid(index, "a source is a table")
        kind = table.get("kind")
        if kind in _LATER_KINDS:
            _invalid(index, f"{kind} sources arrive in a later version")
        if kind not in ("folder", "file"):
            _invalid(index, "kind is folder or file")
        allowed = _FOLDER_KEYS if kind == "folder" else _FILE_KEYS
        unknown = sorted(set(table) - allowed)
        if unknown:
            _invalid(index, f"a {kind} source has no key {unknown[0]}")
        path = table.get("path")
        if not isinstance(path, str) or not path:
            _invalid(index, "path is a non-empty string")
        if not _encodes(str(path)):
            _invalid(index, "path is not valid Unicode")
        if "name" in table:
            name = table["name"]
            if not isinstance(name, str) or not _SLUG.fullmatch(name):
                _invalid(index, "name is a slug: [a-z0-9][a-z0-9-]{0,47}")
            if name in explicit:
                _invalid(index, "two sources have one name")
            explicit.add(name)  # type: ignore[arg-type]
        tables.append(table)

    roots: list[Root] = []
    taken = set(explicit)
    for index, table in enumerate(tables):
        path = Path(str(table["path"]))
        name = table.get("name")
        if name is None:
            name = default_name(path)
            if name in taken:
                _invalid(index, "two sources would share a name; give this source a name")
            taken.add(name)
        roots.append(
            Root(
                kind=table["kind"],  # type: ignore[arg-type]
                name=str(name),
                path=path,
                include=_patterns(table.get("include", []), index, "include"),
                exclude=_patterns(table.get("exclude", []), index, "exclude"),
                recursive=_bool(table.get("recursive", True), index, "recursive"),
                follow_symlinks=_bool(
                    table.get("follow_symlinks", False), index, "follow_symlinks"
                ),
                tags=_str_list(table.get("tags", []), index, "tags"),
            )
        )
    return roots


def default_name(path: Path) -> str:
    """The slug of `path`'s base name (accents dropped, other runs of characters as `-`, cut to
    the 48 characters of the slug form), or `root` when nothing is left. The base name is the
    last component of `path` made absolute and normalized without following links, so `.` and
    `..` name the folder they stand for (spec 03 section 3.1). It depends on nothing but `path`
    (and, for a relative one, the working directory): `parse_roots` refuses a list in which two
    roots would share it (U8-F2)."""
    base = os.path.basename(os.path.abspath(path))
    ascii_text = unicodedata.normalize("NFKD", base).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-")
    return slug[:SLUG_MAX].rstrip("-") or "root"


def check_rename(txn: ReadTxn, old: Root, new: Root) -> None:
    """Refuse a new name for a root that has sources, active or removed (`ING_ROOT_NAME_FIXED`,
    ING-014). A changed path with the same name is a rebase and passes."""
    if old.name == new.name:
        return
    repo = DocumentRepo(txn)
    if old.kind == "folder":
        fixed = repo.has_source_with_uri_prefix(f"folder:{old.name}:")
    else:
        fixed = repo.source_by_uri(f"file:{old.name}") is not None
    if fixed:
        raise_error("ING_ROOT_NAME_FIXED", detail={"root": old.name, "new_name": new.name})


# --- identity -------------------------------------------------------------------------------------


def _encodes(text: str) -> bool:
    """Whether `text` is valid Unicode: it encodes as UTF-8, so it holds no lone surrogate."""
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def fold_segment(segment: str, rule: CaseRule) -> str:
    """One path segment as identity holds it: NFC; under `fold` then `str.casefold` and NFC
    again, since a full case fold can decompose (`ǰ`, polytonic Greek), so every segment is
    NFC (D-077)."""
    normal = unicodedata.normalize("NFC", segment)
    if rule != "fold":
        return normal
    return unicodedata.normalize("NFC", normal.casefold())


def canonical_uri(root: Root, rel_posix: str, rule: CaseRule) -> str:
    """The canonical URI of a file under `root` (ING-011). `rel_posix` is the raw path relative
    to a folder root with `/` between segments; a file root's URI is `file:<name>` and ignores
    it."""
    if root.kind == "file":
        return f"file:{root.name}"
    segments = rel_posix.split("/")
    if not rel_posix or any(s in ("", ".", "..") for s in segments):
        raise ValueError("a relative path is one or more named segments joined by '/'")
    if not _encodes(rel_posix):
        raise UndecodableName("a file name that is not valid Unicode has no identifier")
    return f"folder:{root.name}:" + "/".join(fold_segment(s, rule) for s in segments)


def assign_uris(root: Root, rel_paths: Collection[str], rule: CaseRule) -> UriAssignment:
    """Each raw relative path's URI; of two paths with one URI the first in sorted order of the
    raw names keeps it and the other is a `Collision` (ING-019). A path that is not valid
    Unicode gets no URI and is an `Undecodable` (U8-F7)."""
    holder: dict[str, str] = {}
    uris: dict[str, str] = {}
    collisions: list[Collision] = []
    undecodable: list[Undecodable] = []
    for rel in sorted(set(rel_paths)):
        try:
            uri = canonical_uri(root, rel, rule)
        except UndecodableName:
            escaped = rel.encode("utf-8", "backslashreplace").decode("utf-8")
            undecodable.append(Undecodable(root=root.name, path=escaped))
            continue
        kept = holder.get(uri)
        if kept is None:
            holder[uri] = rel
            uris[rel] = uri
        else:
            collisions.append(Collision(root=root.name, canonical_uri=uri, kept=kept, skipped=rel))
    return UriAssignment(uris=uris, collisions=tuple(collisions), undecodable=tuple(undecodable))


# --- file identity and the case rule ---------------------------------------------------------


def _resolve(path: Path) -> Path:
    """`path` with every link followed, which must exist. Raises `OSError` for a missing path
    and for a symbolic-link loop alike: `Path.resolve(strict=True)` raises `RuntimeError` for a
    loop on Python 3.12 and `OSError` on 3.13, `os.path.realpath(strict=True)` `OSError` on
    both (U8-S1)."""
    return Path(os.path.realpath(path, strict=True))


def _file_key(path: Path) -> tuple[object, ...]:
    """The identity of the file at `path` after resolution: `(st_dev, st_ino)`, or the resolved
    absolute path where `st_ino` is 0 (CH-057). Raises `OSError` when it cannot be read."""
    info = os.stat(path)
    if info.st_ino == 0:
        return ("path", str(_resolve(path)))
    return ("id", info.st_dev, info.st_ino)


def _entry_key(path: Path) -> tuple[object, ...]:
    """The identity of the directory entry at `path` itself, by `lstat` (U8-F3): a symbolic
    link or a junction is its own file, never the file it points to. Raises `OSError`."""
    info = os.lstat(path)
    if stat.S_ISLNK(info.st_mode) or getattr(info, "st_reparse_tag", 0) == _JUNCTION_TAG:
        return ("link", str(path))
    if info.st_ino == 0:
        return ("path", str(_resolve(path)))
    return ("id", info.st_dev, info.st_ino)


def _same_file(known: Path, other: Path) -> bool:
    try:
        other_key = _entry_key(other)
    except (FileNotFoundError, NotADirectoryError):
        return False
    return _entry_key(known) == other_key


def _swappable(char: str) -> bool:
    """A letter whose swap is a plain case variant: one other character that swaps back (and
    so folds alike). `ß` and `İ` (two characters), `ı`, `ſ`, `ς` and the Kelvin sign (no way
    back) are not: a folding file system need not map the swap onto them (U8-F8)."""
    other = char.swapcase()
    return len(other) == 1 and other != char and other.swapcase() == char


def _swap_case(name: str) -> str | None:
    """`name` with its letters' case swapped, or None when it has no letter to swap. Only
    ASCII letters are swapped when the name has one, since every folding file system folds
    those; otherwise each swappable letter is (U8-F8)."""
    ascii_only = any(char.isascii() and _swappable(char) for char in name)
    swapped = [
        char.swapcase() if _swappable(char) and (char.isascii() or not ascii_only) else char
        for char in name
    ]
    result = "".join(swapped)
    return result if result != name else None


def _on_parent_device(real: Path, info: os.stat_result) -> bool:
    """Whether the resolved directory `real` is on its parent's device, so a lookup in the
    parent tests the same file system (U8-F1). A root of the file system, or a parent that
    cannot be read, is not."""
    if real.parent == real:
        return False
    try:
        return os.stat(real.parent).st_dev == info.st_dev
    except OSError:
        return False


def default_case_rule() -> CaseRule:
    """The system's usual rule (ING-019): `fold` on Windows and macOS, `exact` elsewhere."""
    return "fold" if sys.platform in ("win32", "darwin") else "exact"


def probe_case_rule(root: Root) -> tuple[CaseRule, bool]:
    """The case rule of a folder root's file system and whether it was probed (ING-019): its
    first lettered entry, else its own name when it shares its parent's device, else the
    system default (`probed` false). An entry whose swapped name the directory also lists is
    `exact`, whatever their identity (a hard link at the swapped name, U8-R6). Raises `OSError`
    when the root cannot be resolved or listed."""
    if root.kind != "folder":
        raise ValueError("only a folder root has a case rule")
    real = _resolve(root.path)
    info = os.stat(real)
    if not stat.S_ISDIR(info.st_mode):
        raise NotADirectoryError(f"the root {root.name} is not a directory")
    with os.scandir(real) as listing:
        listed = [(entry.name, entry.is_symlink() or entry.is_junction()) for entry in listing]
    names = {name for name, _link in listed}
    entries = sorted(name for name, link in listed if not link)
    for name in entries:
        swapped = _swap_case(name)
        if swapped is None:
            continue
        if swapped in names:  # both listed: the directory keeps them apart (U8-R6)
            return "exact", True
        return ("fold" if _same_file(real / name, real / swapped) else "exact"), True
    swapped = _swap_case(real.name)
    if swapped is not None and _on_parent_device(real, info):
        return ("fold" if _same_file(real, real.parent / swapped) else "exact"), True
    return default_case_rule(), False


def settle_case_rules(
    roots: Sequence[Root],
    *,
    read: Callable[[], AbstractContextManager[ReadTxn]],
    write: Callable[[], AbstractContextManager[WriteTxn]],
    now: Callable[[], str] = utc_now,
    record: bool = True,
) -> CaseRules:
    """The case rule of every folder root (ING-019, plan choice 14). Records are read in one
    read transaction; roots with none, and roots whose rule is recorded as assumed while they
    have no sources (CH-093), are probed outside any transaction; the answers are written in one
    short write. A probed record, or an assumed one whose root has sources, is final. In the
    write a record found there stands: another declaration's first record or probe, or a
    source added since the read, wins. An assumed root that cannot be read now keeps its
    recorded rule. With `record=False` (a dry run, ING-032) the rules a real run would use are
    returned, `write` is never called, and a later run probes again."""
    folders: list[Root] = []
    for root in roots:  # a name declared twice is settled once, by its first declaration
        if root.kind == "folder" and all(root.name != f.name for f in folders):
            folders.append(root)
    rules: dict[str, CaseRule] = {}
    assumed: set[str] = set()
    with read() as txn:
        records = RootIdentities(txn)
        repo = DocumentRepo(txn)
        for root in folders:
            found = records.get(root.name)
            if found is None:
                continue
            rules[root.name] = found.case_rule
            if not found.probed and not repo.has_source_with_uri_prefix(f"folder:{root.name}:"):
                assumed.add(root.name)
    pending: dict[str, RootIdentity] = {}
    replacing: dict[str, RootIdentity] = {}
    unavailable: list[str] = []
    for root in folders:
        if root.name in rules and root.name not in assumed:
            continue
        try:
            rule, probed = probe_case_rule(root)
        except OSError:
            if root.name not in rules:
                unavailable.append(root.name)
            continue
        identity = RootIdentity(root.name, rule, probed, now())
        if root.name not in rules:
            pending[root.name] = identity
        elif probed:
            replacing[root.name] = identity
    if not record:
        rules.update((name, i.case_rule) for name, i in (*pending.items(), *replacing.items()))
    elif pending or replacing:
        with write() as txn:
            records = RootIdentities(txn)
            repo = DocumentRepo(txn)
            for name, identity in pending.items():
                present = records.get(name)
                if present is None:
                    records.record(identity)
                    rules[name] = identity.case_rule
                else:
                    rules[name] = present.case_rule
            for name, identity in replacing.items():
                present = records.get(name)  # never None: no step deletes a record
                if present is not None and (
                    present.probed or repo.has_source_with_uri_prefix(f"folder:{name}:")
                ):
                    rules[name] = present.case_rule
                else:
                    records.replace_assumed(identity)
                    rules[name] = identity.case_rule
    return CaseRules(rules=rules, unavailable=tuple(unavailable))


# --- overlap ------------------------------------------------------------------------------------


def _raw_rel(root: Root, path: Path) -> str:
    """The raw path of `path` relative to `root`, segments joined by `/`: the order in which
    one root's paths to one file are ranked (ING-012, CH-093). A path outside the root's path
    as declared ranks by its own POSIX form."""
    try:
        return path.relative_to(root.path).as_posix()
    except ValueError:
        return path.as_posix()


def claim(roots: Sequence[Root], found: Mapping[str, Iterable[Path]]) -> Claims:
    """Group the files each root's walk found by file identity (ING-012): `found` maps a root's
    name to the paths its walk reached (links followed only where that root follows them; a
    file root's own path). Each file is owned by the first declared root that found it, and
    the tags of all of them merge, so ownership never depends on where a file resolves to
    (U8-F4). A file one root reached by several paths is named by the first of them in sorted
    order of the raw relative paths, whatever the walk's order (CH-093). A path that is gone
    (`FileNotFoundError`, `NotADirectoryError`) is listed in `vanished`; one that cannot be read
    for another `OSError` is listed in `unreadable`, so the caller records
    `ING_FILE_UNREADABLE` and keeps its source (U8-R3). Names in `found` that no declared root
    has are ignored. Claims come in the order the owners found them."""
    by_key: dict[tuple[object, ...], dict[str, tuple[str, Path]]] = {}
    unreadable: list[Unclaimed] = []
    vanished: list[Unclaimed] = []
    for root in roots:
        for path in found.get(root.name, ()):
            try:
                key = _file_key(path)
            except (FileNotFoundError, NotADirectoryError) as exc:
                vanished.append(Unclaimed(root.name, path, type(exc).__name__, exc.errno))
                continue
            except OSError as exc:
                unreadable.append(Unclaimed(root.name, path, type(exc).__name__, exc.errno))
                continue
            rank = _raw_rel(root, path)
            paths = by_key.setdefault(key, {})
            held = paths.get(root.name)
            if held is None or rank < held[0]:
                paths[root.name] = (rank, path)
    claims: list[Claim] = []
    for paths in by_key.values():
        reached = tuple(root for root in roots if root.name in paths)
        tags = tuple(dict.fromkeys(tag for root in reached for tag in root.tags))
        owner = reached[0]
        claims.append(Claim(owner=owner, roots=reached, tags=tags, path=paths[owner.name][1]))
    return Claims(claims=tuple(claims), unreadable=tuple(unreadable), vanished=tuple(vanished))


def owner_of(roots: Sequence[Root], found: Mapping[str, Iterable[Path]], path: Path) -> Root | None:
    """The owner of the file at `path` (ING-012): the owner of the claim, by `claim`, whose
    file is `path`'s file, or None when no root found it or it is gone. `found` is as for
    `claim`, and so is the answer, whatever the order of the walks. It raises the `OSError`
    of `path` itself when that cannot be read (U8-R3), and of nothing else (U8-S2)."""
    try:
        key = _file_key(path)
    except (FileNotFoundError, NotADirectoryError):
        return None
    for held in claim(roots, found).claims:
        try:
            if _file_key(held.path) == key:
                return held.owner
        except OSError:  # it was read a moment ago, in `claim`; now it is gone or locked
            continue
    return None
