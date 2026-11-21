"""The corpus store: open modes, transactions, the lease hook (Task 14)."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest

from retrellysrag.model.ids import source_id
from retrellysrag.model.records import CorpusRecord
from retrellysrag.storage import corpus as corpus_module
from retrellysrag.storage.corpus import LeaseLost, SqliteCorpusStore, set_lease_verifier
from tests.support.store_fixtures import make_registry

NOW = "2026-11-20T10:00:00.000Z"


@dataclass(frozen=True)
class Token:
    corpus_uid: str
    holder_id: str
    generation: int


@pytest.fixture
def record(data_home: Path) -> Iterator[CorpusRecord]:
    reg, _ = make_registry(data_home)
    yield reg.create_corpus("alpha")


@pytest.fixture
def cfg(data_home: Path):  # type: ignore[no-untyped-def]
    return make_registry(data_home)[1]


@pytest.fixture(autouse=True)
def _no_verifier() -> Iterator[None]:
    set_lease_verifier(None)
    yield
    set_lease_verifier(None)


def add_source(txn, uid: str, uri: str) -> str:  # type: ignore[no-untyped-def]
    sid = source_id(uid, uri)
    txn.execute(
        "INSERT INTO sources (source_id, canonical_uri, uri_kind, status, first_seen_at)"
        " VALUES (?, ?, 'file', 'active', ?)",
        (sid, uri, NOW),
    )
    return sid


def test_open_read_write_and_meta__STO_050(record: CorpusRecord, cfg) -> None:  # type: ignore[no-untyped-def]
    store = SqliteCorpusStore.open(record, "write", cfg)
    try:
        meta = store.meta()
        assert meta.corpus_uid == record.corpus_uid and meta.corpus_id == "alpha"
        assert meta.schema_version == 1 and meta.min_compatible_version >= 1
        assert meta.created_at == record.created_at or meta.created_at.endswith("Z")
        with store.write(name="job_row") as txn:
            txn.execute("INSERT INTO corpus_meta (key, value) VALUES (?, ?)", ("probe", "é value"))
        with store.read() as rtxn:
            rows = rtxn.query("SELECT value FROM corpus_meta WHERE key = ?", ("probe",))
        assert rows == [("é value",)]
    finally:
        store.close()


def test_read_mode_refuses_writes__STO_050(record: CorpusRecord, cfg) -> None:  # type: ignore[no-untyped-def]
    SqliteCorpusStore.open(record, "write", cfg).close()  # make sure the file is current
    store = SqliteCorpusStore.open(record, "read", cfg)
    try:
        assert store.meta().corpus_id == "alpha"
        with pytest.raises(RuntimeError):
            with store.write(name="nope"):
                pass
    finally:
        store.close()


def test_open_checks_the_directory__STO_234(
    record: CorpusRecord,
    cfg,
    monkeypatch: pytest.MonkeyPatch,  # type: ignore[no-untyped-def]
) -> None:
    seen: list[Path] = []
    real = corpus_module.ensure_data_home

    def spy(path: Path, *, allow_unsafe: bool):  # type: ignore[no-untyped-def]
        seen.append(Path(path))
        return real(path, allow_unsafe=allow_unsafe)

    monkeypatch.setattr(corpus_module, "ensure_data_home", spy)
    SqliteCorpusStore.open(record, "write", cfg).close()
    assert seen == [record.path]


def test_content_write_needs_a_held_lease__STO_053(record: CorpusRecord, cfg) -> None:  # type: ignore[no-untyped-def]
    store = SqliteCorpusStore.open(record, "write", cfg)
    token = Token(record.corpus_uid, "wk_test", 1)
    try:
        with pytest.raises(LeaseLost):
            with store.write(name="doc", content=True):
                pass
        # With no verifier installed (Task 17 installs it) a token alone is not enough.
        with pytest.raises(LeaseLost):
            with store.write(name="doc", content=True, lease=token):
                pass

        calls: list[object] = []

        def verifier(tok: object) -> bool:
            calls.append(tok)
            return getattr(tok, "generation", 0) == 1

        set_lease_verifier(verifier)
        with store.write(name="doc", content=True, lease=token) as txn:
            add_source(txn, record.corpus_uid, "file:a")
            store.bump_epoch(txn, "document")
        assert calls == [token]
        with pytest.raises(LeaseLost):
            with store.write(name="doc", content=True, lease=Token(record.corpus_uid, "wk", 2)):
                pass
        # A write that is not content needs no lease.
        with store.write(name="settings"):
            pass
    finally:
        store.close()


def test_change_and_epoch_commit_together__STO_060(record: CorpusRecord, cfg) -> None:  # type: ignore[no-untyped-def]
    store = SqliteCorpusStore.open(record, "write", cfg)
    try:
        with pytest.raises(ZeroDivisionError):
            with store.write(name="doc") as txn:
                add_source(txn, record.corpus_uid, "file:a")
                store.bump_epoch(txn, "document")
                1 / 0  # noqa: B018
        with store.read() as rtxn:
            assert rtxn.query("SELECT count(*) FROM sources") == [(0,)]
        assert store.epoch().epoch == 1

        with store.write(name="doc") as txn:
            add_source(txn, record.corpus_uid, "file:a")
            store.bump_epoch(txn, "document")
        with store.read() as rtxn:
            assert rtxn.query("SELECT count(*) FROM sources") == [(1,)]
        assert store.epoch().epoch == 2
    finally:
        store.close()


def test_store_is_closed_cleanly__STO_017(record: CorpusRecord, cfg) -> None:  # type: ignore[no-untyped-def]
    store = SqliteCorpusStore.open(record, "write", cfg)
    store.close()
    store.close()  # closing twice is harmless
    conn = sqlite3.connect(record.path / "corpus.db")
    conn.execute("SELECT 1").fetchall()
    conn.close()
