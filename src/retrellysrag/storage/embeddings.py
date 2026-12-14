"""Embeddings in SQLite: spaces, vectors, orphans, reuse by index-text hash and coverage (spec 02
section 7, STO-100 to STO-109; M1 P1 Task 17), the vector-file methods, which delegate to
`storage/vecfile.py` (spec 02 section 8; Task 18), and the re-embed marks with write step 1's
count (spec 02 section 5, Re-embed marks; spec 04 section 5.3; M1 P2 Task 36).

`SqliteVectorIndex` is the default `VectorIndex`. Every method of this part runs inside a
transaction its caller opened and passes in; none opens, commits or raises the epoch.
`embeddings` and `embedding_spaces` are visible tables (STO-151), so the caller raises it with its
own reason: `embeddings` for an embed batch (STO-104), the caller's reason for an `orphan` inside
propagation, and `space` for the `ensure_space` that creates the first space (STO-101, SR-19);
`ensure_space` appends the fingerprint to `created` when it creates the space, so the caller
can tell. A caller that forgets is rolled back by the store's guard.

**Re-embed marks.** `reembed_marks` is outside the visible set (STO-151): a mark write alone needs
no epoch raise, and the change that writes one raises the epoch for its own reason. A mark is
written by `mark_reembed` for every space of the corpus whatever its `state`, with `INSERT ...
SELECT ... WHERE NOT EXISTS`, never an upsert or `REPLACE`, so an id already marked keeps its one
row, its `mark_seq` and its first `marked_at`. It is deleted in the transaction of the event:
`add` (a stored or a refused vector) and `copy_vector` for that id and space, `unmark`,
`orphan` with `drop_marks` (unindexing, every space; STO-103) and `delete_space` (STO-107, in
`vecfile.delete_space`'s transaction that deletes the space row). The dense-off orphan of TIR-025
passes `drop_marks=False` and keeps them. The mark reads touch no `embeddings` row, and
`count_wanting_or_marked` reads no `vector`.

A vector crosses the protocol as little-endian float32 `bytes` of `dim` values (STO-320, MST-041),
in both directions, whatever `embedding_spaces.db_dtype` stores. NumPy is used inside this module
only and never returned.

Errors: a vector of the wrong length, an index id named twice in one `add` batch, an unknown
space, a `dim` that differs from the space's and a `copy_vector` whose source row is gone raise
`ValueError`; a second fingerprint while a space is `active` raises `RuntimeError` (a second
space is M3's `build_beside`). Each is a programming or input error the caller's transaction
rolls back on; none is retryable. A vector with a non-finite
value or a zero norm is not an error: it is skipped and its index id appended to `rejected`, so
the embed job records it failed (STO-100, STO-167); the id's non-orphan row in the space, if any,
is orphaned in the same call, because "the chunk gets no row" (STO-100).
"""

from __future__ import annotations

import json
import logging
from collections.abc import Collection, Iterable, Iterator, Sequence
from pathlib import Path

import numpy as np

from retrellysrag.config.service import ConfigService
from retrellysrag.model.notices import Notice
from retrellysrag.model.timefmt import utc_now
from retrellysrag.storage import vecfile
from retrellysrag.storage.artifacts import INDEX_ID_BASE
from retrellysrag.storage.corpus import LeaseToken, ReadTxn, SqliteCorpusStore, WriteTxn
from retrellysrag.storage.protocols import (
    Coverage,
    DeleteSpaceReport,
    GenerationSweep,
    RebuildReport,
    SpaceRecord,
    StoredVector,
    VectorRow,
)

log = logging.getLogger("retrellysrag.storage.embeddings")

__all__ = ["INDEXABLE_ARTIFACT_KINDS", "SqliteVectorIndex"]

INDEXABLE_ARTIFACT_KINDS = ("table_summary", "figure_description")
"""Artifact kinds that get an index entry and a vector (TIR-029); later milestones add kinds."""

_NUMPY_DTYPE: dict[str, str] = {"float16": "<f2", "float32": "<f4"}
_F32 = "<f4"
_ID_BATCH = 500  # ids per `IN (...)` list, well under SQLite's variable limit

_SPACE_COLUMNS = (
    "model_fingerprint, state, dim, db_dtype, fingerprint_json, file_name, file_generation,"
    " created_at, retired_at"
)
_KINDS_SQL = ", ".join(f"'{kind}'" for kind in INDEXABLE_ARTIFACT_KINDS)
# Indexable artifacts (STO-108): `valid` and of an indexed kind.
_ARTIFACTS_SQL = f"a.status = 'valid' AND a.kind IN ({_KINDS_SQL})"
# A non-orphan row of the space for an index id, found in the covering partial index
# `embeddings_live` (STO-105), so no table row is read. `INDEXED BY` pins it: left to itself the
# planner prefers the unique (`model_fingerprint`, `chunk_seq`) index, which does not hold
# `orphaned_at` and so reads the row. The `orphaned_at IS NULL` term is what lets SQLite use the
# partial index. No statement here names `vector` unless it returns it.
_HAS_VECTOR_SQL = (
    "EXISTS (SELECT 1 FROM embeddings AS e INDEXED BY embeddings_live"
    " WHERE e.model_fingerprint = ? AND e.chunk_seq = {id} AND e.orphaned_at IS NULL)"
)


def _batches(ids: Iterable[int]) -> Iterator[list[int]]:
    batch: list[int] = []
    for index_id in ids:
        batch.append(int(index_id))
        if len(batch) == _ID_BATCH:
            yield batch
            batch = []
    if batch:
        yield batch


def _placeholders(n: int) -> str:
    return ", ".join("?" * n)


def _space_record(row: tuple) -> SpaceRecord:
    return SpaceRecord(
        model_fingerprint=str(row[0]),
        state=row[1],
        dim=int(row[2]),
        db_dtype=row[3],
        fingerprint_json=str(row[4]),
        file_name=None if row[5] is None else str(row[5]),
        file_generation=int(row[6]),
        created_at=str(row[7]),
        retired_at=None if row[8] is None else str(row[8]),
    )


def _to_float32_bytes(stored: bytes, db_dtype: str) -> bytes:
    """Stored values as little-endian float32 bytes (STO-106): `float32(stored value)`."""
    if db_dtype == "float32":
        return bytes(stored)
    return np.frombuffer(stored, dtype=_NUMPY_DTYPE[db_dtype]).astype(_F32).tobytes()


def _normalized(vector: bytes, db_dtype: str) -> bytes | None:
    """L2-normalize in float32, then cast to `db_dtype` (STO-100, D-051). `None` for a vector
    with a non-finite value or a zero norm, before or after the cast.

    The values are first divided by their largest magnitude (in float32) so that the squares
    neither overflow nor underflow; the result is the same unit vector."""
    values = np.frombuffer(vector, dtype=_F32)
    if not np.all(np.isfinite(values)):
        return None
    scale = np.max(np.abs(values)) if values.size else np.float32(0)
    if scale == 0:
        return None
    scaled = values / scale
    norm = np.sqrt(np.dot(scaled, scaled), dtype=np.float32)
    if not np.isfinite(norm) or norm == 0:
        return None
    unit = (scaled / norm).astype(_F32)
    cast_values = unit.astype(_NUMPY_DTYPE[db_dtype])
    if not np.all(np.isfinite(cast_values)) or not np.any(cast_values):
        return None
    return cast_values.tobytes()


class SqliteVectorIndex:
    """The default `VectorIndex`: SQLite rows (spec 02 section 7) and vector files (section 8)."""

    def __init__(self, store: SqliteCorpusStore, cfg: ConfigService, corpus_dir: Path) -> None:
        self._store = store
        self._cfg = cfg
        self._corpus_dir = corpus_dir  # `vectors/` lives here
        # `takes_effect` is `restart`: read once; 0 reads as 1 (R1-F8)
        self._max_open = max(1, int(cfg.snapshot().get("hardware.max_open_vector_files")))  # type: ignore[arg-type]

    # --- spaces (STO-101) ------------------------------------------------------------------

    def _space(self, txn: ReadTxn, fingerprint: str) -> SpaceRecord | None:
        rows = txn.query(
            f"SELECT {_SPACE_COLUMNS} FROM embedding_spaces WHERE model_fingerprint = ?",
            (fingerprint,),
        )
        return _space_record(rows[0]) if rows else None

    def _required_space(self, txn: ReadTxn, fingerprint: str) -> SpaceRecord:
        space = self._space(txn, fingerprint)
        if space is None:
            raise ValueError("no embedding space has this fingerprint")
        return space

    def ensure_space(
        self,
        txn: WriteTxn,
        fingerprint: str,
        dim: int,
        fingerprint_json: str,
        *,
        created: list[str] | None = None,
    ) -> SpaceRecord:
        """The space of `fingerprint`, created `active` if the corpus has none (STO-101).

        The new space takes `db_dtype` from `data.vectors.db_dtype` and keeps it for life. When
        this call creates the space it appends `fingerprint` to `created` (when given); the
        caller then raises the epoch with reason `space` in this transaction (STO-151, SR-19).
        A call that finds the space, or raises, appends nothing."""
        if dim <= 0:
            raise ValueError("dim must be positive")
        existing = self._space(txn, fingerprint)
        if existing is not None:
            if existing.dim != dim:
                raise ValueError(f"the space has dim {existing.dim}, not {dim}")
            return existing
        active = txn.query("SELECT 1 FROM embedding_spaces WHERE state = 'active' LIMIT 1")
        if active:
            raise RuntimeError(
                "another embedding space is active; a second space is `build_beside` (M3)"
            )
        db_dtype = str(self._cfg.snapshot().get("data.vectors.db_dtype"))
        if db_dtype not in _NUMPY_DTYPE:
            raise ValueError("data.vectors.db_dtype is float16 or float32")
        txn.execute(
            "INSERT INTO embedding_spaces (model_fingerprint, state, dim, db_dtype,"
            " fingerprint_json, file_name, file_generation, created_at, retired_at)"
            " VALUES (?, 'active', ?, ?, ?, NULL, 0, ?, NULL)",
            (fingerprint, dim, db_dtype, fingerprint_json, utc_now()),
        )
        space = self._required_space(txn, fingerprint)
        if created is not None:
            created.append(fingerprint)
        return space

    # --- vectors (STO-100, STO-102, STO-109) -------------------------------------------------

    def _insert(
        self,
        txn: WriteTxn,
        fingerprint: str,
        index_id: int,
        stored: bytes,
        index_text_sha256: str,
        truncated: bool,
    ) -> int:
        """Replace whatever row the space holds for `index_id`, orphan or not, with a new row
        and a new `embedding_id` (STO-109). An orphan is never revived (STO-120)."""
        txn.execute(
            "DELETE FROM embeddings WHERE model_fingerprint = ? AND chunk_seq = ?",
            (fingerprint, index_id),
        )
        rows = txn.query(
            "INSERT INTO embeddings (model_fingerprint, chunk_seq, vector, index_text_sha256,"
            " truncated, embedded_at, orphaned_at) VALUES (?, ?, ?, ?, ?, ?, NULL)"
            " RETURNING embedding_id",
            (fingerprint, index_id, stored, index_text_sha256, int(truncated), utc_now()),
        )
        return int(rows[0][0])

    def add(
        self,
        txn: WriteTxn,
        fingerprint: str,
        rows: Sequence[VectorRow],
        *,
        rejected: list[int] | None = None,
    ) -> list[int]:
        """Store `rows` in the space; return the `embedding_id`s of the stored rows, in order.

        Every length is checked, and an index id named twice refused, before anything is
        written (`ValueError` naming the index id). A vector with a non-finite value or a zero
        norm is not stored and its index id is appended to `rejected` when given; the id's
        non-orphan row in this space, if any, is orphaned, so the id is wanting again and no
        stale vector serves (STO-100: "the chunk gets no row")."""
        space = self._required_space(txn, fingerprint)
        size = 4 * space.dim
        seen: set[int] = set()
        for vector_row in rows:
            index_id = int(vector_row.index_id)
            if len(vector_row.vector) != size:
                raise ValueError(
                    f"index id {index_id}: the vector has {len(vector_row.vector)}"
                    f" bytes, not {size} ({space.dim} float32 values)"
                )
            if index_id in seen:
                raise ValueError(f"index id {index_id} is named twice in one batch")
            seen.add(index_id)
        ids: list[int] = []
        for vector_row in rows:
            # the id's mark in this space goes with the event, stored or refused (STO-109)
            self._unmark_one(txn, fingerprint, int(vector_row.index_id))
            stored = _normalized(vector_row.vector, space.db_dtype)
            if stored is None:
                txn.execute(
                    "UPDATE embeddings SET orphaned_at = ? WHERE model_fingerprint = ?"
                    " AND chunk_seq = ? AND orphaned_at IS NULL",
                    (utc_now(), fingerprint, int(vector_row.index_id)),
                )
                if rejected is not None:
                    rejected.append(int(vector_row.index_id))
                continue
            ids.append(
                self._insert(
                    txn,
                    fingerprint,
                    int(vector_row.index_id),
                    stored,
                    vector_row.index_text_sha256,
                    vector_row.truncated,
                )
            )
        return ids

    def find_vector(
        self, txn: ReadTxn, fingerprint: str, index_text_sha256: str
    ) -> StoredVector | None:
        """A row of the space with this index-text hash, an orphan included (STO-102); a
        non-orphan row, and then the newest, is preferred."""
        space = self._space(txn, fingerprint)
        if space is None:
            return None
        rows = txn.query(
            "SELECT embedding_id, chunk_seq, vector, index_text_sha256, orphaned_at"
            " FROM embeddings WHERE model_fingerprint = ? AND index_text_sha256 = ?"
            " ORDER BY orphaned_at IS NOT NULL, embedding_id DESC LIMIT 1",
            (fingerprint, index_text_sha256),
        )
        if not rows:
            return None
        embedding_id, index_id, vector, text_sha, orphaned_at = rows[0]
        return StoredVector(
            embedding_id=int(embedding_id),
            index_id=int(index_id),
            vector=_to_float32_bytes(vector, space.db_dtype),
            index_text_sha256=str(text_sha),
            orphaned=orphaned_at is not None,
        )

    def copy_vector(self, txn: WriteTxn, stored: StoredVector, index_id: int) -> int:
        """Insert a row for `index_id` with the stored bytes, hash and truncation of the row
        `stored` names, in its space (STO-102); returns the new `embedding_id`.

        The source row is read first, so copying a chunk's own orphan back to it replaces the
        orphan (STO-109). `ValueError` when the source row no longer exists."""
        rows = txn.query(
            "SELECT model_fingerprint, vector, index_text_sha256, truncated FROM embeddings"
            " WHERE embedding_id = ?",
            (stored.embedding_id,),
        )
        if not rows:
            raise ValueError(f"embedding {stored.embedding_id} no longer exists")
        fingerprint, vector, text_sha, truncated = rows[0]
        self._unmark_one(txn, str(fingerprint), int(index_id))  # STO-102
        return self._insert(
            txn, str(fingerprint), int(index_id), bytes(vector), str(text_sha), bool(truncated)
        )

    def get_vectors(
        self, txn: ReadTxn, fingerprint: str, index_ids: Iterable[int]
    ) -> dict[int, bytes]:
        """The non-orphan vectors of the space as little-endian float32 bytes (STO-106). An id
        with no such row is absent; nothing is computed for it."""
        space = self._space(txn, fingerprint)
        if space is None:
            return {}
        found: dict[int, bytes] = {}
        for batch in _batches(index_ids):
            rows = txn.query(
                "SELECT chunk_seq, vector FROM embeddings WHERE model_fingerprint = ?"
                f" AND chunk_seq IN ({_placeholders(len(batch))}) AND orphaned_at IS NULL",
                (fingerprint, *batch),
            )
            for index_id, vector in rows:
                found[int(index_id)] = _to_float32_bytes(vector, space.db_dtype)
        return found

    def live_ids(self, txn: ReadTxn, index_ids: Iterable[int]) -> set[int]:
        """The ids among `index_ids` with a non-orphan row in any space (the DAT-170 audit asks
        this instead of reading `embeddings`, review R9-F7). Reads no `vector`; one statement
        per space and batch, so the (`model_fingerprint`, `chunk_seq`) key serves it."""
        ids = sorted({int(i) for i in index_ids})
        if not ids:
            return set()
        spaces = [str(r[0]) for r in txn.query("SELECT model_fingerprint FROM embedding_spaces")]
        found: set[int] = set()
        for fingerprint in spaces:
            for batch in _batches(ids):
                rows = txn.query(
                    "SELECT chunk_seq FROM embeddings WHERE model_fingerprint = ?"
                    f" AND chunk_seq IN ({_placeholders(len(batch))}) AND orphaned_at IS NULL",
                    (fingerprint, *batch),
                )
                found.update(int(r[0]) for r in rows)
        return found

    # --- orphans (STO-103) -----------------------------------------------------------------

    def orphan(self, txn: WriteTxn, index_ids: Iterable[int], *, drop_marks: bool = True) -> int:
        """Set `orphaned_at` on the rows of every space for these ids; return how many rows
        changed (rows already orphaned are left as they are).

        With `drop_marks` (the default: the ids stop being indexed, STO-103) the ids' re-embed
        marks are deleted in every space too, whether or not they had a row. TIR-025's dense-off
        orphan of a chunk that stays indexed passes `drop_marks=False` and keeps them, so
        `coverage.marked` goes on counting them (spec 02 section 5's deletion list names only
        unindexing)."""
        ids = [int(i) for i in index_ids]
        if not ids:
            return 0
        if drop_marks:
            for batch in _batches(ids):
                txn.execute(
                    f"DELETE FROM reembed_marks WHERE chunk_seq IN ({_placeholders(len(batch))})",
                    tuple(batch),
                )
        now = utc_now()
        spaces = [str(r[0]) for r in txn.query("SELECT model_fingerprint FROM embedding_spaces")]
        changed = 0
        for fingerprint in spaces:
            for batch in _batches(ids):
                changed += txn.execute(
                    "UPDATE embeddings SET orphaned_at = ? WHERE model_fingerprint = ?"
                    f" AND chunk_seq IN ({_placeholders(len(batch))}) AND orphaned_at IS NULL",
                    (now, fingerprint, *batch),
                )
        return changed

    # --- re-embed marks (spec 02 section 5, Re-embed marks; TIR-063) -------------------------

    def mark_reembed(self, txn: WriteTxn, index_ids: Sequence[int]) -> int:
        """Mark each id for re-embedding in every space of the corpus, whatever its `state`
        (TIR-025, STO-124); return the rows added. An id already marked in a space keeps its
        one row, its `mark_seq` and its first `marked_at`; with no space nothing is written
        (CH-056)."""
        added = 0
        now = utc_now()
        for index_id in index_ids:
            added += txn.execute(
                "INSERT INTO reembed_marks (model_fingerprint, chunk_seq, marked_at)"
                " SELECT s.model_fingerprint, ?1, ?2 FROM embedding_spaces AS s WHERE NOT EXISTS"
                " (SELECT 1 FROM reembed_marks AS r WHERE r.model_fingerprint = s.model_fingerprint"
                " AND r.chunk_seq = ?1) ORDER BY s.model_fingerprint",
                (int(index_id), now),
            )
        return added

    def _unmark_one(self, txn: WriteTxn, fingerprint: str, index_id: int) -> None:
        txn.execute(
            "DELETE FROM reembed_marks WHERE model_fingerprint = ? AND chunk_seq = ?",
            (fingerprint, index_id),
        )

    def unmark(self, txn: WriteTxn, fingerprint: str, index_ids: Sequence[int]) -> int:
        """Delete the marks of these ids in this space only (the embed job's call for an id no
        longer indexed, spec 04 section 5.3 step 1); return how many were deleted."""
        deleted = 0
        for batch in _batches(index_ids):
            deleted += txn.execute(
                "DELETE FROM reembed_marks WHERE model_fingerprint = ?"
                f" AND chunk_seq IN ({_placeholders(len(batch))})",
                (fingerprint, *batch),
            )
        return deleted

    def marked(
        self,
        txn: ReadTxn,
        fingerprint: str,
        *,
        max_mark_seq: int | None,
        after: int | None,
        limit: int,
    ) -> list[int]:
        """The ids marked in the space with `mark_seq` at most `max_mark_seq` (`None`: no
        limit), above `after` (`None`: from the start), in id order, at most `limit`. Reads no
        `embeddings`. The `COALESCE` (index ids are positive) lets SQLite start at `after` in the
        (space, id) index; `?3 IS NULL OR ...` made each page walk the space from its first
        mark."""
        if limit <= 0:
            return []
        return [
            int(r[0])
            for r in txn.query(
                "SELECT chunk_seq FROM reembed_marks WHERE model_fingerprint = ?1"
                " AND (?2 IS NULL OR mark_seq <= ?2) AND chunk_seq > COALESCE(?3, -1)"
                " ORDER BY chunk_seq LIMIT ?4",
                (fingerprint, max_mark_seq, after, int(limit)),
            )
        ]

    def count_marked(self, txn: ReadTxn, fingerprint: str, *, max_mark_seq: int | None) -> int:
        """How many ids `marked` lists for the same limit, all pages together."""
        return int(
            txn.query(
                "SELECT count(*) FROM reembed_marks WHERE model_fingerprint = ?1"
                " AND (?2 IS NULL OR mark_seq <= ?2)",
                (fingerprint, max_mark_seq),
            )[0][0]
        )

    def max_mark_seq(self, txn: ReadTxn) -> int:
        """The highest `mark_seq` ever given (the `AUTOINCREMENT` sequence, so a deleted mark
        does not lower it), 0 when none was. Reads no `embeddings`."""
        rows = txn.query("SELECT seq FROM sqlite_sequence WHERE name = 'reembed_marks'")
        return int(rows[0][0]) if rows else 0

    def count_wanting_or_marked(
        self,
        txn: ReadTxn,
        fingerprint: str,
        *,
        max_chunk_seq: int,
        max_artifact_seq: int,
        max_mark_seq: int,
        skip: Collection[tuple[int, int]] = (),
    ) -> int:
        """Write step 1's count (spec 04 section 5.3): the distinct index ids that want a vector
        in the space (STO-105) within `max_chunk_seq` (chunks) or `max_artifact_seq`
        (artifacts), or are marked in it with `mark_seq` at most `max_mark_seq`, less those
        `skip` holds out. `skip` pairs an index id with the `max_mark_seq()` read at its
        refusal; the id is held out while it has an entry and no mark in the space above that
        entry's `mark_seq` (CH-058). One count over a union, so an id both wanting and marked
        counts once. Reads no `vector`."""
        chunk_has = _HAS_VECTOR_SQL.replace("?", "?1").format(id="c.chunk_seq")
        artifact_has = _HAS_VECTOR_SQL.replace("?", "?1").format(id="?6 + a.artifact_seq")
        sql = (
            "WITH skip_in (id, m) AS (SELECT value ->> 0, value ->> 1 FROM json_each(?5)),"
            " held (id) AS (SELECT s.id FROM skip_in AS s WHERE NOT EXISTS (SELECT 1 FROM"
            " reembed_marks AS h WHERE h.model_fingerprint = ?1 AND h.chunk_seq = s.id"
            " AND h.mark_seq > s.m)),"
            " ids (id) AS ("
            f" SELECT c.chunk_seq FROM chunks AS c WHERE c.indexed = 1 AND c.chunk_seq <= ?2"
            f" AND NOT {chunk_has}"
            f" UNION SELECT ?6 + a.artifact_seq FROM derived_artifacts AS a WHERE {_ARTIFACTS_SQL}"
            f" AND a.artifact_seq <= ?3 AND NOT {artifact_has}"
            " UNION SELECT r.chunk_seq FROM reembed_marks AS r WHERE r.model_fingerprint = ?1"
            " AND r.mark_seq <= ?4)"
            " SELECT count(*) FROM ids WHERE id NOT IN (SELECT id FROM held)"
        )
        pairs = json.dumps([[int(i), int(m)] for i, m in skip])
        params = (
            fingerprint,
            int(max_chunk_seq),
            int(max_artifact_seq),
            int(max_mark_seq),
            pairs,
            INDEX_ID_BASE,
        )
        return int(txn.query(sql, params)[0][0])

    # --- wanting and coverage (STO-105, STO-108) ---------------------------------------------

    def wanting(self, txn: ReadTxn, fingerprint: str, *, limit: int) -> list[int]:
        """Index ids wanting a vector in the space, lowest first: indexed chunks, then
        indexable artifacts, with no non-orphan row. Reads no `vector`."""
        if limit <= 0:
            return []
        chunk_has = _HAS_VECTOR_SQL.format(id="c.chunk_seq")
        ids = [
            int(r[0])
            for r in txn.query(
                f"SELECT c.chunk_seq FROM chunks AS c WHERE c.indexed = 1 AND NOT {chunk_has}"
                " ORDER BY c.chunk_seq LIMIT ?",
                (fingerprint, limit),
            )
        ]
        if len(ids) < limit:
            artifact_has = _HAS_VECTOR_SQL.format(id="? + a.artifact_seq")
            ids += [
                int(r[0])
                for r in txn.query(
                    f"SELECT ? + a.artifact_seq FROM derived_artifacts AS a WHERE {_ARTIFACTS_SQL}"
                    f" AND NOT {artifact_has} ORDER BY a.artifact_seq LIMIT ?",
                    (INDEX_ID_BASE, fingerprint, INDEX_ID_BASE, limit - len(ids)),
                )
            ]
        return ids

    def coverage(self, txn: ReadTxn, fingerprint: str) -> Coverage:
        """What STO-105 reports, in the caller's snapshot. The file fields come from a usable
        vector file's counters; without one they are 0 and every non-orphan row is delta
        (STO-120). `share` is the chunks' share; artifacts are counted apart (STO-108). Reads
        no `vector`."""
        chunk_has = _HAS_VECTOR_SQL.format(id="c.chunk_seq")
        indexed, with_vector = txn.query(
            f"SELECT count(*), COALESCE(SUM({chunk_has}), 0) FROM chunks AS c WHERE c.indexed = 1",
            (fingerprint,),
        )[0]
        artifact_has = _HAS_VECTOR_SQL.format(id="? + a.artifact_seq")
        artifacts, artifacts_with_vector = txn.query(
            f"SELECT count(*), COALESCE(SUM({artifact_has}), 0) FROM derived_artifacts AS a"
            f" WHERE {_ARTIFACTS_SQL}",
            (fingerprint, INDEX_ID_BASE),
        )[0]
        live, truncated = txn.query(
            "SELECT count(*), COALESCE(SUM(truncated), 0) FROM embeddings"
            " INDEXED BY embeddings_live WHERE model_fingerprint = ? AND orphaned_at IS NULL",
            (fingerprint,),
        )[0]
        indexed, with_vector = int(indexed), int(with_vector)
        file_rows, file_live, high_water = vecfile.file_counts(
            txn, self._store.record.corpus_uid, self._vectors_dir, fingerprint, limit=self._max_open
        )
        delta = int(live)
        if file_rows or high_water:
            delta = int(
                txn.query(
                    "SELECT count(*) FROM embeddings WHERE embedding_id > ?"
                    " AND model_fingerprint = ? AND orphaned_at IS NULL",
                    (high_water, fingerprint),
                )[0][0]
            )
        return Coverage(
            indexed=indexed,
            with_vector=with_vector,
            file_rows=file_rows,
            file_live_rows=file_live,
            delta_rows=delta,
            truncated=int(truncated),
            share=float(with_vector / indexed) if indexed else 0.0,
            artifacts_indexed=int(artifacts),
            artifacts_with_vector=int(artifacts_with_vector),
            marked=self.count_marked(txn, fingerprint, max_mark_seq=None),
        )

    # --- vector files (spec 02 section 8; Task 18) -----------------------------------------

    @property
    def _vectors_dir(self) -> Path:
        return self._corpus_dir / vecfile.VECTORS_DIR

    def _wanting_count(self, txn: ReadTxn, fingerprint: str) -> int:
        cov = self.coverage(txn, fingerprint)
        return (cov.indexed - cov.with_vector) + (cov.artifacts_indexed - cov.artifacts_with_vector)

    def _request_rebuild(self, txn: ReadTxn, fingerprint: str) -> None:
        """A search found the file unusable or the delta large: one `rebuild_vector_file`
        unless one is pending, as a no-wait write that never blocks the query (STO-055,
        STO-230; review R8-F2). Given up when the database is busy or the write fails; the
        search answers anyway and the next search asks again."""
        vecfile.request_rebuild_nowait(txn, self._store.record, self._cfg.snapshot(), fingerprint)

    def publish(self, lease: LeaseToken, fingerprint: str) -> None:
        """Append the committed rows above the file's `high_water` (STO-111)."""
        vecfile.publish(self._store, lease, fingerprint)

    def tombstone(self, lease: LeaseToken, fingerprint: str, index_ids: Iterable[int]) -> None:
        """Tombstone file rows after the commit that unindexed them (STO-115)."""
        vecfile.tombstone(self._store, lease, fingerprint, index_ids)

    def search_dense(
        self,
        txn: ReadTxn,
        fingerprint: str,
        query: bytes,
        k: int,
        allowed: frozenset[int] | None = None,
        *,
        notices: list[Notice] | None = None,
    ) -> list[tuple[int, float]]:
        """Exact top `k` `(index_id, score)` pairs by cosine (STO-121). A zero or non-finite
        query raises `ValueError`."""
        snap = self._cfg.snapshot()
        return vecfile.search_dense(
            txn,
            corpus_uid=self._store.record.corpus_uid,
            corpus_id=self._store.record.corpus_id,
            vectors_dir=self._vectors_dir,
            fingerprint=fingerprint,
            query=bytes(query),
            k=int(k),
            allowed=allowed,
            notices=notices,
            block=max(1, int(snap.get("data.vectors.search_block_rows"))),  # type: ignore[arg-type]
            scan_rows=int(snap.get("data.vectors.sqlite_scan_rows")),  # type: ignore[arg-type]
            delta_max=int(snap.get("data.vectors.delta_max_rows")),  # type: ignore[arg-type]
            max_open=self._max_open,
            request_rebuild=lambda: self._request_rebuild(txn, fingerprint),
            snapshot_epoch=self._store.epoch(txn).epoch,
        )

    def rebuild(
        self, lease: LeaseToken, fingerprint: str, *, compact: bool = False
    ) -> RebuildReport:
        """Build the next file generation from SQLite (STO-113, STO-114)."""
        return vecfile.rebuild(
            self._store,
            lease,
            fingerprint,
            wanting=lambda txn: self._wanting_count(txn, fingerprint),
            compact=compact,
        )

    def delete_space(self, lease: LeaseToken, fingerprint: str) -> DeleteSpaceReport:
        """Delete a retired space's rows and files (STO-107)."""
        return vecfile.delete_space(self._store, lease, fingerprint)

    def tombstone_stale(self, lease: LeaseToken, fingerprint: str) -> int:
        """STO-115 at lease start; delegates to `vecfile.tombstone_stale_ids` (SR-26)."""
        return vecfile.tombstone_stale_ids(self._store, lease, fingerprint)

    def sweep_leftovers(self, lease: LeaseToken) -> GenerationSweep:
        """STO-116; delegates to `vecfile.sweep_leftovers` (SR-26)."""
        return vecfile.sweep_leftovers(self._store, lease)
