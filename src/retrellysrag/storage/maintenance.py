"""Collection of temporary files and the checks (spec 02 sections 16 and 21).

* `collect_tmp` deletes old files in the scratch directories (STO-279). It is the part of
  orphan collection M0 needs; the worker lease runs it at step 6 of acquisition (STO-190) through
  `collect_tmp_hook`.
* `check_data_home` and `check_corpus` look and report; they write nothing (STO-280, STO-281).
  `check_corpus` covers the items whose tables exist in M0: items 1, 4, 6 and 9 of STO-281.
  Items 2, 3, 5, 7 and 8 arrive with their tables.
* A check that finds loss in a base table reports it with the hint to restore a snapshot and
  repairs nothing (STO-286). No primitive here writes to a database.

A report names a path relative to the data home, or `external/<corpus_id>/...` for a corpus
outside it, never an absolute path.
"""

from __future__ import annotations

import logging
import os
import re
import sqlite3
import time
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from retrellysrag.config.service import ConfigService
from retrellysrag.model.errors import RagError
from retrellysrag.model.records import CorpusRecord
from retrellysrag.model.timefmt import parse_utc_text
from retrellysrag.storage.corpus import SqliteCorpusStore
from retrellysrag.storage.jobs import LeaseToken
from retrellysrag.storage.migrate import Migrator
from retrellysrag.storage.oslock import long_path
from retrellysrag.storage.registry import SqliteRegistry
from retrellysrag.storage.sqlite import APPLICATION_ID, DbKind, connect, inspect_database
from retrellysrag.storage.texts import placement_mismatches

log = logging.getLogger("retrellysrag.storage.maintenance")

__all__ = ["CheckReport", "CollectReport", "Finding", "Maintenance"]

MAX_EXAMPLES = 20  # STO-281 [CAL]
INFO_FINDINGS = frozenset({"databases"})  # facts, not damage: they do not make a report not ok
_HASH = re.compile(r"[0-9a-f]{64}")
_RESTORE = "Restore the corpus from a snapshot (spec 13); a check never repairs a base table."
_COLLECT = "A later orphan collection (STO-282) removes it."
_LEFTOVER_TMP = (
    "Orphan collection removes old files under tmp/ and vectors/ (STO-279); the next migration"
    " removes those in backups/ and migrations-backup/ (STO-253); others can be deleted by hand"
    " while no RetrellysRAG process runs."
)

_unlink_real = os.unlink


def _unlink(path: Path) -> None:
    _unlink_real(long_path(path))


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
            if not record.path.is_dir():
                continue
            found.extend((p, record) for p in _files(record.path / "tmp", recursive=True))
            found.extend(
                (p, record) for p in _files(record.path / "vectors", recursive=False, suffix=".tmp")
            )
            found.extend(
                (p, record)
                for p in _files(record.path / "vectors" / "ann", recursive=False, suffix=".tmp")
            )
        return found

    def collect_tmp(self, *, apply: bool = False) -> CollectReport:
        """STO-279: files in `<data home>/tmp/`, in each corpus's `tmp/`, and `*.tmp` files in
        `vectors/` and `vectors/ann/` older than `data.tmp.max_age_hours`. A dry run lists them;
        `apply` deletes them. A file that cannot be deleted stays and is not reported."""
        hours = int(self._cfg.snapshot().get("data.tmp.max_age_hours"))  # type: ignore[arg-type]
        cutoff = time.time() - hours * 3600
        count = 0
        size = 0
        labels: list[str] = []
        seen: set[Path] = set()
        for path, record in self._tmp_candidates():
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
            count += 1
            size += info.st_size
            labels.append(self._label(path, record))
        if apply:
            log.info("temporary files collected: files=%d bytes=%d", count, size)
        return CollectReport(count, size, tuple(sorted(labels)))

    def collect_tmp_hook(self, token: LeaseToken) -> None:
        """The `on_acquire` hook of the worker lease (STO-190 step 6): `collect_tmp(apply=True)`."""
        self.collect_tmp(apply=True)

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
        self._inspect(found, databases)
        return found.report("data_home")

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
        except sqlite3.DatabaseError:
            found.add("database_unreadable", "SQLite reported damage while checking")
        finally:
            store.close()
        return found.report(level)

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
