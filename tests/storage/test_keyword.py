"""The keyword index: `chunk_fts`, the optional `chunk_trgm` and the rebuild tables (M1 P1 Task 16).

STO-090 to STO-097, STO-108, STO-151, STO-255, STO-283. Rows are seeded with direct SQL, so this
file uses no repository of Tasks 13 to 15. Every test runs on Windows, macOS and Linux in CI;
the FTS5 behaviours the design rests on (plan Review Focus 1) are tests here, not probes.
"""

from __future__ import annotations

import hashlib
import itertools
import json
import logging
import re
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest

from retrellysrag.model.errors import lookup
from retrellysrag.model.ids import source_id, source_version_id
from retrellysrag.model.notices import Notice
from retrellysrag.storage.corpus import SqliteCorpusStore, WriteTxn
from retrellysrag.storage.keyword import (
    ARTIFACT_INDEX_BASE,
    REBUILD_STATE_KEY,
    TRIGRAM_SEARCH_SQL,
    KeywordOptions,
    KeywordRebuild,
    RebuildOptions,
    SqliteKeywordIndex,
    create_rebuild_tables,
    rebuild_state,
    recorded_options,
    split_identifiers,
)
from retrellysrag.storage.protocols import KeywordFields, KeywordFilters
from tests.support.maint_fixtures import NOW, make_env

WEIGHTS = (1.0, 1.0, 1.0, 1.0, 1.0)
_serial = itertools.count(1)


# --- seeding helpers (direct SQL) ---------------------------------------------------------------


@contextmanager
def write(store: SqliteCorpusStore, reason: str | None = "document") -> Iterator[WriteTxn]:
    """A write transaction that raises the epoch with `reason` once its body returns."""
    with store.write(name="test") as txn:
        yield txn
        if reason is not None:
            store.bump_epoch(txn, reason)


def seed_version(
    store: SqliteCorpusStore,
    texts: list[str],
    *,
    uri: str = "file:a",
    searchable: bool = True,
    status: str = "current",
    indexed: bool = True,
    sid: str | None = None,
) -> tuple[str, list[int]]:
    """A source (created once per `uri`; its id is `sid` when given), one new version of it
    and one chunk per text, each placed in that version. Returns (source_id, chunk_seqs)."""
    sid = sid or source_id("uid", uri)
    n = next(_serial)
    digest = hashlib.sha256(f"{uri}#{n}".encode()).hexdigest()
    svid = source_version_id(sid, digest)
    seqs: list[int] = []
    with write(store) as txn:
        txn.execute(
            "INSERT OR IGNORE INTO sources (source_id, canonical_uri, uri_kind, status,"
            " first_seen_at) VALUES (?, ?, 'file', 'active', ?)",
            (sid, uri, NOW),
        )
        txn.execute(
            "INSERT INTO source_versions (source_version_id, source_id, content_sha256,"
            " size_bytes, status, ingest_state, ingested_at, original_state, searchable)"
            " VALUES (?, ?, ?, 1, ?, 'recorded', ?, 'not_stored', ?)",
            (svid, sid, digest, status, NOW, int(searchable)),
        )
        for ordinal, text in enumerate(texts):
            cid = f"ch_{n:08d}{ordinal:016d}"
            seq = txn.query(
                "INSERT INTO chunks (chunk_id, source_id, text, text_sha256, heading_path,"
                " occurrence, block_type, chunker_name, chunker_version, indexed)"
                " VALUES (?, ?, ?, ?, '[]', 0, 'paragraph', 'fixture', '1', ?)"
                " RETURNING chunk_seq",
                (cid, sid, text, hashlib.sha256(text.encode()).hexdigest(), int(indexed)),
            )[0][0]
            txn.execute(
                "INSERT INTO chunk_placements (source_version_id, ordinal, chunk_seq, char_start,"
                " char_end, line_start, line_end) VALUES (?, ?, ?, 0, ?, 1, 1)",
                (svid, ordinal, seq, len(text)),
            )
            seqs.append(int(seq))
    return sid, seqs


def seed_artifact(store: SqliteCorpusStore, support_chunk_seq: int, role: str = "support") -> int:
    """A valid `table_summary` artifact with one link (`support` unless `role` says otherwise)
    to a chunk; returns its index id (STO-108)."""
    with write(store, "artifact") as txn:
        seq = int(
            txn.query("SELECT COALESCE(MAX(artifact_seq), 0) + 1 FROM derived_artifacts")[0][0]
        )
        txn.execute(
            "INSERT INTO derived_artifacts (artifact_id, artifact_seq, kind, text, text_sha256,"
            " generator_kind, parameters_json, code_version, generator_fingerprint,"
            " input_fingerprint, status, generated_at) VALUES (?, ?, 'table_summary', 'x', ?,"
            " 'algorithm', '{}', '1', 'gf', 'if', 'valid', ?)",
            (f"art_{seq:020d}", seq, "0" * 64, NOW),
        )
    add_link(store, ARTIFACT_INDEX_BASE + seq, support_chunk_seq, role)
    return ARTIFACT_INDEX_BASE + seq


def add_link(store: SqliteCorpusStore, index_id: int, chunk_seq: int, role: str) -> None:
    """A `derivation_links` row from the artifact at `index_id` to a chunk, with `role`."""
    with write(store, "artifact") as txn:
        artifact_id = txn.query(
            "SELECT artifact_id FROM derived_artifacts WHERE artifact_seq = ?",
            (index_id - ARTIFACT_INDEX_BASE,),
        )[0][0]
        chunk_id = txn.query("SELECT chunk_id FROM chunks WHERE chunk_seq = ?", (chunk_seq,))
        txn.execute(
            "INSERT INTO derivation_links (artifact_id, input_kind, input_id, role, input_hash)"
            " VALUES (?, 'chunk', ?, ?, ?)",
            (artifact_id, chunk_id[0][0], role, "0" * 64),
        )


def body(text: str, *, heading: str = "", prefix: str = "") -> KeywordFields:
    return KeywordFields(heading=heading, header="", prefix=prefix, body=text)


def set_recorded(store: SqliteCorpusStore, split: bool, trigram: bool) -> None:
    with write(store, None) as txn:
        txn.execute(
            "UPDATE corpus_meta SET value = ? WHERE key = 'keyword_options'",
            (json.dumps({"split_identifiers": split, "trigram": trigram}),),
        )


def enable_trigram(store: SqliteCorpusStore, *, split: bool = True) -> None:
    """Make the live tables trigram-on as Task 21's swap would: build the new tables with
    `create_rebuild_tables`, drop the old ones, rename, record the options, raise `index`."""
    with write(store, "index") as txn:
        create_rebuild_tables(txn, KeywordOptions(split_identifiers=split, trigram=True))
        txn.execute("DROP TABLE chunk_fts")
        txn.execute("DROP TABLE IF EXISTS chunk_trgm")
        txn.execute("ALTER TABLE chunk_fts_new RENAME TO chunk_fts")
        txn.execute("ALTER TABLE chunk_trgm_new RENAME TO chunk_trgm")
        txn.execute(
            "UPDATE corpus_meta SET value = ? WHERE key = 'keyword_options'",
            (json.dumps({"split_identifiers": split, "trigram": True}),),
        )


def plant_rebuild_row(store: SqliteCorpusStore, **options: bool) -> None:
    value = {
        "chunk_seq_bound": 10,
        "artifact_seq_bound": 2,
        "options": {"split_identifiers": False, "trigram": True, "lexical": True, **options},
        "covered_upto": 4,
    }
    with write(store, None) as txn:
        txn.execute(
            "INSERT OR REPLACE INTO corpus_meta (key, value) VALUES (?, ?)",
            (REBUILD_STATE_KEY, json.dumps(value)),
        )


def rowids(store: SqliteCorpusStore, table: str) -> set[int]:
    with store.read() as txn:
        return {int(r[0]) for r in txn.query(f"SELECT id FROM {table}_docsize")}


def matches(store: SqliteCorpusStore, table: str, expression: str) -> set[int]:
    with store.read() as txn:
        return {
            int(r[0])
            for r in txn.query(f"SELECT rowid FROM {table} WHERE {table} MATCH ?", (expression,))
        }


def table_exists(store: SqliteCorpusStore, name: str) -> bool:
    with store.read() as txn:
        return bool(txn.query("SELECT 1 FROM sqlite_master WHERE name = ?", (name,)))


def check_trigram_index(store: SqliteCorpusStore, table: str = "chunk_trgm") -> None:
    """FTS5's `integrity-check` with `rank = 1`: compares the external-content trigram index with
    the `chunks` rows. Raises `sqlite3.DatabaseError` ("malformed") when a delete was given the
    wrong text or skipped. Every `chunks` row must be indexed in `table` when it runs."""
    with write(store, "document" if table == "chunk_trgm" else None) as txn:
        txn.execute(f"INSERT INTO {table} ({table}, rank) VALUES ('integrity-check', 1)")


def drop_chunks_except(store: SqliteCorpusStore, keep: set[int]) -> None:
    """Delete every chunk (placement first) but `keep`, as a caller does after `remove`."""
    with write(store) as txn:
        for (seq,) in txn.query("SELECT chunk_seq FROM chunks"):
            if seq not in keep:
                txn.execute("DELETE FROM chunk_placements WHERE chunk_seq = ?", (seq,))
                txn.execute("DELETE FROM chunks WHERE chunk_seq = ?", (seq,))


def plant_meta(store: SqliteCorpusStore, key: str, value: str) -> None:
    with write(store, None) as txn:
        txn.execute("INSERT OR REPLACE INTO corpus_meta (key, value) VALUES (?, ?)", (key, value))


@contextmanager
def statement_spy(store: SqliteCorpusStore) -> Iterator[list[str]]:
    """Every statement the store's connection runs while the block is open."""
    seen: list[str] = []
    conn = store._connection()
    conn.set_trace_callback(seen.append)
    try:
        yield seen
    finally:
        conn.set_trace_callback(None)


def trigram_deletes(statements: list[str]) -> list[str]:
    return [s for s in statements if "'delete'" in s and "chunk_trgm" in s]


def search(
    index: SqliteKeywordIndex,
    store: SqliteCorpusStore,
    expression: str,
    *,
    weights: tuple[float, float, float, float, float] = WEIGHTS,
    limit: int = 100,
    filters: KeywordFilters | None = None,
    notices: list[Notice] | None = None,
) -> list[tuple[int, float]]:
    with store.read() as txn:
        return index.search(
            txn, expression, weights=weights, limit=limit, filters=filters, notices=notices
        )


def trigram(
    index: SqliteKeywordIndex, store: SqliteCorpusStore, s: str, limit: int = 100
) -> list[int]:
    with store.read() as txn:
        return index.trigram_search(txn, s, limit=limit)


def ids(results: list[tuple[int, float]]) -> list[int]:
    return [i for i, _ in results]


@pytest.fixture
def store(data_home: Path) -> Iterator[SqliteCorpusStore]:
    _, _, _, opened = make_env(data_home)
    yield opened
    opened.close()


@pytest.fixture
def index() -> SqliteKeywordIndex:
    return SqliteKeywordIndex()


@pytest.fixture(scope="module")
def shared_store(tmp_path_factory: pytest.TempPathFactory) -> Iterator[SqliteCorpusStore]:
    """One corpus with one indexed chunk for the parametrized cases that only read it (the
    malformed expressions and the error messages): one corpus for the module, not one per case."""
    _, _, _, opened = make_env(tmp_path_factory.mktemp("keyword") / "data home é")
    _, (seq,) = seed_version(opened, ["alpha"])
    with write(opened, "index") as txn:
        SqliteKeywordIndex().add(txn, seq, body("alpha"))
    yield opened
    opened.close()


# --- STO-090 to STO-092 -------------------------------------------------------------------------


def test_snake_case_is_one_token_and_phrases_work__STO_090(store, index) -> None:  # type: ignore[no-untyped-def]
    _, (seq,) = seed_version(store, ["json_decoder loads"])
    with write(store) as txn:
        index.add(txn, seq, body("json_decoder loads"))
    assert ids(search(index, store, "json_decoder")) == [seq]
    assert ids(search(index, store, '"json_decoder loads"')) == [seq]
    assert search(index, store, "body: json") == []  # the underscore keeps one token
    with store.read() as txn:
        sql = txn.query("SELECT sql FROM sqlite_master WHERE name = 'chunk_fts'")[0][0]
    compact = re.sub(r"\s+", "", sql)
    assert "tokenchars'_'" in compact and "detail=full" in compact


def test_ident_column_filled_when_recorded_on__STO_091(store, index) -> None:  # type: ignore[no-untyped-def]
    _, (a, b, c, d, *fill) = seed_version(
        store, ["JSONDecoder", "XMLDecoder", "decoder", "JSONDecoder other", "p", "q", "r"]
    )
    set_recorded(store, False, False)
    with write(store) as txn:
        index.add(txn, a, body("JSONDecoder"))
    assert search(index, store, "decoder") == []  # recorded off: no ident
    set_recorded(store, True, False)
    with write(store) as txn:
        index.add(txn, b, body("XMLDecoder"))
    assert ids(search(index, store, "decoder")) == [b]

    # The five weights act per column: `decoder` in `body` against `decoder` only in `ident`.
    with write(store) as txn:
        index.remove(txn, [a, b])
        index.add(txn, c, body("decoder"))
        index.add(txn, d, body("JSONDecoder other"))
        for n, seq in enumerate(fill):
            index.add(txn, seq, body(f"filler words number{n}"))
    assert ids(search(index, store, "decoder", weights=(1, 1, 1, 1, 0.5))) == [c, d]
    assert ids(search(index, store, "decoder", weights=(1, 1, 1, 0.1, 1))) == [d, c]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("HTTPServer", "http server"),
        ("snake_case_name", "snake case name"),
        ("parseJSON2Xml", "parse json xml"),
        ("getResponse2", "get response"),  # the digit piece has one character: dropped
        ("x_y", ""),
        ("decoder", ""),  # its only piece is itself
        ("Decoder", ""),
        ("HttpServer http_server", "http server"),  # distinct pieces, once
        ("2fast", ""),  # the match is `fast`, whose only piece is itself
        ("x2fast", "fast"),  # the match is `x2fast`: pieces x, 2, fast
        ("2fastLane", "fast lane"),
        ("überCool", "ber cool"),  # a non-ASCII letter ends a match: `berCool`
        ("naïveParser", "ve parser"),  # `na` (only itself) and `veParser`
        ("", ""),
    ],
)
def test_identifier_splitting__STO_092(text: str, expected: str) -> None:
    assert split_identifiers(text) == expected


def test_ident_is_built_from_the_four_columns_each_split_alone__STO_092(store, index) -> None:  # type: ignore[no-untyped-def]
    _, (seq,) = seed_version(store, ["c"])
    fields = KeywordFields(
        heading="fooBar", header="bazQux", prefix="quuxCorge", body="graultWaldo"
    )
    with write(store) as txn:
        index.add(txn, seq, fields)
    # An identifier in any one column reaches `ident` (a body-only `ident` misses three of them).
    for piece in ("foo", "bar", "baz", "qux", "quux", "corge", "grault", "waldo"):
        assert ids(search(index, store, f"ident: {piece}")) == [seq], piece
    # The last word of one column never joins the first word of the next into one identifier.
    for joined in ("barbaz", "quxquux", "corgegrault"):
        assert search(index, store, f"ident: {joined}") == [], joined


# --- STO-093 ------------------------------------------------------------------------------------


def test_rows_follow_add_and_remove__STO_093(store, index) -> None:  # type: ignore[no-untyped-def]
    _, (one, two, three, four) = seed_version(store, ["c one", "c two", "c three", "c four"])
    with write(store) as txn:
        index.add(txn, one, body("alpha"))
    with write(store) as txn:
        index.remove(txn, [one])
    with store.read() as txn:
        assert index.count(txn) == 0

    with write(store) as txn:
        index.add(txn, one, body("alpha", prefix="old"))
    with write(store) as txn:
        index.add(txn, one, body("alpha", prefix="newer"))  # a changed prefix replaces the row
    with store.read() as txn:
        assert index.count(txn) == 1
    assert ids(search(index, store, "prefix: newer")) == [one]
    assert search(index, store, "prefix: old") == []

    with write(store) as txn:
        index.remove(txn, [two])  # no row: nothing changes
    with store.read() as txn:
        assert index.count(txn) == 1

    class Boom(Exception):
        pass

    with pytest.raises(Boom):
        with write(store) as txn:
            index.remove(txn, [one])
            raise Boom
    with store.read() as txn:
        assert index.count(txn) == 1  # rolled back with the caller's transaction

    with write(store) as txn:
        index.remove(txn, [one])
    enable_trigram(store)
    with write(store) as txn:
        for seq in (one, two, three):
            index.add(txn, seq, body(f"row {seq}"))
        index.add(txn, two, body("row two again"))
        index.remove(txn, [three])
    with statement_spy(store) as seen:
        with write(store) as txn:
            index.remove(txn, [four])  # its `chunks` row exists; it has no keyword row
    assert trigram_deletes(seen) == []
    assert rowids(store, "chunk_trgm") == rowids(store, "chunk_fts") == {one, two}
    # The deletes passed each chunk's text: the index still agrees with `chunks` (R4-F6).
    drop_chunks_except(store, {one, two})  # the caller deletes the chunks it removed
    check_trigram_index(store)


@pytest.mark.probe
def test_fts5_contentless_delete_rename_and_trigram_like__STO_093__STO_094(store, index) -> None:  # type: ignore[no-untyped-def]
    with store.read() as txn:
        print("sqlite_version()", txn.query("SELECT sqlite_version()")[0][0])
    _, (seq,) = seed_version(store, ["raise JSONDecodeError here"])

    # Contentless chunk_fts with contentless_delete = 1: match, then delete by rowid.
    with write(store) as txn:
        index.add(txn, seq, body("raise JSONDecodeError here"))
    assert matches(store, "chunk_fts", "jsondecodeerror") == {seq}
    with write(store) as txn:
        txn.execute("DELETE FROM chunk_fts WHERE rowid = ?", (seq,))
    assert matches(store, "chunk_fts", "jsondecodeerror") == set()

    # Create chunk_fts_new, drop chunk_fts and rename in one BEGIN IMMEDIATE transaction.
    with write(store, "index") as txn:
        create_rebuild_tables(txn, KeywordOptions(split_identifiers=True, trigram=True))
        txn.execute(
            "INSERT INTO chunk_fts_new (rowid, heading, header, prefix, body, ident)"
            " VALUES (?, '', '', '', 'renamed table answers', '')",
            (seq,),
        )
        txn.execute("INSERT INTO chunk_trgm_new (rowid, text) VALUES (?, ?)", (seq, "x"))
        txn.execute(
            "INSERT INTO chunk_trgm_new (chunk_trgm_new, rowid, text) VALUES ('delete', ?, 'x')",
            (seq,),
        )
        txn.execute("DROP TABLE chunk_fts")
        txn.execute("ALTER TABLE chunk_fts_new RENAME TO chunk_fts")
        txn.execute("ALTER TABLE chunk_trgm_new RENAME TO chunk_trgm")
    assert matches(store, "chunk_fts", "renamed") == {seq}

    # The external-content trigram table answers LIKE, and misses after the delete command.
    with write(store) as txn:
        txn.execute(
            "INSERT INTO chunk_trgm (rowid, text) SELECT chunk_seq, text FROM chunks"
            " WHERE chunk_seq = ?",
            (seq,),
        )
    like = "SELECT rowid FROM chunk_trgm WHERE text LIKE '%SONDecodeErr%'"
    with store.read() as txn:
        assert [r[0] for r in txn.query(like)] == [seq]
    with write(store) as txn:
        txn.execute(
            "INSERT INTO chunk_trgm (chunk_trgm, rowid, text) VALUES ('delete', ?, ?)",
            (seq, "raise JSONDecodeError here"),
        )
    with store.read() as txn:
        assert txn.query(like) == []

        # The exact statement trigram_search issues answers through the trigram index.
        for substring in ("SONDecodeErr", "json_decode"):
            plan = [
                r[3] for r in txn.query("EXPLAIN QUERY PLAN " + TRIGRAM_SEARCH_SQL, (substring,))
            ]
            print(f"plan of TRIGRAM_SEARCH_SQL for {substring!r}: {plan}")
            trgm = [p for p in plan if re.search(r"\bt VIRTUAL TABLE INDEX", p)]
            assert len(trgm) == 1 and re.search(r"INDEX \d+:L0$", trgm[0]), plan
            # `chunks` by primary key and `chunk_fts` by rowid equality, never a scan per row.
            assert any(re.search(r"^SEARCH c USING INTEGER PRIMARY KEY", p) for p in plan), plan
            fts = [p for p in plan if re.search(r"\bf VIRTUAL TABLE INDEX", p)]
            assert len(fts) == 1 and re.search(r"INDEX \d+:=$", fts[0]), plan
        escaped = TRIGRAM_SEARCH_SQL.replace("|| '%'", "|| '%' ESCAPE '\\'", 1)
        assert escaped != TRIGRAM_SEARCH_SQL
        plan = [r[3] for r in txn.query("EXPLAIN QUERY PLAN " + escaped, ("SONDecodeErr",))]
        print(f"plan with ESCAPE (not used): {plan}")


def test_keyword_writes_need_the_callers_epoch_raise__STO_093__STO_151(store, index) -> None:  # type: ignore[no-untyped-def]
    _, (seq,) = seed_version(store, ["alpha"])
    before = store.epoch()
    with pytest.raises(RuntimeError):
        with write(store, None) as txn:
            index.add(txn, seq, body("alpha"))
    with store.read() as txn:
        assert index.count(txn) == 0
    with write(store, "document") as txn:
        index.add(txn, seq, body("alpha"))
    after = store.epoch()
    assert after.epoch == before.epoch + 1 and after.last_reason == "document"
    with store.read() as txn:
        assert index.count(txn) == 1


# --- STO-094 ------------------------------------------------------------------------------------


def test_trigram_table_written_and_searched__STO_094(store, index) -> None:  # type: ignore[no-untyped-def]
    _, (seq, x_only, k_only, accent, unindexed) = seed_version(
        store, ["raise JSONDecodeError now", "jsonXdecode", "count 5000", "café", "SONDecodeErr"]
    )
    # Trigram off (recorded): no table, no rows, nothing found.
    assert not table_exists(store, "chunk_trgm")
    with write(store) as txn:
        index.add(txn, seq, body("raise JSONDecodeError now"))
    assert trigram(index, store, "SONDecodeErr") == []

    enable_trigram(store)
    with write(store) as txn:
        for s, text in ((seq, "raise JSONDecodeError now"), (x_only, "jsonXdecode")):
            index.add(txn, s, body(text))
        index.add(txn, k_only, body("count 5000"))
        index.add(txn, accent, body("café"))
    assert rowids(store, "chunk_trgm") == {seq, x_only, k_only, accent}
    assert trigram(index, store, "SONDecodeErr") == [seq]
    assert trigram(index, store, "sondecodeerr") == [seq]  # ASCII case is folded, as LIKE does
    assert trigram(index, store, "CAFÉ") == []  # non-ASCII case is not
    assert trigram(index, store, "cafÉ") == []
    assert trigram(index, store, "café") == [accent]

    # `%` and `_` are literal, though the statement lets them act as wildcards.
    assert trigram(index, store, "json_decode") == []
    assert trigram(index, store, "500%") == []
    assert trigram(index, store, "abc%") == []  # accepted: a run of 3 free of % and _

    # A substring with no run of 3 characters free of % and _ runs no statement.
    for bad in ("js", "a%b_c", "%%%", "ab_cd"):
        with store.read() as txn:
            with statement_spy(store) as seen:
                with pytest.raises(ValueError):
                    index.trigram_search(txn, bad, limit=5)
        assert seen == [], bad

    # A chunk that holds the substring but has no chunk_fts row is never returned.
    with write(store) as txn:
        txn.execute(
            "INSERT INTO chunk_trgm (rowid, text) SELECT chunk_seq, text FROM chunks"
            " WHERE chunk_seq = ?",
            (unindexed,),
        )
    assert trigram(index, store, "SONDecodeErr") == [seq]

    # `limit` counts rows that pass, first by chunk_seq.
    _, five = seed_version(store, [f"needle{n} JSONDecodeError" for n in range(5)], uri="file:b")
    with write(store) as txn:
        for s in five:
            index.add(txn, s, body("needle"))
    assert trigram(index, store, "SONDecodeErr", limit=2) == [seq, five[0]]
    assert trigram(index, store, "needle", limit=2) == five[:2]

    # remove deletes the trigram row before the chunk row goes; no stale match afterwards.
    with write(store) as txn:
        index.remove(txn, [seq])
        txn.execute("DELETE FROM chunk_placements WHERE chunk_seq = ?", (seq,))
        txn.execute("DELETE FROM chunks WHERE chunk_seq = ?", (seq,))
    assert seq not in rowids(store, "chunk_trgm")
    assert trigram(index, store, "SONDecodeErr") == five
    check_trigram_index(store)  # a delete with the wrong text or none leaves a stale entry


def test_trigram_delete_runs_before_the_chunk_row_and_with_its_text__STO_094(store, index) -> None:  # type: ignore[no-untyped-def]
    _, (a, b, c) = seed_version(store, ["alpha JSONDecodeError", "beta needle", "gamma other"])
    enable_trigram(store)
    with write(store) as txn:
        for seq, text in ((a, "alpha JSONDecodeError"), (b, "beta needle"), (c, "gamma other")):
            index.add(txn, seq, body(text))
    check_trigram_index(store)  # every chunk is indexed: the check passes

    # The right order: remove, then the caller deletes the chunk row. The index stays exact.
    with write(store) as txn:
        index.remove(txn, [a])
        txn.execute("DELETE FROM chunk_placements WHERE chunk_seq = ?", (a,))
        txn.execute("DELETE FROM chunks WHERE chunk_seq = ?", (a,))
    check_trigram_index(store)
    assert trigram(index, store, "SONDecodeErr") == []

    # The wrong order: the chunk row is gone, so the delete command cannot be given its text.
    # The caller's mistake is loud (`RuntimeError`) and the transaction rolls back whole.
    with pytest.raises(RuntimeError):
        with write(store) as txn:
            txn.execute("DELETE FROM chunk_placements WHERE chunk_seq = ?", (b,))
            txn.execute("DELETE FROM chunks WHERE chunk_seq = ?", (b,))
            index.remove(txn, [b])
    assert rowids(store, "chunk_fts") == rowids(store, "chunk_trgm") == {b, c}
    assert trigram(index, store, "needle") == [b]
    check_trigram_index(store)


# --- STO-095, STO-096, STO-108 ------------------------------------------------------------------


def test_search_returns_ids_and_scores_with_sql_filters__STO_095(store, index) -> None:  # type: ignore[no-untyped-def]
    pads = iter(range(1000))

    def texts(n: int) -> list[str]:
        return [f"needle {' '.join(['pad'] * next(pads))}" for _ in range(n)]

    s1, one = seed_version(store, texts(5), uri="file:one")
    s2, two = seed_version(store, texts(30), uri="file:two", searchable=False)
    s3, three = seed_version(store, texts(15), uri="file:three")
    _, old = seed_version(store, texts(1), uri="file:old", status="superseded")
    with store.read() as txn:
        text_of = dict(txn.query("SELECT chunk_seq, text FROM chunks"))
    with write(store) as txn:
        for seq in (*one, *two, *three, *old):
            index.add(txn, seq, body(text_of[seq]))

    everything = search(index, store, "needle", limit=1000)
    assert {i for i, _ in everything} == {*one, *two, *three, *old}
    scores = [s for _, s in everything]
    assert scores == sorted(scores, reverse=True) and len(set(scores)) == len(scores)
    assert all(isinstance(i, int) and isinstance(s, float) for i, s in everything)

    five = search(
        index, store, "needle", limit=10, filters=KeywordFilters(source_ids=frozenset({s1, s2}))
    )
    assert [i for i, _ in five] == [i for i, _ in everything if i in set(one)]
    assert len(five) == 5

    passing = set(one) | set(three)
    ten = search(
        index, store, "needle", limit=10, filters=KeywordFilters(source_ids=frozenset({s1, s3}))
    )
    assert ten == [r for r in everything if r[0] in passing][:10]  # the filter runs first

    default = search(index, store, "needle", limit=1000, filters=KeywordFilters())
    assert set(ids(default)) == passing  # neither the unsearchable nor the superseded
    unsearchable = search(
        index,
        store,
        "needle",
        limit=1000,
        filters=KeywordFilters(source_ids=frozenset({s2}), searchable_only=False),
    )
    assert set(ids(unsearchable)) == set(two)

    with store.read() as txn, pytest.raises(ValueError):
        index.search(txn, '"unterminated', weights=WEIGHTS, limit=5)


def test_artifact_rows_under_index_ids__STO_096__STO_108(store, index) -> None:  # type: ignore[no-untyped-def]
    s1, (chunk,) = seed_version(store, ["the table"], uri="file:one")
    s2, _ = seed_version(store, ["other"], uri="file:two")
    enable_trigram(store)
    art = seed_artifact(store, chunk)
    assert art == ARTIFACT_INDEX_BASE + 1
    with write(store, "artifact") as txn:
        index.add(
            txn, art, KeywordFields(heading="Revenue table", header="", prefix="", body="quarterly")
        )
    assert ids(search(index, store, "quarterly")) == [art]
    assert ids(search(index, store, "heading: revenue")) == [art]
    only_s1 = KeywordFilters(source_ids=frozenset({s1}))
    only_s2 = KeywordFilters(source_ids=frozenset({s2}))
    assert ids(search(index, store, "quarterly", filters=only_s1)) == [art]
    assert search(index, store, "quarterly", filters=only_s2) == []
    assert ids(search(index, store, "quarterly", filters=KeywordFilters())) == [art]
    assert rowids(store, "chunk_trgm") == set()  # no trigram row for an artifact
    with write(store, "artifact") as txn:
        index.remove(txn, [art])
    assert search(index, store, "quarterly") == []
    with store.read() as txn:
        assert index.count(txn) == 0


MARKER = "zqmarkerx"  # query text that no message or repr may carry
MALFORMED_EXPRESSIONS = [
    '"unterminated',
    "(",
    "a AND",
    "AND",
    "foo: bar",  # no such column
    "*",
    "NEAR(a b, -1)",
    "NEAR(a b, x)",  # "expected integer", with text from the expression
    f"NEAR(a b, {MARKER})",
    f"{MARKER}: a",
    f'"{MARKER}',
    " NOT ".join(["a"] * 2000),  # deeper than FTS5's 256 levels of tree
    "(" * 5000,  # parser stack overflow
]


@pytest.mark.parametrize("expression", MALFORMED_EXPRESSIONS, ids=lambda e: e[:14])
def test_every_malformed_expression_is_a_value_error_without_its_text__STO_095(  # type: ignore[no-untyped-def]
    shared_store, index, expression
) -> None:
    secret = MARKER if MARKER in expression else expression[:6]
    shown = (lambda e: str(e) + repr(e)) if MARKER in expression else str  # a repr has `(`
    with shared_store.read() as txn:
        with pytest.raises(ValueError) as caught:
            index.search(txn, expression, weights=WEIGHTS, limit=5)
    assert len(str(caught.value)) < 100
    assert secret not in shown(caught.value)


def test_a_missing_table_is_not_a_value_error__STO_095(store, index) -> None:  # type: ignore[no-untyped-def]
    """`SQLITE_ERROR` that is not the expression's fault (the table is gone) keeps its class."""
    with write(store, "index") as txn:
        txn.execute("DROP TABLE chunk_fts")
    with store.read() as txn, pytest.raises(sqlite3.OperationalError) as caught:
        index.search(txn, "alpha", weights=WEIGHTS, limit=5)
    assert not isinstance(caught.value, ValueError)


def test_a_damaged_fts5_format_row_is_a_database_error_not_a_value_error__STO_095(  # type: ignore[no-untyped-def]
    data_home, index
) -> None:
    """FB4-F1. `invalid fts5 file format ... run 'rebuild'` is a primary `SQLITE_ERROR` about the
    index's state (a damaged `chunk_fts_config` row, or an SQLite older than the format), not
    about the expression. Every query meets it, so it is never the caller's `ValueError`."""
    _, cfg, record, opened = make_env(data_home)
    _, (seq,) = seed_version(opened, ["alpha"])
    with write(opened, "index") as txn:
        index.add(txn, seq, body("alpha"))
    opened.close()
    raw = sqlite3.connect(record.path / "corpus.db")
    raw.execute("UPDATE chunk_fts_config SET v = 99 WHERE k = 'version'")
    raw.commit()
    raw.close()
    reopened = SqliteCorpusStore.open(record, "write", cfg)
    try:
        with reopened.read() as txn, pytest.raises(sqlite3.OperationalError) as caught:
            index.search(txn, "alpha", weights=WEIGHTS, limit=5)
    finally:
        reopened.close()
    assert not isinstance(caught.value, ValueError)
    assert "invalid fts5 file format" in str(caught.value)


@pytest.mark.parametrize(
    "message",
    [
        "invalid fts5 file format (found 99, expected 4 or 5) - run 'rebuild'",
        "unable to use function MATCH in the requested context",
        "no such table: main.chunk_fts",
        "no such module: fts5",
        "SQL logic error",
        "something SQLite says in a later release",
    ],
)
def test_sqlite_error_messages_outside_the_parser_allow_list_are_database_errors__STO_095(
    shared_store, index, message
) -> None:  # type: ignore[no-untyped-def]
    """FB4-F1. The expression rule is an allow-list of the FTS5 parser's messages: any other
    primary `SQLITE_ERROR` message is a database error, and is re-raised as it came."""

    class FailingTxn:
        def query(self, sql: str, params: object = ()) -> list[tuple]:
            if "MATCH" in sql:
                error = sqlite3.OperationalError(message)
                error.sqlite_errorcode = sqlite3.SQLITE_ERROR
                raise error
            with shared_store.read() as txn:
                return txn.query(sql, params)  # type: ignore[arg-type]

    with pytest.raises(sqlite3.OperationalError):
        index.search(FailingTxn(), "alpha", weights=WEIGHTS, limit=5)  # type: ignore[arg-type]


def test_artifact_filter_needs_support_to_a_passing_chunk__STO_095__STO_108(store, index) -> None:  # type: ignore[no-untyped-def]
    sa, (ca,) = seed_version(store, ["a"], uri="file:a")
    sb, (cb,) = seed_version(store, ["b"], uri="file:b")
    sc, (cc,) = seed_version(store, ["c"], uri="file:c", searchable=False)
    # Supported by source b, but with a `context` / `member` link to a chunk of source a.
    by_context = seed_artifact(store, cb)
    add_link(store, by_context, ca, "context")
    by_member = seed_artifact(store, cb)
    add_link(store, by_member, ca, "member")
    supported = seed_artifact(store, ca)  # `support` link to source a
    hidden = seed_artifact(store, cc)  # `support` link to a chunk in an unsearchable version
    with write(store, "artifact") as txn:
        for index_id in (by_context, by_member, supported, hidden):
            index.add(txn, index_id, body("needle"))

    def found(filters: KeywordFilters | None) -> set[int]:
        return set(ids(search(index, store, "needle", filters=filters)))

    assert found(None) == {by_context, by_member, supported, hidden}
    # Only a `support` link counts: `context` and `member` links to source a do not pass it.
    assert found(KeywordFilters(source_ids=frozenset({sa}))) == {supported}
    assert found(KeywordFilters(source_ids=frozenset({sb}))) == {by_context, by_member}
    # The supporting chunk must be in a searchable version for `searchable_only`.
    assert found(KeywordFilters()) == {by_context, by_member, supported}
    assert found(KeywordFilters(searchable_only=False)) == {
        by_context,
        by_member,
        supported,
        hidden,
    }
    assert found(KeywordFilters(source_ids=frozenset({sc}))) == set()
    assert found(KeywordFilters(source_ids=frozenset({sc}), searchable_only=False)) == {hidden}


# --- STO-097 ------------------------------------------------------------------------------------


def test_add_follows_recorded_not_configured_options__STO_097(data_home: Path, index) -> None:  # type: ignore[no-untyped-def]
    registry, cfg, record, store = make_env(data_home)
    try:
        cfg.write_user("data.keyword.split_identifiers", False, actor="test")
        cfg.write_user("data.keyword.trigram", True, actor="test")
        with store.read() as txn:
            assert recorded_options(txn) == KeywordOptions(split_identifiers=True, trigram=False)
        _, (seq,) = seed_version(store, ["JSONDecoder"])
        with write(store) as txn:
            index.add(txn, seq, body("JSONDecoder"))
        assert matches(store, "chunk_fts", "ident: decoder") == {seq}
        assert not table_exists(store, "chunk_trgm")
    finally:
        store.close()


def test_missing_keyword_options_row_uses_new_corpus_options__STO_097(store, index) -> None:  # type: ignore[no-untyped-def]
    with write(store, None) as txn:
        txn.execute("DELETE FROM corpus_meta WHERE key = 'keyword_options'")
    with store.read() as txn:
        assert recorded_options(txn) is None
    _, (seq,) = seed_version(store, ["JSONDecoder"])
    with write(store) as txn:
        index.add(txn, seq, body("JSONDecoder"))
    assert matches(store, "chunk_fts", "ident: decoder") == {seq}
    assert not table_exists(store, "chunk_trgm")


@pytest.mark.parametrize(
    "value",
    [
        {"split_identifiers": "false", "trigram": "false"},  # `bool("false")` is true
        {"split_identifiers": 1, "trigram": 0},
        {"split_identifiers": True, "trigram": None},
        {"split_identifiers": True},
        [True, False],
        "text",
    ],
)
def test_recorded_options_parse_strictly__STO_097(store, value) -> None:  # type: ignore[no-untyped-def]
    plant_meta(store, "keyword_options", json.dumps(value))
    with store.read() as txn:
        assert recorded_options(txn) is None  # unreadable counts as differing (RR-3)
    plant_meta(store, "keyword_options", json.dumps({"split_identifiers": False, "trigram": True}))
    with store.read() as txn:
        assert recorded_options(txn) == KeywordOptions(split_identifiers=False, trigram=True)


# --- STO-255 ------------------------------------------------------------------------------------


def test_unavailable_while_migration_rebuild_pending__STO_255(store, index) -> None:  # type: ignore[no-untyped-def]
    _, (seq,) = seed_version(store, ["alpha"])
    with write(store) as txn:
        index.add(txn, seq, body("alpha"))
    with write(store, None) as txn:
        txn.execute("INSERT INTO corpus_meta (key, value) VALUES ('keyword_rebuild_pending', '2')")
    with store.read() as txn:
        assert index.available(txn) is False
    notices: list[Notice] = []
    assert search(index, store, "alpha", notices=notices) == []
    assert [n.code for n in notices] == ["STO_KEYWORD_REBUILDING"]
    entry = lookup("STO_KEYWORD_REBUILDING")
    assert entry.kind == "notice" and entry.retryable is False
    assert notices[0].message == entry.message
    assert search(index, store, "alpha") == []  # no list given: still no rows, no error

    with write(store, None) as txn:
        txn.execute("DELETE FROM corpus_meta WHERE key = 'keyword_rebuild_pending'")
    notices = []
    with store.read() as txn:
        assert index.available(txn) is True
    assert ids(search(index, store, "alpha", notices=notices)) == [seq]
    assert notices == []


# --- STO-283 ------------------------------------------------------------------------------------


def test_dual_writes_inside_add_and_remove__STO_283(store, index) -> None:  # type: ignore[no-untyped-def]
    _, seqs = seed_version(store, [f"chunk text {n}" for n in range(1, 13)])
    assert seqs == list(range(1, 13))
    for _ in range(3):
        seed_artifact(store, 1)
    art = ARTIFACT_INDEX_BASE + 3
    with write(store, None) as txn:
        create_rebuild_tables(txn, KeywordOptions(split_identifiers=False, trigram=True))

    # Without the row, live writes leave the new tables untouched.
    with write(store) as txn:
        for seq in (3, 7, 12, art):
            index.add(txn, seq, body(f"JSONDecoder c{seq}"))
    assert rowids(store, "chunk_fts_new") == set() and rowids(store, "chunk_trgm_new") == set()
    with write(store) as txn:
        index.remove(txn, [3, 7, 12, art])

    plant_rebuild_row(store)
    before = store.epoch()
    with write(store) as txn:
        for seq in (3, 7, 12, art):
            index.add(txn, seq, body(f"JSONDecoder c{seq}"))
    after = store.epoch()
    assert after.epoch == before.epoch + 1 and after.last_reason == "document"
    assert rowids(store, "chunk_fts") == {3, 7, 12, art}
    assert rowids(store, "chunk_fts_new") == {3, 12, art}  # 7 lies between covered_upto and 10
    assert rowids(store, "chunk_trgm_new") == {3, 12}
    assert matches(store, "chunk_fts", "ident: decoder") == {3, 7, 12, art}  # recorded: split
    assert matches(store, "chunk_fts_new", "ident: decoder") == set()  # the row's options: not
    assert matches(store, "chunk_fts_new", "body: jsondecoder") == {3, 12, art}

    with write(store) as txn:
        index.remove(txn, [3])
    assert 3 not in rowids(store, "chunk_fts") | rowids(store, "chunk_fts_new")
    assert rowids(store, "chunk_trgm_new") == {12}

    # A rebuild started with `index.lexical` off writes no new rows (STO-283, RR-7), but the
    # remove side still runs, so no row outlives its entry.
    plant_rebuild_row(store, lexical=False)
    with write(store) as txn:
        index.add(txn, 11, body("JSONDecoder c11"))
        index.remove(txn, [12])
    assert rowids(store, "chunk_fts") == {7, 11, art}
    assert rowids(store, "chunk_fts_new") == {art}
    assert rowids(store, "chunk_trgm_new") == set()
    drop_chunks_except(store, set())  # the caller deleted its chunks after `remove`
    check_trigram_index(store, "chunk_trgm_new")  # no stale entry from a wrong-text delete


def test_rebuild_table_writes_follow_the_rebuild_row__STO_283(store, index) -> None:  # type: ignore[no-untyped-def]
    _, seqs = seed_version(store, [f"chunk text {n}" for n in range(1, 13)])
    with write(store, None) as txn:
        create_rebuild_tables(txn, KeywordOptions(split_identifiers=False, trigram=True))
    with store.read() as txn:
        sql = dict(txn.query("SELECT name, sql FROM sqlite_master WHERE type = 'table'"))

    def normal(text: str, name: str) -> str:
        return re.sub(r"\s+", " ", text.replace(f'"{name}"', name).replace(name, "T")).strip()

    assert normal(sql["chunk_fts_new"], "chunk_fts_new") == normal(sql["chunk_fts"], "chunk_fts")
    trgm = re.sub(r"\s+", "", sql["chunk_trgm_new"])
    for part in ("content='chunks'", "content_rowid='chunk_seq'", "tokenize='trigram'",
                 "detail=none", "fts5(text,"):  # fmt: skip
        assert part in trgm, sql["chunk_trgm_new"]

    # Called again it drops and recreates both (a planted row is gone).
    with write(store, None) as txn:
        txn.execute(
            "INSERT INTO chunk_fts_new (rowid, heading, header, prefix, body, ident)"
            " VALUES (1, '', '', '', 'planted', '')"
        )
    with write(store, None) as txn:
        create_rebuild_tables(txn, KeywordOptions(split_identifiers=False, trigram=True))
    assert rowids(store, "chunk_fts_new") == set()
    # With trigram false no chunk_trgm_new is made, and a leftover one is dropped.
    with write(store, None) as txn:
        create_rebuild_tables(txn, KeywordOptions(split_identifiers=True, trigram=False))
    assert table_exists(store, "chunk_fts_new") and not table_exists(store, "chunk_trgm_new")

    # Without the row: rebuild_state is None and table="rebuild" is a caller error.
    with store.read() as txn:
        assert rebuild_state(txn) is None
    with pytest.raises(RuntimeError):
        with write(store, None) as txn:
            index.add(txn, 3, body("x"), table="rebuild")
    with pytest.raises(RuntimeError):
        with write(store, None) as txn:
            index.remove(txn, [3], table="rebuild")

    with write(store, None) as txn:
        create_rebuild_tables(txn, KeywordOptions(split_identifiers=False, trigram=True))
    plant_rebuild_row(store)
    with store.read() as txn:
        state = rebuild_state(txn)
    assert state == KeywordRebuild(
        chunk_seq_bound=10,
        artifact_seq_bound=2,
        covered_upto=4,
        options=RebuildOptions(split_identifiers=False, trigram=True, lexical=True),
    )
    for yes in (3, 4, 11, ARTIFACT_INDEX_BASE + 3):
        assert state.dual_write(yes), yes
    for no in (5, 10, ARTIFACT_INDEX_BASE + 2):
        assert not state.dual_write(no), no

    before = store.epoch()
    with write(store, None) as txn:  # commits without bump_epoch: no visible table written
        for seq in (3, 5, 6):
            index.add(txn, seq, body(f"JSONDecoder c{seq}"), table="rebuild")
    assert store.epoch() == before
    assert rowids(store, "chunk_fts") == set()  # untouched
    assert rowids(store, "chunk_fts_new") == {3, 5, 6}
    assert rowids(store, "chunk_trgm_new") == {3, 5, 6}
    assert matches(store, "chunk_fts_new", "ident: decoder") == set()  # the row's options

    with statement_spy(store) as seen:
        with write(store, None) as txn:
            index.remove(txn, [5], table="rebuild")
    deletes = trigram_deletes(seen)
    assert len(deletes) == 1 and "chunk text 5" in deletes[0]  # passes the chunk's text
    with statement_spy(store) as seen:
        with write(store, None) as txn:
            index.remove(txn, [9], table="rebuild")  # no row
    assert trigram_deletes(seen) == []
    assert rowids(store, "chunk_trgm_new") == rowids(store, "chunk_fts_new") == {3, 6}
    assert rowids(store, "chunk_fts") == set()
    assert seqs[0] == 1
    drop_chunks_except(store, {3, 6})
    check_trigram_index(store, "chunk_trgm_new")


def _rebuild_row(**changes: object) -> str:
    value: dict[str, object] = {
        "chunk_seq_bound": 10,
        "artifact_seq_bound": 2,
        "covered_upto": 4,
        "options": {"split_identifiers": False, "trigram": True, "lexical": True},
    }
    value.update(changes)
    return json.dumps(value)


MALFORMED_REBUILD_ROWS = [
    "SECRETMARKER {not json",
    json.dumps(["SECRETMARKER"]),
    json.dumps({"SECRETMARKER": 1}),  # keys missing
    _rebuild_row(options="SECRETMARKER"),
    _rebuild_row(options={"split_identifiers": "false", "trigram": "true", "lexical": "true"}),
    _rebuild_row(options={"split_identifiers": 0, "trigram": 1, "lexical": 1}),
    _rebuild_row(options={"split_identifiers": False, "trigram": True}),  # `lexical` missing
    _rebuild_row(chunk_seq_bound="SECRETMARKER"),
]


@pytest.mark.parametrize("raw", MALFORMED_REBUILD_ROWS)
def test_malformed_rebuild_row_is_treated_as_missing__STO_283(  # type: ignore[no-untyped-def]
    store, index, caplog, raw
) -> None:
    """A row that does not parse is a missing one: live writes skip the dual writes and log one
    warning that names no text from the row; `rebuild_state` gives `None` (Task 21's unit then
    starts over). Halting every document commit over derived data would be out of proportion."""
    _, seqs = seed_version(store, [f"chunk text {n}" for n in range(1, 13)])
    with write(store, None) as txn:
        create_rebuild_tables(txn, KeywordOptions(split_identifiers=False, trigram=True))
    plant_meta(store, REBUILD_STATE_KEY, raw)
    logger = "retrellysrag.storage.keyword"

    def warnings() -> list[logging.LogRecord]:
        return [r for r in caplog.records if r.name == logger and r.levelno == logging.WARNING]

    with caplog.at_level(logging.DEBUG, logger=logger):
        with store.read() as txn:
            assert rebuild_state(txn) is None
        assert len(warnings()) == 1

        caplog.clear()
        with write(store) as txn:  # ids 3, 12 are in the dual-write range of a valid row
            for seq in (3, 12):
                index.add(txn, seq, body(f"JSONDecoder c{seq}"))
        assert len(warnings()) == 2  # one per `add` call, never an exception
        assert rowids(store, "chunk_fts") == {3, 12}
        assert rowids(store, "chunk_fts_new") == set() == rowids(store, "chunk_trgm_new")

        caplog.clear()
        with write(store) as txn:
            index.remove(txn, [3, 12])  # one call, two ids: one warning
        assert len(warnings()) == 1
        assert rowids(store, "chunk_fts") == set()

        # `table="rebuild"` needs a usable row, as for a missing one.
        caplog.clear()
        with pytest.raises(RuntimeError):
            with write(store, None) as txn:
                index.add(txn, 3, body("x"), table="rebuild")
    assert "SECRETMARKER" not in caplog.text and all(
        "SECRETMARKER" not in str(r.args) for r in caplog.records
    )

    # A well-formed row logs nothing and dual-writes again.
    plant_meta(store, REBUILD_STATE_KEY, _rebuild_row())
    caplog.clear()
    with caplog.at_level(logging.DEBUG, logger=logger):
        with write(store) as txn:
            index.add(txn, 3, body("JSONDecoder c3"))
    assert warnings() == [] and rowids(store, "chunk_fts_new") == {3}
    assert seqs[0] == 1


def test_sqlite_error_other_than_a_bad_expression_is_not_a_value_error__STO_095(
    store, index, monkeypatch
) -> None:  # type: ignore[no-untyped-def]
    """Only a malformed expression is the caller's `ValueError`; a database error keeps its
    own class (error boundary: a busy or corrupt database is not a programming error)."""
    _, (seq,) = seed_version(store, ["alpha"])
    with write(store) as txn:
        index.add(txn, seq, body("alpha"))

    class FailingTxn:
        def query(self, sql: str, params: object = ()) -> list[tuple]:
            if "MATCH" in sql:
                raise sqlite3.OperationalError("database is locked")
            with store.read() as txn:
                return txn.query(sql, params)  # type: ignore[arg-type]

    with pytest.raises(sqlite3.OperationalError):
        index.search(FailingTxn(), "alpha", weights=WEIGHTS, limit=5)  # type: ignore[arg-type]
