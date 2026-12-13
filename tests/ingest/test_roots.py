"""Roots and source identity (M1 P2 Task 12; spec 03 ING-011, ING-012, ING-014, ING-019).

Every test runs on every system. Where systems differ (whether a file system folds case,
whether it keeps two Unicode forms of one name apart, whether this account may create a
symbolic link) the test asks the file system what it did and branches on the answer, never on
the platform: an oracle creates a name and then tries to create its other form exclusively. The
one platform-dependent expectation is the system default of ING-019's assumed rule, which the
spec defines per system. Fixture trees are built by the tests.
"""

from __future__ import annotations

import os
import re
import shutil
import sys
import unicodedata
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import pytest

from retrellysrag.ingest import roots as roots_module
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
SLUG = re.compile(r"[a-z0-9][a-z0-9-]{0,47}")
COMPOSED = "café"  # é as one code point (NFC)
DECOMPOSED = "café"  # e followed by a combining acute accent (NFD)


# --- helpers -----------------------------------------------------------------------------------


def folder(name: str, path: Path, *, tags: tuple[str, ...] = (), recursive: bool = True) -> Root:
    return Root(kind="folder", name=name, path=path, tags=tags, recursive=recursive)


def fs_folds_case(scratch: Path) -> bool:
    """Oracle: does the file system under `scratch` ignore case? Create a name, then try to
    create its upper-case form exclusively."""
    probe = scratch / "case-oracle"
    probe.mkdir(parents=True, exist_ok=True)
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

    def settle(self, roots: list[Root]) -> roots_module.CaseRules:
        return settle_case_rules(roots, read=self.read, write=self.write, now=lambda: NOW)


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

    # A second declaration of the same names reads the record and does not probe.
    probe_spy.clear()
    again = fx.settle([folder("docs", tmp_path / "moved"), *roots[1:]])
    assert dict(again.rules) == dict(settled.rules)
    assert probe_spy == []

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

    real_stat = os.stat

    class _Other:
        def __init__(self, real: os.stat_result) -> None:
            self._real = real
            self.st_ino = real.st_ino + 1

        def __getattr__(self, name: str) -> object:
            return getattr(self._real, name)

    def other_file(path: object, *args: object, **kwargs: object) -> object:
        info = real_stat(path, *args, **kwargs)  # type: ignore[arg-type]
        return _Other(info) if Path(str(path)).name == "dOCS" else info

    monkeypatch.setattr(os, "stat", other_file)
    assert probe_case_rule(folder("docs", root)) == ("exact", True)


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


def test_first_declared_root_owns_overlap_and_tags_merge__ING_012(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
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

    for path in (target, through_link):
        assert owner_of([a, b, other], path) == a
        assert owner_of([b, a, other], path) == b
        found = claim([a, b, other], path)
        assert found is not None and found.owner == a
        assert found.tags == ("alpha", "both", "beta")
    assert owner_of([a, b], elsewhere / "g.md") is None
    assert owner_of([other, a], elsewhere / "g.md") == other
    flat = folder("flat", shared, recursive=False)
    assert owner_of([flat], target) is None  # not reachable through a non-recursive root

    # The same folder named with other letter case: on a folding file system it overlaps.
    upper = tmp_path / "SHARED"
    if fs_folds_case(tmp_path):
        c = folder("c", upper, tags=("gamma",))
        found = claim([c, a], target)
        assert found is not None and found.owner == c and found.tags == ("gamma", "alpha", "both")
    else:  # a case-sensitive file system: SHARED is another folder, no overlap
        (upper / "sub").mkdir(parents=True)
        (upper / "sub" / "f.md").write_bytes(b"F")
        c = folder("c", upper, tags=("gamma",))
        assert owner_of([c, a], target) == a
        assert owner_of([a, c], upper / "sub" / "f.md") == c

    # st_ino reported as 0: the resolved paths decide (CH-057).
    zero_inodes(monkeypatch)
    for path in (target, through_link):
        assert owner_of([b, a], path) == b
        assert owner_of([a, b], path) == a
    # Two other folders, both reporting inode 0 on one device, are not one file.
    assert owner_of([other], target) is None
    assert owner_of([a], elsewhere / "g.md") is None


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
    assert default_name(Path("parent") / "My Docs", ()) == "my-docs"
    assert default_name(Path("My Docs"), {"my-docs"}) == "my-docs-2"
    assert default_name(Path("My Docs"), {"my-docs", "my-docs-2"}) == "my-docs-3"
    assert default_name(Path(f"{COMPOSED} Notes"), ()) == "cafe-notes"
    assert default_name(Path(f"{DECOMPOSED} Notes"), ()) == "cafe-notes"
    assert default_name(Path("report.PDF"), ()) == "report-pdf"
    assert default_name(Path("--__--"), ()) == "root"
    assert default_name(Path("???"), {"root"}) == "root-2"
    long = default_name(Path("x" * 80), ())
    assert long == "x" * 48
    long_taken = default_name(Path("x" * 80), {"x" * 48})
    assert long_taken == "x" * 46 + "-2"
    for name in ("my-docs", "cafe-notes", long, long_taken):
        assert SLUG.fullmatch(name)


def test_parse_roots_names_and_defaults__ING_011(tmp_path: Path) -> None:
    value = [
        {"kind": "folder", "path": str(tmp_path / "a" / "Notes")},
        {"kind": "folder", "path": str(tmp_path / "b" / "Notes"), "tags": ["t"]},
        {"kind": "folder", "path": str(tmp_path / "c"), "name": "notes"},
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
    # An explicit name is reserved first; defaults take the next free slug in order.
    assert [r.name for r in parsed] == ["notes-2", "notes-3", "notes", "report-md", "d"]
    assert [r.kind for r in parsed] == ["folder", "folder", "folder", "file", "folder"]
    assert parsed[0] == Root(
        kind="folder",
        name="notes-2",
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
    ],
)
def test_parse_roots_refuses_invalid_declarations__ING_011(value: object) -> None:
    with pytest.raises(RagError) as refused:
        parse_roots(value)
    assert refused.value.code == "ING_SOURCE_INVALID"
