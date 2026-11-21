"""Contract of the `Registry` protocol (STO-015 to STO-017, STO-033, STO-034, MST-040).

A subclass provides the fixture `registry`: an empty registry in a fresh data home.
"""

from __future__ import annotations

import pytest

from retrellysrag.model.errors import RagError
from retrellysrag.model.records import CorpusRecord, DeleteReport, RediscoverReport


class RegistryContract:
    def test_create_list_get_roundtrip__STO_017(self, registry) -> None:  # type: ignore[no-untyped-def]
        assert registry.list_corpora() == []
        created = registry.create_corpus("alpha")
        assert isinstance(created, CorpusRecord)
        assert created.corpus_id == "alpha" and created.state == "active"
        assert registry.list_corpora() == [created]
        assert registry.get_corpus("alpha") == created
        assert registry.get_corpus(created.corpus_uid) == created
        assert registry.corpus_dir(created.corpus_uid) == created.path

    def test_create_refuses_a_taken_or_reserved_id__STO_017(self, registry) -> None:  # type: ignore[no-untyped-def]
        registry.create_corpus("alpha")
        with pytest.raises(RagError) as taken:
            registry.create_corpus("alpha")
        assert taken.value.code == "COR_ID_EXISTS"
        for bad in ("all", "Not Valid", ""):
            with pytest.raises(RagError) as invalid:
                registry.create_corpus(bad)
            assert invalid.value.code == "COR_ID_INVALID"

    def test_unknown_corpus_is_an_error__STO_016(self, registry) -> None:  # type: ignore[no-untyped-def]
        with pytest.raises(RagError) as err:
            registry.get_corpus("nope")
        assert err.value.code == "COR_CORPUS_NOT_FOUND"

    def test_set_state_and_delete__STO_017(self, registry) -> None:  # type: ignore[no-untyped-def]
        record = registry.create_corpus("alpha")
        registry.set_state(record.corpus_uid, "missing")
        assert registry.list_corpora()[0].state == "missing"
        report = registry.delete_corpus(record.corpus_uid)
        assert isinstance(report, DeleteReport)
        assert report.corpus_uid == record.corpus_uid and report.bytes_freed > 0
        assert registry.list_corpora() == []
        assert not record.path.exists()

    def test_rediscover_finds_nothing_new_in_a_known_home__STO_033(self, registry) -> None:  # type: ignore[no-untyped-def]
        registry.create_corpus("alpha")
        report = registry.rediscover_corpora()
        assert isinstance(report, RediscoverReport)
        assert report.registered == ()

    def test_pending_approval_is_recorded__STO_034(self, registry) -> None:  # type: ignore[no-untyped-def]
        approval = registry.record_pending_approval(
            kind="tool_call",
            tool="fixture",
            parameters={"a": 1},
            summary="s",
            requested_by="test",
        )
        assert isinstance(approval, str) and approval.startswith("ap_")

    def test_a_writable_registry_reports_so__STO_034(self, registry) -> None:  # type: ignore[no-untyped-def]
        assert registry.readonly() is False
        assert isinstance(registry.pending_notices(), list)
