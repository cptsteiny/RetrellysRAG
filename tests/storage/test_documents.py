"""Sources, versions, ledger, origins, date candidates and secret findings through
`DocumentRepo` (M1 P1 Task 13).

Requirements: DAT-002, DAT-003, DAT-038, DAT-071, STO-051, STO-071, STO-257. The repository never
opens a transaction and never raises the epoch: each test writes inside `store.write(...)` and
calls `bump_epoch` itself. Records are never keyed or put in sets (R1-F9): a record holding a map
is unhashable, so the tests compare lists and compare by id.
"""

from __future__ import annotations

import dataclasses
import inspect
import sqlite3
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from retrellysrag.model.data import (
    DateCandidate,
    LedgerEvent,
    OriginRecord,
    SecretFinding,
    Source,
    SourceVersion,
)
from retrellysrag.model.ids import new_id, sha256_hex, source_id, source_version_id
from retrellysrag.model.records import CorpusRecord
from retrellysrag.storage.corpus import SqliteCorpusStore, WriteTxn
from retrellysrag.storage.documents import (
    SOURCE_MUTABLE,
    VERSION_ALWAYS,
    VERSION_REPROCESS,
    VERSION_TOUCH,
    DocumentRepo,
)
from tests.support.store_fixtures import make_registry

NOW = "2026-11-30T10:00:00.000Z"
LATER = "2026-11-30T11:00:00.000Z"
URI = "file:docs-a"


@pytest.fixture
def setup(data_home: Path) -> Iterator[tuple[SqliteCorpusStore, CorpusRecord]]:
    reg, cfg = make_registry(data_home)
    record = reg.create_corpus("alpha")
    store = SqliteCorpusStore.open(record, "write", cfg)
    try:
        yield store, record
    finally:
        store.close()


def make_source(record: CorpusRecord, uri: str = URI, **changes: object) -> Source:
    base = Source(
        source_id=source_id(record.corpus_uid, uri),
        corpus_uid=record.corpus_uid,
        canonical_uri=uri,
        uri_kind="file",
        title="Title",
        mimetype="text/plain",
        authority_class="reference",
        tags=("a", "é"),
        status="active",
        current_version_id=None,
        first_seen_at=NOW,
    )
    return dataclasses.replace(base, **changes)


def make_version(sid: str, name: str, **changes: object) -> SourceVersion:
    sha = sha256_hex(name.encode())
    base = SourceVersion(
        source_version_id=source_version_id(sid, sha),
        source_id=sid,
        content_sha256=sha,
        size_bytes=10,
        source_modified_at="2026-11-29T00:00:00.000Z",
        source_mtime_ns=1_700_000_000_000_000_000,
        status="current",
        ingested_at=NOW,
        superseded_at=None,
        removed_at=None,
        expired_at=None,
        replaced_by=None,
        parser_name="plain",
        parser_version="1",
        extracted_text_sha256=sha,
        processing_fingerprint="pf1",
        parse_status="ok",
        doc_properties={"author": "Zoë", "n": 3},
        scope_hints={"k": ["x", "y"]},
        page_count=2,
        language="en",
        original_state="stored",
        original_has_secret=False,
        secret_scan_mode="report",
        secret_rules_version="r1",
        searchable=True,
        ingest_state="recorded",
    )
    return dataclasses.replace(base, **changes)


def null_version(sid: str, name: str) -> SourceVersion:
    """Every nullable field null (DAT-003)."""
    return make_version(
        sid,
        name,
        source_modified_at=None,
        source_mtime_ns=None,
        parser_name=None,
        parser_version=None,
        extracted_text_sha256=None,
        processing_fingerprint=None,
        parse_status=None,
        doc_properties=None,
        scope_hints=None,
        page_count=None,
        language=None,
        secret_scan_mode=None,
        secret_rules_version=None,
    )


def make_event(sid: str, svid: str | None, kind: str, **detail: object) -> LedgerEvent:
    return LedgerEvent(
        event_id=new_id("ev"),
        at=NOW,
        source_id=sid,
        source_version_id=svid,
        kind=kind,  # type: ignore[arg-type]
        detail=detail,
    )


def make_origin(sid: str, svid: str, acquired_at: str = NOW, **changes: object) -> OriginRecord:
    base = OriginRecord(
        origin_id=new_id("rec"),
        source_id=sid,
        source_version_id=svid,
        acquired_at=acquired_at,
        acquired_on_host="host-1",
        fs_path=None,
        fs_relative_path=None,
        fs_birthtime=None,
        os_meta_kind=None,
        os_download_url=None,
        os_referrer_url=None,
        os_zone_id=None,
        fetch_requested_url=None,
        fetch_final_url=None,
        fetch_at=None,
        http_status=None,
        content_type=None,
        http_etag=None,
        http_last_modified=None,
        vcs_kind=None,
        vcs_remote_url=None,
        vcs_commit=None,
        vcs_commit_date=None,
        vcs_branch=None,
        vcs_relative_path=None,
        vcs_dirty=None,
    )
    return dataclasses.replace(base, **changes)


def make_candidate(svid: str, extractor: str, n: int = 0, **changes: object) -> DateCandidate:
    base = DateCandidate(
        candidate_id=f"dc-{extractor}-{n}",
        source_version_id=svid,
        kind="frontmatter",
        value="2026-01-02",
        precision="day",
        found_in="front matter",
        raw_text="date: 2026-01-02",
        char_start=5,
        char_end=21,
        confidence=0.9,
        extractor=extractor,
    )
    return dataclasses.replace(base, **changes)


def finding(svid: str, rule: str, start: int, end: int | None = None) -> SecretFinding:
    return SecretFinding(
        source_version_id=svid,
        rule_id=rule,
        rules_version="r1",
        char_start=start,
        char_end=start + 8 if end is None else end,
        line_start=1,
        line_end=1,
    )


def seed(txn: WriteTxn, record: CorpusRecord) -> tuple[DocumentRepo, str, str]:
    repo = DocumentRepo(txn)
    source = make_source(record)
    repo.add_source(source)
    version = make_version(source.source_id, "v1")
    repo.add_version(version)
    return repo, source.source_id, version.source_version_id


def row_of(txn: WriteTxn, svid: str) -> tuple:
    return txn.query("SELECT * FROM source_versions WHERE source_version_id = ?", (svid,))[0]


# --- DAT-071 -----------------------------------------------------------------------------------

STATUS_VALUES: dict[str, object] = {
    "status": "superseded",
    "superseded_at": LATER,
    "removed_at": LATER,
    "expired_at": LATER,
    "replaced_by": "svr_next",
    "searchable": False,
    "original_state": "purged",
    "ingest_state": "failed",
}
TOUCH_VALUES: dict[str, object] = {"source_mtime_ns": 1_800_000_000_000_000_000}
REPROCESS_VALUES: dict[str, object] = {
    "parser_name": "pdf",
    "parser_version": "2",
    "extracted_text_sha256": "e" * 64,
    "processing_fingerprint": "pf2",
    "parse_status": "partial",
    "doc_properties": {"title": "New"},
    "scope_hints": {"k": 1},
    "page_count": 9,
    "language": "fr",
    "original_has_secret": True,
    "secret_scan_mode": "mask",
    "secret_rules_version": "r2",
}
NEVER = ("content_sha256", "size_bytes", "ingested_at", "source_id", "source_version_id")


def test_field_sets_are_the_dat_071_lists__DAT_071() -> None:
    assert VERSION_ALWAYS == frozenset(STATUS_VALUES)
    assert VERSION_TOUCH == frozenset(TOUCH_VALUES)
    assert VERSION_REPROCESS == frozenset(REPROCESS_VALUES)
    assert SOURCE_MUTABLE == frozenset(
        {
            "title",
            "mimetype",
            "authority_class",
            "tags",
            "status",
            "current_version_id",
            "removed_by_user",
        }
    )


def test_update_version_allows_only_dat_071_fields__DAT_071(setup) -> None:  # type: ignore[no-untyped-def]
    store, record = setup
    with store.write(name="t") as txn:
        repo, sid, svid = seed(txn, record)
        for field, value in STATUS_VALUES.items():
            repo.update_version(svid, {field: value})  # context "status" by default
            repo.update_version(svid, {field: value}, context="status")
        got = repo.get_version(svid)
        assert got is not None
        assert (got.status, got.superseded_at, got.searchable, got.ingest_state) == (
            "superseded",
            LATER,
            False,
            "failed",
        )
        # Fields of the other contexts, and the fixed ones, are refused in "status", and the
        # row is the same afterwards.
        refused = [*TOUCH_VALUES, *REPROCESS_VALUES, *NEVER]
        for field in refused:
            before = row_of(txn, svid)
            value = {**TOUCH_VALUES, **REPROCESS_VALUES}.get(field, "x")
            with pytest.raises(ValueError, match=field):
                repo.update_version(svid, {field: value})
            assert row_of(txn, svid) == before, field
        # One bad field among good ones writes none of them.
        before = row_of(txn, svid)
        with pytest.raises(ValueError, match="content_sha256"):
            repo.update_version(svid, {"status": "removed", "content_sha256": "0" * 64})
        assert row_of(txn, svid) == before
        # The fixed fields are refused in every context.
        for context in ("status", "touch", "reprocess"):
            for field in NEVER:
                before = row_of(txn, svid)
                with pytest.raises(ValueError, match=field):
                    repo.update_version(svid, {field: "x"}, context=context)  # type: ignore[arg-type]
                assert row_of(txn, svid) == before
        # An unknown field and an unknown context are refused too.
        with pytest.raises(ValueError, match="no_such_field"):
            repo.update_version(svid, {"no_such_field": 1})
        with pytest.raises(ValueError, match="context"):
            repo.update_version(svid, {"status": "current"}, context="other")  # type: ignore[arg-type]
        store.bump_epoch(txn, "document")


def test_touch_and_reprocess_contexts__DAT_071(setup) -> None:  # type: ignore[no-untyped-def]
    store, record = setup
    with store.write(name="t") as txn:
        repo, sid, svid = seed(txn, record)
        repo.update_version(svid, TOUCH_VALUES, context="touch")
        repo.update_version(svid, {"status": "removed"}, context="touch")  # plus the always set
        got = repo.get_version(svid)
        assert got is not None and got.source_mtime_ns == 1_800_000_000_000_000_000
        for field in REPROCESS_VALUES:
            before = row_of(txn, svid)
            with pytest.raises(ValueError, match=field):
                repo.update_version(svid, {field: REPROCESS_VALUES[field]}, context="touch")
            assert row_of(txn, svid) == before
        for field, value in REPROCESS_VALUES.items():
            repo.update_version(svid, {field: value}, context="reprocess")
        # `source_mtime_ns` changes only for a touched file, never in a reprocess (R3-F7).
        before = row_of(txn, svid)
        with pytest.raises(ValueError, match="source_mtime_ns"):
            repo.update_version(svid, TOUCH_VALUES, context="reprocess")
        assert row_of(txn, svid) == before
        repo.update_version(svid, {"searchable": True}, context="reprocess")  # plus the always set
        got = repo.get_version(svid)
        assert got is not None
        assert got.parser_name == "pdf" and got.page_count == 9 and got.language == "fr"
        assert got.original_has_secret is True and got.secret_scan_mode == "mask"
        assert dict(got.doc_properties or {}) == {"title": "New"}
        assert dict(got.scope_hints or {}) == {"k": 1}
        # A reprocess may set a field back to null.
        repo.update_version(svid, {"language": None, "doc_properties": None}, context="reprocess")
        got = repo.get_version(svid)
        assert got is not None and got.language is None and got.doc_properties is None
        raw = row_of(txn, svid)
        assert None in raw
        store.bump_epoch(txn, "document")


def test_update_of_a_missing_row_is_refused__DAT_071(setup) -> None:  # type: ignore[no-untyped-def]
    store, record = setup
    with store.write(name="t") as txn:
        repo, sid, svid = seed(txn, record)
        with pytest.raises(ValueError, match="svr_missing"):
            repo.update_version("svr_missing", {"status": "removed"})
        with pytest.raises(ValueError, match="src_missing"):
            repo.update_source("src_missing", {"title": "x"})
        store.bump_epoch(txn, "document")


def test_update_source_allows_only_mutable_fields__DAT_071(setup) -> None:  # type: ignore[no-untyped-def]
    store, record = setup
    with store.write(name="t") as txn:
        repo, sid, svid = seed(txn, record)
        repo.update_source(
            sid,
            {
                "title": "New",
                "mimetype": None,
                "authority_class": "draft",
                "tags": ("x", "y"),
                "status": "removed",
                "current_version_id": svid,
                "removed_by_user": True,
            },
        )
        got = repo.get_source(sid)
        assert got is not None
        assert (got.title, got.mimetype, got.authority_class) == ("New", None, "draft")
        assert got.tags == ("x", "y")
        assert (got.status, got.current_version_id, got.removed_by_user) == ("removed", svid, True)
        for field in ("source_id", "canonical_uri", "uri_kind", "first_seen_at", "corpus_uid"):
            before = txn.query("SELECT * FROM sources WHERE source_id = ?", (sid,))
            with pytest.raises(ValueError, match=field):
                repo.update_source(sid, {field: "x"})
            assert txn.query("SELECT * FROM sources WHERE source_id = ?", (sid,)) == before
        store.bump_epoch(txn, "document")


# --- DAT-038 -----------------------------------------------------------------------------------


def test_origin_records_never_deleted_while_ledger_entry_exists__DAT_038(setup) -> None:  # type: ignore[no-untyped-def]
    store, record = setup
    with store.write(name="t") as txn:
        repo, sid, svid = seed(txn, record)
        repo.append_event(make_event(sid, svid, "added"))
        first = make_origin(sid, svid, NOW)
        second = make_origin(sid, svid, LATER, fs_path="/data/a.txt")
        repo.add_origin(first)
        repo.add_origin(second)
        # The repository has no method that deletes or updates an origin.
        names = [n for n, _ in inspect.getmembers(DocumentRepo, inspect.isfunction)]
        assert sorted(n for n in names if "origin" in n) == [
            "add_origin",
            "current_origin",
            "origins",
        ]
        with pytest.raises(sqlite3.IntegrityError, match="origin_records are kept"):
            txn.execute("DELETE FROM origin_records WHERE origin_id = ?", (first.origin_id,))
        repo.update_version(svid, {"status": "expired", "expired_at": LATER})
        assert [o.origin_id for o in repo.origins(svid)] == [first.origin_id, second.origin_id]
        # A version with no ledger entry has no such protection (the trigger's scope).
        other = make_version(sid, "v2", status="superseded")
        repo.add_version(other)
        loose = make_origin(sid, other.source_version_id)
        repo.add_origin(loose)
        txn.execute("DELETE FROM origin_records WHERE origin_id = ?", (loose.origin_id,))
        assert repo.origins(other.source_version_id) == []
        store.bump_epoch(txn, "document")


def test_origin_orders_and_current_origin__DAT_038(setup) -> None:  # type: ignore[no-untyped-def]
    store, record = setup
    with store.write(name="t") as txn:
        repo, sid, svid = seed(txn, record)
        assert repo.current_origin(sid) is None  # no current version recorded on the source yet
        repo.update_source(sid, {"current_version_id": svid})
        assert repo.current_origin(sid) is None  # no origin yet
        late = make_origin(sid, svid, LATER)
        early = make_origin(sid, svid, NOW)
        repo.add_origin(late)
        repo.add_origin(early)
        old = make_version(sid, "v0", status="superseded")
        repo.add_version(old)
        repo.add_origin(make_origin(sid, old.source_version_id, "2026-12-31T00:00:00.000Z"))
        assert [o.origin_id for o in repo.origins(svid)] == [early.origin_id, late.origin_id]
        got = repo.current_origin(sid)
        assert got is not None and got.origin_id == late.origin_id
        assert repo.current_origin("src_unknown") is None
        store.bump_epoch(txn, "document")


# --- STO-071 -----------------------------------------------------------------------------------


def test_ledger_append_only_through_repo__STO_071(setup) -> None:  # type: ignore[no-untyped-def]
    store, record = setup
    with store.write(name="t") as txn:
        repo, sid, svid = seed(txn, record)
        events = [
            make_event(sid, svid, "added", why="first", n=1),
            make_event(sid, None, "removed"),
            make_event(sid, svid, "expired", note="é"),
        ]
        for event in events:
            repo.append_event(event)
        other = make_source(record, "file:docs-b")
        repo.add_source(other)
        repo.append_event(make_event(other.source_id, None, "removed"))
        got = repo.events(sid)
        assert [e.event_id for e in got] == [e.event_id for e in events]
        assert got == events  # a stored map compares equal to the dict it came from
        assert got[0].detail == {"why": "first", "n": 1}
        raw = txn.query(
            "SELECT detail_json FROM ledger_events WHERE event_id = ?", (events[0].event_id,)
        )
        assert raw == [('{"n":1,"why":"first"}',)]  # compact, sorted JSON
        assert repo.events("src_none") == []
        # No method updates or deletes an event; the M0 triggers still refuse SQL.
        names = [n for n, _ in inspect.getmembers(DocumentRepo, inspect.isfunction)]
        assert [n for n in names if "event" in n and not n.startswith("_")] == [
            "append_event",
            "events",
        ]
        with pytest.raises(sqlite3.IntegrityError, match="ledger_events is append-only"):
            txn.execute(
                "UPDATE ledger_events SET kind = 'added' WHERE event_id = ?", (events[1].event_id,)
            )
        with pytest.raises(sqlite3.IntegrityError, match="ledger_events is append-only"):
            txn.execute("DELETE FROM ledger_events WHERE event_id = ?", (events[1].event_id,))
        # An appended event cannot be appended twice.
        with pytest.raises(sqlite3.IntegrityError):
            repo.append_event(events[0])
        store.bump_epoch(txn, "document")


# --- DAT-003 -----------------------------------------------------------------------------------


def test_records_round_trip_with_nulls__DAT_003(setup) -> None:  # type: ignore[no-untyped-def]
    store, record = setup
    with store.write(name="t") as txn:
        repo = DocumentRepo(txn)
        source = make_source(
            record, title=None, mimetype=None, authority_class=None, tags=(), uri_kind="url"
        )
        repo.add_source(source)
        sid = source.source_id
        bare = null_version(sid, "bare")
        full = make_version(sid, "full", status="superseded")
        repo.add_version(bare)
        repo.add_version(full)
        assert repo.get_source(sid) == source
        assert repo.get_version(bare.source_version_id) == bare
        assert repo.get_version(full.source_version_id) == full
        assert repo.get_version("svr_missing") is None
        assert repo.get_source("src_missing") is None
        # Nulls are SQL NULL, never an empty string, "null" or 0.
        raw = dict(
            zip(
                [c[1] for c in txn.query("PRAGMA table_info(source_versions)")],
                row_of(txn, bare.source_version_id),
                strict=True,
            )
        )
        for name in (
            "source_modified_at",
            "source_mtime_ns",
            "parser_name",
            "parser_version",
            "extracted_text_sha256",
            "processing_fingerprint",
            "parse_status",
            "doc_properties",
            "scope_hints",
            "page_count",
            "language",
            "secret_scan_mode",
            "secret_rules_version",
            "superseded_at",
            "removed_at",
            "expired_at",
            "replaced_by",
        ):
            assert raw[name] is None, name
        src_raw = txn.query("SELECT title, mimetype, authority_class FROM sources")[0]
        assert src_raw == (None, None, None)
        # JSON fields come back as maps and tuples, and a source's tags as a tuple.
        got = repo.get_version(full.source_version_id)
        assert got is not None
        assert got.doc_properties is not None and got.doc_properties["author"] == "Zoë"
        # A date candidate with null raw_text and offsets.
        cand = make_candidate(
            bare.source_version_id, "x", raw_text=None, char_start=None, char_end=None
        )
        repo.add_date_candidates([cand])
        assert repo.date_candidates(bare.source_version_id) == [cand]
        nulls = txn.query("SELECT raw_text, char_start, char_end FROM date_candidates")
        assert nulls == [(None, None, None)]
        # An origin record with only the identity group.
        origin = make_origin(sid, bare.source_version_id)
        repo.add_origin(origin)
        assert repo.origins(bare.source_version_id) == [origin]
        cols = txn.query("SELECT * FROM origin_records")[0]
        assert cols[5:] == (None,) * 21
        # Secret findings.
        findings = [
            finding(full.source_version_id, "aws", 3),
            finding(full.source_version_id, "gh", 40),
        ]
        repo.replace_secret_findings(full.source_version_id, findings)
        assert repo.secret_findings(full.source_version_id) == findings
        # A full origin round trips too, with booleans and integers.
        rich = make_origin(
            sid,
            full.source_version_id,
            os_meta_kind="zone_identifier",
            os_zone_id=3,
            http_status=200,
            vcs_kind="git",
            vcs_dirty=False,
            fs_path="/some/where/é.txt",
        )
        repo.add_origin(rich)
        assert repo.origins(full.source_version_id) == [rich]
        store.bump_epoch(txn, "document")


def test_versions_filter_and_order__DAT_071(setup) -> None:  # type: ignore[no-untyped-def]
    store, record = setup
    with store.write(name="t") as txn:
        repo = DocumentRepo(txn)
        source = make_source(record)
        repo.add_source(source)
        sid = source.source_id
        v1 = make_version(sid, "v1", status="superseded", ingested_at="2026-11-30T08:00:00.000Z")
        v2 = make_version(sid, "v2", status="current", ingested_at="2026-11-30T09:00:00.000Z")
        v3 = make_version(sid, "v3", status="expired", ingested_at="2026-11-30T09:00:00.000Z")
        for version in (v3, v1, v2):
            repo.add_version(version)
        tied = sorted([v2, v3], key=lambda v: v.source_version_id)
        assert [v.source_version_id for v in repo.versions(sid)] == [
            v1.source_version_id,
            *[v.source_version_id for v in tied],
        ]
        assert [v.source_version_id for v in repo.versions(sid, statuses={"current"})] == [
            v2.source_version_id
        ]
        got = repo.versions(sid, statuses=["superseded", "expired"])
        assert sorted(v.source_version_id for v in got) == sorted(
            [v1.source_version_id, v3.source_version_id]
        )
        assert repo.versions(sid, statuses=[]) == []
        assert repo.versions("src_none") == []
        store.bump_epoch(txn, "document")


# --- DAT-002 -----------------------------------------------------------------------------------


def test_source_corpus_uid_checked__DAT_002(setup) -> None:  # type: ignore[no-untyped-def]
    store, record = setup
    with store.write(name="t") as txn:
        repo = DocumentRepo(txn)
        with pytest.raises(ValueError, match="corpus_uid"):
            repo.add_source(make_source(record, corpus_uid="c" * 32))
        assert txn.query("SELECT COUNT(*) FROM sources") == [(0,)]
        source = make_source(record)
        repo.add_source(source)
        got = repo.get_source(source.source_id)
        assert got is not None and got.corpus_uid == record.corpus_uid
        assert "corpus_uid" not in [c[1] for c in txn.query("PRAGMA table_info(sources)")]
        by_uri = repo.source_by_uri(URI)
        assert by_uri is not None and by_uri.source_id == source.source_id
        assert by_uri.corpus_uid == record.corpus_uid
        assert repo.source_by_uri("file:nothing") is None
        store.bump_epoch(txn, "document")


# --- STO-257 -----------------------------------------------------------------------------------


def test_date_candidates_only_added__STO_257(setup) -> None:  # type: ignore[no-untyped-def]
    store, record = setup
    with store.write(name="t") as txn:
        repo, sid, svid = seed(txn, record)
        first = [make_candidate(svid, "fm", 0), make_candidate(svid, "fm", 1, kind="body_mention")]
        repo.add_date_candidates(first)
        before = txn.query("SELECT * FROM date_candidates ORDER BY candidate_id")
        second = [make_candidate(svid, "git", 0, kind="git_first", value="2025-05-05")]
        repo.add_date_candidates(second)
        assert repo.date_candidates(svid) == [*first, *second]
        after = txn.query("SELECT * FROM date_candidates ORDER BY candidate_id")
        assert [r for r in after if r in before] == before  # the first rows are unchanged
        assert repo.date_candidates("svr_none") == []
        # No update or delete method.
        names = [n for n, _ in inspect.getmembers(DocumentRepo, inspect.isfunction)]
        assert [n for n in names if "date_candidates" in n] == [
            "add_date_candidates",
            "date_candidates",
        ]
        # An existing candidate_id is not replaced.
        with pytest.raises(sqlite3.IntegrityError):
            repo.add_date_candidates([make_candidate(svid, "fm", 0, value="1999-01-01")])
        store.bump_epoch(txn, "document")


def test_secret_findings_keyed_by_offset_and_rule__STO_257(setup) -> None:  # type: ignore[no-untyped-def]
    store, record = setup
    with store.write(name="t") as txn:
        repo, sid, svid = seed(txn, record)
        other = make_version(sid, "v2", status="superseded")
        repo.add_version(other)
        o = other.source_version_id
        repo.replace_secret_findings(o, [finding(o, "aws", 1)])
        repo.replace_secret_findings(svid, [finding(svid, "aws", 10), finding(svid, "gh", 10)])
        assert [(f.char_start, f.rule_id) for f in repo.secret_findings(svid)] == [
            (10, "aws"),
            (10, "gh"),
        ]  # two rules at one offset are two rows
        repo.replace_secret_findings(svid, [finding(svid, "slack", 5), finding(svid, "aws", 90)])
        assert [(f.char_start, f.rule_id) for f in repo.secret_findings(svid)] == [
            (5, "slack"),
            (90, "aws"),
        ]  # the set is replaced, not merged
        assert len(repo.secret_findings(o)) == 1  # another version is untouched
        # A finding of another version, or a duplicate key, is refused and the set stays.
        with pytest.raises(ValueError, match="source_version_id"):
            repo.replace_secret_findings(svid, [finding(o, "aws", 1)])
        with pytest.raises(ValueError, match="duplicate"):
            repo.replace_secret_findings(
                svid, [finding(svid, "aws", 1), finding(svid, "aws", 1, 20)]
            )
        assert [(f.char_start, f.rule_id) for f in repo.secret_findings(svid)] == [
            (5, "slack"),
            (90, "aws"),
        ]
        assert repo.delete_secret_findings(svid) == 2
        assert repo.secret_findings(svid) == []
        assert repo.delete_secret_findings(svid) == 0
        repo.replace_secret_findings(o, [])  # an empty replacement clears the set
        assert repo.secret_findings(o) == []
        store.bump_epoch(txn, "document")


# --- STO-051 -----------------------------------------------------------------------------------


def test_write_with_read_txn_refused__STO_051(setup) -> None:  # type: ignore[no-untyped-def]
    store, record = setup
    with store.write(name="seed") as txn:
        repo, sid, svid = seed(txn, record)
        repo.append_event(make_event(sid, svid, "added"))
        repo.add_origin(make_origin(sid, svid))
        repo.add_date_candidates([make_candidate(svid, "fm")])
        repo.replace_secret_findings(svid, [finding(svid, "aws", 1)])
        store.bump_epoch(txn, "document")
    source = make_source(record, "file:docs-c")
    version = make_version(sid, "v9")
    calls: list[Callable[[DocumentRepo], object]] = [
        lambda r: r.add_source(source),
        lambda r: r.update_source(sid, {"title": "x"}),
        lambda r: r.add_version(version),
        lambda r: r.update_version(svid, {"status": "removed"}),
        lambda r: r.append_event(make_event(sid, svid, "removed")),
        lambda r: r.add_origin(make_origin(sid, svid)),
        lambda r: r.add_date_candidates([make_candidate(svid, "other")]),
        lambda r: r.replace_secret_findings(svid, []),
        lambda r: r.delete_secret_findings(svid),
    ]
    with store.read() as rtxn:
        repo = DocumentRepo(rtxn)
        for call in calls:
            with pytest.raises(TypeError):
                call(repo)
        # Reads work, and nothing was written.
        assert repo.get_source(sid) is not None
        assert len(repo.events(sid)) == 1
        assert len(repo.secret_findings(svid)) == 1
        assert rtxn.query("SELECT COUNT(*) FROM sources") == [(1,)]
        assert rtxn.query("SELECT COUNT(*) FROM source_versions") == [(1,)]


def test_repository_never_commits_replaces_or_hashes_records__STO_051(setup) -> None:  # type: ignore[no-untyped-def]
    """A write that raises inside the caller's transaction is rolled back with it; the module
    controls no transaction and never replaces a row (R1-F4: `origin_records_keep` is bypassed by
    REPLACE); no record is hashed (R1-F9)."""
    store, record = setup
    with pytest.raises(KeyError):
        with store.write(name="t") as txn:
            seed(txn, record)
            store.bump_epoch(txn, "document")
            raise KeyError("the caller fails after the repository wrote")
    with store.read() as rtxn:
        assert rtxn.query("SELECT COUNT(*) FROM sources") == [(0,)]
        assert rtxn.query("SELECT COUNT(*) FROM source_versions") == [(0,)]
    import retrellysrag.storage.documents as module

    source = inspect.getsource(module)  # SQL is upper case, prose is not
    for word in (
        "COMMIT",
        "BEGIN",
        "ROLLBACK",
        "SAVEPOINT",
        "OR REPLACE",
        "REPLACE INTO",
        "ON CONFLICT",
        "UPSERT",
    ):
        assert word not in source, word


def test_update_leaves_fixed_columns_alone__DAT_038(setup) -> None:  # type: ignore[no-untyped-def]
    """An origin row survives every repository write of its version (R1-F4)."""
    store, record = setup
    with store.write(name="t") as txn:
        repo, sid, svid = seed(txn, record)
        repo.append_event(make_event(sid, svid, "added"))
        origin = make_origin(sid, svid)
        repo.add_origin(origin)
        repo.update_version(svid, {"status": "superseded", "superseded_at": LATER})
        repo.update_version(svid, {"source_mtime_ns": 5}, context="touch")
        repo.update_version(svid, {"language": "de"}, context="reprocess")
        repo.update_source(sid, {"status": "removed", "removed_by_user": True})
        assert repo.origins(svid) == [origin]
        store.bump_epoch(txn, "document")


# --- DAT-074 (FB-13a, review R9-F7) --------------------------------------------------------------


def test_sources_with_searchable_superseded_until__DAT_074(setup) -> None:  # type: ignore[no-untyped-def]
    """The units of the `history_unsearchable` job: the sources with a `superseded`,
    `searchable` version superseded at or before the cutoff, in `source_id` order, read through
    the repository rather than by SQL in `ingest` (review R9-F7)."""
    store, record = setup
    early, cutoff, late = "2026-11-30T08:00:00.000Z", NOW, LATER
    with store.write(name="t") as txn:
        repo = DocumentRepo(txn)
        rows = {
            "file:a": [("v1", "superseded", True, early)],  # a unit
            "file:b": [("v1", "superseded", True, cutoff)],  # a unit: at the cutoff
            "file:c": [("v1", "superseded", True, late)],  # superseded after the cutoff
            "file:d": [("v1", "superseded", False, early)],  # not searchable
            "file:e": [("v1", "removed", True, early)],  # not superseded
            "file:f": [("v1", "superseded", True, early), ("v2", "superseded", True, early)],
        }
        sids: dict[str, str] = {}
        for uri, versions in rows.items():
            source = make_source(record, uri)
            repo.add_source(source)
            sids[uri] = source.source_id
            for name, status, searchable, at in versions:
                repo.add_version(
                    make_version(
                        source.source_id,
                        uri + name,
                        status=status,
                        searchable=searchable,
                        superseded_at=at if status == "superseded" else None,
                        removed_at=at if status == "removed" else None,
                    )
                )
        store.bump_epoch(txn, "document")
    with store.read() as rtxn:
        found = DocumentRepo(rtxn).sources_with_searchable_superseded(until=cutoff)
    assert found == sorted([sids["file:a"], sids["file:b"], sids["file:f"]])
    with store.read() as rtxn:
        assert DocumentRepo(rtxn).sources_with_searchable_superseded(until=early) == sorted(
            [sids["file:a"], sids["file:f"]]
        )
