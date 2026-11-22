"""Contract of the `CorpusStore` protocol (STO-051 to STO-053, STO-150 to STO-152, MST-123).

A subclass provides the fixture `store`: a store opened for writing on an empty corpus.
"""

from __future__ import annotations

import pytest

from retrellysrag.model.records import CorpusMeta, EpochState
from retrellysrag.storage.corpus import LeaseLost


class CorpusStoreContract:
    def test_meta_matches_the_record__STO_150(self, store) -> None:  # type: ignore[no-untyped-def]
        meta = store.meta()
        assert isinstance(meta, CorpusMeta)
        assert meta.corpus_uid == store.record.corpus_uid
        assert meta.corpus_id == store.record.corpus_id

    def test_a_new_corpus_starts_at_epoch_1__STO_150(self, store) -> None:  # type: ignore[no-untyped-def]
        state = store.epoch()
        assert isinstance(state, EpochState)
        assert state.epoch == 1 and state.graph_generation == 0

    def test_bump_epoch_is_one_step_per_transaction__STO_151(self, store) -> None:  # type: ignore[no-untyped-def]
        with store.write(name="t") as txn:
            first = store.bump_epoch(txn, "ingest")
            second = store.bump_epoch(txn, "settings")
            assert first == second == 2
        state = store.epoch()
        assert state.epoch == 2 and state.last_reason == "ingest"  # the first reason is kept

    def test_the_epoch_seen_in_a_read_is_that_snapshot__STO_152(self, store) -> None:  # type: ignore[no-untyped-def]
        with store.read() as txn:
            before = store.epoch(txn).epoch
        with store.write(name="t") as txn:
            store.bump_epoch(txn, "ingest")
        with store.read() as txn:
            assert store.epoch(txn).epoch == before + 1

    def test_a_failed_transaction_leaves_the_epoch__STO_151(self, store) -> None:  # type: ignore[no-untyped-def]
        with pytest.raises(ValueError):
            with store.write(name="t") as txn:
                store.bump_epoch(txn, "ingest")
                raise ValueError("fail after the bump")
        assert store.epoch().epoch == 1

    def test_a_visible_change_without_an_epoch_raise_is_refused__MST_123(self, store) -> None:  # type: ignore[no-untyped-def]
        with pytest.raises(RuntimeError):
            with store.write(name="t") as txn:
                txn.execute(
                    "INSERT INTO sources (source_id, canonical_uri, uri_kind, status,"
                    " first_seen_at) VALUES ('src_x', 'file:x', 'file', 'active', 'now')"
                )
        with store.read() as txn:
            assert txn.query("SELECT count(*) FROM sources")[0][0] == 0

    def test_a_content_write_needs_a_lease__STO_053(self, store) -> None:  # type: ignore[no-untyped-def]
        with pytest.raises(LeaseLost):
            with store.write(name="t", content=True):
                pass

    def test_a_read_transaction_never_writes__STO_051(self, store) -> None:  # type: ignore[no-untyped-def]
        with pytest.raises(Exception):  # noqa: B017 - each backend raises its own error
            with store.read() as txn:
                txn.execute(
                    "INSERT INTO sources (source_id, canonical_uri, uri_kind, status,"
                    " first_seen_at) VALUES ('src_x', 'file:x', 'file', 'active', 'now')"
                )
        with store.read() as txn:
            assert txn.query("SELECT count(*) FROM sources")[0][0] == 0
        assert store.epoch().epoch == 1
