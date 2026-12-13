"""Extracted texts, chunks, placements, regions and tables over a transaction (M1 P1 Task 14).

`ChunkRepo` is plain SQL over the transaction it is given. It never opens a transaction,
never commits and never raises the index epoch: the caller's write transaction does (STO-151;
a commit uses reason `document`, expiry and reprocessing `propagation`). A write method called
with a read transaction raises `TypeError` before any statement.

* Extracted text is zlib-compressed (STO-075).
* A chunk row is shared by every version that places it (MST-062, MST-063); its placements
  are the per-version rows (spec 02 section 5) and carry `chunk_seq` internally and the
  logical chunk ids outside.
* `indexed` is "has a placement in a searchable version", `live` is "has a placement in a
  current version" (DAT-012); a chunk exists while a retained version places it (DAT-011).

Errors are not caught: a `ValueError` or `TypeError` is a programming error that fails the
calling unit, and an `sqlite3.IntegrityError` from a key or a foreign key propagates and rolls
the caller's transaction back.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass

from retrellysrag.model.data import (
    BlockType,
    Chunk,
    ChunkPlacement,
    ChunkRegion,
    ExtractedText,
    TableCell,
    TableRecord,
)
from retrellysrag.model.ids import canonical_json, sha256_hex
from retrellysrag.storage.corpus import ReadTxn, WriteTxn
from retrellysrag.storage.texts import compress_text, decompress_text

__all__ = ["ChunkRepo", "IndexedChange", "line_count_of"]

_BATCH = 500

_CHUNK_COLUMNS = (
    "chunk_seq, chunk_id, source_id, text, text_sha256, heading_path, occurrence, block_type,"
    " index_header, chunker_name, chunker_version, indexed, token_count"
)
_PLACEMENT_SELECT = (
    "SELECT c.chunk_id, p.source_version_id, p.ordinal, p.char_start, p.char_end, p.line_start,"
    " p.line_end, p.page_start, p.page_end, p.page_label, p.table_id, p.figure_id,"
    " p.cell_range, p.symbol_path, p.byte_start, p.byte_end, p.native,"
    " pc.chunk_id, vc.chunk_id, nc.chunk_id"
    " FROM chunk_placements AS p"
    " JOIN chunks AS c ON c.chunk_seq = p.chunk_seq"
    " LEFT JOIN chunks AS pc ON pc.chunk_seq = p.parent_seq"
    " LEFT JOIN chunks AS vc ON vc.chunk_seq = p.prev_seq"
    " LEFT JOIN chunks AS nc ON nc.chunk_seq = p.next_seq"
)
_TABLE_COLUMNS = (
    "source_version_id, table_id, n_rows, n_cols, page, x0, y0, x1, y1, coord_origin, unit, caption"
)
_CELL_COLUMNS = (
    "source_version_id, table_id, row_idx, col_idx, row_span, col_span, text, header_kind,"
    " page, x0, y0, x1, y1"
)


@dataclass(frozen=True)
class IndexedChange:
    """The chunks whose `indexed` flag `refresh_indexed` changed, in `chunk_seq` order."""

    became_indexed: tuple[int, ...]
    became_unindexed: tuple[int, ...]


def line_count_of(text: str) -> int:
    """Lines of an extracted text. `\\n` is its only line break (DAT-101); a final `\\n` ends
    a line and opens none; the empty text has no lines."""
    if not text:
        return 0
    return text.count("\n") + (0 if text.endswith("\n") else 1)


def _batches(items: Sequence[object]) -> Iterator[Sequence[object]]:
    for start in range(0, len(items), _BATCH):
        yield items[start : start + _BATCH]


def _marks(count: int) -> str:
    return ",".join("?" * count)


def _json_or_null(value: object) -> str | None:
    return None if value is None else canonical_json(value)


class ChunkRepo:
    """Texts, chunks, placements, regions and tables of one corpus transaction."""

    def __init__(self, txn: ReadTxn | WriteTxn, *, compression_level: int = 6) -> None:
        self._txn = txn
        self._level = compression_level

    # --- guards ----------------------------------------------------------------------------

    def _writer(self) -> WriteTxn:
        if not isinstance(self._txn, WriteTxn):
            raise TypeError("this method writes and needs the transaction of a write()")
        return self._txn

    # --- extracted texts -------------------------------------------------------------------

    def put_text(self, text: ExtractedText) -> None:
        """Store the text of a version, replacing an earlier one (reprocess)."""
        txn = self._writer()
        if text.text_sha256 != sha256_hex(text.text.encode("utf-8")):
            raise ValueError(f"text_sha256 does not match the text of {text.source_version_id}")
        if text.char_count != len(text.text):
            raise ValueError(f"char_count does not match the text of {text.source_version_id}")
        if text.line_count != line_count_of(text.text):
            raise ValueError(f"line_count does not match the text of {text.source_version_id}")
        blob = compress_text(text.text, self._level)
        txn.execute(
            "INSERT INTO extracted_texts (source_version_id, text_z, compression, text_sha256,"
            " char_count, line_count) VALUES (?, ?, 'zlib', ?, ?, ?)"
            " ON CONFLICT (source_version_id) DO UPDATE SET text_z = excluded.text_z,"
            " compression = excluded.compression, text_sha256 = excluded.text_sha256,"
            " char_count = excluded.char_count, line_count = excluded.line_count",
            (text.source_version_id, blob, text.text_sha256, text.char_count, text.line_count),
        )

    def get_text(self, source_version_id: str) -> ExtractedText | None:
        rows = self._txn.query(
            "SELECT text_z, text_sha256, char_count, line_count FROM extracted_texts"
            " WHERE source_version_id = ?",
            (source_version_id,),
        )
        if not rows:
            return None
        blob, sha, chars, lines = rows[0]
        return ExtractedText(source_version_id, decompress_text(blob), sha, chars, lines)

    def delete_text(self, source_version_id: str) -> bool:
        txn = self._writer()
        return (
            txn.execute(
                "DELETE FROM extracted_texts WHERE source_version_id = ?", (source_version_id,)
            )
            > 0
        )

    # --- chunks ----------------------------------------------------------------------------

    def upsert_chunk(self, chunk: Chunk) -> int:
        """Store a chunk and return its `chunk_seq`. A stored `chunk_id` keeps its row and
        its seq and changes nothing (MST-062, MST-063)."""
        txn = self._writer()
        rows = txn.query(
            "SELECT chunk_seq, text_sha256 FROM chunks WHERE chunk_id = ?", (chunk.chunk_id,)
        )
        if rows:
            seq, stored_sha = rows[0]
            if stored_sha != chunk.text_sha256:
                raise ValueError(
                    f"chunk {chunk.chunk_id} is stored with another text_sha256: the identifier"
                    " is content-derived, so this is corruption"
                )
            return int(seq)
        inserted = txn.query(
            "INSERT INTO chunks (chunk_id, source_id, text, text_sha256, heading_path,"
            " occurrence, block_type, index_header, chunker_name, chunker_version, indexed,"
            " token_count) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?) RETURNING chunk_seq",
            (
                chunk.chunk_id,
                chunk.source_id,
                chunk.text,
                chunk.text_sha256,
                canonical_json(list(chunk.heading_path)),
                chunk.occurrence,
                chunk.block_type,
                chunk.index_header,
                chunk.chunker_name,
                chunk.chunker_version,
                chunk.token_count,
            ),
        )
        return int(inserted[0][0])

    def set_index_header(self, chunk_id: str, index_header: str | None) -> bool:
        """Write a stored chunk's `index_header` in place and return whether it changed (spec 01
        section 2.3, STO-093). The header is not part of the identity: it takes the value of
        the latest commit or reprocess that places the chunk. No other column changes; an
        unknown chunk or an equal header writes nothing and returns False."""
        txn = self._writer()
        return (
            txn.execute(
                "UPDATE chunks SET index_header = ? WHERE chunk_id = ? AND index_header IS NOT ?",
                (index_header, chunk_id, index_header),
            )
            > 0
        )

    def get_chunk(self, chunk_id: str) -> Chunk | None:
        rows = self._txn.query(
            f"SELECT {_CHUNK_COLUMNS} FROM chunks WHERE chunk_id = ?", (chunk_id,)
        )
        if not rows:
            return None
        (seq, cid, sid, text, sha, heading, occ, block, header, name, version, indexed, tokens) = (
            rows[0]
        )
        block_type: BlockType = block
        return Chunk(
            chunk_id=cid,
            source_id=sid,
            text=text,
            text_sha256=sha,
            heading_path=tuple(json.loads(heading)),
            occurrence=occ,
            block_type=block_type,
            index_header=header,
            chunker_name=name,
            chunker_version=version,
            indexed=bool(indexed),
            token_count=tokens,
            chunk_seq=seq,
        )

    def max_chunk_seq(self) -> int:
        """`MAX(chunk_seq)` of `chunks`, 0 when it is empty: the `chunk_seq` of an `embed`
        job's bound (spec 02 section 18; spec 04 section 5.3)."""
        return int(self._txn.query("SELECT COALESCE(MAX(chunk_seq), 0) FROM chunks")[0][0])

    def chunk_seqs(self, chunk_ids: Iterable[str]) -> dict[str, int]:
        """`chunk_id` to `chunk_seq` for the stored ones among `chunk_ids`."""
        found: dict[str, int] = {}
        for batch in _batches(sorted(set(chunk_ids))):
            for cid, seq in self._txn.query(
                f"SELECT chunk_id, chunk_seq FROM chunks WHERE chunk_id IN ({_marks(len(batch))})",
                batch,
            ):
                found[cid] = int(seq)
        return found

    def chunk_ids(self, chunk_seqs: Iterable[int]) -> dict[int, str]:
        """`chunk_seq` to `chunk_id` for the stored ones among `chunk_seqs`."""
        found: dict[int, str] = {}
        for batch in _batches(sorted(set(chunk_seqs))):
            for seq, cid in self._txn.query(
                f"SELECT chunk_seq, chunk_id FROM chunks WHERE chunk_seq IN ({_marks(len(batch))})",
                batch,
            ):
                found[int(seq)] = cid
        return found

    # --- placements ------------------------------------------------------------------------

    def put_placements(self, placements: Sequence[ChunkPlacement]) -> None:
        """Place chunks in one version (all in one call). Nothing is written when a check
        fails: each chunk must be stored, a parent, previous or next chunk must be placed in
        this call, and each chunk's text must equal the span of the version's extracted text
        (DAT-010)."""
        txn = self._writer()
        if not placements:
            return
        versions = {p.source_version_id for p in placements}
        if len(versions) != 1:
            raise ValueError("the placements of one call belong to one version")
        version_id = next(iter(versions))
        stored = self.get_text(version_id)
        if stored is None:
            raise ValueError(f"version {version_id} has no extracted text to place chunks in")
        wanted = {p.chunk_id for p in placements}
        chunk_rows: dict[str, tuple[int, str]] = {}
        for batch in _batches(sorted(wanted)):
            for cid, seq, text in txn.query(
                f"SELECT chunk_id, chunk_seq, text FROM chunks WHERE chunk_id IN"
                f" ({_marks(len(batch))})",
                batch,
            ):
                chunk_rows[cid] = (int(seq), text)
        for placement in placements:
            if placement.chunk_id not in chunk_rows:
                raise ValueError(
                    f"chunk {placement.chunk_id} is not stored (version {version_id},"
                    f" ordinal {placement.ordinal})"
                )
            for neighbour in (
                placement.parent_chunk_id,
                placement.prev_chunk_id,
                placement.next_chunk_id,
            ):
                if neighbour is not None and neighbour not in wanted:
                    raise ValueError(
                        f"chunk {neighbour} is not placed in the same call (version"
                        f" {version_id}, ordinal {placement.ordinal})"
                    )
            span = stored.text[placement.char_start : placement.char_end]
            if placement.char_end > len(stored.text) or span != chunk_rows[placement.chunk_id][1]:
                raise ValueError(
                    f"chunk text differs from the extracted text (version {version_id},"
                    f" ordinal {placement.ordinal})"
                )
        for placement in placements:
            seq = chunk_rows[placement.chunk_id][0]
            txn.execute(
                "INSERT INTO chunk_placements (source_version_id, ordinal, chunk_seq, char_start,"
                " char_end, line_start, line_end, page_start, page_end, page_label, table_id,"
                " figure_id, cell_range, symbol_path, byte_start, byte_end, native, parent_seq,"
                " prev_seq, next_seq) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,"
                " ?, ?, ?)",
                (
                    version_id,
                    placement.ordinal,
                    seq,
                    placement.char_start,
                    placement.char_end,
                    placement.line_start,
                    placement.line_end,
                    placement.page_start,
                    placement.page_end,
                    placement.page_label,
                    placement.table_id,
                    placement.figure_id,
                    placement.cell_range,
                    placement.symbol_path,
                    placement.byte_start,
                    placement.byte_end,
                    _json_or_null(placement.native),
                    _neighbour(chunk_rows, placement.parent_chunk_id),
                    _neighbour(chunk_rows, placement.prev_chunk_id),
                    _neighbour(chunk_rows, placement.next_chunk_id),
                ),
            )

    def placements(self, source_version_id: str) -> list[ChunkPlacement]:
        rows = self._txn.query(
            _PLACEMENT_SELECT + " WHERE p.source_version_id = ? ORDER BY p.ordinal",
            (source_version_id,),
        )
        return [_placement(row) for row in rows]

    def current_placement(self, chunk_id: str) -> ChunkPlacement | None:
        """The chunk's placement in a `current` version, or None."""
        rows = self._txn.query(
            _PLACEMENT_SELECT
            + " JOIN source_versions AS v ON v.source_version_id = p.source_version_id"
            " WHERE c.chunk_id = ? AND v.status = 'current' ORDER BY p.ordinal LIMIT 1",
            (chunk_id,),
        )
        return _placement(rows[0]) if rows else None

    def delete_placements(self, source_version_id: str) -> int:
        """Delete the version's regions, then its placements; returns the placements."""
        txn = self._writer()
        txn.execute("DELETE FROM chunk_regions WHERE source_version_id = ?", (source_version_id,))
        return txn.execute(
            "DELETE FROM chunk_placements WHERE source_version_id = ?", (source_version_id,)
        )

    def chunks_of_version(self, source_version_id: str) -> list[int]:
        """`chunk_seq` of the version's placements, in ordinal order."""
        rows = self._txn.query(
            "SELECT chunk_seq FROM chunk_placements WHERE source_version_id = ? ORDER BY ordinal",
            (source_version_id,),
        )
        return [int(r[0]) for r in rows]

    # --- regions ---------------------------------------------------------------------------

    def put_regions(self, regions: Sequence[ChunkRegion]) -> None:
        """Store boxes of stored placements; a region names its placement's chunk."""
        txn = self._writer()
        owners: dict[tuple[str, int], str | None] = {}
        for region in regions:
            key = (region.source_version_id, region.ordinal)
            if key not in owners:
                rows = txn.query(
                    "SELECT c.chunk_id FROM chunk_placements AS p JOIN chunks AS c"
                    " ON c.chunk_seq = p.chunk_seq"
                    " WHERE p.source_version_id = ? AND p.ordinal = ?",
                    key,
                )
                owners[key] = rows[0][0] if rows else None
            if owners[key] != region.chunk_id:
                raise ValueError(
                    f"no placement of chunk {region.chunk_id} at version"
                    f" {region.source_version_id}, ordinal {region.ordinal}"
                )
        for region in regions:
            txn.execute(
                "INSERT INTO chunk_regions (source_version_id, ordinal, region_no, page, x0, y0,"
                " x1, y1, coord_origin, unit, page_width, page_height, char_start, char_end)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    region.source_version_id,
                    region.ordinal,
                    region.region_no,
                    region.page,
                    region.x0,
                    region.y0,
                    region.x1,
                    region.y1,
                    region.coord_origin,
                    region.unit,
                    region.page_width,
                    region.page_height,
                    region.char_start,
                    region.char_end,
                ),
            )

    def regions(self, source_version_id: str) -> list[ChunkRegion]:
        rows = self._txn.query(
            "SELECT c.chunk_id, r.source_version_id, r.region_no, r.page, r.x0, r.y0, r.x1,"
            " r.y1, r.coord_origin, r.unit, r.page_width, r.page_height, r.char_start,"
            " r.char_end, r.ordinal FROM chunk_regions AS r"
            " JOIN chunk_placements AS p ON p.source_version_id = r.source_version_id"
            " AND p.ordinal = r.ordinal JOIN chunks AS c ON c.chunk_seq = p.chunk_seq"
            " WHERE r.source_version_id = ? ORDER BY r.ordinal, r.region_no",
            (source_version_id,),
        )
        return [ChunkRegion(*row) for row in rows]

    # --- tables ----------------------------------------------------------------------------

    def put_tables(self, tables: Sequence[TableRecord], cells: Sequence[TableCell]) -> None:
        """Store tables, then their cells (a cell of a table that is not stored is refused by
        the foreign key)."""
        txn = self._writer()
        for table in tables:
            txn.execute(
                f"INSERT INTO tables ({_TABLE_COLUMNS}) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,"
                " ?)",
                (
                    table.source_version_id,
                    table.table_id,
                    table.n_rows,
                    table.n_cols,
                    table.page,
                    table.x0,
                    table.y0,
                    table.x1,
                    table.y1,
                    table.coord_origin,
                    table.unit,
                    table.caption,
                ),
            )
        for cell in cells:
            txn.execute(
                f"INSERT INTO table_cells ({_CELL_COLUMNS}) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?,"
                " ?, ?, ?, ?)",
                (
                    cell.source_version_id,
                    cell.table_id,
                    cell.row_idx,
                    cell.col_idx,
                    cell.row_span,
                    cell.col_span,
                    cell.text,
                    cell.header_kind,
                    cell.page,
                    cell.x0,
                    cell.y0,
                    cell.x1,
                    cell.y1,
                ),
            )

    def tables(self, source_version_id: str) -> list[TableRecord]:
        rows = self._txn.query(
            f"SELECT {_TABLE_COLUMNS} FROM tables WHERE source_version_id = ? ORDER BY table_id",
            (source_version_id,),
        )
        return [TableRecord(*row) for row in rows]

    def cells(self, source_version_id: str, table_id: str) -> list[TableCell]:
        rows = self._txn.query(
            f"SELECT {_CELL_COLUMNS} FROM table_cells WHERE source_version_id = ?"
            " AND table_id = ? ORDER BY row_idx, col_idx",
            (source_version_id, table_id),
        )
        return [TableCell(*row) for row in rows]

    def delete_tables(self, source_version_id: str) -> int:
        """Delete the version's cells, then its tables; returns the tables."""
        txn = self._writer()
        txn.execute("DELETE FROM table_cells WHERE source_version_id = ?", (source_version_id,))
        return txn.execute("DELETE FROM tables WHERE source_version_id = ?", (source_version_id,))

    # --- liveness and the indexed flag -----------------------------------------------------

    def _placed(self, chunk_seqs: Iterable[int], condition: str) -> set[int]:
        """The seqs among `chunk_seqs` with a placement in a version meeting `condition`."""
        found: set[int] = set()
        for batch in _batches(sorted(set(chunk_seqs))):
            rows = self._txn.query(
                "SELECT DISTINCT p.chunk_seq FROM chunk_placements AS p"
                " JOIN source_versions AS v ON v.source_version_id = p.source_version_id"
                f" WHERE {condition} AND p.chunk_seq IN ({_marks(len(batch))})",
                batch,
            )
            found.update(int(r[0]) for r in rows)
        return found

    def live(self, chunk_seqs: Iterable[int]) -> set[int]:
        """Seqs with a placement in a `current` version (DAT-012)."""
        return self._placed(chunk_seqs, "v.status = 'current'")

    def lost(self, chunk_seqs: Iterable[int]) -> list[int]:
        """Seqs with no placement in any `current` version, ascending (spec 01 section 9
        step 3)."""
        given = sorted(set(chunk_seqs))
        live = self.live(given)
        return [seq for seq in given if seq not in live]

    def unplaced(self, chunk_seqs: Iterable[int]) -> list[int]:
        """Seqs with no placement in a retained (not `expired`) version, ascending (DAT-011)."""
        given = sorted(set(chunk_seqs))
        retained = self._placed(given, "v.status != 'expired'")
        return [seq for seq in given if seq not in retained]

    def indexed_by_placement(self, chunk_seqs: Iterable[int]) -> set[int]:
        """Seqs with a placement in a `searchable` version: indexed by DAT-012, read from the
        placements, not from the stored `indexed` flag (the DAT-170 audit, review R9-F3)."""
        return self._placed(chunk_seqs, "v.searchable = 1")

    def cached_text_hashes(self, text_sha256s: Iterable[str]) -> set[str]:
        """The hashes among `text_sha256s` that an `llm_cache_inputs` row names (the cache
        check of the DAT-170 audit). Empty while the table does not exist: it arrives with the
        query-time LLM cache in M4 (TIR-276, spec 02 section 5)."""
        wanted = sorted(set(text_sha256s))
        if not wanted or not self._txn.query(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'llm_cache_inputs'"
        ):
            return set()
        found: set[str] = set()
        for batch in _batches(wanted):
            rows = self._txn.query(
                "SELECT DISTINCT text_sha256 FROM llm_cache_inputs"
                f" WHERE text_sha256 IN ({_marks(len(batch))})",
                batch,
            )
            found.update(str(r[0]) for r in rows)
        return found

    def refresh_indexed(self, chunk_seqs: Iterable[int]) -> IndexedChange:
        """Recompute `indexed` as "has a placement in a searchable version" (DAT-012); write
        the flags that changed and return the changes."""
        txn = self._writer()
        given = sorted(set(chunk_seqs))
        should = self._placed(given, "v.searchable = 1")
        became_indexed: list[int] = []
        became_unindexed: list[int] = []
        for batch in _batches(given):
            for seq, flag in txn.query(
                f"SELECT chunk_seq, indexed FROM chunks WHERE chunk_seq IN ({_marks(len(batch))})",
                batch,
            ):
                if bool(flag) != (seq in should):
                    (became_indexed if seq in should else became_unindexed).append(int(seq))
        for seqs, value in ((became_indexed, 1), (became_unindexed, 0)):
            for batch in _batches(seqs):
                txn.execute(
                    f"UPDATE chunks SET indexed = ? WHERE chunk_seq IN ({_marks(len(batch))})",
                    (value, *batch),
                )
        return IndexedChange(tuple(sorted(became_indexed)), tuple(sorted(became_unindexed)))

    def delete_chunks(self, chunk_seqs: Iterable[int]) -> int:
        """Delete chunk rows. A chunk placed in a retained version is never deleted
        (DAT-011): `ValueError` and nothing is deleted."""
        txn = self._writer()
        given = sorted(set(chunk_seqs))
        unplaced = set(self.unplaced(given))
        placed = [seq for seq in given if seq not in unplaced]
        if placed:
            raise ValueError(f"chunks {placed} are placed in a retained version")
        deleted = 0
        for batch in _batches(given):
            deleted += txn.execute(
                f"DELETE FROM chunks WHERE chunk_seq IN ({_marks(len(batch))})", batch
            )
        return deleted


def _neighbour(rows: dict[str, tuple[int, str]], chunk_id: str | None) -> int | None:
    return None if chunk_id is None else rows[chunk_id][0]


def _placement(row: tuple) -> ChunkPlacement:
    native = row[16]
    return ChunkPlacement(
        chunk_id=row[0],
        source_version_id=row[1],
        ordinal=row[2],
        char_start=row[3],
        char_end=row[4],
        line_start=row[5],
        line_end=row[6],
        page_start=row[7],
        page_end=row[8],
        page_label=row[9],
        table_id=row[10],
        figure_id=row[11],
        cell_range=row[12],
        symbol_path=row[13],
        byte_start=row[14],
        byte_end=row[15],
        native=None if native is None else json.loads(native),
        parent_chunk_id=row[17],
        prev_chunk_id=row[18],
        next_chunk_id=row[19],
    )
