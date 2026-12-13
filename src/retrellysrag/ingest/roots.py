"""Source roots and source identity (spec 03 section 3.1; ING-011, ING-012, ING-014, ING-019;
D-075, D-077).

* `parse_roots` reads `ingest.sources` (a list of tables; spec 10 section 12.4 lists the keys)
  into `Root`s. M1 has `folder` and `file` roots; `url` and `git` roots wait for M7 (spec 03
  section 21) and are refused with `ING_SOURCE_INVALID`, as is any malformed declaration. A
  root without a `name` gets `default_name`: a slug of the path's base name (the slug form of
  master section 5), made unique among the names of the list, explicit names reserved first.
* Identity: `folder:<name>:<posix relative path>` and `file:<name>` (ING-011, D-075). Each path
  segment is NFC-normalized, then case-folded with `str.casefold` under a `fold` root (D-077).
  The identifier is `model.ids.source_id(corpus_uid, canonical_uri)` (D-101).
* `assign_uris` gives every raw relative path of one root its URI. Two raw names that map to
  one URI (case folding under `fold`, NFC under either rule) keep the first in sorted order of
  the raw names; the others are returned as `Collision`s, code `ING_CASE_COLLISION`, a
  run-report warning (ING-019).
* The case rule (ING-019): `probe_case_rule` looks up the resolved root directory with the
  letters of its own name's case swapped, or, when that name has no letter, the root's first
  entry (in sorted order of the raw names, links and junctions passed over) whose name has one;
  the rule is `fold` when the swapped name is the same file. With nothing to test the rule is
  the system default (`fold` on Windows and macOS, `exact` elsewhere) and `probed` is false.
  `settle_case_rules` reads the records in one read transaction, probes the folder roots that
  have none outside any transaction, and records the answers in one short write; a root
  declared again with a recorded name uses the record and is not probed. Plan choice 14.
* File identity (ING-012, ING-017): `(st_dev, st_ino)` after resolution, or the resolved
  absolute path where the system reports `st_ino` as 0 (CH-057). `claim` finds every root
  that reaches a path; the first declared owns it and the tags of all of them merge.
* `check_rename` refuses a new name for a root that has sources (`ING_ROOT_NAME_FIXED`,
  ING-014); a path change keeps the name and so every identifier.

Error classes. `probe_case_rule` raises `OSError` when the root cannot be resolved, read or
listed; `settle_case_rules` then leaves that root out of the rules and lists it in
`unavailable`, records nothing for it (an assumed rule recorded now would fix a wrong answer
for good), and goes on with the other roots: discovery reports the root `unavailable`
(ING-013). A swapped name that does not exist, or a path component that is not a directory,
means "not the same file". Any other exception propagates. A database error propagates
unchanged; the caller's job maps it.
"""

from __future__ import annotations

import os
import re
import stat
import sys
import unicodedata
from collections.abc import Callable, Collection, Mapping, Sequence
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
    "CaseRule",
    "CaseRules",
    "Claim",
    "Collision",
    "Root",
    "RootKind",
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
class UriAssignment:
    """`uris` maps each kept raw relative path to its canonical URI."""

    uris: Mapping[str, str]
    collisions: tuple[Collision, ...]


@dataclass(frozen=True)
class CaseRules:
    """The case rule of each folder root that has one; `unavailable` names the folder roots
    with no record that could not be probed this time (nothing recorded for them)."""

    rules: Mapping[str, CaseRule]
    unavailable: tuple[str, ...]


@dataclass(frozen=True)
class Claim:
    """The roots that reach one file, in declared order: the first owns it (ING-012)."""

    owner: Root
    roots: tuple[Root, ...]
    tags: tuple[str, ...]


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
            name = default_name(path, taken)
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


def default_name(path: Path, taken: Collection[str]) -> str:
    """A slug of `path`'s base name (accents dropped, other runs of characters as `-`), or
    `root` when nothing is left; made unique against `taken` with `-2`, `-3`, ... within the
    48 characters of the slug form."""
    ascii_text = unicodedata.normalize("NFKD", path.name).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-")
    slug = slug[:SLUG_MAX].rstrip("-") or "root"
    if slug not in taken:
        return slug
    number = 2
    while True:
        suffix = f"-{number}"
        candidate = slug[: SLUG_MAX - len(suffix)].rstrip("-") + suffix
        if candidate not in taken:
            return candidate
        number += 1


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


def fold_segment(segment: str, rule: CaseRule) -> str:
    """One path segment as identity holds it: NFC, then `str.casefold` under `fold` (D-077)."""
    normal = unicodedata.normalize("NFC", segment)
    return normal.casefold() if rule == "fold" else normal


def canonical_uri(root: Root, rel_posix: str, rule: CaseRule) -> str:
    """The canonical URI of a file under `root` (ING-011). `rel_posix` is the raw path relative
    to a folder root with `/` between segments; a file root's URI is `file:<name>` and ignores
    it."""
    if root.kind == "file":
        return f"file:{root.name}"
    segments = rel_posix.split("/")
    if not rel_posix or any(s in ("", ".", "..") for s in segments):
        raise ValueError("a relative path is one or more named segments joined by '/'")
    return f"folder:{root.name}:" + "/".join(fold_segment(s, rule) for s in segments)


def assign_uris(root: Root, rel_paths: Collection[str], rule: CaseRule) -> UriAssignment:
    """Each raw relative path's URI; of two paths with one URI the first in sorted order of the
    raw names keeps it and the other is a `Collision` (ING-019)."""
    holder: dict[str, str] = {}
    uris: dict[str, str] = {}
    collisions: list[Collision] = []
    for rel in sorted(set(rel_paths)):
        uri = canonical_uri(root, rel, rule)
        kept = holder.get(uri)
        if kept is None:
            holder[uri] = rel
            uris[rel] = uri
        else:
            collisions.append(Collision(root=root.name, canonical_uri=uri, kept=kept, skipped=rel))
    return UriAssignment(uris=uris, collisions=tuple(collisions))


# --- file identity and the case rule ---------------------------------------------------------


def _file_key(path: Path) -> tuple[object, ...]:
    """The identity of the file at `path` after resolution: `(st_dev, st_ino)`, or the resolved
    absolute path where `st_ino` is 0 (CH-057). Raises `OSError` when it cannot be read."""
    info = os.stat(path)
    if info.st_ino == 0:
        return ("path", str(path.resolve(strict=True)))
    return ("id", info.st_dev, info.st_ino)


def _same_file(known: Path, other: Path) -> bool:
    try:
        other_key = _file_key(other)
    except (FileNotFoundError, NotADirectoryError):
        return False
    return _file_key(known) == other_key


def _swap_case(name: str) -> str | None:
    """`name` with each letter's case swapped, or None when it has no letter to swap. A letter
    whose swap is not one character (`ß`, `İ`) is kept: no file system's lookup maps it so."""
    swapped = []
    changed = False
    for char in name:
        other = char.swapcase()
        if len(other) == 1 and other != char:
            swapped.append(other)
            changed = True
        else:
            swapped.append(char)
    return "".join(swapped) if changed else None


def default_case_rule() -> CaseRule:
    """The system's usual rule (ING-019): `fold` on Windows and macOS, `exact` elsewhere."""
    return "fold" if sys.platform in ("win32", "darwin") else "exact"


def probe_case_rule(root: Root) -> tuple[CaseRule, bool]:
    """The case rule of a folder root's file system and whether it was probed (ING-019).
    Raises `OSError` when the root cannot be resolved or listed."""
    if root.kind != "folder":
        raise ValueError("only a folder root has a case rule")
    real = root.path.resolve(strict=True)
    if not stat.S_ISDIR(os.stat(real).st_mode):
        raise NotADirectoryError(f"the root {root.name} is not a directory")
    swapped = _swap_case(real.name)
    if swapped is not None:
        return ("fold" if _same_file(real, real.parent / swapped) else "exact"), True
    with os.scandir(real) as listing:
        entries = sorted(
            entry.name for entry in listing if not (entry.is_symlink() or entry.is_junction())
        )
    for name in entries:
        swapped = _swap_case(name)
        if swapped is not None:
            return ("fold" if _same_file(real / name, real / swapped) else "exact"), True
    return default_case_rule(), False


def settle_case_rules(
    roots: Sequence[Root],
    *,
    read: Callable[[], AbstractContextManager[ReadTxn]],
    write: Callable[[], AbstractContextManager[WriteTxn]],
    now: Callable[[], str] = utc_now,
) -> CaseRules:
    """The case rule of every folder root: recorded ones read in one read transaction, new ones
    probed outside any transaction and recorded in one short write (plan choice 14). A name
    recorded by another declaration between the read and the write keeps that record."""
    folders = [r for r in roots if r.kind == "folder"]
    rules: dict[str, CaseRule] = {}
    with read() as txn:
        records = RootIdentities(txn)
        for root in folders:
            found = records.get(root.name)
            if found is not None:
                rules[root.name] = found.case_rule
    pending: dict[str, RootIdentity] = {}
    unavailable: list[str] = []
    for root in folders:
        if root.name in rules or root.name in pending or root.name in unavailable:
            continue
        try:
            rule, probed = probe_case_rule(root)
        except OSError:
            unavailable.append(root.name)
            continue
        pending[root.name] = RootIdentity(root.name, rule, probed, now())
    if pending:
        with write() as txn:
            records = RootIdentities(txn)
            for name, identity in pending.items():
                present = records.get(name)
                if present is None:
                    records.record(identity)
                    rules[name] = identity.case_rule
                else:
                    rules[name] = present.case_rule
    return CaseRules(rules=rules, unavailable=tuple(unavailable))


# --- overlap ------------------------------------------------------------------------------------


def claim(roots: Sequence[Root], path: Path) -> Claim | None:
    """The roots, in declared order, that reach the file at `path` by file identity (ING-012):
    a file root that is that file, a recursive folder root that is one of its directories, a
    flat folder root that is its directory. None when no root reaches it or it cannot be read.
    Discovery passes the roots whose filters admitted the file."""
    try:
        real = path.resolve(strict=True)
        file_key = _file_key(real)
        parents = [_file_key(p) for p in real.parents]
    except OSError:
        return None
    reached: list[Root] = []
    for root in roots:
        try:
            key = _file_key(root.path)
        except OSError:
            continue
        if root.kind == "file":
            hit = key == file_key
        elif root.recursive:
            hit = key in parents
        else:
            hit = bool(parents) and key == parents[0]
        if hit:
            reached.append(root)
    if not reached:
        return None
    tags = tuple(dict.fromkeys(tag for root in reached for tag in root.tags))
    return Claim(owner=reached[0], roots=tuple(reached), tags=tags)


def owner_of(roots: Sequence[Root], path: Path) -> Root | None:
    """The first declared root that reaches `path` (ING-012), or None."""
    found = claim(roots, path)
    return found.owner if found is not None else None
