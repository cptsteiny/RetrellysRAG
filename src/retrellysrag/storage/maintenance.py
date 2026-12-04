"""Collection of temporary files and the checks (spec 02 sections 16 and 21).

* `collect_tmp` deletes old files in the scratch directories (STO-279). It is the part of
  orphan collection M0 needs; the worker lease runs it at step 6 of acquisition (STO-190) through
  `collect_tmp_hook`.
  It skips every `purge-*` file of a corpus's `tmp/` (only `recover_moved` handles them,
  STO-143) and every `*.vec.*.tmp` of `vectors/` (only `sweep_leftovers` of a holder with
  `worker.lock` removes them, STO-116), whatever their age (M1 P1 Task 21, SR-21).
* `check_data_home` and `check_corpus` look and report; they write nothing (STO-280, STO-281).
  `check_corpus` covers items 1, 4, 5 (stale vector-file ids, reported as awaiting
  `worker.lock` while the holder has none, SR-28), 6 (with the moved objects of
  `moved_pending()`, and `purge-*` names that are not a moved object's, review R11-N4) and 9 of
  STO-281. Items 2, 3, 7 and 8 arrive with their checks.
* A check that finds loss in a base table reports it with the hint to restore a snapshot and
  repairs nothing (STO-286). No check writes to a database.
* `collect_orphans` (STO-282; `collect_corpus_orphans` is the body the job of the same name
  runs) is the one collector that writes: under the lease, it puts moved objects back first
  (`recover_moved`), then deletes the old files and rows that a check classes as
  unreferenced, raising the epoch with reason `orphans`, and runs `incremental_vacuum`.
* `recover_moved_hook` and `vector_file_checks` are the acquire step 6 hooks Task 21 registers
  (`storage/rebuild.py`, `register_lease_hooks`); each opens the corpus store itself.

Error classes of `collect_orphans` (P1 plan, "Error boundaries"): an originals object whose
deletion meets a sharing error is retried with the file retry rule (STO-140) and, when it still
fails, listed in `kept`, logged at warning and tried again at the next collection; any other
error propagates (`LeaseLost` stops; `STO_DB_BUSY`, `STO_DISK_FULL` and `STO_DB_CORRUPT` are
classed by the worker running the job).

A report names a path relative to the data home, or `external/<corpus_id>/...` for a corpus
outside it, never an absolute path.
"""

from __future__ import annotations

import logging
import os
import random
import re
import sqlite3
import time
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from retrellysrag.config.service import ConfigService
from retrellysrag.model.errors import RagError
from retrellysrag.model.records import CorpusRecord
from retrellysrag.model.timefmt import parse_utc_text, to_utc_text
from retrellysrag.storage.corpus import SqliteCorpusStore
from retrellysrag.storage.durable import REPLACE_DELAY_RANGE_S, REPLACE_RETRIES
from retrellysrag.storage.jobs import LeaseToken
from retrellysrag.storage.migrate import Migrator
from retrellysrag.storage.oslock import long_path
from retrellysrag.storage.registry import SqliteRegistry
from retrellysrag.storage.sqlite import (
    APPLICATION_ID,
    DbKind,
    connect,
    inspect_database,
    translate,
)
from retrellysrag.storage.texts import placement_mismatches

if TYPE_CHECKING:
    from retrellysrag.storage.corpus import LeaseToken as StoreLeaseToken

log = logging.getLogger("retrellysrag.storage.maintenance")

__all__ = [
    "ORPHAN_BATCH",
    "CheckReport",
    "CollectReport",
    "Finding",
    "Maintenance",
    "OrphanReport",
    "collect_corpus_orphans",
]

MAX_EXAMPLES = 20  # STO-281 [CAL]
ORPHAN_BATCH = 1000  # [CAL] rows per fenced deletion of `collect_orphans` (STO-282)
# Facts, not damage: they do not make a report not ok. Stale vector-file ids while the holder
# has no `worker.lock` are expected (STO-115, STO-281 item 5, SR-28).
INFO_FINDINGS = frozenset({"databases", "stale_ids_awaiting_lock"})
ORPHAN_CATEGORIES = ("tmp", "vector_files", "originals", "embeddings", "chunks", "vacuum")
PURGE_PREFIX = "purge-"  # `originals.PURGE_PREFIX`; only `recover_moved` handles these (STO-143)
_VEC_NAME = re.compile(r"^(?P<fp>[^.]+)\.(?P<g>\d+)\.vec$")  # vecfile's file names (STO-113)
_VEC_TMP = re.compile(r"^[^.]+\.\d+\.vec\..+\.tmp$")  # a rebuild attempt's own file
_HASH = re.compile(r"[0-9a-f]{64}")
_RESTORE = "Restore the corpus from a snapshot (spec 13); a check never repairs a base table."
_COLLECT = "A later orphan collection (STO-282) removes it."
_MOVED_HINT = (
    "An object a purge moved aside: the next lease start of the corpus puts it back or deletes"
    " it (recover_moved, STO-143)."
)
_MALFORMED_MOVED = (
    "A purge- file that is not a moved object's name: nothing recovers or removes it; check it"
    " and delete it by hand while no RetrellysRAG process runs."
)
_STALE_AWAITING = (
    "Expected while the holder lacks worker.lock: they are tombstoned when a holder first holds"
    " it (STO-115)."
)
_STALE_DAMAGE = (
    "The holder holds worker.lock, so these should have been tombstoned at its lease start;"
    " a rebuild_vector_file job rebuilds the file from SQLite (STO-113)."
)
_LEFTOVER_TMP = (
    "Orphan collection removes old files under tmp/ and vectors/ (STO-279); the next migration"
    " removes those in backups/ and migrations-backup/ (STO-253); others can be deleted by hand"
    " while no RetrellysRAG process runs."
)

_unlink_real = os.unlink
_sleep = time.sleep  # seam: the delays of the file retry rule (STO-140)


def _unlink(path: Path) -> None:
    _unlink_real(long_path(path))


def _delete_with_retry(path: Path) -> int:
    """Delete `path` with the file retry rule of STO-140: a sharing error (`PermissionError`)
    is retried up to `REPLACE_RETRIES` times with random delays. Returns the bytes freed (0 when
    the file is already gone); raises the last `OSError` when the retries run out."""
    for attempt in range(REPLACE_RETRIES + 1):
        try:
            size = path.stat().st_size
            _unlink(path)
            return size
        except FileNotFoundError:
            return 0
        except PermissionError:
            if attempt == REPLACE_RETRIES:
                raise
            _sleep(random.uniform(*REPLACE_DELAY_RANGE_S))
    return 0  # pragma: no cover


@dataclass(frozen=True)
class OrphanReport:
    """What `collect_orphans` deleted (or, in a dry run, would delete), per category of
    `ORPHAN_CATEGORIES`: bytes and counts. `kept`: files a deletion could not remove (a sharing
    error after the file retry rule), as paths relative to the corpus directory."""

    applied: bool
    bytes_by_category: dict[str, int]
    counts: dict[str, int]
    kept: tuple[str, ...]


@dataclass(frozen=True)
class Finding:
    """One kind of problem: how many, up to 20 examples, and what to do about it."""

    name: str
    count: int
    examples: tuple[str, ...]
    hint: str = ""


@dataclass(frozen=True)
class CheckReport:
    """The outcome of a check. `ok` is false when any finding other than a fact is present."""

    level: str
    ok: bool
    findings: tuple[Finding, ...]


@dataclass(frozen=True)
class CollectReport:
    """Files and bytes removed (or listed, in a dry run); `paths` are relative, sorted."""

    files: int
    bytes: int
    paths: tuple[str, ...]


class _Findings:
    """Collects findings by name, in order of first appearance, with the cap on examples."""

    def __init__(self) -> None:
        self._items: dict[str, tuple[list[str], int, str]] = {}

    def add(self, name: str, example: str, hint: str = "") -> None:
        self.add_many(name, [example], 1, hint)

    def add_many(self, name: str, examples: list[str], count: int, hint: str = "") -> None:
        if count <= 0:
            return
        found, total, old_hint = self._items.get(name, ([], 0, hint))
        found = (found + examples)[:MAX_EXAMPLES]
        self._items[name] = (found, total + count, old_hint or hint)

    def report(self, level: str) -> CheckReport:
        findings = tuple(
            Finding(name, count, tuple(examples), hint)
            for name, (examples, count, hint) in self._items.items()
        )
        return CheckReport(level, all(f.name in INFO_FINDINGS for f in findings), findings)


def _same_path(a: Path, b: Path) -> bool:
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def _files(root: Path, *, recursive: bool, suffix: str | None = None) -> Iterator[Path]:
    """Regular files under `root` (symbolic links are never followed or returned)."""
    if not root.is_dir() or root.is_symlink():
        return
    stack = [root]
    while stack:
        directory = stack.pop()
        try:
            entries = sorted(os.scandir(directory), key=lambda e: e.name)
        except OSError:
            continue
        for entry in entries:
            try:
                if entry.is_symlink():
                    continue
                if entry.is_dir(follow_symlinks=False):
                    if recursive:
                        stack.append(Path(entry.path))
                elif entry.is_file(follow_symlinks=False) and (
                    suffix is None or entry.name.endswith(suffix)
                ):
                    yield Path(entry.path)
            except OSError:
                continue


class Maintenance:
    """`Maintenance` over the registry and the corpora it lists (spec 02 section 18)."""

    def __init__(self, registry: SqliteRegistry, cfg: ConfigService) -> None:
        self._registry = registry
        self._cfg = cfg
        self.data_home: Path = registry.data_home

    # --- naming ----------------------------------------------------------------------------

    def _label(self, path: Path, record: CorpusRecord | None = None) -> str:
        """`path` relative to the data home; `external/<id>/...` for a corpus outside it."""
        try:
            return path.relative_to(self.data_home).as_posix()
        except ValueError:
            pass
        if record is not None:
            try:
                rel = path.relative_to(record.path).as_posix()
            except ValueError:
                rel = path.name
            return f"external/{record.corpus_id}/{rel}"
        return path.name

    def _corpora(self) -> list[CorpusRecord]:
        return [r for r in self._registry.list_corpora() if r.state != "deleting"]

    # --- STO-279 ---------------------------------------------------------------------------

    def _tmp_candidates(self) -> list[tuple[Path, CorpusRecord | None]]:
        found: list[tuple[Path, CorpusRecord | None]] = [
            (p, None) for p in _files(self.data_home / "tmp", recursive=True)
        ]
        for record in self._corpora():
            found.extend(_corpus_tmp_candidates(record))
        return found

    def collect_tmp(self, *, apply: bool = False) -> CollectReport:
        """STO-279: files in `<data home>/tmp/`, in each corpus's `tmp/`, and `*.tmp` files in
        `vectors/` and `vectors/ann/` older than `data.tmp.max_age_hours`. A dry run lists them;
        `apply` deletes them. A file that cannot be deleted stays and is not reported. The
        `purge-*` files of a corpus's `tmp/` and the `*.vec.*.tmp` files of `vectors/` are
        skipped, whatever their age."""
        found = _collect_files(self._tmp_candidates(), self._cfg, apply=apply)
        if apply:
            log.info("temporary files collected: files=%d bytes=%d", len(found), _size(found))
        labels = [self._label(path, record) for path, record, _ in found]
        return CollectReport(len(found), _size(found), tuple(sorted(labels)))

    def collect_tmp_hook(self, token: LeaseToken) -> None:
        """The `on_acquire` hook of the worker lease (STO-190 step 6): `collect_tmp(apply=True)`."""
        self.collect_tmp(apply=True)

    # --- STO-282 and the acquire step 6 hooks of M1 (Task 21) -----------------------------

    def collect_orphans(
        self, corpus_uid: str, *, lease: StoreLeaseToken, apply: bool = False
    ) -> OrphanReport:
        """STO-282 for one corpus, under `lease`: `collect_corpus_orphans` on a store this
        method opens and closes. A dry run (`apply=False`) counts and deletes nothing."""
        record = self._registry.get_corpus(corpus_uid)
        with SqliteCorpusStore.open(record, "write", self._cfg) as store:
            return collect_corpus_orphans(store, self._cfg, lease, apply=apply)

    def rebuild_keyword_index(self, corpus_uid: str) -> str | None:
        """Enqueue one `rebuild_keyword_index` job unless one is queued, running or paused
        (STO-283); the job id or None (`rebuild.enqueue_keyword_rebuild`)."""
        from retrellysrag.storage.jobs import SqliteJobQueue
        from retrellysrag.storage.rebuild import enqueue_keyword_rebuild

        record = self._registry.get_corpus(corpus_uid)
        with SqliteCorpusStore.open(record, "write", self._cfg) as store:
            return enqueue_keyword_rebuild(store, SqliteJobQueue(store, self._cfg))

    def recover_moved_hook(self, token: LeaseToken) -> None:
        """Acquire step 6, before `collect_tmp` (P1 plan choice 3, STO-143): put back or delete
        the corpus's moved objects. `recover_moved` raises only `LeaseLost` and
        `STO_DB_CORRUPT`; an error opening the store is raised for the hook's caller."""
        from retrellysrag.storage.originals import DirOriginalsStore

        record = self._registry.get_corpus(token.corpus_uid)
        with SqliteCorpusStore.open(record, "write", self._cfg) as store:
            DirOriginalsStore(store, record.path).recover_moved(token)

    def vector_file_checks(self, token: LeaseToken) -> None:
        """The `on_os_lock` hook (STO-111, STO-115, STO-116): Task 18's `vector_file_checks` on
        a store this method opens from the token's registry record and closes. Every error is
        raised: the lease keeps the checks due and file writes disallowed until the list
        returns (Task 8)."""
        from retrellysrag.storage import vecfile

        record = self._registry.get_corpus(token.corpus_uid)
        with SqliteCorpusStore.open(record, "write", self._cfg) as store:
            vecfile.vector_file_checks(store, token)

    # --- STO-280 ---------------------------------------------------------------------------

    def check_data_home(self) -> CheckReport:
        """STO-280: the registry opens; each registered path exists and holds a `corpus.db`
        with the right `corpus_uid`; unregistered directories; leftover `*.tmp`; the
        `application_id` and `user_version` of each database."""
        found = _Findings()
        try:
            records = self._corpora()
        except RagError as err:
            found.add("registry_unreadable", err.code)
            records = []
        snapshot = self._cfg.snapshot()
        databases: list[tuple[str, DbKind, Path]] = [
            ("registry.db", "registry", self.data_home / "registry.db")
        ]
        if (self.data_home / "logs" / "queries.db").is_file():
            databases.append(
                ("logs/queries.db", "querylog", self.data_home / "logs" / "queries.db")
            )
        for record in records:
            db = record.path / "corpus.db"
            label = self._label(db, record)
            if not record.path.is_dir() or not db.is_file():
                found.add("corpus_path_missing", record.corpus_id)
                continue
            databases.append((label, "corpus", db))
            uid = self._stored_uid(db, snapshot)
            if uid is None:
                found.add("database_unreadable", label)
            elif uid != record.corpus_uid:
                found.add("corpus_uid_mismatch", record.corpus_id)
        home_corpora = self.data_home / "corpora"
        if home_corpora.is_dir():
            for entry in sorted(home_corpora.iterdir(), key=lambda p: p.name):
                if entry.is_dir() and not any(_same_path(r.path, entry) for r in records):
                    found.add("unregistered_directory", self._label(entry))
        for path, record in self._leftover_tmp(records):
            found.add("leftover_tmp", self._label(path, record), _LEFTOVER_TMP)
        for record in records:
            # Moved objects are reported apart, never as removable leftovers (STO-280, RR-8).
            if record.path.is_dir():
                self._moved_findings(found, record, prefix=f"{record.corpus_id}: ")
        self._inspect(found, databases)
        return found.report("data_home")

    def _moved_findings(self, found: _Findings, record: CorpusRecord, *, prefix: str = "") -> None:
        """STO-281 item 6's moved objects (`moved_pending()`, with hash, size and age) and the
        `purge-*` files whose names are not a moved object's (review R11-N4). Reads the
        directory only."""
        from retrellysrag.storage.originals import _MOVED_NAME, DirOriginalsStore

        pending = DirOriginalsStore(None, record.path).moved_pending()  # type: ignore[arg-type]
        found.add_many(
            "moved_original_pending",
            [
                f"{prefix}{m.content_sha256} size={m.size} age_s={m.age_s:.0f}"
                for m in pending[:MAX_EXAMPLES]
            ],
            len(pending),
            _MOVED_HINT,
        )
        malformed = [
            self._label(path, record)
            for path in _files(record.path / "tmp", recursive=False)
            if path.name.startswith(PURGE_PREFIX) and _MOVED_NAME.fullmatch(path.name) is None
        ]
        found.add_many(
            "malformed_moved_original", malformed[:MAX_EXAMPLES], len(malformed), _MALFORMED_MOVED
        )

    @staticmethod
    def _stored_uid(db: Path, snapshot: object) -> str | None:
        """`corpus_uid` stored in `corpus_meta`, read without writing; `None` if unreadable."""
        try:
            conn = connect(db, "corpus", mode="read", cfg=snapshot)  # type: ignore[arg-type]
        except (RagError, sqlite3.Error, OSError):
            return None
        try:
            row = conn.execute("SELECT value FROM corpus_meta WHERE key = 'corpus_uid'").fetchone()
        except sqlite3.Error:
            return None
        finally:
            conn.close()
        return None if row is None else str(row[0])

    def _leftover_tmp(self, records: list[CorpusRecord]) -> list[tuple[Path, CorpusRecord | None]]:
        places: list[tuple[Path, bool, CorpusRecord | None]] = [
            (self.data_home, False, None),
            (self.data_home / "backups", False, None),
            (self.data_home / "logs", False, None),
            (self.data_home / "tmp", True, None),
        ]
        for record in records:
            if record.path.is_dir():
                places += [
                    (record.path, False, record),
                    (record.path / "migrations-backup", False, record),
                    (record.path / "vectors", False, record),
                    (record.path / "vectors" / "ann", False, record),
                    (record.path / "tmp", True, record),
                ]
        found: dict[Path, CorpusRecord | None] = {}
        for root, recursive, record in places:
            for path in _files(root, recursive=recursive, suffix=".tmp"):
                if record is not None and _is_moved_name(path, record):
                    continue  # a moved object awaiting `recover_moved`, reported apart
                found.setdefault(path, record)
        return sorted(found.items(), key=lambda item: self._label(item[0], item[1]))

    def _inspect(self, found: _Findings, databases: list[tuple[str, DbKind, Path]]) -> None:
        """`application_id` and `user_version` of each database (a fact, plus any mismatch)."""
        lines: list[str] = []
        for label, kind, path in databases:
            try:
                state = inspect_database(path)
            except RagError:
                found.add("database_unreadable", label)
                continue
            lines.append(
                f"{label}: application_id=0x{state.application_id:08x}"
                f" user_version={state.user_version}"
            )
            if state.exists and state.application_id != APPLICATION_ID[kind]:
                found.add(
                    "application_id",
                    f"{label}: expected 0x{APPLICATION_ID[kind]:08x},"
                    f" found 0x{state.application_id:08x}",
                )
            latest = self._latest_version(kind)
            if state.exists and state.user_version != latest:
                found.add(
                    "schema_version", f"{label}: expected {latest}, found {state.user_version}"
                )
        found.add_many("databases", lines[:MAX_EXAMPLES], len(lines))

    @staticmethod
    def _latest_version(kind: DbKind) -> int:
        known = Migrator(kind).known()
        return known[-1].version if known else 0

    # --- STO-281 ---------------------------------------------------------------------------

    def check_corpus(self, corpus_uid: str, level: Literal["quick", "full"]) -> CheckReport:
        """STO-281. `quick`: `quick_check`, `application_id`, schema version. `full` runs
        `integrity_check` instead and adds `foreign_key_check` and items 1, 4, 6 and 9 (those
        whose tables exist in M0). Item 1 looks at every placement, not a sample. Writes
        nothing."""
        if level not in ("quick", "full"):
            raise ValueError("level is 'quick' or 'full'")
        record = self._registry.get_corpus(corpus_uid)
        found = _Findings()
        db = record.path / "corpus.db"
        if not record.path.is_dir() or not db.is_file():
            found.add("corpus_path_missing", record.corpus_id)
            return found.report(level)
        label = self._label(db, record)
        try:
            state = inspect_database(db)
        except RagError:
            found.add("database_unreadable", label)
            return found.report(level)
        if state.application_id != APPLICATION_ID["corpus"]:
            found.add(
                "application_id",
                f"expected 0x{APPLICATION_ID['corpus']:08x}, found 0x{state.application_id:08x}",
            )
            return found.report(level)
        latest = self._latest_version("corpus")
        if state.user_version != latest:
            found.add("schema_version", f"expected {latest}, found {state.user_version}")
        try:
            store = SqliteCorpusStore.open(record, "read", self._cfg)
        except RagError as err:
            found.add("database_unreadable", err.code)
            return found.report(level)
        try:
            self._run_checks(store, record, level, found)
            if level == "full":
                self._stale_id_findings(store, record, found)
                self._moved_findings(found, record)
        except sqlite3.DatabaseError:
            found.add("database_unreadable", "SQLite reported damage while checking")
        finally:
            store.close()
        return found.report(level)

    def _stale_id_findings(
        self, store: SqliteCorpusStore, record: CorpusRecord, found: _Findings
    ) -> None:
        """STO-281 item 5, its stale-id part (SR-28): ids in a usable vector file with no
        non-orphan `embeddings` row of the space. While the corpus's `worker_leases` row has
        `holds_os_lock = 0` they are expected (STO-115) and reported as information; otherwise
        as damage."""
        stale = _stale_vector_ids(store)
        if not stale:
            return
        with self._registry._read() as conn:  # noqa: SLF001
            row = conn.execute(
                "SELECT holds_os_lock FROM worker_leases WHERE corpus_uid = ?",
                (record.corpus_uid,),
            ).fetchone()
        awaiting = row is not None and int(row[0]) == 0
        found.add_many(
            "stale_ids_awaiting_lock" if awaiting else "vector_file_stale_ids",
            stale[:MAX_EXAMPLES],
            len(stale),
            _STALE_AWAITING if awaiting else _STALE_DAMAGE,
        )

    def _run_checks(
        self, store: SqliteCorpusStore, record: CorpusRecord, level: str, found: _Findings
    ) -> None:
        with store.read() as txn:
            pragma = "integrity_check" if level == "full" else "quick_check"
            rows = [str(r[0]) for r in txn.query(f"PRAGMA {pragma}")]
            if rows != ["ok"]:
                found.add_many(pragma, rows[:MAX_EXAMPLES], len(rows), _RESTORE)
            if level != "full":
                return
            fks = txn.query("PRAGMA foreign_key_check")
            found.add_many(
                "foreign_key_check",
                [f"{r[0]} rowid={r[1]} -> {r[2]}" for r in fks[:MAX_EXAMPLES]],
                len(fks),
                _RESTORE,
            )
            # (1) placements against the extracted text (DAT-010)
            bad = placement_mismatches(store._connection(), sample_pct=None)  # noqa: SLF001
            found.add_many(
                "placement_text_mismatch",
                [f"{svid}#{ordinal}" for svid, ordinal in bad[:MAX_EXAMPLES]],
                len(bad),
                _RESTORE,
            )
            # (4) chunks with no placement in a retained version (DAT-011)
            unplaced = (
                "FROM chunks AS c WHERE NOT EXISTS (SELECT 1 FROM chunk_placements AS p"
                " JOIN source_versions AS v ON v.source_version_id = p.source_version_id"
                " WHERE p.chunk_seq = c.chunk_seq AND v.status <> 'expired')"
            )
            count = int(txn.query(f"SELECT count(*) {unplaced}")[0][0])
            examples = txn.query(
                f"SELECT c.chunk_id {unplaced} ORDER BY c.chunk_seq LIMIT {MAX_EXAMPLES}"
            )
            found.add_many("chunk_without_placement", [r[0] for r in examples], count, _COLLECT)
            # (6) `originals` rows and files
            rows_hashes = {str(r[0]) for r in txn.query("SELECT content_sha256 FROM originals")}
            file_hashes = self._original_files(record)
            no_file = sorted(rows_hashes - file_hashes)
            found.add_many(
                "original_row_without_file",
                no_file[:MAX_EXAMPLES],
                len(no_file),
                "The original cannot be rebuilt: restore a snapshot or ingest the source again.",
            )
            no_row = sorted(file_hashes - rows_hashes)
            found.add_many(
                "original_file_without_row", no_row[:MAX_EXAMPLES], len(no_row), _COLLECT
            )
            # (9) `running` jobs with no live lease
            orphans = self._orphaned_jobs(
                record,
                txn.query(
                    "SELECT job_id, lease_holder, lease_generation FROM jobs"
                    " WHERE state = 'running' ORDER BY created_at, job_id"
                ),
            )
            found.add_many(
                "running_job_without_lease",
                orphans[:MAX_EXAMPLES],
                len(orphans),
                "The next lease holder sets it queued (STO-190 step 6).",
            )

    @staticmethod
    def _original_files(record: CorpusRecord) -> set[str]:
        hashes: set[str] = set()
        for path in _files(record.path / "originals", recursive=True):
            if _HASH.fullmatch(path.name) and path.parent.name == path.name[:2]:
                hashes.add(path.name)
        return hashes

    def _orphaned_jobs(self, record: CorpusRecord, jobs: list[tuple]) -> list[str]:
        if not jobs:
            return []
        lapse_s = float(self._cfg.snapshot().get("data.worker.lapse_s"))  # type: ignore[arg-type]
        with self._registry._read() as conn:  # noqa: SLF001
            row = conn.execute(
                "SELECT holder_id, generation, heartbeat_at FROM worker_leases"
                " WHERE corpus_uid = ?",
                (record.corpus_uid,),
            ).fetchone()
        live_holder: str | None = None
        live_generation = -1
        if row is not None and row[0] is not None and row[2] is not None:
            age = (datetime.now(UTC) - parse_utc_text(row[2])).total_seconds()
            if age <= lapse_s:
                live_holder, live_generation = str(row[0]), int(row[1])
        return [
            str(job_id)
            for job_id, holder, generation in jobs
            if live_holder is None or holder != live_holder or generation != live_generation
        ]


# --- helpers of collect_tmp and collect_orphans ------------------------------------------------


def _is_moved_name(path: Path, record: CorpusRecord) -> bool:
    """A `purge-*` file directly in the corpus's `tmp/` (STO-143)."""
    return path.name.startswith(PURGE_PREFIX) and _same_path(path.parent, record.path / "tmp")


def _corpus_tmp_candidates(record: CorpusRecord) -> list[tuple[Path, CorpusRecord | None]]:
    """The files of one corpus that `collect_tmp` considers (STO-279): everything in `tmp/`
    but `purge-*` files, and the `*.tmp` files of `vectors/` and `vectors/ann/` but the
    `*.vec.*.tmp` files of `vectors/` (SR-21)."""
    if not record.path.is_dir():
        return []
    found: list[tuple[Path, CorpusRecord | None]] = [
        (p, record)
        for p in _files(record.path / "tmp", recursive=True)
        if not p.name.startswith(PURGE_PREFIX)
    ]
    found.extend(
        (p, record)
        for p in _files(record.path / "vectors", recursive=False, suffix=".tmp")
        if _VEC_TMP.match(p.name) is None
    )
    found.extend(
        (p, record) for p in _files(record.path / "vectors" / "ann", recursive=False, suffix=".tmp")
    )
    return found


def _collect_files(
    candidates: list[tuple[Path, CorpusRecord | None]], cfg: ConfigService, *, apply: bool
) -> list[tuple[Path, CorpusRecord | None, int]]:
    """The candidates older than `data.tmp.max_age_hours` (deleted with `apply`), with sizes.
    A file that cannot be deleted stays and is not listed."""
    hours = int(cfg.snapshot().get("data.tmp.max_age_hours"))  # type: ignore[arg-type]
    cutoff = time.time() - hours * 3600
    out: list[tuple[Path, CorpusRecord | None, int]] = []
    seen: set[Path] = set()
    for path, record in candidates:
        if path in seen:
            continue
        seen.add(path)
        try:
            info = path.stat()
        except OSError:
            continue
        if info.st_mtime >= cutoff:
            continue
        if apply:
            try:
                _unlink(path)
            except FileNotFoundError:
                continue
            except OSError:
                log.warning("a temporary file could not be deleted; it is kept")
                continue
        out.append((path, record, info.st_size))
    return out


def _size(found: list[tuple[Path, CorpusRecord | None, int]]) -> int:
    return sum(size for _, _, size in found)


def _stale_vector_ids(store: SqliteCorpusStore) -> list[str]:
    """`<fingerprint>:<id>` for each id a usable vector file holds with no non-orphan row of
    its space. Reads the file with plain reads (Task 18's header parser); an unusable file is
    left to its rebuild (STO-111) and not examined here."""
    import numpy as np

    from retrellysrag.storage import vecfile

    out: list[str] = []
    with store.read() as txn:
        spaces = [s for s in vecfile._all_spaces(txn) if s.file_name is not None]  # noqa: SLF001
        live = {
            s.fingerprint: {
                int(r[0])
                for r in txn.query(
                    "SELECT chunk_seq FROM embeddings WHERE model_fingerprint = ?"
                    " AND orphaned_at IS NULL",
                    (s.fingerprint,),
                )
            }
            for s in spaces
        }
    vectors = store.record.path / vecfile.VECTORS_DIR
    for space in spaces:
        path = vectors / str(space.file_name)
        on_disk = vecfile._read_on_disk(path, space, store.record.corpus_uid)  # noqa: SLF001
        if on_disk is None or on_disk.counters is None:
            continue
        try:
            with open(path, "rb") as fh:
                fh.seek(on_disk.header.ids_offset)
                ids = np.frombuffer(fh.read(on_disk.counters.row_count * 8), dtype="<i8")
        except OSError:
            continue
        filed = sorted({int(i) for i in ids if int(i) != -1})
        out.extend(f"{space.fingerprint}:{i}" for i in filed if i not in live[space.fingerprint])
    return out


def _vector_candidates(store: SqliteCorpusStore) -> list[Path]:
    """The files `vecfile.sweep_below_current` deletes (STO-116): each `*.vec` below its
    space's `file_generation` (committed snapshot) and each `*.vec` of no space row."""
    with store.read() as txn:
        generations = {
            str(r[0]): int(r[1])
            for r in txn.query("SELECT model_fingerprint, file_generation FROM embedding_spaces")
        }
    directory = store.record.path / "vectors"
    try:
        listing = sorted(p for p in directory.iterdir() if p.is_file())
    except FileNotFoundError:
        return []
    out: list[Path] = []
    for path in listing:
        match = _VEC_NAME.match(path.name)
        if match is None:
            continue
        fp, generation = match.group("fp"), int(match.group("g"))
        if fp in generations and generation >= generations[fp]:
            continue
        out.append(path)
    return out


_OBJECT_HASH = re.compile(r"[0-9a-f]{64}")


def _object_files(store: SqliteCorpusStore) -> list[Path]:
    root = store.record.path / "originals"
    return [
        p
        for p in _files(root, recursive=True)
        if _OBJECT_HASH.fullmatch(p.name) and p.parent.name == p.name[:2]
    ]


def _file_size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def _unplaced_sql(columns: str) -> str:
    # DAT-011: chunks with no placement at all. Expiry deletes an expired version's placements
    # (DAT-077), so this is the check's "no placement in a retained version" in practice, and a
    # chunk row is never deleted while a placement row still references it.
    return (
        f"SELECT {columns} FROM chunks AS c WHERE NOT EXISTS"
        " (SELECT 1 FROM chunk_placements AS p WHERE p.chunk_seq = c.chunk_seq)"
    )


def collect_corpus_orphans(
    store: SqliteCorpusStore,
    cfg: ConfigService,
    lease: StoreLeaseToken,
    *,
    apply: bool = False,
) -> OrphanReport:
    """STO-282 on one open corpus store, under `lease`. In order: `recover_moved` (STO-143;
    `apply` only); the corpus's files of `collect_tmp` (STO-279, the same skips); vector files
    below the current generation (`sweep_below_current`, STO-116); originals objects with no
    `originals` row, each decided inside a fenced write transaction and deleted with the file
    retry rule (STO-140; still failing: `kept`, one warning); `embeddings` rows orphaned
    longer than `data.vectors.reuse_grace_hours` (STO-103; 0: every orphan); chunks with no
    placement (DAT-011, their keyword rows first); then `incremental_vacuum`. Row deletions
    are fenced writes of `ORPHAN_BATCH` rows, each raising the epoch with reason `orphans`. It
    never touches `ledger_events`, `origin_records` or `extracted_texts`. With `apply=False`
    rows and files are counted, nothing is deleted and `recover_moved` is not run."""
    from retrellysrag.storage import vecfile
    from retrellysrag.storage.keyword import SqliteKeywordIndex
    from retrellysrag.storage.originals import DirOriginalsStore

    record = store.record
    sizes = dict.fromkeys(ORPHAN_CATEGORIES, 0)
    counts = dict.fromkeys(ORPHAN_CATEGORIES, 0)
    kept: list[str] = []
    if apply:
        store.fence_check(lease)  # `LeaseLost` before any file is touched
        DirOriginalsStore(store, record.path).recover_moved(lease)

    # Temporary files of this corpus (STO-279).
    tmp = _collect_files(_corpus_tmp_candidates(record), cfg, apply=apply)
    counts["tmp"], sizes["tmp"] = len(tmp), _size(tmp)

    # Vector generations below the current one (STO-116).
    if apply:
        sweep = vecfile.sweep_below_current(store)
        counts["vector_files"], sizes["vector_files"] = len(sweep.removed), sweep.bytes_freed
        kept.extend(f"vectors/{name}" for name in sweep.kept)
    else:
        below = _vector_candidates(store)
        counts["vector_files"] = len(below)
        sizes["vector_files"] = sum(_file_size(p) for p in below)

    # Originals objects with no `originals` row (STO-140, STO-282); no crops before M7.
    with store.read() as txn:
        referenced = {str(r[0]) for r in txn.query("SELECT content_sha256 FROM originals")}
    for path in _object_files(store):
        digest = path.name
        if digest in referenced:
            continue
        if not apply:
            counts["originals"] += 1
            sizes["originals"] += _file_size(path)
            continue
        # Decided inside a fenced write: no row can commit between the check and the delete.
        with store.write(name="orphans.originals", lease=lease) as txn:
            if txn.query("SELECT 1 FROM originals WHERE content_sha256 = ?", (digest,)):
                continue
            try:
                freed = _delete_with_retry(path)
            except OSError as exc:
                log.warning(
                    "an unreferenced original could not be deleted; it is kept: %s errno=%s",
                    digest,
                    exc.errno,
                )
                kept.append(f"originals/{digest[:2]}/{digest}")
                continue
        counts["originals"] += 1
        sizes["originals"] += freed

    # `embeddings` rows orphaned longer than the grace (STO-103).
    hours = int(cfg.snapshot().get("data.vectors.reuse_grace_hours"))  # type: ignore[arg-type]
    cutoff = to_utc_text(datetime.now(UTC) - timedelta(hours=max(0, hours)))
    where = "orphaned_at IS NOT NULL AND orphaned_at <= ?"
    if apply:
        while True:
            with store.write(name="orphans.embeddings", lease=lease, content=True) as txn:
                rows = txn.query(
                    f"SELECT embedding_id, length(vector) FROM embeddings WHERE {where}"
                    f" ORDER BY embedding_id LIMIT {ORPHAN_BATCH}",
                    (cutoff,),
                )
                if rows:
                    marks = ", ".join("?" for _ in rows)
                    txn.execute(
                        f"DELETE FROM embeddings WHERE embedding_id IN ({marks})",
                        [int(r[0]) for r in rows],
                    )
                    store.bump_epoch(txn, "orphans")
            counts["embeddings"] += len(rows)
            sizes["embeddings"] += sum(int(r[1] or 0) for r in rows)
            if len(rows) < ORPHAN_BATCH:
                break
    else:
        with store.read() as txn:
            n, size = txn.query(
                f"SELECT count(*), COALESCE(SUM(length(vector)), 0) FROM embeddings WHERE {where}",
                (cutoff,),
            )[0]
        counts["embeddings"], sizes["embeddings"] = int(n), int(size)

    # Chunks with no placement (DAT-011).
    if apply:
        keyword = SqliteKeywordIndex()
        while True:
            with store.write(name="orphans.chunks", lease=lease, content=True) as txn:
                rows = txn.query(
                    _unplaced_sql("c.chunk_seq, length(c.text)")
                    + f" ORDER BY c.chunk_seq LIMIT {ORPHAN_BATCH}"
                )
                if rows:
                    seqs = [int(r[0]) for r in rows]
                    keyword.remove(txn, seqs)  # before the rows go: the trigram rule
                    marks = ", ".join("?" for _ in seqs)
                    txn.execute(f"DELETE FROM chunks WHERE chunk_seq IN ({marks})", seqs)
                    store.bump_epoch(txn, "orphans")
            counts["chunks"] += len(rows)
            sizes["chunks"] += sum(int(r[1] or 0) for r in rows)
            if len(rows) < ORPHAN_BATCH:
                break
    else:
        with store.read() as txn:
            n, size = txn.query(_unplaced_sql("count(*), COALESCE(SUM(length(c.text)), 0)"))[0]
        counts["chunks"], sizes["chunks"] = int(n), int(size)

    # Free pages back to the file system (STO-282).
    if apply:
        pages, freed = _incremental_vacuum(store)
        counts["vacuum"], sizes["vacuum"] = pages, freed
    report = OrphanReport(apply, sizes, counts, tuple(sorted(kept)))
    log.info(
        "orphans %s: corpus_uid=%s counts=%s kept=%d",
        "collected" if apply else "counted",
        record.corpus_uid,
        counts,
        len(kept),
    )
    return report


def _incremental_vacuum(store: SqliteCorpusStore) -> tuple[int, int]:
    """`PRAGMA incremental_vacuum` outside any transaction: (pages freed, bytes freed). A
    database error is raised translated with the storage rules."""
    conn = store._connection()  # noqa: SLF001 - the store's own connection, no transaction open
    try:
        before = int(conn.execute("PRAGMA freelist_count").fetchone()[0])
        page = int(conn.execute("PRAGMA page_size").fetchone()[0])
        conn.execute("PRAGMA incremental_vacuum").fetchall()
        after = int(conn.execute("PRAGMA freelist_count").fetchone()[0])
    except sqlite3.Error as exc:
        err = translate(exc)
        if err is None:
            raise
        raise err from exc
    return before - after, (before - after) * page
