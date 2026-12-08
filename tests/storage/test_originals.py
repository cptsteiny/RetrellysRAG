"""The originals store (STO-003, STO-061, STO-140, STO-142, STO-143, STO-288), Task 15."""

from __future__ import annotations

import errno
import hashlib
import io
import json
import os
from collections.abc import Iterator
from pathlib import Path

import pytest

from retrellysrag.model.errors import RagError
from retrellysrag.model.records import CorpusRecord
from retrellysrag.storage import durable
from retrellysrag.storage import originals as originals_module
from retrellysrag.storage.corpus import LeaseLost, SqliteCorpusStore, set_lease_verifier
from retrellysrag.storage.originals import DirOriginalsStore, PutResult
from retrellysrag.storage.texts import ref_count
from tests.support.originals_fixtures import add_text_chunk_origin, add_version
from tests.support.store_fixtures import make_corpus, make_registry

ABC = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"


class Token:
    corpus_uid = "uid"
    holder_id = "holder"
    generation = 1


@pytest.fixture(autouse=True)
def _lease_verifier() -> Iterator[None]:
    """Task 17 installs the real verifier; these tests install one that accepts every token."""
    set_lease_verifier(lambda token: True)
    yield
    set_lease_verifier(None)


def _set_fence(store: SqliteCorpusStore, generation: int) -> None:
    """The corpus fence (STO-197) as a holder's acquire step 6 leaves it."""
    with store.write(name="test.fence") as txn:
        txn.execute(
            "UPDATE corpus_meta SET value = ? WHERE key = 'lease_generation'", (str(generation),)
        )


@pytest.fixture
def env(data_home: Path) -> Iterator[tuple[SqliteCorpusStore, DirOriginalsStore, CorpusRecord]]:
    reg, cfg = make_registry(data_home)
    record = make_corpus(reg, "alpha")
    store = SqliteCorpusStore.open(record, "write", cfg)
    _set_fence(store, Token.generation)  # `Token` is the holder
    try:
        yield store, DirOriginalsStore(store, record.path), record
    finally:
        store.close()


def _put(originals: DirOriginalsStore, data: bytes) -> PutResult:
    return originals.put(io.BytesIO(data))


def _stored_version(store, originals, record, data: bytes, uri: str, *, has_secret=False):  # type: ignore[no-untyped-def]
    """Put `data`, add a version for `uri` and record it; returns (put, sid, svid)."""
    put = _put(originals, data)
    with store.write(name="doc", lease=Token(), content=True) as txn:
        sid, svid = add_version(txn, record.corpus_uid, uri, put.content_sha256, len(data))
        originals.record(txn, put, source_version_id=svid, has_secret=has_secret)
        store.bump_epoch(txn, "document")
    return put, sid, svid


def _count(store: SqliteCorpusStore, table: str) -> int:
    with store.read() as txn:
        return int(txn.query(f"SELECT count(*) FROM {table}")[0][0])


def test_object_named_by_sha256_hex__STO_003(env) -> None:  # type: ignore[no-untyped-def]
    store, originals, record = env
    put = _put(originals, b"abc")
    assert put.content_sha256 == ABC == hashlib.sha256(b"abc").hexdigest()
    assert put.size_bytes == 3 and put.existed is False
    assert put.storage_ref == f"originals/ba/{ABC}"
    assert (record.path / "originals" / "ba" / ABC).read_bytes() == b"abc"
    assert originals.exists(ABC) and not originals.exists("0" * 64)
    with originals.open(ABC) as handle:
        assert handle.read() == b"abc"
    # Nothing is written to the database until `record`.
    assert _count(store, "originals") == 0
    for bad in ("../x", "A" * 64, "ab", ABC.upper()):
        with pytest.raises(ValueError):
            originals.open(bad)
        with pytest.raises(ValueError):
            originals.exists(bad)
    with pytest.raises(FileNotFoundError):
        originals.open("0" * 64)


def test_empty_and_large_stream_hash_in_chunks__STO_003(env) -> None:  # type: ignore[no-untyped-def]
    _, originals, _ = env
    assert _put(originals, b"").content_sha256 == hashlib.sha256(b"").hexdigest()
    big = os.urandom(3 * (1 << 20) + 17)
    put = _put(originals, big)
    assert put.content_sha256 == hashlib.sha256(big).hexdigest() and put.size_bytes == len(big)
    with originals.open(put.content_sha256) as handle:
        assert handle.read() == big


def test_put_atomic_and_retry__STO_140(env, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    _, originals, record = env
    final = record.path / "originals" / "ba" / ABC

    # A crash after the temporary write and before the replace leaves nothing under the name.
    def crash(src: Path, dst: Path) -> None:
        raise KeyboardInterrupt("simulated crash")

    with monkeypatch.context() as patch:
        patch.setattr(originals_module, "replace_with_retry", crash)
        with pytest.raises(KeyboardInterrupt):
            _put(originals, b"abc")
    assert not final.exists()

    first = _put(originals, b"abc")
    assert first.existed is False and final.exists()
    before = final.stat().st_mtime_ns
    second = _put(originals, b"abc")
    assert second.existed is True and second.storage_ref == first.storage_ref
    assert final.stat().st_mtime_ns == before
    assert list((record.path / "tmp").iterdir()) == []

    # The file retry rule of Task 7: a sharing error on the replace is retried.
    monkeypatch.setattr(durable, "_sleep", lambda seconds: None)
    real_replace, calls = os.replace, []

    def flaky(src, dst):  # type: ignore[no-untyped-def]
        calls.append(1)
        if len(calls) <= 2:
            raise PermissionError("sharing violation")
        real_replace(src, dst)

    monkeypatch.setattr(os, "replace", flaky)
    third = _put(originals, b"another object")
    assert len(calls) == 3 and originals.exists(third.content_sha256)


def test_put_flushes_and_syncs_in_order__STO_140(env, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    _, originals, _ = env
    events: list[str] = []
    monkeypatch.setattr(originals_module, "fsync_file", lambda fd: events.append("fsync_file"))
    monkeypatch.setattr(originals_module, "fsync_dir", lambda path: events.append("fsync_dir"))
    real = originals_module.replace_with_retry

    def traced(src: Path, dst: Path) -> None:
        events.append("replace")
        real(src, dst)

    monkeypatch.setattr(originals_module, "replace_with_retry", traced)
    _put(originals, b"abc")
    assert events[0] == "fsync_file"
    assert events.index("replace") == 1
    assert events[2:] and set(events[2:]) == {"fsync_dir"}


@pytest.mark.parametrize("where", ["write", "fsync"])
def test_disk_full_during_put__STO_288__STO_140(env, monkeypatch, where) -> None:  # type: ignore[no-untyped-def]
    store, originals, record = env

    def full(*args: object) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(
        originals_module, "_write_chunk" if where == "write" else "fsync_file", full
    )
    with pytest.raises(RagError) as info:
        _put(originals, b"abc")
    assert info.value.code == "STO_DISK_FULL" and info.value.retryable is True
    assert list((record.path / "tmp").iterdir()) == []
    assert not (record.path / "originals" / "ba" / ABC).exists()
    assert _count(store, "originals") == 0


def test_other_os_errors_pass_through__STO_140(env, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    _, originals, record = env

    def broken(*args: object) -> None:
        raise OSError(errno.EIO, "I/O error")

    monkeypatch.setattr(originals_module, "_write_chunk", broken)
    with pytest.raises(OSError) as info:
        _put(originals, b"abc")
    assert info.value.errno == errno.EIO and not isinstance(info.value, RagError)
    assert list((record.path / "tmp").iterdir()) == []


def test_file_before_reference__STO_061(env, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    store, originals, record = env
    ghost = PutResult(ABC, 3, False, f"originals/ba/{ABC}")
    with store.write(name="doc", lease=Token(), content=True) as txn:
        _, svid = add_version(txn, record.corpus_uid, "file:ghost", ABC, 3)
        with pytest.raises(FileNotFoundError):
            originals.record(txn, ghost, source_version_id=svid, has_secret=False)
        store.bump_epoch(txn, "document")
    assert _count(store, "originals") == 0
    with store.read() as txn:
        assert txn.query("SELECT original_state FROM source_versions") == [("not_stored",)]

    # The file exists first; the row and the state arrive with `record`.
    put = _put(originals, b"abc")
    assert _count(store, "originals") == 0
    with store.write(name="doc", lease=Token(), content=True) as txn:
        originals.record(txn, put, source_version_id=svid, has_secret=False)
        store.bump_epoch(txn, "document")
    with store.read() as txn:
        assert txn.query("SELECT content_sha256, size_bytes, storage_ref FROM originals") == [
            (ABC, 3, put.storage_ref)
        ]
        assert txn.query("SELECT original_state FROM source_versions") == [("stored",)]

    # A purge moves the file aside while the row still exists, commits the rows, then deletes
    # the moved file (STO-061, STO-143).
    seen: dict[str, object] = {}
    real_move = originals_module.replace_with_retry
    real_unlink = originals_module._unlink

    def moving(src: Path, dst: Path) -> None:
        seen["row_when_moving"] = _count(store, "originals")
        real_move(src, dst)

    def watching(path: Path) -> None:
        seen["row_when_deleting"] = _count(store, "originals")
        real_unlink(path)

    monkeypatch.setattr(originals_module, "replace_with_retry", moving)
    monkeypatch.setattr(originals_module, "_unlink", watching)
    originals.purge([ABC], lease=Token())
    assert seen["row_when_moving"] == 1 and seen["row_when_deleting"] == 0
    assert _count(store, "originals") == 0
    assert not (record.path / "originals" / "ba" / ABC).exists()


def test_record_needs_a_matching_version__STO_061(env) -> None:  # type: ignore[no-untyped-def]
    store, originals, record = env
    put = _put(originals, b"abc")
    with store.write(name="doc", lease=Token(), content=True) as txn:
        _, svid = add_version(txn, record.corpus_uid, "file:other", "c" * 64)
        with pytest.raises(ValueError):  # the version holds other bytes
            originals.record(txn, put, source_version_id=svid, has_secret=False)
        with pytest.raises(ValueError):  # no such version
            originals.record(txn, put, source_version_id="sv_missing", has_secret=False)
        store.bump_epoch(txn, "document")
    assert _count(store, "originals") == 0


def test_failure_before_row_txn_in_purge_moves_object_back__STO_061__STO_143(  # type: ignore[no-untyped-def]
    env, monkeypatch
) -> None:
    """An injected failure (not a crash) when the row transaction starts: the purge puts the
    moved object back (STO-143 step 5), the row stays, and a rerun finishes the work. A killed
    process never reaches step 5; that case is `recover_moved`'s, tested with a crash-left
    `purge-` file in `test_purge_superseded_holder.py` (and Task 21's killed-holder test)."""
    store, originals, record = env
    _stored_version(store, originals, record, b"abc", "file:a")

    def fail(**kwargs: object) -> None:
        raise RuntimeError("injected failure before the transaction")

    with monkeypatch.context() as patch:
        patch.setattr(store, "write", fail)
        with pytest.raises(RuntimeError):
            originals.purge([ABC], lease=Token())
    # M1 (STO-143 step 5): the moved object went back; the row stays.
    assert originals.exists(ABC) and _count(store, "originals") == 1
    assert not [p for p in (record.path / "tmp").iterdir() if p.name.startswith("purge-")]
    # Running the purge again finishes the work.
    report = originals.purge([ABC], lease=Token())
    assert report.purged == (ABC,) and report.failed == () and report.bytes_freed == 3
    assert _count(store, "originals") == 0
    with store.read() as txn:
        assert txn.query("SELECT original_state FROM source_versions") == [("purged",)]


def test_secret_flag_and_listing__STO_142(env) -> None:  # type: ignore[no-untyped-def]
    store, originals, record = env
    put, _, _ = _stored_version(store, originals, record, b"abc", "file:a", has_secret=False)
    clean, _, _ = _stored_version(store, originals, record, b"clean", "file:c")
    assert [r.has_secret for r in originals.list(exclude_secret=False)] == [False, False]
    # A second version of the same bytes, flagged: the object is flagged.
    with store.write(name="doc", lease=Token(), content=True) as txn:
        _, svid = add_version(txn, record.corpus_uid, "file:b", put.content_sha256, 3)
        again = _put(originals, b"abc")
        assert again.existed is True
        originals.record(txn, again, source_version_id=svid, has_secret=True)
        store.bump_epoch(txn, "document")
    with store.read() as txn:
        assert txn.query("SELECT has_secret FROM originals WHERE content_sha256 = ?", (ABC,)) == [
            (1,)
        ]
    assert ref_count_of(store, ABC) == 2
    everything = originals.list(exclude_secret=False)
    assert {r.content_sha256: r.has_secret for r in everything} == {
        ABC: True,
        clean.content_sha256: False,
    }
    safe = originals.list(exclude_secret=True)
    assert [r.content_sha256 for r in safe] == [clean.content_sha256]
    assert safe[0].size_bytes == 5 and safe[0].storage_ref == clean.storage_ref


def ref_count_of(store: SqliteCorpusStore, content_sha256: str) -> int:
    return ref_count(store._connection(), content_sha256)


def test_purge_originals__STO_143(env, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    store, originals, record = env
    keep_text = {}
    shared, sid_a, sv_a = _stored_version(store, originals, record, b"abc", "file:a")
    with store.write(name="doc", lease=Token(), content=True) as txn:
        sid_b, sv_b = add_version(txn, record.corpus_uid, "file:b", shared.content_sha256, 3)
        originals.record(txn, shared, source_version_id=sv_b, has_secret=False)
        store.bump_epoch(txn, "document")
    solo, sid_c, sv_c = _stored_version(store, originals, record, b"solo bytes", "file:c")
    stuck, sid_d, sv_d = _stored_version(store, originals, record, b"stuck", "file:d")
    with store.write(name="doc", lease=Token(), content=True) as txn:
        for sid, sv, put in ((sid_a, sv_a, shared), (sid_c, sv_c, solo), (sid_d, sv_d, stuck)):
            add_text_chunk_origin(txn, sid, sv, put.content_sha256)
        store.bump_epoch(txn, "document")
    for table in ("origin_records", "extracted_texts", "chunks", "chunk_placements"):
        keep_text[table] = _count(store, table)
    assert originals.usage() == 3 + 10 + 5
    epoch_before = store.epoch().epoch

    stuck_path = record.path / stuck.storage_ref
    real_replace = os.replace

    def failing(src, dst):  # type: ignore[no-untyped-def]
        if Path(src) == stuck_path:
            raise PermissionError("sharing violation")
        real_replace(src, dst)

    monkeypatch.setattr(os, "replace", failing)
    monkeypatch.setattr(durable, "_sleep", lambda seconds: None)
    hashes = [shared.content_sha256, solo.content_sha256, stuck.content_sha256, "9" * 64]
    report = originals.purge(hashes, lease=Token())

    assert set(report.purged) == {shared.content_sha256, solo.content_sha256}
    assert report.failed == (stuck.content_sha256,)
    assert report.bytes_freed == 3 + 10
    assert not (record.path / shared.storage_ref).exists()
    assert not (record.path / solo.storage_ref).exists()
    assert stuck_path.exists()
    # Empty fan-out directories are gone; the one holding the stuck file stays.
    assert not (record.path / "originals" / "ba").exists()
    assert stuck_path.parent.exists()
    assert originals.usage() == 5
    assert store.epoch().epoch == epoch_before + 1

    with store.read() as txn:
        assert [r[0] for r in txn.query("SELECT content_sha256 FROM originals")] == [
            stuck.content_sha256
        ]
        states = dict(txn.query("SELECT source_version_id, original_state FROM source_versions"))
        assert states == {sv_a: "purged", sv_b: "purged", sv_c: "purged", sv_d: "stored"}
        events = txn.query(
            "SELECT source_id, source_version_id, kind, detail_json FROM ledger_events"
            " WHERE kind = 'original_purged' ORDER BY source_version_id"
        )
    assert {(e[0], e[1]) for e in events} == {(sid_a, sv_a), (sid_b, sv_b), (sid_c, sv_c)}
    details = {e[1]: json.loads(e[3]) for e in events}
    assert details[sv_a] == {"content_sha256": shared.content_sha256, "bytes_freed": 3}
    assert details[sv_b] == {"content_sha256": shared.content_sha256, "bytes_freed": 3}
    assert details[sv_c] == {"content_sha256": solo.content_sha256, "bytes_freed": 10}
    for table, count in keep_text.items():
        assert _count(store, table) == count, table


def test_purge_needs_a_lease__STO_053__STO_143(env) -> None:  # type: ignore[no-untyped-def]
    store, originals, record = env
    put, _, _ = _stored_version(store, originals, record, b"abc", "file:a")
    with pytest.raises(LeaseLost):
        originals.purge([ABC])
    set_lease_verifier(lambda token: False)
    with pytest.raises(LeaseLost):
        originals.purge([ABC], lease=Token())
    # Refused before any file was touched.
    assert originals.exists(ABC) and _count(store, "originals") == 1
    assert put.content_sha256 == ABC


def test_purge_checks_the_fence_before_deleting_files__STO_143__STO_197(env) -> None:  # type: ignore[no-untyped-def]
    store, originals, record = env
    _stored_version(store, originals, record, b"abc", "file:a")
    _set_fence(store, Token.generation + 1)  # a successor's step 6
    with pytest.raises(LeaseLost):
        originals.purge([ABC], lease=Token())
    assert originals.exists(ABC)  # refused before any file was touched
    assert _count(store, "originals") == 1


def test_purge_rows_are_fenced__STO_143__STO_197(env, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """A successor that raises the fence between the move aside and the row transaction: the
    rows stay and the object goes back to its path (M1, STO-143 step 5)."""
    store, originals, record = env
    _stored_version(store, originals, record, b"abc", "file:a")
    successor = SqliteCorpusStore.open(record, "write", store._cfg)
    real_move = originals_module.replace_with_retry

    def move_then_lose(src: Path, dst: Path) -> None:
        real_move(src, dst)
        _set_fence(successor, Token.generation + 1)

    monkeypatch.setattr(originals_module, "replace_with_retry", move_then_lose)
    try:
        epoch = store.epoch().epoch
        with pytest.raises(LeaseLost):
            originals.purge([ABC], lease=Token())
        assert originals.exists(ABC)
        assert not [p for p in (record.path / "tmp").iterdir() if p.name.startswith("purge-")]
        assert _count(store, "originals") == 1
        with store.read() as txn:
            assert txn.query("SELECT original_state FROM source_versions") == [("stored",)]
            assert txn.query(
                "SELECT count(*) FROM ledger_events WHERE kind = 'original_purged'"
            ) == [(0,)]
        assert store.epoch().epoch == epoch
    finally:
        successor.close()
