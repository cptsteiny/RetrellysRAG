"""Texts, chunks, placements, regions and tables through `ChunkRepo` (M1 P1 Task 14).

Requirements: DAT-010, DAT-011, DAT-012, MST-063, STO-075, STO-151, STO-257 and, for the rule
that a write needs a write transaction, STO-051. The repository never opens a transaction and
never raises the epoch: each test writes inside `store.write(...)` with `bump_epoch`.
"""

from __future__ import annotations

import sqlite3
import zlib
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from retrellysrag.model.data import (
    Chunk,
    ChunkPlacement,
    ChunkRegion,
    ExtractedText,
    TableCell,
    TableRecord,
)
from retrellysrag.model.ids import chunk_id as make_chunk_id
from retrellysrag.model.ids import sha256_hex, source_id, source_version_id
from retrellysrag.model.records import CorpusRecord
from retrellysrag.storage.chunks import ChunkRepo, IndexedChange, line_count_of
from retrellysrag.storage.corpus import SqliteCorpusStore, WriteTxn
from retrellysrag.storage.texts import placement_mismatches
from tests.support.store_fixtures import make_registry

NOW = "2026-11-30T10:00:00.000Z"
URI = "file:chunks-a"


@pytest.fixture
def setup(data_home: Path) -> Iterator[tuple[SqliteCorpusStore, CorpusRecord]]:
    reg, cfg = make_registry(data_home)
    record = reg.create_corpus("alpha")
    store = SqliteCorpusStore.open(record, "write", cfg)
    try:
        yield store, record
    finally:
        store.close()


def sid_of(record: CorpusRecord) -> str:
    return source_id(record.corpus_uid, URI)


def add_source(txn: WriteTxn, record: CorpusRecord) -> str:
    sid = sid_of(record)
    txn.execute(
        "INSERT INTO sources (source_id, canonical_uri, uri_kind, status, first_seen_at)"
        " VALUES (?, ?, 'file', 'active', ?)",
        (sid, URI, NOW),
    )
    return sid


def add_version(
    txn: WriteTxn, sid: str, name: str, *, status: str = "current", searchable: int = 1
) -> str:
    svid = source_version_id(sid, sha256_hex(name.encode()))
    txn.execute(
        "INSERT INTO source_versions (source_version_id, source_id, content_sha256, size_bytes,"
        " status, ingest_state, ingested_at, original_state, searchable)"
        " VALUES (?, ?, ?, 1, ?, 'recorded', ?, 'not_stored', ?)",
        (svid, sid, sha256_hex(name.encode()), status, NOW, searchable),
    )
    return svid


def text_record(svid: str, text: str) -> ExtractedText:
    return ExtractedText(
        source_version_id=svid,
        text=text,
        text_sha256=sha256_hex(text.encode("utf-8")),
        char_count=len(text),
        line_count=line_count_of(text),
    )


def chunk_record(
    sid: str, text: str, *, occurrence: int = 0, heading: tuple[str, ...] = ()
) -> Chunk:
    sha = sha256_hex(text.encode("utf-8"))
    return Chunk(
        chunk_id=make_chunk_id(sid, sha, heading, "1", occurrence),
        source_id=sid,
        text=text,
        text_sha256=sha,
        heading_path=heading,
        occurrence=occurrence,
        block_type="paragraph",
        index_header=None,
        chunker_name="fixture",
        chunker_version="1",
    )


def placement(
    chunk: Chunk,
    svid: str,
    ordinal: int,
    start: int,
    end: int,
    *,
    text: str,
    parent: str | None = None,
    prev: str | None = None,
    next_: str | None = None,
    table_id: str | None = None,
    native: dict[str, object] | None = None,
) -> ChunkPlacement:
    return ChunkPlacement(
        chunk_id=chunk.chunk_id,
        source_version_id=svid,
        ordinal=ordinal,
        char_start=start,
        char_end=end,
        line_start=text.count("\n", 0, start) + 1,
        line_end=text.count("\n", 0, max(end - 1, start)) + 1,
        page_start=None,
        page_end=None,
        page_label=None,
        table_id=table_id,
        figure_id=None,
        cell_range=None,
        symbol_path=None,
        byte_start=None,
        byte_end=None,
        native=native,
        parent_chunk_id=parent,
        prev_chunk_id=prev,
        next_chunk_id=next_,
    )


def place_text(
    repo: ChunkRepo, sid: str, svid: str, text: str, spans: list[tuple[int, int]]
) -> list[Chunk]:
    """Store `text` for the version, one chunk per span, and place them in order."""
    repo.put_text(text_record(svid, text))
    chunks = [chunk_record(sid, text[s:e], occurrence=i) for i, (s, e) in enumerate(spans)]
    for chunk in chunks:
        repo.upsert_chunk(chunk)
    repo.put_placements(
        [
            placement(c, svid, i, s, e, text=text)
            for i, (c, (s, e)) in enumerate(zip(chunks, spans, strict=True))
        ]
    )
    return chunks


# --- DAT-010 -----------------------------------------------------------------------------------


def test_placement_text_equals_extracted_span__DAT_010(setup) -> None:  # type: ignore[no-untyped-def]
    store, record = setup
    text = "é first\nsecond 😀 line\nthird"
    spans = [(0, 7), (8, 20), (21, len(text))]
    with store.write(name="t") as txn:
        sid = add_source(txn, record)
        svid = add_version(txn, sid, "v1")
        repo = ChunkRepo(txn)
        chunks = place_text(repo, sid, svid, text, spans)
        store.bump_epoch(txn, "document")
        assert [text[s:e] for s, e in spans] == [c.text for c in chunks]
        assert placement_mismatches(txn._conn, sample_pct=None) == []

        # One code point off: refused, and none of the call's placements is written.
        svid2 = add_version(txn, sid, "v2", status="superseded")
        repo.put_text(text_record(svid2, text))
        good = chunk_record(sid, text[0:7], occurrence=7)
        bad = chunk_record(sid, text[8:20], occurrence=8)
        repo.upsert_chunk(good)
        repo.upsert_chunk(bad)
        with pytest.raises(ValueError, match=rf"{svid2}.*1|1.*{svid2}"):
            repo.put_placements(
                [
                    placement(good, svid2, 0, 0, 7, text=text),
                    placement(bad, svid2, 1, 9, 21, text=text),  # shifted by one
                ]
            )
        assert repo.placements(svid2) == []

        # A span past the end of the text.
        short = chunk_record(sid, "tail", occurrence=9)
        repo.upsert_chunk(short)
        with pytest.raises(ValueError):
            repo.put_placements(
                [placement(short, svid2, 0, len(text) - 4, len(text) + 5, text=text)]
            )
        assert repo.placements(svid2) == []

        # A version with no extracted text.
        svid3 = add_version(txn, sid, "v3", status="superseded")
        with pytest.raises(ValueError, match=svid3):
            repo.put_placements([placement(good, svid3, 0, 0, 7, text=text)])
        assert repo.placements(svid3) == []


def test_put_placements_checks_the_call__DAT_010(setup) -> None:  # type: ignore[no-untyped-def]
    store, record = setup
    text = "alpha beta gamma"
    with store.write(name="t") as txn:
        sid = add_source(txn, record)
        v1 = add_version(txn, sid, "v1")
        v2 = add_version(txn, sid, "v2", status="superseded")
        repo = ChunkRepo(txn)
        repo.put_text(text_record(v1, text))
        repo.put_text(text_record(v2, text))
        a = chunk_record(sid, "alpha", occurrence=0)
        b = chunk_record(sid, "beta", occurrence=1)
        stranger = chunk_record(sid, "gamma", occurrence=2)  # never stored
        repo.upsert_chunk(a)
        repo.upsert_chunk(b)
        # A chunk that is not stored.
        with pytest.raises(ValueError):
            repo.put_placements([placement(stranger, v1, 0, 11, 16, text=text)])
        # A neighbour that is not placed in the same call.
        with pytest.raises(ValueError):
            repo.put_placements([placement(a, v1, 0, 0, 5, text=text, next_=b.chunk_id)])
        # Placements of two versions in one call.
        with pytest.raises(ValueError):
            repo.put_placements(
                [placement(a, v1, 0, 0, 5, text=text), placement(b, v2, 0, 6, 10, text=text)]
            )
        assert repo.placements(v1) == [] and repo.placements(v2) == []
        store.bump_epoch(txn, "document")


# --- DAT-011 -----------------------------------------------------------------------------------


def test_chunk_exists_while_retained_placement__DAT_011(setup) -> None:  # type: ignore[no-untyped-def]
    store, record = setup
    text = "shared paragraph text"
    with store.write(name="t") as txn:
        sid = add_source(txn, record)
        v1 = add_version(txn, sid, "v1", status="superseded")
        v2 = add_version(txn, sid, "v2", status="current")
        repo = ChunkRepo(txn)
        (chunk,) = place_text(repo, sid, v1, text, [(0, len(text))])
        repo.put_text(text_record(v2, text))
        assert repo.upsert_chunk(chunk) == repo.chunk_seqs([chunk.chunk_id])[chunk.chunk_id]
        repo.put_placements([placement(chunk, v2, 0, 0, len(text), text=text)])
        seq = repo.chunk_seqs([chunk.chunk_id])[chunk.chunk_id]

        assert repo.unplaced([seq]) == []
        repo.delete_placements(v2)
        assert repo.unplaced([seq]) == []  # v1 is retained
        with pytest.raises(ValueError):
            repo.delete_chunks([seq])  # placed in a retained version
        assert repo.get_chunk(chunk.chunk_id) is not None

        txn.execute(
            "UPDATE source_versions SET status = 'expired' WHERE source_version_id = ?", (v1,)
        )
        repo.delete_placements(v1)
        assert repo.unplaced([seq]) == [seq]
        assert repo.delete_chunks([seq]) == 1
        assert repo.get_chunk(chunk.chunk_id) is None
        store.bump_epoch(txn, "propagation")


def test_expired_version_placement_does_not_retain__DAT_011(setup) -> None:  # type: ignore[no-untyped-def]
    store, record = setup
    text = "only in an expired version"
    with store.write(name="t") as txn:
        sid = add_source(txn, record)
        v1 = add_version(txn, sid, "v1", status="expired", searchable=0)
        repo = ChunkRepo(txn)
        (chunk,) = place_text(repo, sid, v1, text, [(0, len(text))])
        seq = repo.chunk_seqs([chunk.chunk_id])[chunk.chunk_id]
        assert repo.unplaced([seq]) == [seq]  # its only placement is in an expired version
        txn.execute(
            "UPDATE source_versions SET status = 'removed' WHERE source_version_id = ?", (v1,)
        )
        assert repo.unplaced([seq]) == []  # a removed version is retained
        store.bump_epoch(txn, "document")


def test_lost_chunks_query__DAT_011(setup) -> None:  # type: ignore[no-untyped-def]
    store, record = setup
    text = "one two three"
    spans = [(0, 3), (4, 7), (8, 13)]
    with store.write(name="t") as txn:
        sid = add_source(txn, record)
        v1 = add_version(txn, sid, "v1", status="superseded")
        v2 = add_version(txn, sid, "v2", status="current")
        repo = ChunkRepo(txn)
        chunks = place_text(repo, sid, v1, text, spans)
        repo.put_text(text_record(v2, text))
        repo.put_placements([placement(chunks[1], v2, 0, 4, 7, text=text)])
        seqs = repo.chunk_seqs([c.chunk_id for c in chunks])
        ordered = [seqs[c.chunk_id] for c in chunks]
        assert repo.lost(ordered) == [ordered[0], ordered[2]]
        assert repo.live(ordered) == {ordered[1]}
        store.bump_epoch(txn, "document")


# --- DAT-012 -----------------------------------------------------------------------------------


def test_live_and_indexed_flags__DAT_012(setup) -> None:  # type: ignore[no-untyped-def]
    store, record = setup
    text = "alpha beta"
    with store.write(name="t") as txn:
        sid = add_source(txn, record)
        old = add_version(txn, sid, "old", status="superseded", searchable=1)
        cur = add_version(txn, sid, "cur", status="current", searchable=1)
        repo = ChunkRepo(txn)
        (a,) = place_text(repo, sid, old, text, [(0, 5)])
        repo.put_text(text_record(cur, "gamma"))
        c = chunk_record(sid, "gamma", occurrence=3)
        repo.upsert_chunk(c)
        repo.put_placements([placement(c, cur, 0, 0, 5, text="gamma")])
        seq_a = repo.chunk_seqs([a.chunk_id])[a.chunk_id]
        seq_c = repo.chunk_seqs([c.chunk_id])[c.chunk_id]
        assert not repo.get_chunk(a.chunk_id).indexed  # type: ignore[union-attr]

        change = repo.refresh_indexed([seq_c, seq_a])
        assert isinstance(change, IndexedChange)
        assert change.became_indexed == (seq_a, seq_c) and change.became_unindexed == ()
        assert repo.get_chunk(a.chunk_id).indexed is True  # type: ignore[union-attr]
        assert repo.live([seq_a, seq_c]) == {seq_c}  # a is indexed but not live
        assert repo.refresh_indexed([seq_a, seq_c]) == IndexedChange((), ())  # nothing changed

        txn.execute("UPDATE source_versions SET searchable = 0 WHERE source_version_id = ?", (old,))
        change = repo.refresh_indexed([seq_a, seq_c])
        assert change == IndexedChange((), (seq_a,))
        assert repo.get_chunk(a.chunk_id).indexed is False  # type: ignore[union-attr]
        assert repo.live([seq_a]) == set()  # neither live nor indexed
        assert repo.get_chunk(c.chunk_id).indexed is True  # type: ignore[union-attr]
        assert repo.live([seq_c]) == {seq_c}
        store.bump_epoch(txn, "propagation")


# --- MST-063 -----------------------------------------------------------------------------------


def test_shared_chunk_one_row_two_placements__MST_063(setup) -> None:  # type: ignore[no-untyped-def]
    store, record = setup
    text1 = "intro\nshared body\noutro"
    text2 = "preface\n\nintro\nshared body\nclosing remarks"
    with store.write(name="t") as txn:
        sid = add_source(txn, record)
        v1 = add_version(txn, sid, "v1", status="superseded")
        v2 = add_version(txn, sid, "v2", status="current")
        repo = ChunkRepo(txn)
        repo.put_text(text_record(v1, text1))
        repo.put_text(text_record(v2, text2))
        intro = chunk_record(sid, "intro", occurrence=0)
        shared = chunk_record(sid, "shared body", occurrence=0)
        outro = chunk_record(sid, "outro", occurrence=0)
        tail = chunk_record(sid, "closing remarks", occurrence=0)
        seq_shared = repo.upsert_chunk(shared)
        for c in (intro, outro, tail):
            repo.upsert_chunk(c)
        repo.put_placements(
            [
                placement(intro, v1, 0, 0, 5, text=text1, next_=shared.chunk_id),
                placement(
                    shared,
                    v1,
                    1,
                    6,
                    17,
                    text=text1,
                    parent=intro.chunk_id,
                    prev=intro.chunk_id,
                    next_=outro.chunk_id,
                    native={"k": [1, 2]},
                ),
                placement(outro, v1, 2, 18, 23, text=text1, prev=shared.chunk_id),
            ]
        )
        repo.put_placements(
            [
                placement(shared, v2, 3, 15, 26, text=text2, prev=None, next_=tail.chunk_id),
                placement(tail, v2, 4, 27, 42, text=text2, prev=shared.chunk_id),
            ]
        )
        assert repo.upsert_chunk(shared) == seq_shared  # the second call changes nothing
        rows = txn.query("SELECT COUNT(*) FROM chunks WHERE chunk_id = ?", (shared.chunk_id,))
        assert rows == [(1,)]
        counts = txn.query(
            "SELECT COUNT(*) FROM chunk_placements WHERE chunk_seq = ?", (seq_shared,)
        )
        assert counts == [(2,)]

        p1 = {p.ordinal: p for p in repo.placements(v1)}
        p2 = {p.ordinal: p for p in repo.placements(v2)}
        assert p1[1].char_start == 6 and p1[1].char_end == 17 and p1[1].line_start == 2
        assert p2[3].char_start == 15 and p2[3].char_end == 26 and p2[3].line_start == 4
        assert p1[1].parent_chunk_id == intro.chunk_id
        assert p1[1].prev_chunk_id == intro.chunk_id and p1[1].next_chunk_id == outro.chunk_id
        assert p1[1].native == {"k": [1, 2]}
        assert p1[0].parent_chunk_id is None and p1[0].prev_chunk_id is None
        assert p2[3].prev_chunk_id is None and p2[3].next_chunk_id == tail.chunk_id
        assert p2[4].prev_chunk_id == shared.chunk_id
        assert repo.current_placement(shared.chunk_id) == p2[3]
        assert repo.current_placement(outro.chunk_id) is None  # only in a superseded version
        assert [p.ordinal for p in repo.placements(v1)] == [0, 1, 2]

        # The unique (chunk_seq, source_version_id) index refuses a second placement.
        with pytest.raises(sqlite3.IntegrityError):
            repo.put_placements([placement(shared, v2, 9, 15, 26, text=text2)])
        store.bump_epoch(txn, "document")


def test_upsert_chunk_refuses_changed_content__MST_063(setup) -> None:  # type: ignore[no-untyped-def]
    store, record = setup
    with store.write(name="t") as txn:
        sid = add_source(txn, record)
        repo = ChunkRepo(txn)
        chunk = chunk_record(sid, "same id", heading=("A", "é"))
        seq = repo.upsert_chunk(chunk)
        stored = repo.get_chunk(chunk.chunk_id)
        assert stored is not None
        assert stored.chunk_seq == seq and stored.indexed is False
        assert stored.heading_path == ("A", "é") and stored.token_count is None
        # Same id, different content hash: corruption of a content-derived identifier.
        other = chunk_record(sid, "other text")
        forged = Chunk(**{**other.__dict__, "chunk_id": chunk.chunk_id})
        with pytest.raises(ValueError, match=chunk.chunk_id):
            repo.upsert_chunk(forged)
        assert repo.get_chunk(chunk.chunk_id) == stored
        assert repo.chunk_ids([seq, 999_999]) == {seq: chunk.chunk_id}
        assert repo.chunk_seqs([chunk.chunk_id, "ch_unknown"]) == {chunk.chunk_id: seq}
        store.bump_epoch(txn, "document")


def test_lookups_batch_large_id_lists__MST_063(setup) -> None:  # type: ignore[no-untyped-def]
    store, record = setup
    with store.write(name="t") as txn:
        sid = add_source(txn, record)
        repo = ChunkRepo(txn)
        chunks = [chunk_record(sid, f"chunk {i}", occurrence=i) for i in range(1203)]
        seqs = [repo.upsert_chunk(c) for c in chunks]
        assert len(set(seqs)) == 1203
        assert repo.chunk_seqs([c.chunk_id for c in chunks]) == {
            c.chunk_id: s for c, s in zip(chunks, seqs, strict=True)
        }
        assert repo.chunk_ids(seqs) == {s: c.chunk_id for c, s in zip(chunks, seqs, strict=True)}
        assert repo.unplaced(seqs) == sorted(seqs)
        assert repo.lost(seqs) == sorted(seqs)
        assert repo.delete_chunks(seqs) == 1203
        store.bump_epoch(txn, "propagation")


# --- STO-075 -----------------------------------------------------------------------------------


def test_text_zlib_compressed__STO_075(setup) -> None:  # type: ignore[no-untyped-def]
    store, record = setup
    text = ("naïve café 😀 repeated line\n" * 200).rstrip("\n")
    with store.write(name="t") as txn:
        sid = add_source(txn, record)
        v1 = add_version(txn, sid, "v1")
        v2 = add_version(txn, sid, "v2", status="superseded")
        low, high = ChunkRepo(txn, compression_level=1), ChunkRepo(txn, compression_level=9)
        low.put_text(text_record(v1, text))
        high.put_text(text_record(v2, text))
        for svid, level in ((v1, 1), (v2, 9)):
            blob, compression = txn.query(
                "SELECT text_z, compression FROM extracted_texts WHERE source_version_id = ?",
                (svid,),
            )[0]
            assert compression == "zlib"
            assert zlib.decompress(blob).decode("utf-8") == text
            assert blob == zlib.compress(text.encode("utf-8"), level)
        assert low.get_text(v2) == text_record(v2, text)
        assert high.get_text(v1) == text_record(v1, text)
        assert high.get_text("sv_missing") is None

        # Replacing a text (reprocess) keeps one row.
        newer = "replacement é"
        low.put_text(text_record(v1, newer))
        assert low.get_text(v1) == text_record(v1, newer)
        assert txn.query("SELECT COUNT(*) FROM extracted_texts") == [(2,)]
        assert low.delete_text(v1) is True and low.delete_text(v1) is False
        store.bump_epoch(txn, "document")


@pytest.mark.parametrize(
    "mutate",
    [
        pytest.param(lambda t: {"char_count": t.char_count + 1}, id="char_count"),
        pytest.param(lambda t: {"line_count": t.line_count + 1}, id="line_count"),
        pytest.param(lambda t: {"text_sha256": "0" * 64}, id="text_sha256"),
    ],
)
def test_text_counts_checked__STO_075(setup, mutate) -> None:  # type: ignore[no-untyped-def]
    store, record = setup
    text = "a😀\nb"  # a code point outside the BMP counts once
    good = text_record("placeholder", text)
    assert good.char_count == 4 and good.line_count == 2
    with store.write(name="t") as txn:
        sid = add_source(txn, record)
        v1 = add_version(txn, sid, "v1")
        repo = ChunkRepo(txn)
        bad = ExtractedText(**{**text_record(v1, text).__dict__, **mutate(good)})
        with pytest.raises(ValueError):
            repo.put_text(bad)
        assert txn.query("SELECT COUNT(*) FROM extracted_texts") == [(0,)]
        store.bump_epoch(txn, "document")


def test_line_count_counts_lines_of_the_text__STO_075() -> None:
    assert line_count_of("") == 0
    assert line_count_of("one") == 1
    assert line_count_of("one\ntwo") == 2
    assert line_count_of("one\ntwo\n") == 2  # a final newline ends a line, it opens none
    assert line_count_of("\n") == 1


# --- STO-257 -----------------------------------------------------------------------------------


def _table(svid: str, table_id: str = "t1") -> tuple[TableRecord, list[TableCell]]:
    table = TableRecord(
        source_version_id=svid,
        table_id=table_id,
        n_rows=2,
        n_cols=2,
        page=3,
        x0=10.5,
        y0=20.0,
        x1=300.25,
        y1=400.0,
        coord_origin="top-left",
        unit="pt",
        caption="Quarterly é",
    )
    cells = [
        TableCell(svid, table_id, 0, 0, 1, 2, "Header 😀", "column", 3, 10.5, 20.0, 300.25, 40.0),
        TableCell(svid, table_id, 1, 0, 1, 1, "a", "none", None, None, None, None, None),
        TableCell(svid, table_id, 1, 1, 1, 1, "b", "row", None, None, None, None, None),
    ]
    return table, cells


def test_tables_and_cells_round_trip__STO_257(setup) -> None:  # type: ignore[no-untyped-def]
    store, record = setup
    with store.write(name="t") as txn:
        sid = add_source(txn, record)
        v1 = add_version(txn, sid, "v1")
        v2 = add_version(txn, sid, "v2", status="superseded")
        repo = ChunkRepo(txn)
        table, cells = _table(v1)
        bare = TableRecord(v1, "t2", 0, 0, None, None, None, None, None, None, None, None)
        other, other_cells = _table(v2)
        repo.put_tables([table, bare], cells)
        repo.put_tables([other], other_cells)
        assert repo.tables(v1) == [table, bare]
        assert repo.cells(v1, "t1") == sorted(cells, key=lambda c: (c.row_idx, c.col_idx))
        assert repo.cells(v1, "t2") == []
        assert repo.tables(v2) == [other]
        # Null boxes are SQL NULL, not zero.
        assert txn.query(
            "SELECT page, x0, coord_origin, unit, caption FROM tables WHERE table_id = 't2'"
        ) == [(None, None, None, None, None)]
        assert txn.query(
            "SELECT page, x0 FROM table_cells WHERE row_idx = 1 AND col_idx = 0"
            " AND source_version_id = ?",
            (v1,),
        ) == [(None, None)]
        # A cell of a table that is not stored is refused by the key.
        stray = TableCell(v1, "missing", 0, 0, 1, 1, "x", "none", None, None, None, None, None)
        with pytest.raises(sqlite3.IntegrityError):
            repo.put_tables([], [stray])
        store.bump_epoch(txn, "document")

    with store.write(name="t2") as txn:
        repo = ChunkRepo(txn)
        assert repo.delete_tables(v1) == 2
        assert repo.tables(v1) == [] and repo.cells(v1, "t1") == []
        assert repo.tables(v2) == [other]  # the other version is untouched
        assert txn.query("PRAGMA foreign_key_check") == []
        assert repo.delete_tables(v1) == 0
        store.bump_epoch(txn, "propagation")


def test_regions_follow_placements__STO_257(setup) -> None:  # type: ignore[no-untyped-def]
    store, record = setup
    text = "first paragraph\nsecond paragraph"
    with store.write(name="t") as txn:
        sid = add_source(txn, record)
        v1 = add_version(txn, sid, "v1")
        repo = ChunkRepo(txn)
        a, b = place_text(repo, sid, v1, text, [(0, 15), (16, len(text))])
        regions = [
            ChunkRegion(
                a.chunk_id, v1, 0, 1, 1.0, 2.0, 3.5, 4.5, "top-left", "pt", 612.0, 792.0, 0, 8, 0
            ),
            ChunkRegion(
                a.chunk_id,
                v1,
                1,
                2,
                1.0,
                2.0,
                3.5,
                4.5,
                "bottom-left",
                "px",
                100.0,
                200.0,
                None,
                None,
                0,
            ),
            ChunkRegion(
                b.chunk_id,
                v1,
                0,
                2,
                5.0,
                6.0,
                7.0,
                8.0,
                "top-left",
                "pt",
                612.0,
                792.0,
                None,
                None,
                1,
            ),
        ]
        repo.put_regions(regions)
        assert repo.regions(v1) == regions
        assert txn.query(
            "SELECT char_start FROM chunk_regions WHERE ordinal = 0 AND region_no = 1"
        ) == [(None,)]
        # A region of a placement that does not exist, or of another chunk, is refused.
        with pytest.raises(ValueError):
            repo.put_regions(
                [
                    ChunkRegion(
                        a.chunk_id,
                        v1,
                        5,
                        1,
                        0.0,
                        0.0,
                        1.0,
                        1.0,
                        "top-left",
                        "pt",
                        1.0,
                        1.0,
                        None,
                        None,
                        7,
                    )
                ]
            )
        with pytest.raises(ValueError):
            repo.put_regions(
                [
                    ChunkRegion(
                        b.chunk_id,
                        v1,
                        5,
                        1,
                        0.0,
                        0.0,
                        1.0,
                        1.0,
                        "top-left",
                        "pt",
                        1.0,
                        1.0,
                        None,
                        None,
                        0,
                    )
                ]
            )
        assert repo.regions(v1) == regions
        store.bump_epoch(txn, "document")

    with store.write(name="t2") as txn:
        repo = ChunkRepo(txn)
        assert repo.delete_placements(v1) == 2
        assert repo.regions(v1) == [] and repo.placements(v1) == []
        assert txn.query("PRAGMA foreign_key_check") == []
        assert repo.delete_placements(v1) == 0
        store.bump_epoch(txn, "propagation")


# --- STO-151 -----------------------------------------------------------------------------------


def _seed_version(store: SqliteCorpusStore, record: CorpusRecord) -> str:
    with store.write(name="seed") as txn:
        sid = add_source(txn, record)
        svid = add_version(txn, sid, "v1")
        store.bump_epoch(txn, "document")
    return svid


def test_table_writes_raise_the_epoch__STO_151(setup) -> None:  # type: ignore[no-untyped-def]
    store, record = setup
    svid = _seed_version(store, record)
    table, cells = _table(svid)
    before = store.epoch()

    with pytest.raises(RuntimeError, match="visible change without epoch raise"):
        with store.write(name="no-epoch") as txn:
            ChunkRepo(txn).put_tables([table], cells)
    with store.read() as rtxn:
        assert rtxn.query("SELECT COUNT(*) FROM tables") == [(0,)]
        assert rtxn.query("SELECT COUNT(*) FROM table_cells") == [(0,)]
    assert store.epoch() == before

    with store.write(name="with-epoch") as txn:
        ChunkRepo(txn).put_tables([table], cells)
        store.bump_epoch(txn, "document")
    after = store.epoch()
    assert after.epoch == before.epoch + 1 and after.last_reason == "document"

    with pytest.raises(RuntimeError, match="visible change without epoch raise"):
        with store.write(name="no-epoch-delete") as txn:
            assert ChunkRepo(txn).delete_tables(svid) == 1
    with store.read() as rtxn:
        assert rtxn.query("SELECT COUNT(*) FROM tables") == [(1,)]
        assert rtxn.query("SELECT COUNT(*) FROM table_cells") == [(3,)]
    assert store.epoch() == after

    with store.write(name="delete") as txn:
        assert ChunkRepo(txn).delete_tables(svid) == 1
        store.bump_epoch(txn, "propagation")
    assert store.epoch().epoch == after.epoch + 1
    assert store.epoch().last_reason == "propagation"


def test_text_chunk_and_placement_writes_need_the_epoch__STO_151(setup) -> None:  # type: ignore[no-untyped-def]
    store, record = setup
    svid = _seed_version(store, record)
    sid = sid_of(record)
    text = "needs an epoch"
    with pytest.raises(RuntimeError, match="visible change without epoch raise"):
        with store.write(name="no-epoch") as txn:
            place_text(ChunkRepo(txn), sid, svid, text, [(0, len(text))])
    with store.read() as rtxn:
        for table in ("extracted_texts", "chunks", "chunk_placements"):
            assert rtxn.query(f"SELECT COUNT(*) FROM {table}") == [(0,)]


# --- STO-051 -----------------------------------------------------------------------------------


def test_write_with_read_txn_refused__STO_051(setup) -> None:  # type: ignore[no-untyped-def]
    store, record = setup
    with store.write(name="seed") as txn:
        sid = add_source(txn, record)
        svid = add_version(txn, sid, "v1")
        repo = ChunkRepo(txn)
        text = "read only"
        (chunk,) = place_text(repo, sid, svid, text, [(0, 9)])
        table, cells = _table(svid)
        repo.put_tables([table], cells)
        store.bump_epoch(txn, "document")
    p = placement(chunk, svid, 1, 0, 9, text=text)
    region = ChunkRegion(
        chunk.chunk_id, svid, 0, 1, 0.0, 0.0, 1.0, 1.0, "top-left", "pt", 1.0, 1.0, None, None, 0
    )
    calls: list[Callable[[ChunkRepo], object]] = [
        lambda r: r.put_text(text_record(svid, text)),
        lambda r: r.delete_text(svid),
        lambda r: r.upsert_chunk(chunk_record(sid, "other", occurrence=4)),
        lambda r: r.put_placements([p]),
        lambda r: r.delete_placements(svid),
        lambda r: r.put_regions([region]),
        lambda r: r.put_tables([table], cells),
        lambda r: r.delete_tables(svid),
        lambda r: r.refresh_indexed([1]),
        lambda r: r.delete_chunks([1]),
    ]
    with store.read() as rtxn:
        repo = ChunkRepo(rtxn)
        for call in calls:
            with pytest.raises(TypeError):
                call(repo)
        # Reads work on a read transaction.
        assert repo.get_text(svid) == text_record(svid, text)
        assert [c.chunk_id for c in map(repo.get_chunk, [chunk.chunk_id]) if c] == [chunk.chunk_id]
        assert len(repo.placements(svid)) == 1 and len(repo.tables(svid)) == 1
        assert repo.chunks_of_version(svid) == [repo.chunk_seqs([chunk.chunk_id])[chunk.chunk_id]]
        assert repo.live([1]) == {1} and repo.lost([1]) == [] and repo.unplaced([1]) == []
    # Nothing was written by the refused calls.
    with store.read() as rtxn:
        assert rtxn.query("SELECT COUNT(*) FROM chunks") == [(1,)]
        assert rtxn.query("SELECT COUNT(*) FROM chunk_placements") == [(1,)]
        assert rtxn.query("SELECT COUNT(*) FROM tables") == [(1,)]


def test_repository_never_commits_or_opens_a_transaction__STO_051(setup) -> None:  # type: ignore[no-untyped-def]
    """A write that raises inside the caller's transaction is rolled back with it."""
    store, record = setup
    text = "rolled back"
    with pytest.raises(KeyError):
        with store.write(name="t") as txn:
            sid = add_source(txn, record)
            svid = add_version(txn, sid, "v1")
            place_text(ChunkRepo(txn), sid, svid, text, [(0, len(text))])
            store.bump_epoch(txn, "document")
            raise KeyError("the caller fails after the repository wrote")
    with store.read() as rtxn:
        assert rtxn.query("SELECT COUNT(*) FROM chunks") == [(0,)]
        assert rtxn.query("SELECT COUNT(*) FROM sources") == [(0,)]
    # No statement of the module controls a transaction or replaces a row (R1-F4).
    import inspect

    import retrellysrag.storage.chunks as module

    source = inspect.getsource(module)  # SQL is upper case, prose is not
    for word in ("COMMIT", "BEGIN", "ROLLBACK", "SAVEPOINT", "OR REPLACE", "REPLACE INTO"):
        assert word not in source, word


def test_chunks_of_version_lists_seqs_in_ordinal_order__DAT_012(setup) -> None:  # type: ignore[no-untyped-def]
    store, record = setup
    text = "aa bb cc dd"
    with store.write(name="t") as txn:
        sid = add_source(txn, record)
        v1 = add_version(txn, sid, "v1")
        repo = ChunkRepo(txn)
        chunks = place_text(repo, sid, v1, text, [(0, 2), (3, 5), (6, 8), (9, 11)])
        seqs = repo.chunk_seqs([c.chunk_id for c in chunks])
        assert repo.chunks_of_version(v1) == [seqs[c.chunk_id] for c in chunks]
        assert repo.chunks_of_version("sv_none") == []
        store.bump_epoch(txn, "document")


# --- FB-13a: DAT-104, STO-093 (a changed index header), DAT-012, DAT-170 --------------------------


@pytest.mark.parametrize(
    ("text", "lines"),
    [("", 0), ("a", 1), ("a\nb", 2), ("a\nb\n", 2), ("\n", 1), ("\n\n", 2), ("a\n\nb", 3)],
)
def test_line_count_refused_unless_dat_104_rule__DAT_104(setup, text, lines) -> None:  # type: ignore[no-untyped-def]
    """`line_count` is the number of lines of DAT-101: 0 for the empty text, else one more than
    the `\\n` characters, except that a final `\\n` ends a line and opens none. The repository
    refuses any other value, in particular the `count("\\n") + 1` of a text ending in `\\n`."""
    store, record = setup
    assert line_count_of(text) == lines
    wrong = {text.count("\n") + 1, lines + 1, lines - 1} - {lines}
    with store.write(name="t") as txn:
        sid = add_source(txn, record)
        svid = add_version(txn, sid, "v1")
        repo = ChunkRepo(txn)
        for count in sorted(wrong):
            bad = ExtractedText(svid, text, sha256_hex(text.encode("utf-8")), len(text), count)
            with pytest.raises(ValueError, match="line_count"):
                repo.put_text(bad)
            assert txn.query("SELECT COUNT(*) FROM extracted_texts") == [(0,)]
        repo.put_text(ExtractedText(svid, text, sha256_hex(text.encode("utf-8")), len(text), lines))
        assert repo.get_text(svid).line_count == lines  # type: ignore[union-attr]
        store.bump_epoch(txn, "document")


def test_set_index_header_changes_only_the_header__STO_093(setup) -> None:  # type: ignore[no-untyped-def]
    """A kept chunk's `index_header` takes the value of the latest commit or reprocess that
    places it, written in place; no other column changes (spec 01 section 2.3, STO-093). The
    call says whether the stored value changed."""
    store, record = setup
    with store.write(name="t") as txn:
        sid = add_source(txn, record)
        repo = ChunkRepo(txn)
        chunk = Chunk(**{**chunk_record(sid, "kept body").__dict__, "index_header": "old"})
        seq = repo.upsert_chunk(chunk)
        before = txn.query("SELECT * FROM chunks WHERE chunk_seq = ?", (seq,))[0]
        assert repo.set_index_header(chunk.chunk_id, "old") is False  # the same value
        assert repo.set_index_header(chunk.chunk_id, "new") is True
        stored = repo.get_chunk(chunk.chunk_id)
        assert stored is not None and stored.index_header == "new"
        after = txn.query("SELECT * FROM chunks WHERE chunk_seq = ?", (seq,))[0]
        columns = [r[1] for r in txn.query("PRAGMA table_info(chunks)")]
        changed = {c for c, x, y in zip(columns, before, after, strict=True) if x != y}
        assert changed == {"index_header"}
        assert repo.set_index_header(chunk.chunk_id, None) is True  # a header dropped
        assert repo.get_chunk(chunk.chunk_id).index_header is None  # type: ignore[union-attr]
        assert repo.set_index_header(chunk.chunk_id, None) is False
        assert repo.set_index_header("ch_unknown", "x") is False  # no such chunk: no row
        store.bump_epoch(txn, "document")
    with store.read() as rtxn, pytest.raises(TypeError):
        ChunkRepo(rtxn).set_index_header(chunk.chunk_id, "other")


def test_indexed_by_placement_reads_placements_not_the_flag__DAT_012(setup) -> None:  # type: ignore[no-untyped-def]
    """`indexed_by_placement` answers DAT-012 from the placements (a placement in a
    `searchable` version), whatever the stored flag says (review R9-F3, R9-F7)."""
    store, record = setup
    text = "alpha beta"
    with store.write(name="t") as txn:
        sid = add_source(txn, record)
        old = add_version(txn, sid, "old", status="superseded", searchable=0)
        cur = add_version(txn, sid, "cur", status="current", searchable=1)
        repo = ChunkRepo(txn)
        a, b = place_text(repo, sid, old, text, [(0, 5), (6, 10)])
        repo.put_text(text_record(cur, "alpha"))
        repo.put_placements([placement(a, cur, 0, 0, 5, text="alpha")])
        seqs = repo.chunk_seqs([a.chunk_id, b.chunk_id])
        sa, sb = seqs[a.chunk_id], seqs[b.chunk_id]
        assert not repo.get_chunk(a.chunk_id).indexed  # type: ignore[union-attr]  # not refreshed
        assert repo.indexed_by_placement([sa, sb, 999_999]) == {sa}
        assert repo.indexed_by_placement([]) == set()
        store.bump_epoch(txn, "document")
    with store.read() as rtxn:  # a read transaction is enough
        assert ChunkRepo(rtxn).indexed_by_placement([sa, sb]) == {sa}


def test_cached_text_hashes_empty_until_the_cache_table_exists__DAT_170(setup) -> None:  # type: ignore[no-untyped-def]
    """The audit's cache check (DAT-170) reads `llm_cache_inputs` through the repository; the
    table arrives in M4, so before it exists nothing is named."""
    store, record = setup
    with store.read() as rtxn:
        assert ChunkRepo(rtxn).cached_text_hashes(["a" * 64]) == set()
    with store.write(name="t") as txn:
        txn.execute("CREATE TABLE llm_cache_inputs (cache_key TEXT, text_sha256 TEXT)")
        txn.execute("INSERT INTO llm_cache_inputs VALUES ('k', ?)", ("a" * 64,))
    with store.read() as rtxn:
        repo = ChunkRepo(rtxn)
        assert repo.cached_text_hashes(["a" * 64, "b" * 64]) == {"a" * 64}
        assert repo.cached_text_hashes([]) == set()
