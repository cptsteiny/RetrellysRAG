"""Disk usage and counts of one corpus (spec 02, STO-301, STO-302; M1 P1 Task 24).

`disk_usage(store, corpus_dir)` reports bytes by category; `corpus_counts(store)` reports the
counts `corpus_info` and `status` show. Both read the database in **one read transaction**
(STO-052, STO-302) and read file sizes after it. A file that is gone by then, or a directory that
does not exist, counts 0. Neither function writes, takes a lock or waits for one.

**Units.** Every figure of `DiskUsage` is bytes, except `OriginalsUsage.purged_versions` and
`never_stored_versions`, which count versions (DAT-057). File sizes are logical (`st_size`), so
sparse files and allocation units, which differ by platform, are not counted differently.

**Database categories.** One constant, `CATEGORY_TABLES`, places every table of spec 02 section 5
that exists (and a few that later milestones add) in a category; `unnamed_tables` and its test
fail when a table exists that the map does not name, so a later table is placed on purpose. A
table the map does not name is still counted, under `other`. With `dbstat` each category is the
sum of `pgsize` over the pages of its tables and their indexes (an FTS5 index by its shadow
tables' name prefix); without it each table's share of the database is estimated and
`DiskUsage.estimated` is true. Free pages belong to no category: they are `reclaimable.free_pages`,
so the categories and the free pages add up to the database file (less the WAL).

**Estimate without `dbstat`.** The weight of a table is its row count times the average size of
up to `_SAMPLE_ROWS` of its rows (the sum of its columns' `length()` plus 8 bytes of row overhead).
Indexes get no weight of their own; the weights are scaled to the pages in use
(`page_count - freelist_count`) times the page size, and `other` takes the rounding remainder.

**Reclaimable.** A vector file's reclaimable parts are counted once each:

* a retired space's rows and files are `retired_spaces`, nothing else;
* of the other spaces, files below the space's current generation, and files of no space, are
  `old_generations`; a file at or above the current generation is never reclaimable here;
* `tombstoned_vector_rows` is the dead rows of each current file times the row size
  (`dim * 4 + 8` bytes), from the file's counters (zero for an unusable file);
* `orphan_embeddings` is the bytes of the orphaned rows' `vector` columns;
* `free_pages` is `freelist_count` times the page size.

Errors: none is raised for a missing or vanishing file. A database error propagates unchanged
(the caller's job or tool maps it); nothing here retries.
"""

from __future__ import annotations

import os
import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from retrellysrag.storage.corpus import ReadTxn, SqliteCorpusStore
from retrellysrag.storage.embeddings import SqliteVectorIndex
from retrellysrag.storage.protocols import Coverage, VectorIndex
from retrellysrag.storage.vecfile import VECTORS_DIR, file_counts

__all__ = [
    "CATEGORIES",
    "CATEGORY_TABLES",
    "CorpusCounts",
    "DiskUsage",
    "OriginalsUsage",
    "Reclaimable",
    "VectorFileUsage",
    "corpus_counts",
    "disk_usage",
    "table_category",
    "tree_bytes",
    "unnamed_tables",
]

CATEGORIES = (
    "text",
    "keyword_index",
    "embeddings",
    "graph",
    "provenance",
    "tables_and_figures",
    "artifacts",
    "jobs_and_reports",
    "other",
)

# category -> (exact table names, name prefixes). A prefix `p` matches `p` and `p_...`, so FTS5's
# shadow tables (`chunk_fts_data`, `chunk_trgm_idx`, the rebuild tables `chunk_fts_new_*`) follow
# their index. `other` is named too, so a table nobody placed is found by `unnamed_tables`.
CATEGORY_TABLES: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "text": (("chunks", "extracted_texts"), ()),
    "keyword_index": ((), ("chunk_fts", "chunk_trgm")),
    "embeddings": (("embedding_spaces", "embeddings", "reembed_marks"), ()),
    "graph": ((), ("graph",)),
    "provenance": (
        (
            "sources",
            "source_versions",
            "ledger_events",
            "origin_records",
            "date_candidates",
            "secret_findings",
            "originals",
            "chunk_placements",
            "chunk_regions",
        ),
        (),
    ),
    "tables_and_figures": (("tables", "table_cells", "figures"), ()),
    "artifacts": (("derived_artifacts", "derivation_links"), ()),
    "jobs_and_reports": (
        ("jobs", "job_checkpoints", "run_reports", "dead_letters", "ingest_skips", "work_items"),
        (),
    ),
    "other": (
        (
            "corpus_meta",
            "index_epoch",
            "schema_migrations",
            "corpus_settings",
            "root_identities",
            "result_cache",
            "golden_queries",
            "golden_entries",
            "eval_records",
        ),
        ("sqlite",),
    ),
}

_SAMPLE_ROWS = 100
_ROW_OVERHEAD = 8
_VEC_NAME = re.compile(r"^(?P<fp>[^.]+)\.(?P<g>\d+)\.vec$")


# --- records ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class VectorFileUsage:
    """One `<fingerprint>.<generation>.vec` file: its space's state (`unregistered` when no
    space row names the fingerprint), its generation and its size."""

    fingerprint: str
    state: str
    generation: int
    file_name: str
    bytes: int


@dataclass(frozen=True)
class OriginalsUsage:
    """Bytes stored once, bytes counting every version that uses an object, and the numbers of
    versions whose original was purged or never stored (DAT-057)."""

    stored_once: int
    counting_versions: int
    purged_versions: int
    never_stored_versions: int


@dataclass(frozen=True)
class Reclaimable:
    """Bytes a collection would free, each counted once (see the module text)."""

    free_pages: int
    tombstoned_vector_rows: int
    orphan_embeddings: int
    old_generations: int
    retired_spaces: int


@dataclass(frozen=True)
class DiskUsage:
    database: dict[str, int]
    estimated: bool
    wal: int
    vector_files: tuple[VectorFileUsage, ...]
    ann_indexes: int
    originals: OriginalsUsage
    figure_crops: int
    evals: int
    tmp: int
    migrations_backups: int
    reclaimable: Reclaimable


@dataclass(frozen=True)
class CorpusCounts:
    sources: int
    versions_by_status: dict[str, int]
    chunks: int
    indexed_chunks: int
    coverage: dict[str, Coverage]


# --- the table map ---------------------------------------------------------------------------


def _named_category(table: str) -> str | None:
    for category, (names, prefixes) in CATEGORY_TABLES.items():
        if table in names or any(table == p or table.startswith(p + "_") for p in prefixes):
            return category
    return None


def table_category(table: str) -> str:
    """The category of a table or index owner; `other` for a name the map does not know."""
    return _named_category(table) or "other"


def unnamed_tables(tables: list[str]) -> list[str]:
    """The tables the category map does not name (a new table must be placed on purpose)."""
    return [t for t in tables if _named_category(t) is None]


# --- files -----------------------------------------------------------------------------------


def _stat_size(path: Path) -> int:
    """A file's logical size; 0 when it is gone or cannot be read."""
    try:
        return os.lstat(path).st_size
    except OSError:
        return 0


def tree_bytes(root: Path, *, skip_suffix: str | None = None) -> int:
    """The sizes of the regular files under `root`, symbolic links not followed. A directory that
    does not exist, or a file that vanishes while walking, counts 0. Files ending in
    `skip_suffix` are left out."""
    total = 0
    stack = [root]
    while stack:
        directory = stack.pop()
        try:
            with os.scandir(directory) as entries:
                listed = list(entries)
        except OSError:
            continue
        for entry in listed:
            try:
                if entry.is_dir(follow_symlinks=False):
                    stack.append(Path(entry.path))
                elif entry.is_file(follow_symlinks=False):
                    if skip_suffix is None or not entry.name.endswith(skip_suffix):
                        total += _stat_size(Path(entry.path))
            except OSError:
                continue
    return total


def _top_files(directory: Path) -> list[Path]:
    try:
        return sorted(p for p in directory.iterdir() if p.is_file() and not p.is_symlink())
    except OSError:
        return []


# --- the database ----------------------------------------------------------------------------


def _has_dbstat(txn: ReadTxn) -> bool:
    """Whether this SQLite build has the `dbstat` virtual table (STO-301)."""
    try:
        txn.query("SELECT 1 FROM dbstat LIMIT 1")
    except sqlite3.OperationalError as exc:
        if "no such table" in str(exc):
            return False
        raise
    return True


def _owners(txn: ReadTxn) -> dict[str, str]:
    """Every table and index name -> the table it belongs to."""
    return {str(n): str(t) for n, t in txn.query("SELECT name, tbl_name FROM sqlite_master")}


def _exact_by_category(txn: ReadTxn) -> dict[str, int]:
    owners = _owners(txn)
    totals = dict.fromkeys(CATEGORIES, 0)
    for name, size in txn.query("SELECT name, SUM(pgsize) FROM dbstat GROUP BY name"):
        totals[table_category(owners.get(str(name), str(name)))] += int(size)
    return totals


def _quoted(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _table_weight(txn: ReadTxn, table: str) -> int:
    columns = [str(r[0]) for r in txn.query("SELECT name FROM pragma_table_info(?)", (table,))]
    if not columns:
        return 0
    quoted = _quoted(table)
    rows = int(txn.query(f"SELECT count(*) FROM {quoted}")[0][0])
    if rows == 0:
        return 0
    row_size = " + ".join(f"COALESCE(length({_quoted(c)}), 0)" for c in columns)
    average = txn.query(
        f"SELECT avg(n) FROM (SELECT {row_size} + {_ROW_OVERHEAD} AS n FROM {quoted}"
        f" LIMIT {_SAMPLE_ROWS})"
    )[0][0]
    return int(rows * float(average or 0))


def _estimated_by_category(txn: ReadTxn, in_use_bytes: int) -> dict[str, int]:
    weights = dict.fromkeys(CATEGORIES, 0)
    tables = txn.query(
        "SELECT name FROM sqlite_master WHERE type = 'table'"
        " AND sql NOT LIKE 'CREATE VIRTUAL TABLE%'"
    )
    for (name,) in tables:
        weights[table_category(str(name))] += _table_weight(txn, str(name))
    total = sum(weights.values())
    totals = dict.fromkeys(CATEGORIES, 0)
    if total == 0:
        totals["other"] = in_use_bytes
        return totals
    for category in CATEGORIES[:-1]:
        totals[category] = in_use_bytes * weights[category] // total
    totals["other"] = in_use_bytes - sum(totals.values())
    return totals


@dataclass(frozen=True)
class _SpaceInfo:
    fingerprint: str
    state: str
    dim: int
    file_name: str | None
    generation: int


def _originals_part(txn: ReadTxn) -> OriginalsUsage:
    stored_once = int(txn.query("SELECT COALESCE(SUM(size_bytes), 0) FROM originals")[0][0])
    counting = int(
        txn.query(
            "SELECT COALESCE(SUM(o.size_bytes), 0) FROM source_versions AS v"
            " JOIN originals AS o ON o.content_sha256 = v.content_sha256"
            " WHERE v.original_state = 'stored'"
        )[0][0]
    )
    states = {
        str(s): int(n)
        for s, n in txn.query(
            "SELECT original_state, count(*) FROM source_versions GROUP BY original_state"
        )
    }
    return OriginalsUsage(
        stored_once, counting, states.get("purged", 0), states.get("not_stored", 0)
    )


def _max_open(store: SqliteCorpusStore) -> int:
    """`hardware.max_open_vector_files` (`restart`: read once; 0 reads as 1)."""
    value = store._cfg.snapshot().get("hardware.max_open_vector_files")  # the store's own config
    return max(1, int(value))  # type: ignore[arg-type]


def disk_usage(store: SqliteCorpusStore, corpus_dir: Path) -> DiskUsage:
    """Bytes by category (STO-301). The database figures come from one read transaction; the
    file sizes are read after it."""
    with store.read() as txn:
        page, count, free = (
            int(txn.query(f"SELECT * FROM pragma_{p}()")[0][0])
            for p in ("page_size", "page_count", "freelist_count")
        )
        exact = _has_dbstat(txn)
        database = (
            _exact_by_category(txn) if exact else _estimated_by_category(txn, (count - free) * page)
        )
        spaces = [
            _SpaceInfo(str(r[0]), str(r[1]), int(r[2]), r[3], int(r[4]))
            for r in txn.query(
                "SELECT model_fingerprint, state, dim, file_name, file_generation"
                " FROM embedding_spaces ORDER BY model_fingerprint"
            )
        ]
        vector_bytes = {
            str(r[0]): (int(r[1]), int(r[2]))
            for r in txn.query(
                "SELECT model_fingerprint, COALESCE(SUM(length(vector)), 0),"
                " COALESCE(SUM(CASE WHEN orphaned_at IS NOT NULL THEN length(vector) ELSE 0 END),"
                " 0) FROM embeddings GROUP BY model_fingerprint"
            )
        }
        limit = _max_open(store)
        dead_rows: dict[str, int] = {}
        for space in spaces:
            if space.state != "retired" and space.file_name is not None:
                rows, live, _ = file_counts(
                    txn,
                    store.record.corpus_uid,
                    corpus_dir / VECTORS_DIR,
                    space.fingerprint,
                    limit=limit,
                )
                dead_rows[space.fingerprint] = max(0, rows - live)
        originals = _originals_part(txn)

    by_fp = {s.fingerprint: s for s in spaces}
    vectors_dir = corpus_dir / VECTORS_DIR
    files: list[VectorFileUsage] = []
    old_generations = retired_files = 0
    for path in _top_files(vectors_dir):
        match = _VEC_NAME.match(path.name)
        if match is None:
            continue
        fingerprint, generation = match["fp"], int(match["g"])
        size = _stat_size(path)
        space = by_fp.get(fingerprint)
        files.append(
            VectorFileUsage(
                fingerprint,
                space.state if space else "unregistered",
                generation,
                path.name,
                size,
            )
        )
        if space is not None and space.state == "retired":
            retired_files += size
        elif space is None or generation < space.generation:
            old_generations += size
    files.sort(key=lambda f: (f.fingerprint, f.generation))

    retired = {s.fingerprint for s in spaces if s.state == "retired"}
    retired_rows = sum(vector_bytes.get(fp, (0, 0))[0] for fp in retired)
    orphans = sum(o for fp, (_, o) in vector_bytes.items() if fp not in retired)
    tombstoned = sum(dead_rows[fp] * (by_fp[fp].dim * 4 + 8) for fp in dead_rows)

    wal = _stat_size(corpus_dir / "corpus.db-wal")
    leftovers = sum(
        _stat_size(p)
        for d in (vectors_dir, vectors_dir / "ann")
        for p in _top_files(d)
        if p.name.endswith(".tmp")
    )
    return DiskUsage(
        database=database,
        estimated=not exact,
        wal=wal,
        vector_files=tuple(files),
        ann_indexes=tree_bytes(vectors_dir / "ann", skip_suffix=".tmp"),
        originals=originals,
        figure_crops=tree_bytes(corpus_dir / "figures"),
        evals=tree_bytes(corpus_dir / "evals"),
        tmp=tree_bytes(corpus_dir / "tmp") + leftovers,
        migrations_backups=tree_bytes(corpus_dir / "migrations-backup"),
        reclaimable=Reclaimable(
            free_pages=free * page,
            tombstoned_vector_rows=tombstoned,
            orphan_embeddings=orphans,
            old_generations=old_generations,
            retired_spaces=retired_rows + retired_files,
        ),
    )


# --- counts ----------------------------------------------------------------------------------


def corpus_counts(store: SqliteCorpusStore, *, vectors: VectorIndex | None = None) -> CorpusCounts:
    """Sources, versions by status, chunks, indexed chunks and the STO-105 coverage of each
    embedding space, in one read transaction (STO-302). `vectors` defaults to the SQLite index
    over the store's own corpus directory."""
    index = vectors or SqliteVectorIndex(store, store._cfg, store.record.path)
    with store.read() as txn:
        sources = int(txn.query("SELECT count(*) FROM sources")[0][0])
        by_status = dict.fromkeys(("current", "superseded", "removed", "expired"), 0)
        for status, n in txn.query("SELECT status, count(*) FROM source_versions GROUP BY status"):
            by_status[str(status)] = int(n)
        chunks, indexed = txn.query("SELECT count(*), COALESCE(SUM(indexed), 0) FROM chunks")[0]
        fingerprints = [
            str(r[0])
            for r in txn.query("SELECT model_fingerprint FROM embedding_spaces ORDER BY 1")
        ]
        coverage = {fp: index.coverage(txn, fp) for fp in fingerprints}
    return CorpusCounts(sources, by_status, int(chunks), int(indexed), coverage)
