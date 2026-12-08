"""The template databases behind `make_registry`, `make_env` and `open_db` (I1 Task 11).

Choice 6 of the I1 plan: one migrated registry, corpus and query-log database per worker,
copied for each test, with the copy's own identity written after the copy. These tests hold
the copy to what a database made by the migration scripts and `create_corpus` is: at the
head migration, independent of every other copy, and carrying its own `corpus_uid`,
`corpus_id`, `created_at` and registry row. The tests are support self-tests; the
requirement each one names is the storage rule the copy must keep (STO-017, STO-250, STO-253).
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from retrellysrag.storage import migrate
from retrellysrag.storage.migrate import Migrator
from retrellysrag.storage.sqlite import APPLICATION_ID, DbKind
from tests.support.db_fixtures import snapshot, templates
from tests.support.maint_fixtures import make_env, seed_document, table_counts
from tests.support.schema_fixtures import db_path, open_db
from tests.support.store_fixtures import make_registry

KINDS: tuple[DbKind, ...] = ("corpus", "registry", "querylog")


def _schema(path: Path) -> list[tuple[str, str, str]]:
    """Every object of the database with its SQL, in a stable order."""
    conn = sqlite3.connect(path)
    try:
        return [
            (str(t), str(n), str(s))
            for t, n, s in conn.execute(
                "SELECT type, name, sql FROM sqlite_master ORDER BY type, name"
            )
        ]
    finally:
        conn.close()


def _pragma(path: Path, name: str) -> object:
    conn = sqlite3.connect(path)
    try:
        return conn.execute(f"PRAGMA {name}").fetchone()[0]
    finally:
        conn.close()


def _meta(path: Path) -> dict[str, str]:
    conn = sqlite3.connect(path)
    try:
        return {str(k): str(v) for k, v in conn.execute("SELECT key, value FROM corpus_meta")}
    finally:
        conn.close()


def _tree(directory: Path) -> list[str]:
    return sorted(p.relative_to(directory).as_posix() for p in directory.rglob("*"))


@pytest.mark.parametrize("kind", KINDS)
def test_template_is_at_the_head_migration__STO_253(kind: DbKind) -> None:
    template = templates().path(kind)
    head = Migrator(kind).known()[-1].version
    assert _pragma(template, "user_version") == head
    assert _pragma(template, "application_id") == APPLICATION_ID[kind]  # STO-250
    # Closed cleanly: one file, so a copy of the file is the whole database.
    assert not Path(f"{template}-wal").exists()
    assert not Path(f"{template}-shm").exists()


def test_the_template_has_no_identity_to_share__STO_017() -> None:
    # `corpus_meta` is written after each copy; a template that held a uid would hand it to
    # every corpus of the run.
    assert {"corpus_uid", "corpus_id", "created_at"}.isdisjoint(_meta(templates().path("corpus")))


def test_no_migration_script_runs_for_a_copy__STO_253(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    make_env(tmp_path / "warm")  # whatever is built once per worker is built here
    open_db("querylog", tmp_path / "warm").close()
    applied: list[str] = []
    real = Migrator._apply_script

    def counting(self: Migrator, conn: sqlite3.Connection, migration: migrate.Migration) -> None:
        applied.append(f"{self.kind}:{migration.version}")
        real(self, conn, migration)

    monkeypatch.setattr(Migrator, "_apply_script", counting)
    registry, _, _, store = make_env(tmp_path / "home")
    store.close()
    open_db("corpus", tmp_path / "other").close()
    open_db("registry", tmp_path / "other2").close()
    assert registry.list_corpora()
    assert applied == []


def test_two_copies_are_independent__STO_017(tmp_path: Path) -> None:
    _, _, _, first = make_env(tmp_path / "a")
    _, _, record, second = make_env(tmp_path / "b")
    before = table_counts(first)
    seed_document(second, record.corpus_uid)
    assert table_counts(second)["sources"] == 1
    assert table_counts(first) == before  # a write in one copy is not seen in the other
    third = make_env(tmp_path / "c")[3]
    assert table_counts(third)["sources"] == 0  # nor does it reach copies made later
    for store in (first, second, third):
        store.close()


def test_registry_copies_are_independent__STO_017(tmp_path: Path) -> None:
    left, _ = make_registry(tmp_path / "a")
    right, _ = make_registry(tmp_path / "b")
    left.create_corpus("alpha")
    assert [r.corpus_id for r in left.list_corpora()] == ["alpha"]
    assert right.list_corpora() == []
    assert make_registry(tmp_path / "c")[0].list_corpora() == []


def test_two_corpora_in_one_test_have_their_own_identity__STO_017(tmp_path: Path) -> None:
    registry, _, first, first_store = make_env(tmp_path / "home", "alpha")
    _, _, second, second_store = make_env(tmp_path / "home", "beta")
    assert first.corpus_uid != second.corpus_uid
    assert (first.corpus_id, second.corpus_id) == ("alpha", "beta")
    for record in (first, second):
        meta = _meta(record.path / "corpus.db")
        assert meta["corpus_uid"] == record.corpus_uid
        assert meta["corpus_id"] == record.corpus_id
        assert meta["created_at"] == record.created_at
    assert {r.corpus_uid for r in registry.list_corpora()} == {first.corpus_uid, second.corpus_uid}
    first_store.close()
    second_store.close()


def test_a_corpus_is_registered_at_the_copys_own_path__STO_016(tmp_path: Path) -> None:
    home = tmp_path / "home"
    registry, _, first, first_store = make_env(home, "alpha")
    _, _, second, second_store = make_env(home, "beta")
    assert first.path == home / "corpora" / "alpha"
    assert second.path == home / "corpora" / "beta"
    for record in (first, second):
        row = registry.get_corpus(record.corpus_id)
        assert row.path == record.path
        assert (row.path / "corpus.db").is_file()
        assert registry.corpus_dir(record.corpus_uid) == record.path
    assert registry.get_corpus("alpha").state == "active"
    first_store.close()
    second_store.close()


def test_a_copy_equals_the_database_the_scripts_make__STO_253(tmp_path: Path) -> None:
    """Every kind: the copy has the schema, `application_id`, `user_version`, `auto_vacuum`,
    journal mode and files of a database made from scratch with the shipped scripts."""
    scratch = tmp_path / "scratch"
    for kind in KINDS:
        from_scripts = db_path(kind, scratch)
        from_scripts.parent.mkdir(parents=True, exist_ok=True)
        Migrator(kind).open_for_write(
            from_scripts, snapshot(scratch), backup_dir=from_scripts.parent / "backups"
        ).close()
        copy = db_path(kind, tmp_path / "copy")
        open_db(kind, tmp_path / "copy").close()
        assert _schema(copy) == _schema(from_scripts), kind
        for name in ("application_id", "user_version", "auto_vacuum", "journal_mode"):
            assert _pragma(copy, name) == _pragma(from_scripts, name), (kind, name)
        assert _tree(copy.parent) == _tree(from_scripts.parent), kind
        assert copy.stat().st_mode == from_scripts.stat().st_mode, kind  # SEC-220: 0600


def test_a_template_corpus_is_laid_out_like_a_created_one__STO_017(tmp_path: Path) -> None:
    registry, _ = make_registry(tmp_path / "home")
    created = registry.create_corpus("real")
    _, _, copied, store = make_env(tmp_path / "home", "copy")
    store.close()
    assert _tree(copied.path) == [p.replace("real", "copy") for p in _tree(created.path)]
    assert _schema(copied.path / "corpus.db") == _schema(created.path / "corpus.db")
    assert sorted(_meta(copied.path / "corpus.db")) == sorted(_meta(created.path / "corpus.db"))
    assert (copied.location_kind, copied.state) == (created.location_kind, created.state)
    assert copied.path.stat().st_mode == created.path.stat().st_mode  # SEC-220
