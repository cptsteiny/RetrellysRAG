"""The keyword index: `chunk_fts`, the optional `chunk_trgm` and the rebuild tables (spec 02
section 6, STO-090 to STO-097, STO-255, STO-283; M1 P1 Task 16).

`SqliteKeywordIndex` is the default `KeywordIndex`. Every method runs inside a transaction its
caller opened and passes in; none opens, commits or raises the epoch (TIR-025, STO-151). The
caller's transaction raises the epoch with its own reason (`document`, `propagation`,
`artifact`); `chunk_fts` and `chunk_trgm` are visible tables, so a caller that forgets is rolled
back by the guard. The rebuild tables `chunk_fts_new` and `chunk_trgm_new` are not visible
tables, and writes to them need no raise.

`chunk_fts` is contentless. `chunk_trgm` is an external-content table over `chunks.text` (plan
choice 1), so its row is deleted with FTS5's `delete` command, passing the chunk's current text:
`remove` runs before the caller deletes or changes a `chunks` row. Whether an id has a row is
read from the contentless table, never from the trigram table, whose rowid lookup reads `chunks`
and so answers for every chunk.

Rows follow the options **recorded** in `corpus_meta.keyword_options` (STO-097), never the
configured `data.keyword.*` values; a missing row means the options a new corpus records.
"""

from __future__ import annotations

import json
import logging
import re
import sqlite3
import string
from collections.abc import Iterable
from dataclasses import dataclass

from retrellysrag.model.notices import Notice, make_notice
from retrellysrag.storage.corpus import ReadTxn, WriteTxn
from retrellysrag.storage.migrate import REBUILD_PENDING_KEY
from retrellysrag.storage.protocols import KeywordFields, KeywordFilters, KeywordTable

log = logging.getLogger("retrellysrag.storage.keyword")

__all__ = [
    "ARTIFACT_INDEX_BASE",
    "FTS_DDL",
    "NEW_CORPUS_OPTIONS",
    "REBUILD_STATE_KEY",
    "TRGM_DDL",
    "TRIGRAM_SEARCH_SQL",
    "KeywordOptions",
    "KeywordRebuild",
    "RebuildOptions",
    "SqliteKeywordIndex",
    "create_rebuild_tables",
    "rebuild_state",
    "recorded_options",
    "split_identifiers",
]

ARTIFACT_INDEX_BASE = 2**62
"""An index id at or above it is an artifact's: `2**62 + artifact_seq` (STO-108)."""

OPTIONS_KEY = "keyword_options"  # the `corpus_meta` row of STO-097
REBUILD_STATE_KEY = "keyword_rebuild"  # the `corpus_meta` progress row of STO-283

# The definitions of spec 02 section 6, with the table name left open. `chunk_fts`'s text is
# the M1 migration's, so `chunk_fts_new` is created with the same definition (STO-283).
FTS_DDL = """CREATE VIRTUAL TABLE {name} USING fts5(
  heading, header, prefix, body, ident,
  content = '', contentless_delete = 1,
  tokenize = "unicode61 tokenchars '_'", detail = full)"""
TRGM_DDL = """CREATE VIRTUAL TABLE {name} USING fts5(
  text,
  content = 'chunks', content_rowid = 'chunk_seq',
  tokenize = 'trigram', detail = none)"""

# Substring search (STO-094). The substring is bound unescaped and no `ESCAPE` clause is given:
# with `ESCAPE` the planner reads every chunk's text through the content table (plan choice 1,
# second probe). `%` and `_` then act as wildcards, so the rows are filtered afterwards. The
# join on `chunk_fts` keeps only chunks that are indexed (SR-5). No `LIMIT`: the cursor is read
# row by row and closed once `limit` rows have passed the filter.
TRIGRAM_SEARCH_SQL = (
    "SELECT t.rowid, c.text FROM chunk_trgm AS t"
    " JOIN chunks AS c ON c.chunk_seq = t.rowid"
    " JOIN chunk_fts AS f ON f.rowid = t.rowid"
    " WHERE t.text LIKE '%' || ? || '%' ORDER BY t.rowid"
)

_LIVE = ("chunk_fts", "chunk_trgm")
_NEW = ("chunk_fts_new", "chunk_trgm_new")
_ID_BATCH = 500  # ids per IN list, below SQLite's variable limit

# Identifiers and their camelCase boundaries (STO-092). ASCII classes only, so a non-ASCII
# letter ends a match.
_IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_BOUNDARY = re.compile(
    r"(?<=[a-z])(?=[A-Z])|(?<=[A-Za-z])(?=[0-9])|(?<=[0-9])(?=[A-Za-z])|(?<=[A-Z])(?=[A-Z][a-z])"
)
_LITERAL_RUN = re.compile(r"[^%_]{3}")
_ASCII_LOWER = str.maketrans(string.ascii_uppercase, string.ascii_lowercase)

# A malformed FTS5 expression is a primary `SQLITE_ERROR` of the one fixed statement, and only
# these messages of the FTS5 query parser say so: "fts5: syntax error near ...", "fts5: parser
# stack overflow", "unterminated string", "no such column: x", "unknown special query: x",
# "expected integer, got ...", "fts5 expression tree is too large (maximum depth 256)". Any other
# `SQLITE_ERROR` ("invalid fts5 file format ... run 'rebuild'", "unable to use function MATCH",
# "no such table") names the state of the index or the statement, so it is a database error.
_EXPRESSION_MESSAGES = (
    "fts5: ",
    "unterminated string",
    "no such column",
    "unknown special query",
    "expected integer",
    "fts5 expression tree is too large",
)


@dataclass(frozen=True)
class KeywordOptions:
    """The options the keyword tables are built with (`corpus_meta.keyword_options`, STO-097)."""

    split_identifiers: bool
    trigram: bool


NEW_CORPUS_OPTIONS = KeywordOptions(split_identifiers=True, trigram=False)
"""What a new corpus records (spec 02 section 6); used while the row is missing (RR-3)."""


@dataclass(frozen=True)
class RebuildOptions:
    """The `options` of a `keyword_rebuild` row: the configured values the rebuild started with
    and `index.lexical` at its start (STO-283, RR-7)."""

    split_identifiers: bool
    trigram: bool
    lexical: bool


@dataclass(frozen=True)
class KeywordRebuild:
    """The parsed `keyword_rebuild` row (STO-283, SR-14)."""

    chunk_seq_bound: int
    artifact_seq_bound: int
    covered_upto: int
    options: RebuildOptions

    def dual_write(self, index_id: int) -> bool:
        """Whether a live write of `index_id` also goes to the new tables: an id the units have
        passed (at or below `covered_upto`), or one above the start bound of its kind. Ids in
        between are left to the units."""
        if index_id <= self.covered_upto:
            return True
        if index_id >= ARTIFACT_INDEX_BASE:
            return index_id > ARTIFACT_INDEX_BASE + self.artifact_seq_bound
        return index_id > self.chunk_seq_bound


def _meta(txn: ReadTxn, key: str) -> str | None:
    rows = txn.query("SELECT value FROM corpus_meta WHERE key = ?", (key,))
    return None if not rows else str(rows[0][0])


def recorded_options(txn: ReadTxn) -> KeywordOptions | None:
    """The recorded `keyword_options`, or `None` when the row is missing or unreadable (which
    counts as differing from the configured values, RR-3)."""
    raw = _meta(txn, OPTIONS_KEY)
    if raw is None:
        return None
    try:
        value = json.loads(raw)
        return KeywordOptions(
            split_identifiers=_boolean(value["split_identifiers"]),
            trigram=_boolean(value["trigram"]),
        )
    except (ValueError, TypeError, KeyError):
        return None


def _boolean(value: object) -> bool:
    """A JSON boolean, nothing else: `bool("false")` is true and a number is not a switch."""
    if not isinstance(value, bool):
        raise ValueError("not a boolean")
    return value


def rebuild_state(txn: ReadTxn) -> KeywordRebuild | None:
    """The `keyword_rebuild` progress row, or `None` when no keyword rebuild is in progress.

    A row that does not parse counts as a missing one, with one warning that names none of its
    text: live writes then skip the dual writes and Task 21's unit starts over (the STO-283
    discard rule). Halting every document commit over a damaged progress row of derived data,
    which the rebuild recomputes from every chunk, would be out of proportion."""
    raw = _meta(txn, REBUILD_STATE_KEY)
    if raw is None:
        return None
    try:
        value = json.loads(raw)
        options = value["options"]
        return KeywordRebuild(
            chunk_seq_bound=int(value["chunk_seq_bound"]),
            artifact_seq_bound=int(value["artifact_seq_bound"]),
            covered_upto=int(value["covered_upto"]),
            options=RebuildOptions(
                split_identifiers=_boolean(options["split_identifiers"]),
                trigram=_boolean(options["trigram"]),
                lexical=_boolean(options["lexical"]),
            ),
        )
    except (ValueError, TypeError, KeyError):
        log.warning(
            "the corpus_meta row %r is malformed and is treated as missing", REBUILD_STATE_KEY
        )
        return None


def create_rebuild_tables(txn: WriteTxn, options: KeywordOptions) -> None:
    """Drop any leftover `chunk_fts_new` and `chunk_trgm_new`, then create `chunk_fts_new` with
    `chunk_fts`'s definition and, when `options.trigram`, `chunk_trgm_new` with `chunk_trgm`'s
    (STO-283). The one source of these definitions."""
    txn.execute(f"DROP TABLE IF EXISTS {_NEW[0]}")
    txn.execute(f"DROP TABLE IF EXISTS {_NEW[1]}")
    txn.execute(FTS_DDL.format(name=_NEW[0]))
    if options.trigram:
        txn.execute(TRGM_DDL.format(name=_NEW[1]))


def split_identifiers(text: str) -> str:
    """The `ident` column for `text` (STO-092): each identifier split on underscores and at
    camelCase boundaries, lowercased, one-character pieces dropped, an identifier whose only
    piece is itself dropped, and the distinct pieces joined by spaces in first-seen order."""
    pieces: dict[str, None] = {}
    for match in _IDENTIFIER.finditer(text):
        identifier = match.group()
        found = [
            piece.lower()
            for part in identifier.split("_")
            if part
            for piece in _BOUNDARY.split(part)
            if len(piece) > 1
        ]
        if found == [identifier.lower()]:
            continue
        pieces.update(dict.fromkeys(found))
    return " ".join(pieces)


def _is_artifact(index_id: int) -> bool:
    return index_id >= ARTIFACT_INDEX_BASE


class SqliteKeywordIndex:
    """`KeywordIndex` over `chunk_fts` and `chunk_trgm` (spec 02 section 6)."""

    # --- writes --------------------------------------------------------------------------------

    def add(
        self,
        txn: WriteTxn,
        index_id: int,
        fields: KeywordFields,
        *,
        table: KeywordTable = "live",
    ) -> None:
        """Write the row of `index_id`, replacing any it has (STO-093). With `table="live"` the
        recorded options decide `ident` and the trigram row, and while a keyword rebuild is in
        progress the row also goes to the new tables when `dual_write` says so (STO-283). With
        `table="rebuild"` only the new tables are written, as the rebuild row's options say."""
        if table == "rebuild":
            new = self._required_state(txn).options
            self._write(txn, _NEW, index_id, fields, new.split_identifiers, new.trigram)
            return
        if table != "live":
            raise ValueError("table is 'live' or 'rebuild'")
        options = recorded_options(txn) or NEW_CORPUS_OPTIONS
        self._write(txn, _LIVE, index_id, fields, options.split_identifiers, options.trigram)
        state = rebuild_state(txn)
        # A rebuild started with `index.lexical` off writes no rows (STO-283, RR-7).
        if state is not None and state.options.lexical and state.dual_write(index_id):
            new = state.options
            self._write(txn, _NEW, index_id, fields, new.split_identifiers, new.trigram)

    def remove(
        self, txn: WriteTxn, index_ids: Iterable[int], *, table: KeywordTable = "live"
    ) -> None:
        """Delete the rows of `index_ids`; an id with no row changes nothing (STO-093). Runs
        before the caller deletes or changes the chunks' `chunks` rows, because a trigram delete
        passes the chunk's current text (STO-094). With `table="live"`, while a keyword rebuild
        is in progress, the rows are also deleted from the new tables, whatever the rebuild's
        options say, so no row outlives its entry (STO-283)."""
        if table == "rebuild":
            state = self._required_state(txn)
            for index_id in index_ids:
                self._delete(txn, _NEW, int(index_id), state.options.trigram)
            return
        if table != "live":
            raise ValueError("table is 'live' or 'rebuild'")
        options = recorded_options(txn) or NEW_CORPUS_OPTIONS
        state = rebuild_state(txn)
        for index_id in index_ids:
            self._delete(txn, _LIVE, int(index_id), options.trigram)
            if state is not None:
                self._delete(txn, _NEW, int(index_id), state.options.trigram)

    @staticmethod
    def _required_state(txn: ReadTxn) -> KeywordRebuild:
        state = rebuild_state(txn)
        if state is None:
            raise RuntimeError("table='rebuild' needs a keyword_rebuild row (STO-283)")
        return state

    def _write(
        self,
        txn: WriteTxn,
        tables: tuple[str, str],
        index_id: int,
        fields: KeywordFields,
        split: bool,
        trigram: bool,
    ) -> None:
        fts, trgm = tables
        self._delete(txn, tables, index_id, trigram)
        columns = (fields.heading, fields.header, fields.prefix, fields.body)
        ident = split_identifiers("\n".join(columns)) if split else ""
        txn.execute(
            f"INSERT INTO {fts} (rowid, heading, header, prefix, body, ident)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (index_id, *columns, ident),
        )
        if trigram and not _is_artifact(index_id):  # an artifact has no `chunks` row
            text = self._chunk_text(txn, index_id)
            txn.execute(f"INSERT INTO {trgm} (rowid, text) VALUES (?, ?)", (index_id, text))

    def _delete(self, txn: WriteTxn, tables: tuple[str, str], index_id: int, trigram: bool) -> None:
        fts, trgm = tables
        # Existence is read from the contentless table: the trigram table's rowid lookup reads
        # `chunks` and would answer for every chunk.
        if not txn.query(f"SELECT rowid FROM {fts} WHERE rowid = ?", (index_id,)):
            return
        if trigram and not _is_artifact(index_id):
            text = self._chunk_text(txn, index_id)
            txn.execute(
                f"INSERT INTO {trgm} ({trgm}, rowid, text) VALUES ('delete', ?, ?)",
                (index_id, text),
            )
        txn.execute(f"DELETE FROM {fts} WHERE rowid = ?", (index_id,))

    @staticmethod
    def _chunk_text(txn: ReadTxn, chunk_seq: int) -> str:
        rows = txn.query("SELECT text FROM chunks WHERE chunk_seq = ?", (chunk_seq,))
        if not rows:
            # The trigram row needs the chunk's text: a write after the chunk row went is a
            # caller error, and guessing the text would corrupt the index.
            raise RuntimeError(f"chunk_seq {chunk_seq} has no chunks row for its trigram row")
        return str(rows[0][0])

    # --- reads ---------------------------------------------------------------------------------

    def search(
        self,
        txn: ReadTxn,
        expression: str,
        *,
        weights: tuple[float, float, float, float, float],
        limit: int,
        filters: KeywordFilters | None = None,
        notices: list[Notice] | None = None,
    ) -> list[tuple[int, float]]:
        """`(index_id, score)` pairs, best first; the score is `-bm25` with the five column
        weights. Filters run in the statement, before `limit` (STO-095). While a migration's
        keyword rebuild is pending: no rows, and the notice `STO_KEYWORD_REBUILDING` (STO-255).
        A malformed FTS5 expression raises `ValueError`."""
        if not self.available(txn):
            if notices is not None:
                notices.append(make_notice("STO_KEYWORD_REBUILDING"))
            return []
        if len(weights) != 5:
            raise ValueError("search takes five column weights")
        if limit <= 0:
            return []
        where, params = _filter_sql(filters)
        sql = (
            "SELECT rowid, -bm25(chunk_fts, ?, ?, ?, ?, ?) AS score FROM chunk_fts"
            f" WHERE chunk_fts MATCH ?{where} ORDER BY score DESC, rowid LIMIT ?"
        )
        try:
            rows = txn.query(sql, (*map(float, weights), expression, *params, int(limit)))
        except sqlite3.OperationalError as exc:
            if _is_expression_error(exc):
                raise ValueError("the keyword expression is malformed") from None
            raise
        return [(int(rowid), float(score)) for rowid, score in rows]

    def trigram_search(self, txn: ReadTxn, substring: str, *, limit: int) -> list[int]:
        """Index ids of indexed chunks whose text contains `substring` under ASCII case folding,
        by `chunk_seq`, at most `limit` (STO-094). `[]` while the recorded options say no
        trigram. `ValueError`, before any statement, for a substring without a run of 3
        characters free of `%` and `_` (SR-5): the caller uses `search` for such a term."""
        if _LITERAL_RUN.search(substring) is None:
            raise ValueError("trigram_search needs a run of 3 characters free of '%' and '_'")
        if limit <= 0:
            return []
        options = recorded_options(txn) or NEW_CORPUS_OPTIONS
        if not options.trigram:
            return []
        needle = substring.translate(_ASCII_LOWER)
        found: list[int] = []
        # Row by row, so the statement needs no LIMIT: the connection's cursor is used directly
        # (`ReadTxn.query` reads every row). The statement only reads.
        cursor = txn._conn.execute(TRIGRAM_SEARCH_SQL, (substring,))
        try:
            for rowid, text in cursor:
                if needle in str(text).translate(_ASCII_LOWER):
                    found.append(int(rowid))
                    if len(found) >= limit:
                        break
        finally:
            cursor.close()
        return found

    def count(self, txn: ReadTxn) -> int:
        return int(txn.query("SELECT count(*) FROM chunk_fts")[0][0])

    def has_rows(self, txn: ReadTxn, index_ids: Iterable[int]) -> set[int]:
        """The ids among `index_ids` that hold a row in the live table `chunk_fts` (the DAT-170
        audit asks this instead of reading the table, review R9-F7). Existence is read from the
        contentless table itself, as `_delete` does."""
        ids = sorted({int(i) for i in index_ids})
        found: set[int] = set()
        for start in range(0, len(ids), _ID_BATCH):
            batch = ids[start : start + _ID_BATCH]
            marks = ", ".join("?" * len(batch))
            rows = txn.query(f"SELECT rowid FROM chunk_fts WHERE rowid IN ({marks})", batch)
            found.update(int(r[0]) for r in rows)
        return found

    def available(self, txn: ReadTxn) -> bool:
        """False while the `corpus_meta` row `keyword_rebuild_pending` exists (STO-255)."""
        return _meta(txn, REBUILD_PENDING_KEY) is None


def _filter_sql(filters: KeywordFilters | None) -> tuple[str, tuple[object, ...]]:
    """The `AND ...` clause of keyword search's filters (STO-095) and its parameters. A chunk
    row passes `searchable_only` with a placement in a current, searchable version, and
    `source_ids` with `chunks.source_id` in the set; an artifact row passes when one of its
    `support` links names a chunk that passes."""
    if filters is None or (filters.source_ids is None and not filters.searchable_only):
        return "", ()
    joins = ""
    conditions = ""
    params: tuple[object, ...] = ()
    if filters.searchable_only:
        joins = (
            " JOIN chunk_placements AS p ON p.chunk_seq = c.chunk_seq"
            " JOIN source_versions AS v ON v.source_version_id = p.source_version_id"
        )
        conditions += " AND v.searchable = 1 AND v.status = 'current'"
    if filters.source_ids is not None:
        conditions += " AND c.source_id IN (SELECT value FROM json_each(?))"
        params = (json.dumps(sorted(filters.source_ids)),)
    base = ARTIFACT_INDEX_BASE
    chunk = (
        f"(chunk_fts.rowid < {base} AND EXISTS (SELECT 1 FROM chunks AS c{joins}"
        f" WHERE c.chunk_seq = chunk_fts.rowid{conditions}))"
    )
    artifact = (
        f"(chunk_fts.rowid >= {base} AND EXISTS (SELECT 1 FROM derivation_links AS l"
        " JOIN derived_artifacts AS a ON a.artifact_id = l.artifact_id"
        f" JOIN chunks AS c ON c.chunk_id = l.input_id{joins}"
        f" WHERE a.artifact_seq = chunk_fts.rowid - {base} AND l.role = 'support'"
        f" AND l.input_kind = 'chunk'{conditions}))"
    )
    return f" AND ({chunk} OR {artifact})", params * 2


def _is_expression_error(exc: sqlite3.OperationalError) -> bool:
    """A malformed expression is a primary `SQLITE_ERROR` with one of the FTS5 parser's
    messages. Everything else keeps its class: a busy, locked, corrupt or I/O error by its code,
    and any other `SQLITE_ERROR` (a damaged or newer index, a missing table) by its message."""
    if getattr(exc, "sqlite_errorcode", None) != sqlite3.SQLITE_ERROR:
        return False
    return str(exc).startswith(_EXPRESSION_MESSAGES)
