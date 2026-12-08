"""The corpus store: open modes, transactions, the lease hook, the corpus fence (Task 14).

The corpus fence (STO-197) is the `corpus_meta` row `lease_generation`. These tests set it with
plain writes, standing in for acquire step 6 of a holder.
"""

from __future__ import annotations

import logging
import sqlite3
import time
from collections.abc import Iterator
from dataclasses import dataclass, replace
from pathlib import Path

import pytest

from retrellysrag.model.errors import RagError
from retrellysrag.model.ids import source_id
from retrellysrag.model.records import CorpusRecord
from retrellysrag.storage import corpus as corpus_module
from retrellysrag.storage.corpus import (
    LeaseLost,
    SqliteCorpusStore,
    set_lease_lost_handler,
    set_lease_verifier,
)
from retrellysrag.storage.migrate import Migrator
from tests.support.store_fixtures import make_corpus, make_registry

NOW = "2026-11-20T10:00:00.000Z"


@dataclass(frozen=True)
class Token:
    corpus_uid: str
    holder_id: str
    generation: int


@pytest.fixture
def record(data_home: Path) -> Iterator[CorpusRecord]:
    reg, _ = make_registry(data_home)
    yield make_corpus(reg, "alpha")


@pytest.fixture
def cfg(data_home: Path):  # type: ignore[no-untyped-def]
    return make_registry(data_home)[1]


def set_fence(store: SqliteCorpusStore, generation: int) -> None:
    """Set the corpus fence as a holder's step 6 would (a plain write, no lease)."""
    with store.write(name="test.fence") as txn:
        txn.execute(
            "UPDATE corpus_meta SET value = ? WHERE key = 'lease_generation'", (str(generation),)
        )


def count_sources(store: SqliteCorpusStore) -> int:
    with store.read() as txn:
        return int(txn.query("SELECT count(*) FROM sources")[0][0])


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
        highest = Migrator("corpus").known()[-1].version
        assert meta.schema_version == highest and meta.min_compatible_version >= 1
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


def test_open_refuses_a_synced_directory__STO_234(
    record: CorpusRecord, cfg, tmp_path: Path
) -> None:  # type: ignore[no-untyped-def]
    synced = tmp_path / "Dropbox" / "alpha"
    synced.mkdir(parents=True)
    with pytest.raises(RagError) as caught:
        SqliteCorpusStore.open(replace(record, path=synced), "write", cfg)
    assert caught.value.code == "STO_PATH_SYNCED"
    assert list(synced.iterdir()) == []  # refused before any file is created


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

        set_fence(store, 1)  # the token's generation is the corpus's (STO-197)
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
    set_fence(store, 1)  # a committed write: the connection has a WAL behind it
    wal = Path(f"{record.path / 'corpus.db'}-wal")
    assert wal.exists()
    store.close()
    store.close()  # closing twice is harmless
    assert not wal.exists()  # the last connection closed and checkpointed the log
    with pytest.raises(RuntimeError, match="closed"):  # and the store refuses further use
        store.read().__enter__()


def test_fence_is_checked_inside_the_write_transaction__STO_197(
    record: CorpusRecord,
    cfg,  # type: ignore[no-untyped-def]
    caplog: pytest.LogCaptureFixture,
) -> None:
    store = SqliteCorpusStore.open(record, "write", cfg)
    successor = SqliteCorpusStore.open(record, "write", cfg)  # another holder's connection
    try:
        set_fence(store, 1)
        token = Token(record.corpus_uid, "wk_old", 1)
        lost: list[tuple[object, bool]] = []
        set_lease_lost_handler(lambda tok: lost.append((tok, store._connection().in_transaction)))

        def verifier(tok: object) -> bool:
            # A successor raises the fence after the holder's own check and before its
            # BEGIN IMMEDIATE: only a check inside the transaction can see it.
            set_fence(successor, 2)
            return True

        set_lease_verifier(verifier)
        caplog.set_level(logging.WARNING, logger="retrellysrag.storage.corpus")
        ran: list[int] = []
        with pytest.raises(LeaseLost):
            with store.write(name="doc", content=True, lease=token) as txn:
                ran.append(1)
                add_source(txn, record.corpus_uid, "file:a")
                store.bump_epoch(txn, "document")
        assert ran == []  # refused before any other statement of the transaction
        assert count_sources(store) == 0 and store.epoch().epoch == 1
        assert lost == [(token, False)]  # told after the rollback (STO-195)
        refusals = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
        assert any("generation=1" in m and "stored=2" in m for m in refusals), refusals

        # Every lease-carrying write is fenced, content or not.
        set_lease_verifier(lambda tok: True)
        with pytest.raises(LeaseLost):
            with store.write(name="job.claim", lease=token):
                pass
        current = Token(record.corpus_uid, "wk_new", 2)
        with store.write(name="doc", content=True, lease=current) as txn:
            add_source(txn, record.corpus_uid, "file:b")
            store.bump_epoch(txn, "document")
        assert count_sources(store) == 1
        # With no fence row there is no current generation: every lease-carrying write fails.
        with store.write(name="test.drop") as txn:
            txn.execute("DELETE FROM corpus_meta WHERE key = 'lease_generation'")
        with pytest.raises(LeaseLost):
            with store.write(name="job.claim", lease=current):
                pass
        # A write that carries no lease has no fence check (STO-053 exceptions).
        with store.write(name="job.enqueue"):
            pass
    finally:
        store.close()
        successor.close()


def test_fence_check_before_file_work__STO_197(record: CorpusRecord, cfg) -> None:  # type: ignore[no-untyped-def]
    """The read-side check a holder runs before work outside the database (STO-143)."""
    store = SqliteCorpusStore.open(record, "write", cfg)
    try:
        set_fence(store, 3)
        lost: list[object] = []
        set_lease_lost_handler(lost.append)
        with pytest.raises(LeaseLost):  # no lease check installed: nothing is held
            store.fence_check(Token(record.corpus_uid, "wk", 3))
        lost.clear()
        set_lease_verifier(lambda tok: True)
        store.fence_check(Token(record.corpus_uid, "wk", 3))
        assert lost == []
        stale = Token(record.corpus_uid, "wk", 2)
        with pytest.raises(LeaseLost):
            store.fence_check(stale)
        assert lost == [stale]
        assert not store._connection().in_transaction
    finally:
        store.close()


def test_read_on_a_write_store_refuses_writes__STO_051(record: CorpusRecord, cfg) -> None:  # type: ignore[no-untyped-def]
    """A read transaction is never upgraded to a write, also on a store opened for writing."""
    store = SqliteCorpusStore.open(record, "write", cfg)
    try:
        with pytest.raises(sqlite3.Error):
            with store.read() as txn:
                txn.execute(
                    "INSERT INTO sources (source_id, canonical_uri, uri_kind, status,"
                    " first_seen_at) VALUES ('src_x', 'file:x', 'file', 'active', ?)",
                    (NOW,),
                )
        assert count_sources(store) == 0 and store.epoch().epoch == 1
        # The connection writes again afterwards, and reads still read.
        with store.write(name="doc") as txn:
            add_source(txn, record.corpus_uid, "file:a")
            store.bump_epoch(txn, "document")
        assert count_sources(store) == 1
    finally:
        store.close()


def test_only_declared_writes_are_exempt_from_the_bound__STO_051(
    record: CorpusRecord,
    cfg,  # type: ignore[no-untyped-def]
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Only the document commit, propagation and the swaps may run past the 1 s bound."""
    assert corpus_module.WRITE_BOUND_S == 1.0
    monkeypatch.setattr(corpus_module, "WRITE_BOUND_S", 0.05)
    caplog.set_level(logging.WARNING, logger="retrellysrag.storage.sqlite")
    store = SqliteCorpusStore.open(record, "write", cfg)
    try:
        set_fence(store, 1)
        set_lease_verifier(lambda tok: True)
        token = Token(record.corpus_uid, "wk", 1)
        with store.write(name="slow.content", lease=token, content=True):
            time.sleep(0.1)  # a content write is not exempt by being content
        with store.write(name="slow.plain"):
            time.sleep(0.1)
        for kind in ("document", "propagation", "swap"):
            with store.write(name=f"slow.{kind}", lease=token, content=True, exempt=kind):
                time.sleep(0.1)
        with pytest.raises(ValueError):
            with store.write(name="slow.other", exempt="other"):  # type: ignore[arg-type]
                pass
        warned = " ".join(r.getMessage() for r in caplog.records)
        assert "slow.content" in warned and "slow.plain" in warned
        assert not any(f"slow.{k}" in warned for k in ("document", "propagation", "swap"))
    finally:
        store.close()
