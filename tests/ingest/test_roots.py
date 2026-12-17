"""Roots and source identity (M1 P2 Task 12; spec 03 ING-011, ING-012, ING-014, ING-019).

Every test runs on every system. Where systems differ (whether a file system folds case,
whether it keeps two Unicode forms of one name apart, whether this account may create a
symbolic link) the test asks the file system what it did and branches on the answer, never on
the platform: an oracle creates a name and then tries to create its other form exclusively. The
one platform-dependent expectation is the system default of ING-019's assumed rule, which the
spec defines per system. Fixture trees are built by the tests.
"""

from __future__ import annotations

import itertools
import os
import re
import shutil
import stat
import sys
import tempfile
import unicodedata
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import pytest

from retrellysrag.ingest import roots as roots_module
from retrellysrag.ingest.codes import CODES as INGEST_CODES
from retrellysrag.ingest.roots import (
    Root,
    assign_uris,
    canonical_uri,
    check_rename,
    claim,
    default_name,
    fold_segment,
    owner_of,
    parse_roots,
    probe_case_rule,
    settle_case_rules,
)
from retrellysrag.model.errors import RagError
from retrellysrag.model.ids import source_id
from retrellysrag.model.records import CorpusRecord
from retrellysrag.storage.corpus import ReadTxn, SqliteCorpusStore, WriteTxn, set_lease_verifier
from retrellysrag.storage.ingest_records import RootIdentities, RootIdentity
from retrellysrag.storage.jobs import LeaseToken, SqliteJobQueue
from tests.support.maint_fixtures import make_env, seed_document

NOW = "2026-12-13T09:00:00.000Z"
LATER = "2026-12-14T10:30:00.000Z"
SLUG = re.compile(r"[a-z0-9][a-z0-9-]{0,47}")
COMPOSED = "café"  # é as one code point (NFC)
DECOMPOSED = "café"  # e followed by a combining acute accent (NFD)


# --- helpers -----------------------------------------------------------------------------------


def folder(name: str, path: Path, *, tags: tuple[str, ...] = (), recursive: bool = True) -> Root:
    return Root(kind="folder", name=name, path=path, tags=tags, recursive=recursive)


def fs_folds_case(scratch: Path) -> bool:
    """Oracle: does the file system under `scratch` ignore case? Create a name, then try to
    create its upper-case form exclusively, in a new folder each time: a second call in one
    folder would find the first call's upper-case file on a case-sensitive file system."""
    scratch.mkdir(parents=True, exist_ok=True)
    probe = Path(tempfile.mkdtemp(prefix="case-oracle-", dir=scratch))
    (probe / "oracle.txt").write_bytes(b"x")
    try:
        with open(probe / "ORACLE.TXT", "xb"):
            pass
    except FileExistsError:
        return True
    return False


def create_exclusive(path: Path, data: bytes = b"x") -> bool:
    """Create `path` exclusively; False when the file system says the name exists already
    (another form of it folded or normalized onto an existing file)."""
    try:
        with open(path, "xb") as handle:
            handle.write(data)
    except FileExistsError:
        return False
    return True


def walk_rel(top: Path) -> list[str]:
    """Every file under `top` as a raw POSIX relative path, as the directory lists it."""
    found: list[str] = []
    for dirpath, _dirs, files in os.walk(top):
        rel_dir = Path(dirpath).relative_to(top)
        for name in files:
            found.append((rel_dir / name).as_posix())
    return sorted(found)


def make_link(link: Path, target: Path) -> str:
    """A directory link at `link` to `target`: a symbolic link where this account may make one,
    otherwise a junction (Windows without the symlink privilege). Returns which it made."""
    try:
        link.symlink_to(target, target_is_directory=True)
    except OSError:
        import _winapi  # type: ignore[import-not-found]  # only reached where symlinks fail

        _winapi.CreateJunction(str(target), str(link))
        return "junction"
    return "symlink"


class _NoIno:
    """A stat result that reports `st_ino` as 0 (some network and FAT volumes, CH-057)."""

    st_ino = 0

    def __init__(self, real: os.stat_result) -> None:
        self._real = real

    def __getattr__(self, name: str) -> object:
        return getattr(self._real, name)


def zero_inodes(monkeypatch: pytest.MonkeyPatch) -> None:
    real_stat, real_lstat = os.stat, os.lstat

    def fake_stat(*args: object, **kwargs: object) -> object:
        return _NoIno(real_stat(*args, **kwargs))  # type: ignore[arg-type]

    def fake_lstat(*args: object, **kwargs: object) -> object:
        return _NoIno(real_lstat(*args, **kwargs))  # type: ignore[arg-type]

    monkeypatch.setattr(os, "stat", fake_stat)
    monkeypatch.setattr(os, "lstat", fake_lstat)


class _Stat:
    """A real stat result with some fields replaced."""

    def __init__(self, real: object, **fields: int) -> None:
        self._real = real
        self.__dict__.update(fields)

    def __getattr__(self, name: str) -> object:
        return getattr(self._real, name)


Answer = object  # a stat result to return, or an exception class to raise


def fake_lookups(
    monkeypatch: pytest.MonkeyPatch,
    table: dict[str, Answer],
    lstat_table: dict[str, Answer] | None = None,
) -> None:
    """`os.stat` answers from `table` and `os.lstat` from `lstat_table` (default: `table`) for
    the paths they name, spelled exactly as the probe builds them; every other path is real.
    This lets every system play a file system it is not: a folding parent over a
    case-sensitive volume, a link at a name the file system would fold."""
    real_stat, real_lstat = os.stat, os.lstat

    def make(real: Callable[..., object], answers: dict[str, Answer]) -> Callable[..., object]:
        def fake(path: object, *args: object, **kwargs: object) -> object:
            if isinstance(path, (str, os.PathLike)):
                answer = answers.get(os.fspath(path), None)  # type: ignore[arg-type]
                if isinstance(answer, type) and issubclass(answer, BaseException):
                    raise answer(os.fspath(path))  # type: ignore[arg-type]
                if answer is not None:
                    return answer
            return real(path, *args, **kwargs)

        return fake

    monkeypatch.setattr(os, "stat", make(real_stat, table))
    monkeypatch.setattr(
        os, "lstat", make(real_lstat, table if lstat_table is None else lstat_table)
    )


# --- a corpus store for the record tests -------------------------------------------------------


@dataclass
class Fx:
    record: CorpusRecord
    store: SqliteCorpusStore
    in_txn: list[str]

    def token(self) -> LeaseToken:
        return LeaseToken(self.record.corpus_uid, "wk_roots", 1)

    @contextmanager
    def read(self) -> Iterator[ReadTxn]:
        with self.store.read() as txn:
            self.in_txn.append("read")
            try:
                yield txn
            finally:
                self.in_txn.pop()

    @contextmanager
    def write(self) -> Iterator[WriteTxn]:
        with self.store.write(name="ingest.roots", lease=self.token(), content=True) as txn:
            self.in_txn.append("write")
            try:
                yield txn
            finally:
                self.in_txn.pop()

    def identity(self, name: str) -> RootIdentity | None:
        with self.store.read() as txn:
            return RootIdentities(txn).get(name)

    def record_rule(self, name: str, rule: str, *, probed: bool = True) -> None:
        with self.write() as txn:
            RootIdentities(txn).record(
                RootIdentity(name=name, case_rule=rule, probed=probed, created_at=NOW)  # type: ignore[arg-type]
            )

    def settle(self, roots: list[Root], *, record: bool = True) -> roots_module.CaseRules:
        return settle_case_rules(
            roots, read=self.read, write=self.write, now=lambda: NOW, record=record
        )


@pytest.fixture
def fx(data_home: Path) -> Iterator[Fx]:
    set_lease_verifier(lambda token: True)
    _, cfg, record, store = make_env(data_home)
    queue = SqliteJobQueue(store, cfg)
    fixture = Fx(record, store, [])
    queue.requeue_orphaned(fixture.token())  # holder at generation 1: the fence (STO-197)
    try:
        yield fixture
    finally:
        store.close()
        set_lease_verifier(None)


@pytest.fixture
def probe_spy(monkeypatch: pytest.MonkeyPatch, fx: Fx) -> list[tuple[str, int]]:
    """Counts probes: each call records the root's name and how many transactions were open."""
    calls: list[tuple[str, int]] = []
    real = roots_module.probe_case_rule

    def spy(root: Root) -> tuple[str, bool]:
        calls.append((root.name, len(fx.in_txn)))
        return real(root)

    monkeypatch.setattr(roots_module, "probe_case_rule", spy)
    return calls


# --- ING-011: identifiers survive a move ---------------------------------------------------------


def build_tree(top: Path) -> None:
    (top / "guides" / "deep").mkdir(parents=True)
    (top / "a.md").write_text("a", encoding="utf-8")
    (top / "guides" / "b.md").write_text("b", encoding="utf-8")
    (top / "guides" / "deep" / "c.txt").write_text("c", encoding="utf-8")


def test_folder_and_file_uris_survive_a_move__ING_011(tmp_path: Path) -> None:
    first, second = tmp_path / "one" / "docs", tmp_path / "two" / "elsewhere"
    build_tree(first)
    shutil.copytree(first, second)

    for rule in ("fold", "exact"):
        at_first = assign_uris(folder("docs", first), walk_rel(first), rule).uris
        at_second = assign_uris(folder("docs", second), walk_rel(second), rule).uris
        assert at_first == at_second
        assert sorted(at_first.values()) == [
            "folder:docs:a.md",
            "folder:docs:guides/b.md",
            "folder:docs:guides/deep/c.txt",
        ]
        for uri in at_first.values():
            assert "\\" not in uri  # the URI uses '/' on every system
            assert str(tmp_path) not in uri  # no absolute path in the identity
        uid = "cu_0123456789abcdef01234567"
        assert {source_id(uid, u) for u in at_first.values()} == {
            source_id(uid, u) for u in at_second.values()
        }

    report_a, report_b = first / "a.md", second / "a.md"
    file_a = Root(kind="file", name="report", path=report_a)
    file_b = Root(kind="file", name="report", path=report_b)
    assert canonical_uri(file_a, "", "exact") == canonical_uri(file_b, "", "fold") == "file:report"


# --- ING-011, ING-019: NFC and the case rule ----------------------------------------------------


def test_nfc_and_case_rule_in_identity__ING_011__ING_019(tmp_path: Path) -> None:
    root = folder("docs", tmp_path)
    for rule in ("fold", "exact"):
        composed = canonical_uri(root, f"{COMPOSED}/note.md", rule)
        decomposed = canonical_uri(root, f"{DECOMPOSED}/note.md", rule)
        assert composed == decomposed == f"folder:docs:{COMPOSED}/note.md"
        assert unicodedata.is_normalized("NFC", composed)

    assert canonical_uri(root, "Readme.md", "fold") == canonical_uri(root, "README.md", "fold")
    assert canonical_uri(root, "Guides/Readme.md", "fold") == "folder:docs:guides/readme.md"
    assert canonical_uri(root, "Readme.md", "exact") != canonical_uri(root, "README.md", "exact")
    assert canonical_uri(root, "Guides/Readme.md", "exact") == "folder:docs:Guides/Readme.md"

    assert fold_segment(DECOMPOSED.upper(), "fold") == COMPOSED
    assert fold_segment(DECOMPOSED.upper(), "exact") == unicodedata.normalize(
        "NFC", DECOMPOSED.upper()
    )


def test_casefold_folds_sharp_s__ING_011(tmp_path: Path) -> None:
    root = folder("docs", tmp_path / "streets")
    assert canonical_uri(root, "Straße.md", "fold") == canonical_uri(root, "STRASSE.md", "fold")
    assert canonical_uri(root, "Straße.md", "fold") == "folder:docs:strasse.md"
    assert canonical_uri(root, "Straße.md", "exact") != canonical_uri(root, "STRASSE.md", "exact")

    # Both names on disk: what the directory holds decides; full case folding joins them.
    root.path.mkdir()
    create_exclusive(root.path / "Straße.md")
    create_exclusive(root.path / "STRASSE.md")
    listed = walk_rel(root.path)
    result = assign_uris(root, listed, "fold")
    if len(listed) == 2:
        assert len(set(result.uris.values())) == 1
        assert [c.code for c in result.collisions] == ["ING_CASE_COLLISION"]
        assert result.collisions[0].kept == min(listed)
        assert result.collisions[0].skipped == max(listed)
        assert list(result.uris) == [min(listed)]
    else:  # the file system itself treated them as one name
        assert result.collisions == ()
        assert list(result.uris.values()) == ["folder:docs:strasse.md"]


# The 26 code points whose full case folding is not NFC (U8-F6), and names built from them.
NOT_NFC_AFTER_CASEFOLD = [
    0x01F0, 0x0390, 0x03B0, 0x1E96, 0x1E97, 0x1E98, 0x1E99, 0x1F50, 0x1F52, 0x1F54, 0x1F56,
    0x1FB6, 0x1FB7, 0x1FC6, 0x1FC7, 0x1FD2, 0x1FD3, 0x1FD6, 0x1FD7, 0x1FE2, 0x1FE3, 0x1FE4,
    0x1FE6, 0x1FE7, 0x1FF6, 0x1FF7,
]  # fmt: skip


def _not_nfc_after_casefold() -> list[int]:
    """Every code point whose NFC form, fully case-folded, is not NFC (this Python's tables)."""
    found = []
    for cp in range(0x110000):
        if 0xD800 <= cp <= 0xDFFF:
            continue
        folded = unicodedata.normalize("NFC", chr(cp)).casefold()
        if not unicodedata.is_normalized("NFC", folded):
            found.append(cp)
    return found


def test_identifier_is_nfc_under_both_rules__ING_011(tmp_path: Path) -> None:
    """Every segment of an identifier is NFC (D-077): under `fold` it is NFC(casefold(NFC(s))),
    since a full case fold can decompose (`ǰ`, polytonic Greek)."""
    root = folder("d", tmp_path)
    scanned = _not_nfc_after_casefold()
    assert set(NOT_NFC_AFTER_CASEFOLD) <= set(scanned)  # the scan is not vacuous
    names = [chr(cp) for cp in sorted({*NOT_NFC_AFTER_CASEFOLD, *scanned})]
    names += ["ǰ.md", "Ἀθῆναι/ῷδή.md", "ΐ", DECOMPOSED, COMPOSED.upper(), "Readme.md"]
    # NFC before the fold matters: for `ᾀ` with a combining grave, NFC(casefold(s)) differs
    # from NFC(casefold(NFC(s))), the form D-077 gives.
    names += ["\u1f80\u0300.md"]
    for name in names:
        for rule in ("fold", "exact"):
            uri = canonical_uri(root, name, rule)
            assert unicodedata.is_normalized("NFC", uri), (name, rule)
        segments = name.split("/")
        expected = "/".join(
            unicodedata.normalize("NFC", unicodedata.normalize("NFC", s).casefold())
            for s in segments
        )
        assert canonical_uri(root, name, "fold") == f"folder:d:{expected}"
        assert fold_segment(segments[0], "fold") == expected.split("/")[0]
    # A decomposed and a composed form of one folded name are one identifier.
    assert canonical_uri(root, "j\u030c.md", "fold") == canonical_uri(root, "\u01f0.md", "fold")


UNDECODABLE = [
    "caf\udce9.md",
    "\ud800.md",
    "sub/x\udcff/y.md",
    "日本/caf\udce9.md",
    "Ärger/\ud800.md",
]
# Each lone surrogate is written as its `backslashreplace` escape; every other character stays
# itself (ING-013, CH-091), so the warning names the entry the user can find and rename.
ESCAPED = {
    "caf\udce9.md": "caf\\udce9.md",
    "\ud800.md": "\\ud800.md",
    "sub/x\udcff/y.md": "sub/x\\udcff/y.md",
    "日本/caf\udce9.md": "日本/caf\\udce9.md",
    "Ärger/\ud800.md": "Ärger/\\ud800.md",
}


def test_undecodable_name_is_skipped_with_a_warning__ING_011(tmp_path: Path) -> None:
    """A file name that is not valid Unicode (Linux bytes under surrogateescape, a lone UTF-16
    surrogate on Windows) never reaches `source_id`: `canonical_uri` refuses it and
    `assign_uris` skips it with warning `ING_NAME_UNDECODABLE`, the path escaped (U8-F7)."""
    root = folder("d", tmp_path)
    for name in UNDECODABLE:
        with pytest.raises(roots_module.UndecodableName):
            canonical_uri(root, name, "exact")
        with pytest.raises(ValueError):
            canonical_uri(root, name, "fold")
    result = assign_uris(root, [*UNDECODABLE, "ok.md"], "fold")
    assert result.uris == {"ok.md": "folder:d:ok.md"}
    assert result.collisions == ()
    assert [(u.root, u.path, u.code) for u in result.undecodable] == [
        ("d", ESCAPED[name], "ING_NAME_UNDECODABLE") for name in sorted(UNDECODABLE)
    ]
    assert ESCAPED["日本/caf\udce9.md"] == "日本/caf" + "\\" + "udce9.md"  # one backslash
    for skipped in result.undecodable:
        skipped.path.encode("utf-8")  # the report can carry it
    assert "ING_NAME_UNDECODABLE" in {d.code for d in INGEST_CODES}
    notice = next(d for d in INGEST_CODES if d.code == "ING_NAME_UNDECODABLE")
    assert notice.kind == "notice" and not notice.retryable

    # On disk where the file system allows it: what the directory lists decides.
    top = tmp_path / "names"
    top.mkdir()
    (top / "fine.md").write_bytes(b"f")
    for raw in (os.fsencode(str(top)) + b"/caf\xe9.md", str(top / "\ud800.md")):
        try:
            os.close(os.open(raw, os.O_CREAT | os.O_WRONLY, 0o600))
        except (OSError, UnicodeError, ValueError):
            pass  # this file system or platform refuses the name (APFS, UTF-8-only volumes)
    listed = sorted(os.listdir(top))
    bad = [n for n in listed if not _encodes(n)]
    result = assign_uris(folder("names", top), listed, "exact")
    assert result.uris == {"fine.md": "folder:names:fine.md"}
    assert len(result.undecodable) == len(bad) == len(listed) - 1


def _encodes(name: str) -> bool:
    try:
        name.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def test_collision_keeps_first_in_sorted_order_of_raw_names__ING_019(tmp_path: Path) -> None:
    """The ordering rule on raw names alone, so every system runs it (no file system needed)."""
    root = folder("docs", tmp_path)
    names = ["readme.md", "Readme.md", "README.md", "guide/x.md", "Guide/x.md"]
    result = assign_uris(root, names, "fold")
    assert result.uris == {
        "Guide/x.md": "folder:docs:guide/x.md",
        "README.md": "folder:docs:readme.md",
    }
    # One collision per skipped name, in the sorted order of the raw names.
    assert [(c.kept, c.skipped) for c in result.collisions] == [
        ("README.md", "Readme.md"),
        ("Guide/x.md", "guide/x.md"),
        ("README.md", "readme.md"),
    ]
    assert {c.canonical_uri for c in result.collisions} == set(result.uris.values())
    assert all(c.root == "docs" and c.code == "ING_CASE_COLLISION" for c in result.collisions)
    # The same names under an exact root are five identifiers; only NFC joins names there.
    assert assign_uris(root, names, "exact").collisions == ()
    assert len(assign_uris(root, names, "exact").uris) == len(names)
    # The input order does not matter: the winner is the first raw name in sorted order.
    assert assign_uris(root, list(reversed(names)), "fold") == result


def test_nfc_collision_under_exact_root__ING_019(tmp_path: Path) -> None:
    top = tmp_path / "accents"
    top.mkdir()
    create_exclusive(top / f"{COMPOSED}.md", b"composed")
    second_kept = create_exclusive(top / f"{DECOMPOSED}.md", b"decomposed")
    listed = walk_rel(top)
    result = assign_uris(folder("acc", top), listed, "exact")
    assert set(result.uris.values()) == {f"folder:acc:{COMPOSED}.md"}
    if len(listed) == 2:  # the directory keeps both forms apart (ext4, NTFS)
        assert second_kept
        assert list(result.uris) == [min(listed)]
        assert [(c.kept, c.skipped, c.code) for c in result.collisions] == [
            (min(listed), max(listed), "ING_CASE_COLLISION")
        ]
    else:  # the file system normalizes (APFS, HFS+): one name, nothing to report
        assert len(listed) == 1
        assert list(result.uris) == listed
        assert result.collisions == ()


# --- ING-019: the probe and its record ------------------------------------------------------------


def test_case_rule_probed_once_and_recorded__ING_019(
    fx: Fx, probe_spy: list[tuple[str, int]], tmp_path: Path
) -> None:
    folds = fs_folds_case(tmp_path)
    expected = "fold" if folds else "exact"
    default = "fold" if sys.platform in ("win32", "darwin") else "exact"  # ING-019's table

    lettered = tmp_path / "Docs"  # a root named with letters: its own name is probed
    lettered.mkdir()
    digits = tmp_path / "123"  # no letter in its name, a lettered entry inside
    digits.mkdir()
    (digits / "456").mkdir()
    (digits / "Beta.txt").write_bytes(b"b")
    # A dangling link sorts before `Beta.txt` and is passed over: a link cannot stand for the
    # directory's file system (U8-F9). Made as a link to a folder that is then removed.
    gone = tmp_path / "gone-target"
    gone.mkdir()
    make_link(digits / "Alpha", gone)
    gone.rmdir()
    bare = tmp_path / "789"  # no letter in its name and no lettered entry
    bare.mkdir()
    (bare / "012_3").write_bytes(b"x")  # no letter, extension included
    roots = [folder("docs", lettered), folder("numbers", digits), folder("bare", bare)]

    assert probe_case_rule(roots[0]) == (expected, True)
    assert probe_case_rule(roots[1]) == (expected, True)
    assert probe_case_rule(roots[2]) == (default, False)
    probe_spy.clear()

    settled = fx.settle(roots)
    assert dict(settled.rules) == {"docs": expected, "numbers": expected, "bare": default}
    assert settled.unavailable == ()
    assert sorted(probe_spy) == [("bare", 0), ("docs", 0), ("numbers", 0)]  # outside any txn
    assert fx.identity("docs") == RootIdentity("docs", expected, True, NOW)
    assert fx.identity("numbers") == RootIdentity("numbers", expected, True, NOW)
    assert fx.identity("bare") == RootIdentity("bare", default, False, NOW)

    # A second declaration of the same names reads the record and does not probe a probed
    # rule. The assumed rule of `bare`, whose root has no sources, is probed again (CH-093);
    # with still nothing to test the record stays as it was.
    probe_spy.clear()
    again = fx.settle([folder("docs", tmp_path / "moved"), *roots[1:]])
    assert dict(again.rules) == dict(settled.rules)
    assert probe_spy == [("bare", 0)]
    assert fx.identity("bare") == RootIdentity("bare", default, False, NOW)
    probe_spy.clear()

    # A recorded rule wins over what this file system would say (the record travels, D-077).
    other = "exact" if folds else "fold"
    fx.record_rule("travelled", other)
    assert dict(fx.settle([folder("travelled", lettered)]).rules) == {"travelled": other}
    assert probe_spy == []


def test_probe_compares_file_identity_not_existence__ING_019(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """On a file system that keeps `Docs` and `dOCS` apart, the swapped name exists but is
    another directory: the rule is `exact`. The second half makes every system show it: the
    swapped name is reported as another file (another inode), and the rule is `exact`."""
    root = tmp_path / "Docs"
    root.mkdir()
    swapped_made = True
    try:
        (tmp_path / "dOCS").mkdir()
    except FileExistsError:
        swapped_made = False
    rule, probed = probe_case_rule(folder("docs", root))
    assert probed
    assert rule == ("exact" if swapped_made else "fold")
    assert swapped_made != fs_folds_case(tmp_path)

    real_stat, real_lstat = os.stat, os.lstat

    class _Other:
        def __init__(self, real: os.stat_result) -> None:
            self._real = real
            self.st_ino = real.st_ino + 1

        def __getattr__(self, name: str) -> object:
            return getattr(self._real, name)

    def other_file(real: Callable[..., os.stat_result]) -> Callable[..., object]:
        def fake(path: object, *args: object, **kwargs: object) -> object:
            info = real(path, *args, **kwargs)
            return _Other(info) if Path(str(path)).name == "dOCS" else info

        return fake

    monkeypatch.setattr(os, "stat", other_file(real_stat))
    monkeypatch.setattr(os, "lstat", other_file(real_lstat))
    assert probe_case_rule(folder("docs", root)) == ("exact", True)


def test_probe_tries_the_first_lettered_entry_first__ING_019(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The entry is tried before the root's own name: the entry's swapped name is looked up in
    the root's own directory, the root's name in its parent's (U8-F1). Every system plays a
    root whose parent folds (`dOCS` finds the root) while the root's own directory keeps case
    apart (`bETA.TXT` is not there): the entry decides, so the rule is `exact`."""
    root = tmp_path / "Docs"
    root.mkdir()
    (root / "Beta.txt").write_bytes(b"b")
    real = root.resolve(strict=True)
    fake_lookups(
        monkeypatch,
        {
            str(real.parent / "dOCS"): os.stat(real),
            str(real / "bETA.TXT"): FileNotFoundError,
        },
    )
    assert probe_case_rule(folder("docs", root)) == ("exact", True)
    # The reverse: the root's directory folds and the parent does not; the entry still decides.
    monkeypatch.undo()
    fake_lookups(
        monkeypatch,
        {
            str(real.parent / "dOCS"): FileNotFoundError,
            str(real / "bETA.TXT"): os.lstat(real / "Beta.txt"),
        },
    )
    assert probe_case_rule(folder("docs", root)) == ("fold", True)


def test_probe_tests_the_roots_own_file_system__ING_019(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A root with no lettered entry falls back to its own name only when it is on its parent's
    device; a root on another device (a mount point) never probes by its own name, since that
    lookup would test the parent's file system: the rule is the assumed default (U8-F1)."""
    default = "fold" if sys.platform in ("win32", "darwin") else "exact"  # ING-019's table
    root = tmp_path / "Mount"
    root.mkdir()
    (root / "123").write_bytes(b"x")  # an entry with no letter
    real = root.resolve(strict=True)
    parent_info = os.stat(real.parent)
    folding_parent = {str(real.parent / "mOUNT"): os.stat(real)}

    # Same device: the parent's answer is the root's, and here the parent folds.
    fake_lookups(monkeypatch, folding_parent)
    assert probe_case_rule(folder("mount", root)) == ("fold", True)
    fake_lookups(monkeypatch, {str(real.parent / "mOUNT"): FileNotFoundError})
    assert probe_case_rule(folder("mount", root)) == ("exact", True)
    monkeypatch.undo()

    # Another device than its parent: the folding parent is not consulted.
    other_device = _Stat(parent_info, st_dev=parent_info.st_dev + 1)
    fake_lookups(monkeypatch, {**folding_parent, str(real.parent): other_device})
    assert probe_case_rule(folder("mount", root)) == (default, False)
    # A lettered entry on that root still decides, whatever the parent says.
    monkeypatch.undo()
    (root / "Beta.txt").write_bytes(b"b")
    fake_lookups(
        monkeypatch,
        {
            **folding_parent,
            str(real.parent): other_device,
            str(real / "bETA.TXT"): FileNotFoundError,
        },
    )
    assert probe_case_rule(folder("mount", root)) == ("exact", True)

    # A parent that cannot be read: step (2) is skipped, not an error, and the root gets the
    # assumed default (ING-019 step 2, CH-091). `lstat` stays real, so resolution still works.
    monkeypatch.undo()
    (root / "Beta.txt").unlink()
    fake_lookups(monkeypatch, {**folding_parent, str(real.parent): PermissionError}, {})
    assert probe_case_rule(folder("mount", root)) == (default, False)


def test_probe_hard_link_at_the_swapped_name_is_exact__ING_019(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A directory that lists both an entry and its swapped name keeps case apart, even when
    the swapped name is a hard link to the entry (one device and inode): the rule is `exact`.
    A folding directory never lists both (U8-R6)."""
    root = tmp_path / "123"
    root.mkdir()
    entry = root / "Beta.txt"
    entry.write_bytes(b"b")
    try:
        os.link(entry, root / "bETA.TXT")
    except FileExistsError:
        pass  # the file system folds: the swapped name is the entry itself
    listed = sorted(os.listdir(root))
    if listed == ["Beta.txt", "bETA.TXT"]:  # a hard link at the swapped name
        assert os.lstat(root / "bETA.TXT").st_ino == os.lstat(entry).st_ino
        assert probe_case_rule(folder("n", root)) == ("exact", True)
    else:
        assert listed == ["Beta.txt"]
        assert probe_case_rule(folder("n", root)) == ("fold", True)

    # Played on every system: the listing holds both names and `lstat` gives one identity.
    real = root.resolve(strict=True)
    one = os.lstat(real / "Beta.txt")
    fake_lookups(monkeypatch, {}, {str(real / "bETA.TXT"): one})
    real_scandir = os.scandir

    @dataclass
    class _Entry:
        name: str

        def is_symlink(self) -> bool:
            return False

        def is_junction(self) -> bool:
            return False

    names: list[str] = []

    @contextmanager
    def listing_of(path: object) -> Iterator[list[_Entry]]:
        if os.fspath(path) == str(real):  # type: ignore[arg-type]
            yield [_Entry(name) for name in names]
        else:
            with real_scandir(path) as listing:  # type: ignore[arg-type]
                yield list(listing)  # type: ignore[misc]

    monkeypatch.setattr(os, "scandir", listing_of)
    names[:] = ["bETA.TXT", "Beta.txt"]
    assert probe_case_rule(folder("n", root)) == ("exact", True)
    # The same identity with only the entry listed is a folding directory.
    names[:] = ["Beta.txt"]
    assert probe_case_rule(folder("n", root)) == ("fold", True)


def test_probe_does_not_follow_a_link_at_the_swapped_name__ING_019(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A link at the swapped name is its own file: the probe compares `lstat` results (U8-F3).
    On a file system that keeps both names, a real link `dOCS -> Docs` gives `exact`; on a
    folding one the name is the root itself and the rule is `fold`. The second half plays the
    link on every system: `stat` of `dOCS` is the root, `lstat` of it is a link."""
    root = tmp_path / "Docs"
    root.mkdir()
    real = root.resolve(strict=True)
    swapped = real.parent / "dOCS"
    if os.path.lexists(swapped):  # the file system folds: no link can take that name
        assert probe_case_rule(folder("docs", root)) == ("fold", True)
    else:
        make_link(swapped, real)
        assert probe_case_rule(folder("docs", root)) == ("exact", True)
        if os.path.islink(swapped):
            os.unlink(swapped)
        else:  # a junction
            os.rmdir(swapped)

    entry = real / "Beta.txt"  # the same through the entry fallback: a link beside an entry
    entry.write_bytes(b"b")
    target = os.stat(real)
    link = _Stat(os.lstat(real), st_mode=stat.S_IFLNK | 0o777, st_ino=target.st_ino + 7)
    fake_lookups(
        monkeypatch,
        {str(swapped): target, str(real / "bETA.TXT"): os.stat(entry)},
        {str(swapped): link, str(real / "bETA.TXT"): _Stat(link, st_ino=link.st_ino + 1)},
    )
    assert probe_case_rule(folder("docs", root)) == ("exact", True)
    entry.unlink()
    assert probe_case_rule(folder("docs", root)) == ("exact", True)

    # Where `st_ino` is 0 resolved paths decide (CH-057), and resolving a link follows it: the
    # link at the swapped name is still its own file. Played on every system: `lstat` reports
    # a link with inode 0, and resolving it reaches the root.
    monkeypatch.undo()
    zero_inodes(monkeypatch)
    fake_lookups(monkeypatch, {}, {str(swapped): _Stat(link, st_ino=0)})
    real_readlink = os.readlink

    def readlink(path: object, *args: object, **kwargs: object) -> object:
        if os.fspath(path) == str(swapped):  # type: ignore[arg-type]
            return str(real)
        return real_readlink(path, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(os, "readlink", readlink)
    assert probe_case_rule(folder("docs", root)) == ("exact", True)


def test_probe_swaps_only_case_variants__ING_019(tmp_path: Path) -> None:
    """A letter is swapped only when its swap is a plain case variant that swaps back (`ı`,
    `ſ`, `ς` and the Kelvin sign are kept), and an ASCII letter is preferred when the name has
    one: `kısa` probes as `KıSA`, which a folding file system finds (U8-F8)."""
    swap = roots_module._swap_case
    assert swap("kısa") == "KıSA"
    assert swap("ı") is None and swap("0ı") is None
    assert swap("\u017f") is None  # long s
    assert swap("\u212a") is None  # Kelvin sign
    assert swap("Éa") == "ÉA"  # an ASCII letter is preferred
    assert swap("é") == "É"  # with none, a non-ASCII case variant is swapped
    assert swap("Straße") == "sTRAßE"

    folds = fs_folds_case(tmp_path)
    expected = "fold" if folds else "exact"
    named = tmp_path / "kısa"
    named.mkdir()
    assert probe_case_rule(folder("kisa", named)) == (expected, True)
    # An entry whose only letter has no plain case variant is passed over: `0ı` sorts first.
    digits = tmp_path / "456"
    digits.mkdir()
    create_exclusive(digits / "0ı")
    create_exclusive(digits / "Beta.txt")
    assert probe_case_rule(folder("digits", digits)) == (expected, True)


def test_probe_reads_identity_when_inode_is_zero__ING_019(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Where `st_ino` is 0 the probe compares resolved paths, so two directories both reported
    with inode 0 are not taken for one file (CH-057). What resolution gives decides the
    expectation: a system whose resolution returns the stored letter case (Windows) or a
    folding lookup that leaves the typed case (macOS), or two directories (Linux)."""
    root = tmp_path / "Docs"
    root.mkdir()
    try:
        (tmp_path / "dOCS").mkdir()
    except FileExistsError:
        pass  # a folding file system: the swapped name is the root itself
    same_resolved = str((tmp_path / "dOCS").resolve(strict=True)) == str(root.resolve(strict=True))
    zero_inodes(monkeypatch)
    assert probe_case_rule(folder("docs", root)) == ("fold" if same_resolved else "exact", True)


def test_canonical_uri_refuses_a_malformed_relative_path__ING_011(tmp_path: Path) -> None:
    root = folder("docs", tmp_path)
    for bad in ("", "a//b", "/a", "a/", "./a", "a/../b"):
        with pytest.raises(ValueError):
            canonical_uri(root, bad, "exact")
    assert canonical_uri(root, "a/b", "exact") == "folder:docs:a/b"


def test_record_written_once_when_another_declaration_won__ING_019(fx: Fx, tmp_path: Path) -> None:
    """Between the read and the short write another declaration recorded the name: the record
    stands and is used; nothing is written twice."""
    root = tmp_path / "Docs"
    root.mkdir()
    folds = fs_folds_case(tmp_path)
    other = "exact" if folds else "fold"

    @contextmanager
    def racing_write() -> Iterator[WriteTxn]:
        with fx.write() as txn:
            RootIdentities(txn).record(RootIdentity("docs", other, False, NOW))
            yield txn

    settled = settle_case_rules(
        [folder("docs", root)], read=fx.read, write=racing_write, now=lambda: NOW
    )
    assert dict(settled.rules) == {"docs": other}
    assert fx.identity("docs") == RootIdentity("docs", other, False, NOW)


def test_dry_run_settles_rules_without_a_record__ING_032(
    fx: Fx, probe_spy: list[tuple[str, int]], tmp_path: Path
) -> None:
    """With `record=False` (a dry run, ING-032) the rules are read and probed but nothing is
    written: no write transaction is opened, and a later real run probes again (U8-F10)."""
    root = tmp_path / "Docs"
    root.mkdir()
    expected = "fold" if fs_folds_case(tmp_path) else "exact"
    fx.record_rule("known", "exact" if expected == "fold" else "fold")
    opened: list[str] = []

    @contextmanager
    def no_write() -> Iterator[WriteTxn]:
        opened.append("write")
        with fx.write() as txn:
            yield txn

    roots = [folder("docs", root), folder("known", root)]
    dry = settle_case_rules(roots, read=fx.read, write=no_write, now=lambda: NOW, record=False)
    assert dict(dry.rules) == {"docs": expected, "known": "exact" if expected == "fold" else "fold"}
    assert opened == []
    assert fx.identity("docs") is None
    assert probe_spy == [("docs", 0)]
    real = fx.settle(roots)
    assert dict(real.rules) == dict(dry.rules)
    assert fx.identity("docs") == RootIdentity("docs", expected, True, NOW)
    assert probe_spy == [("docs", 0), ("docs", 0)]  # the dry run left no record to read


def test_assumed_record_is_probed_again_while_the_root_has_no_source__ING_019(
    fx: Fx, probe_spy: list[tuple[str, int]], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A rule recorded as `assumed` is probed again at each declaration while the root has no
    sources; a successful probe replaces it in one short write outside the probe, and once the
    root has sources, or the rule was probed, the record is final (CH-093)."""
    default = "fold" if sys.platform in ("win32", "darwin") else "exact"  # ING-019's table
    expected = "fold" if fs_folds_case(tmp_path) else "exact"
    other = "exact" if expected == "fold" else "fold"  # never what the probe will find
    top = tmp_path / "123"
    top.mkdir()
    bare = folder("bare", top)
    assert fx.settle([bare]).rules == {"bare": default}
    assert fx.identity("bare") == RootIdentity("bare", default, False, NOW)

    # A lettered entry arrives; the root still has no source.
    (top / "Beta.txt").write_bytes(b"b")
    probe_spy.clear()
    written: list[str] = []

    @contextmanager
    def counted_write() -> Iterator[WriteTxn]:
        written.append("write")
        with fx.write() as txn:
            yield txn

    # `flip` was assumed elsewhere with the rule this file system does not have (an imported
    # corpus, D-077), so its record and the probe's answer differ on every system.
    fx.record_rule("flip", other, probed=False)
    flip = folder("flip", top)

    # A dry run probes and reports the rules a real run would record, and writes nothing.
    dry = settle_case_rules(
        [bare, flip], read=fx.read, write=counted_write, now=lambda: LATER, record=False
    )
    assert dict(dry.rules) == {"bare": expected, "flip": expected}
    assert written == [] and probe_spy == [("bare", 0), ("flip", 0)]
    assert fx.identity("bare") == RootIdentity("bare", default, False, NOW)
    assert fx.identity("flip") == RootIdentity("flip", other, False, NOW)

    real = settle_case_rules([bare, flip], read=fx.read, write=counted_write, now=lambda: LATER)
    assert dict(real.rules) == {"bare": expected, "flip": expected} and real.unavailable == ()
    assert written == ["write"]  # one short write for both
    assert probe_spy == [("bare", 0), ("flip", 0)] * 2  # outside any transaction
    assert fx.identity("bare") == RootIdentity("bare", expected, True, LATER)
    assert fx.identity("flip") == RootIdentity("flip", expected, True, LATER)
    # Now probed: final, never probed again.
    probe_spy.clear()
    assert dict(fx.settle([bare, flip]).rules) == {"bare": expected, "flip": expected}
    assert probe_spy == []

    # An assumed record whose root has a source (active or removed) is final: not probed.
    for status in ("active", "removed"):
        name = f"held-{status}"
        fx.record_rule(name, other, probed=False)
        uri = f"folder:{name}:Beta.txt"
        with fx.store.write(name="test.source") as txn:
            txn.execute(
                "INSERT INTO sources (source_id, canonical_uri, uri_kind, status, first_seen_at)"
                " VALUES (?, ?, 'file', ?, ?)",
                (source_id(fx.record.corpus_uid, uri), uri, status, NOW),
            )
            fx.store.bump_epoch(txn, "ingest")
        assert dict(fx.settle([folder(name, top)]).rules) == {name: other}
        assert fx.identity(name) == RootIdentity(name, other, False, NOW)
    # A root named `held` is not held by the sources of `held-active` (the prefix ends at `:`).
    fx.record_rule("held", other, probed=False)
    assert dict(fx.settle([folder("held", top)]).rules) == {"held": expected}
    assert probe_spy == [("held", 0)]

    # An assumed record whose root cannot be read now keeps its rule: nothing is written and
    # the root is not reported unavailable here, since it has a rule (discovery reports it).
    fx.record_rule("away", other, probed=False)
    written.clear()
    away = settle_case_rules(
        [folder("away", tmp_path / "missing")], read=fx.read, write=counted_write, now=lambda: LATER
    )
    assert dict(away.rules) == {"away": other} and away.unavailable == ()
    assert written == []
    assert fx.identity("away") == RootIdentity("away", other, False, NOW)

    # Races in the short write: a source added, or another declaration's probe recorded,
    # between the read and the write; the record found in the write stands.
    for race in ("source", "probed"):
        name = f"race-{race}"
        fx.record_rule(name, other, probed=False)

        @contextmanager
        def racing_write(name: str = name, race: str = race) -> Iterator[WriteTxn]:
            with fx.write() as txn:
                if race == "source":
                    uri = f"folder:{name}:Beta.txt"
                    txn.execute(
                        "INSERT INTO sources (source_id, canonical_uri, uri_kind, status,"
                        " first_seen_at) VALUES (?, ?, 'file', 'active', ?)",
                        (source_id(fx.record.corpus_uid, uri), uri, NOW),
                    )
                    fx.store.bump_epoch(txn, "ingest")
                else:
                    RootIdentities(txn).replace_assumed(RootIdentity(name, other, True, NOW))
                yield txn

        settled = settle_case_rules(
            [folder(name, top)], read=fx.read, write=racing_write, now=lambda: LATER
        )
        assert dict(settled.rules) == {name: other}
        assert fx.identity(name) == RootIdentity(name, other, race == "probed", NOW)


def test_unreadable_root_is_not_probed_or_recorded__ING_019(
    fx: Fx, probe_spy: list[tuple[str, int]], tmp_path: Path
) -> None:
    """A root that cannot be read gets no rule and no record (an assumed rule recorded now
    would fix the wrong answer for good); the other roots are settled."""
    present = tmp_path / "Present"
    present.mkdir()
    settled = fx.settle([folder("gone", tmp_path / "missing"), folder("here", present)])
    assert settled.unavailable == ("gone",)
    assert set(settled.rules) == {"here"}
    assert fx.identity("gone") is None
    assert fx.identity("here") is not None


def test_loop_root_is_unavailable__ING_019(
    fx: Fx, probe_spy: list[tuple[str, int]], tmp_path: Path
) -> None:
    """A root that is a link loop (`la -> lb`, `lb -> la`) cannot be resolved: with no record it
    is `unavailable` and nothing is recorded, and an assumed record of it keeps its rule, on
    every Python (3.12 raises `RuntimeError` from `Path.resolve`, 3.13 an `OSError`); the other
    roots are settled (U8-S1)."""
    la, lb = tmp_path / "la", tmp_path / "lb"
    make_link(la, lb)
    make_link(lb, la)
    present = tmp_path / "Present"
    present.mkdir()
    with pytest.raises(OSError):
        probe_case_rule(folder("loopy", la))

    settled = fx.settle([folder("loopy", la), folder("here", present)])
    assert settled.unavailable == ("loopy",)
    assert set(settled.rules) == {"here"}
    assert fx.identity("loopy") is None
    assert fx.identity("here") is not None

    # An assumed record whose root became a loop keeps its rule and is not unavailable.
    fx.record_rule("kept", "exact" if fs_folds_case(tmp_path) else "fold", probed=False)
    probe_spy.clear()
    again = fx.settle([folder("kept", la), folder("here", present)])
    assert probe_spy == [("kept", 0)]  # it was probed again, and the loop kept its record
    assert again.unavailable == ()
    assert again.rules["kept"] == fx.identity("kept").case_rule  # type: ignore[union-attr]
    assert fx.identity("kept") == RootIdentity(
        "kept", "exact" if fs_folds_case(tmp_path) else "fold", False, NOW
    )


def test_name_declared_twice_is_settled_by_its_first_declaration__ING_019(
    fx: Fx, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Two declarations of one name (an `ingest` call that repeats a remembered root, ING-014)
    are probed once, by the first, and its answer is the one recorded (U8-S3). The probe is
    played: the first path answers `fold`, any other `exact`."""
    first, second = tmp_path / "first", tmp_path / "second"
    first.mkdir()
    second.mkdir()
    calls: list[Path] = []

    def played(root: Root) -> tuple[str, bool]:
        calls.append(root.path)
        return ("fold" if root.path == first else "exact"), True

    monkeypatch.setattr(roots_module, "probe_case_rule", played)

    # No record yet.
    settled = fx.settle([folder("twin", first), folder("twin", second)])
    assert calls == [first]
    assert dict(settled.rules) == {"twin": "fold"}
    assert fx.identity("twin") == RootIdentity("twin", "fold", True, NOW)

    # An assumed record with no sources is probed again, once, by the first declaration.
    calls.clear()
    fx.record_rule("assumed", "exact", probed=False)
    settled = fx.settle([folder("assumed", first), folder("assumed", second)])
    assert calls == [first]
    assert dict(settled.rules) == {"assumed": "fold"}
    assert fx.identity("assumed") == RootIdentity("assumed", "fold", True, NOW)


def test_probe_error_outside_oserror_propagates__ING_019(
    fx: Fx, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def broken(root: Root) -> tuple[str, bool]:
        raise RuntimeError("not a file system error")

    monkeypatch.setattr(roots_module, "probe_case_rule", broken)
    with pytest.raises(RuntimeError):
        fx.settle([folder("docs", tmp_path)])
    assert fx.identity("docs") is None


def test_moved_fixture_keeps_every_identifier__ING_019(
    fx: Fx, probe_spy: list[tuple[str, int]], tmp_path: Path
) -> None:
    folds = fs_folds_case(tmp_path)
    names = ["Readme.md", f"Notes/{DECOMPOSED}.md", "MixedCase/Sub/File.TXT", "lower.md"]

    for rule in ("fold", "exact"):
        name = f"tree-{rule}"
        before = tmp_path / f"{rule}-before"
        for rel in names:
            (before / rel).parent.mkdir(parents=True, exist_ok=True)
            create_exclusive(before / rel)
        # The first declaration was made where the file system had this rule.
        fx.record_rule(name, rule)
        rules_before = fx.settle([folder(name, before)]).rules
        uris_before = assign_uris(folder(name, before), walk_rel(before), rules_before[name]).uris

        after = tmp_path / "moved" / f"{rule}-after"
        after.parent.mkdir(exist_ok=True)
        os.replace(before, after)
        rules_after = fx.settle([folder(name, after)]).rules
        uris_after = assign_uris(folder(name, after), walk_rel(after), rules_after[name]).uris

        assert rules_before[name] == rules_after[name] == rule
        assert uris_after == uris_before
        assert len(uris_before) == len(names)
        assert all(unicodedata.is_normalized("NFC", uri) for uri in uris_before.values())
    assert probe_spy == []  # both names had a record

    # A collision under `fold`: what the directory holds decides.
    clash = tmp_path / "clash"
    clash.mkdir()
    create_exclusive(clash / "Readme.md")
    both = create_exclusive(clash / "README.md")
    assert both != folds
    listed = walk_rel(clash)
    result = assign_uris(folder("clash", clash), listed, "fold")
    assert set(result.uris.values()) == {"folder:clash:readme.md"}
    if both:
        assert list(result.uris) == ["README.md"]  # "E" sorts before "e"
        assert [(c.kept, c.skipped, c.code) for c in result.collisions] == [
            ("README.md", "Readme.md", "ING_CASE_COLLISION")
        ]
    else:
        assert result.collisions == ()


# --- ING-012: overlap by file identity -----------------------------------------------------------


def owners(roots: list[Root], found: dict[str, list[Path]]) -> dict[str, tuple[str, ...]]:
    """Each claimed file, by the owner's found path, mapped to its roots' names in order."""
    return {os.fspath(c.path): tuple(r.name for r in c.roots) for c in claim(roots, found).claims}


def test_first_declared_root_owns_overlap_and_tags_merge__ING_012(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ownership is decided from what each root's walk found, by file identity: the first
    declared root among those that reached a file owns it and their tags merge. A `file` root
    takes part like a folder root (U8-F5)."""
    shared = tmp_path / "Shared"
    (shared / "sub").mkdir(parents=True)
    target = shared / "sub" / "f.md"
    target.write_bytes(b"f")
    elsewhere = tmp_path / "Other"
    elsewhere.mkdir()
    (elsewhere / "g.md").write_bytes(b"g")

    link = tmp_path / "link"
    make_link(link, shared)
    through_link = link / "sub" / "f.md"
    a = folder("a", shared, tags=("alpha", "both"))
    b = folder("b", link, tags=("both", "beta"))
    other = folder("other", elsewhere, tags=("o",))
    found = {"a": [target], "b": [through_link], "other": [elsewhere / "g.md"]}

    for order, owner in (([a, b, other], a), ([b, a, other], b)):
        claims = claim(order, found).claims
        assert len(claims) == 2  # one source per file
        shared_claim = next(c for c in claims if c.owner != other)
        assert shared_claim.owner == owner
        assert shared_claim.path == found[owner.name][0]  # the owner's own path to it
        assert shared_claim.roots == tuple(r for r in order if r in (a, b))
        assert set(shared_claim.tags) == {"alpha", "both", "beta"}
        assert shared_claim.tags[: len(owner.tags)] == owner.tags  # the owner's tags first
        assert owner_of(order, found, through_link) == owner
        assert owner_of(order, found, target) == owner
    assert owner_of([a, b, other], found, elsewhere / "g.md") == other
    assert owner_of([a, b], found, elsewhere / "g.md") is None  # no declared root found it
    # A path that vanished after the walk is absent: reported as vanished, never claimed.
    gone = claim([a], {"a": [target, tmp_path / "vanished.md"]})
    assert [c.roots for c in gone.claims] == [(a,)]
    assert [(u.root, u.path) for u in gone.vanished] == [("a", tmp_path / "vanished.md")]
    assert gone.unreadable == ()

    # A file root takes part: declared first it owns the file, declared after it does not;
    # named directly or through a link.
    for file_path in (target, through_link):
        single = Root(kind="file", name="single", path=file_path, tags=("one",))
        with_file = {**found, "single": [file_path]}
        assert owner_of([single, a, b], with_file, target) == single
        assert owner_of([a, single, b], with_file, target) == a
        first = next(c for c in claim([single, b, a], with_file).claims if c.owner != other)
        assert first.owner == single and first.roots == (single, b, a)
        assert first.tags == ("one", "both", "beta", "alpha")

    # The same folder named with other letter case: on a folding file system it overlaps.
    upper = tmp_path / "SHARED"
    if fs_folds_case(tmp_path):
        c = folder("c", upper, tags=("gamma",))
        caps = {"c": [upper / "sub" / "f.md"], "a": [target]}
        (only,) = claim([c, a], caps).claims
        assert only.owner == c and only.tags == ("gamma", "alpha", "both")
    else:  # a case-sensitive file system: SHARED is another folder, no overlap
        (upper / "sub").mkdir(parents=True)
        (upper / "sub" / "f.md").write_bytes(b"F")
        c = folder("c", upper, tags=("gamma",))
        caps = {"c": [upper / "sub" / "f.md"], "a": [target]}
        assert owners([c, a], caps) == {
            os.fspath(upper / "sub" / "f.md"): ("c",),
            os.fspath(target): ("a",),
        }

    # st_ino reported as 0: the resolved paths decide (CH-057).
    zero_inodes(monkeypatch)
    for path in (target, through_link):
        assert owner_of([b, a], found, path) == b
        assert owner_of([a, b], found, path) == a
    # Two other files, both reporting inode 0 on one device, are not one file.
    assert len(claim([a, other], found).claims) == 2


def test_followed_link_overlap_owned_by_first_declared__ING_012(tmp_path: Path) -> None:
    """A root that follows links reaches a file through a link into another root's folder, or
    out of every root: ownership comes from what each walk found, not from where the file
    resolves (U8-F4)."""
    a_dir, b_dir, outside = tmp_path / "A", tmp_path / "B", tmp_path / "Outside"
    for top in (a_dir, b_dir, outside):
        top.mkdir()
    (b_dir / "f.md").write_bytes(b"f")
    (outside / "g.md").write_bytes(b"g")
    make_link(a_dir / "into-b", b_dir)
    make_link(a_dir / "out", outside)
    a = Root(kind="folder", name="a", path=a_dir, follow_symlinks=True, tags=("ta",))
    b = folder("b", b_dir, tags=("tb",))
    found = {"a": [a_dir / "into-b" / "f.md", a_dir / "out" / "g.md"], "b": [b_dir / "f.md"]}

    assert owners([a, b], found) == {
        os.fspath(a_dir / "into-b" / "f.md"): ("a", "b"),
        os.fspath(a_dir / "out" / "g.md"): ("a",),
    }
    assert owners([b, a], found) == {
        os.fspath(b_dir / "f.md"): ("b", "a"),
        os.fspath(a_dir / "out" / "g.md"): ("a",),
    }
    merged = {c.owner.name: c.tags for c in claim([a, b], found).claims if len(c.roots) == 2}
    assert merged == {"a": ("ta", "tb")}
    assert owner_of([b, a], found, b_dir / "f.md") == b
    assert owner_of([a, b], found, b_dir / "f.md") == a
    # Only `a` declared: it owns both files it reached, through either link.
    only_a = {"a": found["a"]}
    assert owners([a], only_a) == {
        os.fspath(a_dir / "into-b" / "f.md"): ("a",),
        os.fspath(a_dir / "out" / "g.md"): ("a",),
    }
    assert owner_of([a], only_a, outside / "g.md") == a


def test_one_root_two_paths_to_one_file__ING_012(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A file one root reaches by two paths (a hard link, a followed link inside the root) is
    one claim, at the first of those paths in sorted order of the raw relative paths, whatever
    order the walk found them in (CH-093), so its identifier never depends on the walk."""
    top = tmp_path / "A"
    (top / "v3").mkdir(parents=True)
    target = top / "v3" / "f.md"
    target.write_bytes(b"v3")
    make_link(top / "latest", top / "v3")  # a followed link inside the root
    paths = [top / "v3" / "f.md", top / "latest" / "f.md"]
    try:
        os.link(target, top / "copy.md")  # a hard link
        paths.append(top / "copy.md")
    except OSError:
        pass  # this file system has no hard links; the played half below covers it
    a = Root(kind="folder", name="a", path=top, follow_symlinks=True, tags=("ta",))
    b = folder("b", tmp_path / "B", tags=("tb",))
    expected = min(paths, key=lambda p: p.relative_to(top).as_posix())
    assert expected.relative_to(top).as_posix() in ("copy.md", "latest/f.md")
    for order in itertools.permutations(paths):
        result = claim([a], {"a": list(order)})
        assert [(c.owner, c.path, c.roots) for c in result.claims] == [(a, expected, (a,))]
        # With another root that found it too, the owner's path is still the sorted first.
        both = claim([b, a], {"a": list(order), "b": [target]})
        assert [(c.owner, c.path) for c in both.claims] == [(b, target)]
        assert claim([a, b], {"a": list(order), "b": [target]}).claims[0].path == expected

    # Sorted by the raw relative path with `/` between segments, on every system: `x/f.md`
    # sorts before `x0.md` (`/` is U+002F, `0` U+0030), though `\` (U+005C) would not.
    (top / "x").mkdir()
    (top / "x" / "f.md").write_bytes(b"x")
    (top / "x0.md").write_bytes(b"x0")
    plain = top / "x" / "f.md"
    fake_lookups(monkeypatch, {str(top / "x0.md"): os.stat(plain)})  # played as one file
    for order in ([top / "x0.md", plain], [plain, top / "x0.md"]):
        (only,) = claim([a], {"a": order}).claims
        assert only.path == plain
    # A path outside the root as declared (not what a walk gives) ranks by its own POSIX form
    # and is still claimed, never dropped.
    outside = tmp_path / "elsewhere.md"
    outside.write_bytes(b"e")
    assert [c.path for c in claim([a], {"a": [outside]}).claims] == [outside]


def test_claim_reports_an_unreadable_path__ING_012(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A found path that cannot be read is reported `unreadable` with its error, so the caller
    records `ING_FILE_UNREADABLE` and keeps the source (ING-352, ING-013); a path that vanished
    is reported `vanished`, and only that one is absent (U8-R3)."""
    top = tmp_path / "A"
    top.mkdir()
    fine, locked, gone = top / "fine.md", top / "locked.md", top / "gone.md"
    fine.write_bytes(b"f")
    locked.write_bytes(b"l")
    a = folder("a", top)
    found = {"a": [fine, locked, gone]}
    fake_lookups(monkeypatch, {str(locked): PermissionError}, {})
    result = claim([a], found)
    assert [c.path for c in result.claims] == [fine]
    assert [(u.root, u.path, u.error) for u in result.unreadable] == [
        ("a", locked, "PermissionError")
    ]
    assert [(u.root, u.path, u.error) for u in result.vanished] == [
        ("a", gone, "FileNotFoundError")
    ]
    # A path through a file that is not a folder is gone too, not unreadable.
    through = fine / "x.md"
    assert [u.path for u in claim([a], {"a": [through]}).vanished] == [through]
    # owner_of cannot say who owns a file it cannot read: the error propagates. An unrelated
    # unreadable file among the candidates does not matter (U8-S2).
    with pytest.raises(PermissionError):
        owner_of([a], found, locked)
    assert owner_of([a], {"a": [locked, fine]}, fine) == a
    assert owner_of([a], found, gone) is None
    monkeypatch.undo()

    # On disk: a folder that lists its files but may not be searched (mode 600), where the
    # system enforces it; what `stat` does decides the expectation.
    shut = tmp_path / "Shut"
    shut.mkdir()
    inside = shut / "f.md"
    inside.write_bytes(b"s")
    os.chmod(shut, 0o600)
    try:
        try:
            os.stat(inside)
            blocked = False
        except PermissionError:
            blocked = True
        result = claim([folder("s", shut)], {"s": [inside]})
        if blocked:
            assert result.claims == () and result.vanished == ()
            assert [(u.path, u.error) for u in result.unreadable] == [(inside, "PermissionError")]
        else:  # Windows, or an account the mode does not bind
            assert [c.path for c in result.claims] == [inside]
    finally:
        os.chmod(shut, 0o700)


def test_owner_of_agrees_with_claim_in_every_order__ING_012(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`owner_of` is defined through `claim`: the owner of a file is the owner of the claim
    that holds it, whatever the order of the walks or the roots, and it raises only when the
    asked path itself cannot be read. An unrelated unreadable file in an earlier root does not
    make it raise (U8-S2)."""
    a_dir, b_dir = tmp_path / "A", tmp_path / "B"
    a_dir.mkdir()
    b_dir.mkdir()
    locked, fine_a, f = a_dir / "locked.md", a_dir / "fine.md", b_dir / "f.md"
    for path in (locked, fine_a, f):
        path.write_bytes(b"x")
    a, b = folder("a", a_dir), folder("b", b_dir)
    fake_lookups(monkeypatch, {str(locked): PermissionError}, {})

    for a_walk in ([locked], [locked, fine_a], [fine_a, locked]):
        found = {"a": a_walk, "b": [f]}
        by_claim = {c.path: c.owner for c in claim([a, b], found).claims}
        assert by_claim[f] == b  # only `b` found it
        assert owner_of([a, b], found, f) == b
        if fine_a in a_walk:
            assert owner_of([a, b], found, fine_a) == by_claim[fine_a] == a
        with pytest.raises(PermissionError):
            owner_of([a, b], found, locked)  # the asked path itself cannot be read


# --- ING-014: rebasing a root --------------------------------------------------------------------


def test_rename_of_root_with_sources_refused__ING_014(fx: Fx, tmp_path: Path) -> None:
    uid = fx.record.corpus_uid
    seed_document(fx.store, uid, "folder:docs:guides/a.md")
    seed_document(fx.store, uid, "file:report")
    with fx.store.write(name="test.removed") as txn:  # a removed source still holds the name
        txn.execute(
            "INSERT INTO sources (source_id, canonical_uri, uri_kind, status, first_seen_at)"
            " VALUES (?, ?, 'file', 'removed', ?)",
            (source_id(uid, "folder:gone:x.md"), "folder:gone:x.md", NOW),
        )
        fx.store.bump_epoch(txn, "ingest")
    old_path, new_path = tmp_path / "old", tmp_path / "new"
    build_tree(old_path)
    shutil.copytree(old_path, new_path)

    docs = folder("docs", old_path)
    with fx.store.read() as txn:
        with pytest.raises(RagError) as refused:
            check_rename(txn, docs, folder("documents", old_path))
        assert refused.value.code == "ING_ROOT_NAME_FIXED"
        with pytest.raises(RagError) as refused_file:
            check_rename(
                txn,
                Root(kind="file", name="report", path=old_path / "a.md"),
                Root(kind="file", name="summary", path=old_path / "a.md"),
            )
        assert refused_file.value.code == "ING_ROOT_NAME_FIXED"
        with pytest.raises(RagError) as refused_removed:
            check_rename(txn, folder("gone", old_path), folder("went", old_path))
        assert refused_removed.value.code == "ING_ROOT_NAME_FIXED"

        # A path change keeps the name: allowed, and every identifier stays.
        moved = folder("docs", new_path)
        check_rename(txn, docs, moved)
        # Names without sources may change: "doc" is a prefix of "docs" but holds nothing,
        # and "rep" is a prefix of the file root "report".
        check_rename(txn, folder("doc", old_path), folder("doc2", old_path))
        check_rename(
            txn,
            Root(kind="file", name="rep", path=old_path / "a.md"),
            Root(kind="file", name="rep2", path=old_path / "a.md"),
        )
    for rule in ("fold", "exact"):
        assert (
            assign_uris(docs, walk_rel(old_path), rule).uris
            == assign_uris(moved, walk_rel(new_path), rule).uris
        )


# --- ING-011: names --------------------------------------------------------------------------


def test_default_name_is_unique_slug__ING_011() -> None:
    """A default name is the slug of the base name alone, never suffixed: it depends on nothing
    but the path (U8-F2). Uniqueness is `parse_roots`' refusal of a shared default."""
    assert default_name(Path("parent") / "My Docs") == "my-docs"
    assert default_name(Path("other") / "My Docs") == "my-docs"
    assert default_name(Path(f"{COMPOSED} Notes")) == "cafe-notes"
    assert default_name(Path(f"{DECOMPOSED} Notes")) == "cafe-notes"
    assert default_name(Path("report.PDF")) == "report-pdf"
    assert default_name(Path("--__--")) == "root"
    assert default_name(Path("???")) == "root"
    long = default_name(Path("x" * 80))
    assert long == "x" * 48
    assert default_name(Path("a" * 47 + "-b")) == "a" * 47  # no trailing hyphen
    for name in ("my-docs", "cafe-notes", long):
        assert SLUG.fullmatch(name)


def test_default_name_of_dot_and_dotdot_is_the_folder__ING_014(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The base name is the last component of the path made absolute and normalized without
    following links, so `.` and `..` name the folder they stand for (section 3.1, CH-091)."""
    inner = tmp_path / "My Projects" / "Field Notes"
    inner.mkdir(parents=True)
    target = tmp_path / "Target"
    target.mkdir()
    make_link(inner / "Alias", target)
    monkeypatch.chdir(inner)
    assert default_name(Path(".")) == "field-notes"
    assert default_name(Path("..")) == "my-projects"
    assert default_name(Path("Alias")) == "alias"  # the link's own name, not its target's
    assert default_name(Path("Alias") / "..") == "field-notes"  # `..` taken lexically
    assert default_name(Path("Alias") / ".") == "alias"
    assert default_name(Path("sub") / "Deep" / "..") == "sub"
    assert [r.name for r in parse_roots([{"kind": "folder", "path": "."}])] == ["field-notes"]
    assert parse_roots([{"kind": "folder", "path": "."}])[0].path == Path(".")  # as declared
    anchor = Path(os.path.abspath(os.sep))
    assert default_name(anchor) == "root"  # a file-system root has no base name


def test_parse_roots_names_and_defaults__ING_011(tmp_path: Path) -> None:
    value = [
        {"kind": "folder", "path": str(tmp_path / "a" / "Notes")},
        {"kind": "folder", "path": str(tmp_path / "b" / "Notes"), "tags": ["t"], "name": "b"},
        {"kind": "folder", "path": str(tmp_path / "c"), "name": "notes-c"},
        {"kind": "file", "path": str(tmp_path / "Report.md")},
        {
            "kind": "folder",
            "path": str(tmp_path / "d"),
            "name": "d",
            "include": ["*.md"],
            "exclude": ["drafts/"],
            "recursive": False,
            "follow_symlinks": True,
        },
    ]
    parsed = parse_roots(value)
    assert [r.name for r in parsed] == ["notes", "b", "notes-c", "report-md", "d"]
    assert [r.kind for r in parsed] == ["folder", "folder", "folder", "file", "folder"]
    assert parsed[0] == Root(
        kind="folder",
        name="notes",
        path=tmp_path / "a" / "Notes",
        include=(),
        exclude=(),
        recursive=True,
        follow_symlinks=False,
        tags=(),
    )
    assert parsed[1].tags == ("t",)
    assert parsed[4].include == ("*.md",) and parsed[4].exclude == ("drafts/",)
    assert parsed[4].recursive is False and parsed[4].follow_symlinks is True
    assert parse_roots([]) == []


def test_default_name_does_not_depend_on_other_roots__ING_014(tmp_path: Path) -> None:
    """For every sublist and every order of a list of unnamed roots, each root that parses gets
    the same name, so adding, removing or reordering a root never renames another (D-075,
    U8-F2). Two unnamed roots that would share a default name, or an unnamed root whose default
    is another root's explicit name, are refused with `ING_SOURCE_INVALID`."""
    tables = [
        {"kind": "folder", "path": str(tmp_path / "work" / "Notes")},
        {"kind": "folder", "path": str(tmp_path / "work" / "My Docs")},
        {"kind": "file", "path": str(tmp_path / "Report.md")},
        {"kind": "folder", "path": str(tmp_path / "home" / "Archive")},
    ]
    alone = {t["path"]: parse_roots([t])[0].name for t in tables}
    assert sorted(alone.values()) == ["archive", "my-docs", "notes", "report-md"]
    for size in range(1, len(tables) + 1):
        for chosen in itertools.permutations(tables, size):
            parsed = parse_roots(list(chosen))
            assert [r.name for r in parsed] == [alone[t["path"]] for t in chosen]

    clash = {"kind": "folder", "path": str(tmp_path / "home" / "Notes")}  # default "notes" too
    named = {"kind": "folder", "path": str(tmp_path / "x"), "name": "notes"}
    for other in (clash, named):
        for chosen in itertools.permutations([*tables, other]):
            with pytest.raises(RagError) as refused:
                parse_roots(list(chosen))
            assert refused.value.code == "ING_SOURCE_INVALID"
            assert "name" in str(refused.value.detail["reason"])
    # Naming one of the pair cures it, and the other keeps its default.
    cured = parse_roots([tables[0], {**clash, "name": "home-notes"}])
    assert [r.name for r in cured] == ["notes", "home-notes"]


@pytest.mark.parametrize(
    "value",
    [
        "not a list",
        ["not a table"],
        [{"kind": "folder"}],  # no path
        [{"kind": "folder", "path": ""}],
        [{"kind": "folder", "path": 3}],
        [{"kind": "url", "url": "https://example.org/"}],  # M7 (spec 03 section 21)
        [{"kind": "git", "path": "x", "name": "x"}],  # M7
        [{"kind": "pile", "path": "x"}],
        [{"path": "x"}],  # no kind
        [{"kind": "folder", "path": "x", "name": "Bad Name"}],
        [{"kind": "folder", "path": "x", "name": "-lead"}],
        [{"kind": "folder", "path": "x", "name": "y" * 49}],
        [
            {"kind": "folder", "path": "x", "name": "same"},
            {"kind": "file", "path": "y", "name": "same"},
        ],
        [{"kind": "folder", "path": "x", "colour": "blue"}],  # unknown key
        [{"kind": "file", "path": "x", "include": ["*.md"]}],  # not a key of a file root
        [{"kind": "folder", "path": "x", "include": "*.md"}],
        [{"kind": "folder", "path": "x", "exclude": ["a\\"]}],  # git rejects a trailing \
        [{"kind": "folder", "path": "x", "exclude": ["a\nb"]}],
        [{"kind": "folder", "path": "x", "recursive": "yes"}],
        [{"kind": "folder", "path": "x", "tags": [1]}],
        [{"kind": "folder", "path": "a/Notes"}, {"kind": "folder", "path": "b/notes"}],
        [{"kind": "folder", "path": "a/Notes"}, {"kind": "file", "path": "z", "name": "notes"}],
        [{"kind": "folder", "path": "/x/caf\udce9", "name": "a"}],  # not valid Unicode
        [{"kind": "file", "path": "/y/\ud800.md", "name": "b"}],
        [{"kind": "folder", "path": "x/\udcff"}],
    ],
)
def test_parse_roots_refuses_invalid_declarations__ING_011(value: object) -> None:
    with pytest.raises(RagError) as refused:
        parse_roots(value)
    assert refused.value.code == "ING_SOURCE_INVALID"


def test_parse_roots_refuses_a_path_that_is_not_unicode__ING_013() -> None:
    """A root `path` that is not valid Unicode is refused with `ING_SOURCE_INVALID`, naming the
    entry, so the absolute path of ING-061 always encodes (CH-091)."""
    for kind, path in (("folder", "/x/caf\udce9"), ("file", "/y/\ud800.md")):
        with pytest.raises(RagError) as refused:
            parse_roots(
                [{"kind": "folder", "path": "ok", "name": "ok"}, {"kind": kind, "path": path}]
            )
        assert refused.value.code == "ING_SOURCE_INVALID"
        assert refused.value.detail["source"] == 1
        assert "Unicode" in str(refused.value.detail["reason"])
    assert [r.name for r in parse_roots([{"kind": "folder", "path": "/x/日本 Ärger"}])] == ["arger"]
