"""The registry: `registry.db` and the corpus directories it points to (spec 02 sections 2, 3).

* `create_corpus`, `register` and `delete_corpus` follow STO-015 and STO-017. The data home and
  every corpus directory are checked (STO-013) and created through `ensure_data_home`
  (STO-234, `private_dir`) before use.
* A registered path that has gone marks the corpus `missing` and gives the notice
  `STO_CORPUS_PATH_MISSING`; the row stays (STO-016).
* Every write is one `BEGIN IMMEDIATE` transaction that commits within 100 ms (STO-030).
  A registry file that cannot be written is opened read-only (STO-034).
* `record_pending_approval` inserts a real `pending_approvals` row (D-102 a). Its state
  changes and expiry (STO-032) are the functions of `storage/approvals.py`.
* `create_corpus` creates the corpus's `vectors/` and `evals/` through `private_dir` (SEC-220).
* `set_corpus_path` moves a corpus's row to another directory holding the same corpus, under
  the worker lease, and raises the old database's epoch with the reason `relocated` as its
  last write (STO-155, M1 P1 plan Task 23). A caller whose last step failed calls again with
  `previous_path` (the old directory) to make that raise (review R10-N2).
* `require_version(needed)` refuses with `STO_SCHEMA_TOO_NEW` when `registry.db` is below the
  version a registry repository needs (spec 02 section 14, SR-11). Each registry repository
  declares that version as its module constant `REGISTRY_VERSION_NEEDED` and calls this at
  the start of every operation; a read-only registry is never migrated, so its M0 tables keep
  answering while the newer repositories are refused (STO-034).

Each operation opens its own short connection, so a caller can delete a corpus directory or
the registry file without a connection of this class holding it.
"""

from __future__ import annotations

import json
import logging
import os
import random
import shutil
import sqlite3
import stat
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from typing import Literal

from retrellysrag.config.process import ProcessSettings
from retrellysrag.config.resolver import ConfigSnapshot
from retrellysrag.config.service import ConfigService
from retrellysrag.model.errors import RagError, make_error
from retrellysrag.model.ids import ID_PATTERNS, new_id, uuid7
from retrellysrag.model.notices import Notice, make_notice
from retrellysrag.model.records import (
    CorpusRecord,
    CorpusState,
    DeleteReport,
    LocationKind,
    RediscoverReport,
)
from retrellysrag.model.timefmt import utc_now
from retrellysrag.models.sizing import CHARS4, chars4_notice, invalid_tokenizer_error, parse_fact
from retrellysrag.security.files import private_dir
from retrellysrag.storage.corpus import CORPUS_SUBDIRS, LeaseToken, SqliteCorpusStore
from retrellysrag.storage.migrate import Migrator
from retrellysrag.storage.oslock import long_path
from retrellysrag.storage.paths import ensure_data_home
from retrellysrag.storage.sqlite import connect, read_txn, storage_error, write_txn

log = logging.getLogger("retrellysrag.storage.registry")

__all__ = ["SqliteRegistry", "check_body_json", "validate_corpus_id"]

RESERVED_IDS = frozenset({"all", "default", "none"})  # COR-014
WRITE_BOUND_S = 0.1  # STO-030 [CAL]
READ_BOUND_S = 2.0

# The file retry rule (STO-140): 5 retries [CAL] with random 50 to 200 ms [CAL] delays.
REMOVE_RETRIES = 5
REMOVE_DELAY_RANGE_S = (0.05, 0.2)

_sleep = time.sleep
_rmtree = shutil.rmtree

_ROW = "corpus_uid, corpus_id, path, location_kind, state, created_at, registered_at"
_META_KEYS = ("corpus_uid", "corpus_id", "created_at")


def validate_corpus_id(corpus_id: str) -> str:
    """The id if it has the form of master section 5 and is not reserved, else `COR_ID_INVALID`."""
    if not ID_PATTERNS["corpus_id"].fullmatch(corpus_id) or corpus_id in RESERVED_IDS:
        raise make_error("COR_ID_INVALID")
    return corpus_id


def check_body_json(text: str) -> str:
    """STO-030: a `body_json` value must be valid JSON. Raises `ValueError` before any write."""
    try:
        json.loads(text)
    except ValueError as exc:
        raise ValueError("body_json is not valid JSON") from exc
    return text


def _to_json(value: object) -> str:
    try:
        return check_body_json(json.dumps(value, ensure_ascii=False, sort_keys=True))
    except TypeError as exc:
        raise ValueError("the value is not JSON") from exc


def _record(row: tuple) -> CorpusRecord:
    uid, corpus_id, path, kind, state, created, registered = row
    return CorpusRecord(
        corpus_uid=uid,
        corpus_id=corpus_id,
        path=Path(path),
        location_kind=kind,
        state=state,
        created_at=created,
        registered_at=registered,
    )


def _same_path(a: Path, b: Path) -> bool:
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def _dir_bytes(path: Path) -> int:
    total = 0
    for entry in path.rglob("*"):
        try:
            if entry.is_file():
                total += entry.stat().st_size
        except OSError:
            continue
    return total


def _clear_readonly(func: Callable[[str], object], path: str, exc: BaseException) -> None:
    """`rmtree` hook: a Windows read-only file loses its attribute and is removed again."""
    if isinstance(exc, PermissionError):
        os.chmod(path, stat.S_IWRITE)
        func(path)
    else:
        raise exc


class SqliteRegistry:
    """`Registry` over `registry.db` in the data home."""

    def __init__(self, settings: ProcessSettings, cfg: ConfigService) -> None:
        if settings.data_home is None:
            raise make_error("CFG_FILE_INVALID")
        self.data_home: Path = settings.data_home
        self._cfg = cfg
        self._notices: list[Notice] = []
        snapshot = cfg.snapshot()
        self._check_dir(self.data_home)
        self._db = self.data_home / "registry.db"
        migrator = Migrator("registry")
        known = migrator.known()
        self._expected = known[-1].version if known else 0
        self._readonly = self._db.exists() and not os.access(self._db, os.W_OK)
        if self._readonly:
            conn, notices = migrator.open_for_read(self._db, snapshot)
            self._notices.extend(notices)
        else:
            conn = migrator.open_for_write(
                self._db, snapshot, backup_dir=self.data_home / "backups"
            )
        try:
            # Read once at open (SR-11): a writable registry is current from here on.
            self._version = int(conn.execute("PRAGMA user_version").fetchone()[0])
        finally:
            conn.close()

    # --- plumbing --------------------------------------------------------------------------

    def readonly(self) -> bool:
        """True when `registry.db` cannot be written (STO-034)."""
        return self._readonly

    def pending_notices(self) -> list[Notice]:
        """The notices raised since the last call, each returned once."""
        out, self._notices = self._notices, []
        return out

    def _check_dir(self, path: Path) -> None:
        """STO-013 and STO-234: check the path, then create it through `private_dir`."""
        allow = bool(self._cfg.snapshot().get("data.allow_unsafe_paths"))
        result = ensure_data_home(path, allow_unsafe=allow)
        self._notices.extend(result.notices)

    def require_version(self, needed: int) -> None:
        """Refuse with `STO_SCHEMA_TOO_NEW` when `registry.db` is below `needed` (SR-11).

        A registry repository calls this with its `REGISTRY_VERSION_NEEDED` before each
        operation, so nothing is read or written against tables the file does not have.
        """
        if self._version < needed:
            raise make_error("STO_SCHEMA_TOO_NEW")

    def _require_writable(self) -> None:
        if self._readonly:
            raise storage_error("STO_REGISTRY_READONLY", logger=log)

    def _snapshot(self) -> ConfigSnapshot:
        return self._cfg.snapshot()

    @contextmanager
    def _write(self, name: str) -> Iterator[sqlite3.Connection]:
        """One registry write transaction that commits within 100 ms (STO-030)."""
        self._require_writable()
        conn = connect(self._db, "registry", mode="write", cfg=self._snapshot())
        try:
            with write_txn(conn, name=name, bound_s=WRITE_BOUND_S, expected_version=self._expected):
                yield conn
        finally:
            conn.close()

    @contextmanager
    def _read(self) -> Iterator[sqlite3.Connection]:
        conn = connect(self._db, "registry", mode="read", cfg=self._snapshot())
        try:
            with read_txn(conn, bound_s=READ_BOUND_S):
                yield conn
        finally:
            conn.close()

    def _all_rows(self) -> list[CorpusRecord]:
        with self._read() as conn:
            rows = conn.execute(f"SELECT {_ROW} FROM corpora ORDER BY corpus_id").fetchall()  # noqa: S608
        return [_record(tuple(row)) for row in rows]

    def _row(self, key: str) -> CorpusRecord:
        with self._read() as conn:
            row = conn.execute(
                f"SELECT {_ROW} FROM corpora WHERE corpus_uid = ? OR corpus_id = ?",  # noqa: S608
                (key, key),
            ).fetchone()
        if row is None:
            raise make_error("COR_CORPUS_NOT_FOUND")
        return _record(tuple(row))

    def _insert_corpus_row(self, record: CorpusRecord) -> None:
        """Insert the row, refusing a registered uid or a taken id inside the transaction."""
        with self._write("corpus_insert") as conn:
            if conn.execute(
                "SELECT 1 FROM corpora WHERE corpus_uid = ?", (record.corpus_uid,)
            ).fetchone():
                raise make_error("STO_CORPUS_DUPLICATE_UID")
            if conn.execute(
                "SELECT 1 FROM corpora WHERE corpus_id = ?", (record.corpus_id,)
            ).fetchone():
                raise make_error("COR_ID_EXISTS")
            conn.execute(
                "INSERT INTO corpora (corpus_uid, corpus_id, path, location_kind, state,"
                " created_at, registered_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    record.corpus_uid,
                    record.corpus_id,
                    str(record.path),
                    record.location_kind,
                    record.state,
                    record.created_at,
                    record.registered_at,
                ),
            )

    def _id_taken(self, corpus_id: str) -> bool:
        with self._read() as conn:
            return (
                conn.execute("SELECT 1 FROM corpora WHERE corpus_id = ?", (corpus_id,)).fetchone()
                is not None
            )

    # --- reading ---------------------------------------------------------------------------

    def list_corpora(self) -> list[CorpusRecord]:
        return self._all_rows()

    def get_corpus(self, corpus_id_or_uid: str) -> CorpusRecord:
        """The record, after checking its directory (STO-016): a gone directory sets the corpus
        `missing` and queues `STO_CORPUS_PATH_MISSING`; a returned one makes it `active`."""
        record = self._row(corpus_id_or_uid)
        if record.state == "deleting":
            return record
        present = record.path.is_dir()
        if not present:
            self._notices.append(make_notice("STO_CORPUS_PATH_MISSING", corpus=record.corpus_id))
            if record.state != "missing":
                record = self._mark(record, "missing")
        elif record.state == "missing":
            record = self._mark(record, "active")
        return record

    def _mark(self, record: CorpusRecord, state: CorpusState) -> CorpusRecord:
        if not self._readonly:
            self.set_state(record.corpus_uid, state)
        return replace(record, state=state)

    def corpus_dir(self, corpus_uid: str) -> Path:
        """The directory of the row's path, whatever its name (STO-016)."""
        return self._row(corpus_uid).path

    # --- creating, registering, deleting ---------------------------------------------------

    def create_corpus(self, corpus_id: str, *, sizing_tokenizer: str | None = None) -> CorpusRecord:
        """STO-017: create the directory and database, then insert the row.

        `sizing_tokenizer` is the corpus's fixed sizing tokenizer fact (MST-127, MOD-075):
        `chars4` or `<name>@<sha256>`, as `models.sizing.fix_sizing_tokenizer` makes it. It is
        written with the identity rows, once, and nothing changes it afterwards (COR-003).
        `None` records `chars4` and raises the notice `MOD_SIZING_CHARS4` (the default
        embedder's tokenizer is P3's to pass). A string that is not a fact is
        `API_INVALID_PARAMETER` (parameter `sizing_tokenizer`), raised before anything is
        created."""
        self._require_writable()
        validate_corpus_id(corpus_id)
        fact = CHARS4 if sizing_tokenizer is None else sizing_tokenizer
        try:
            parse_fact(fact)
        except ValueError:
            raise invalid_tokenizer_error("sizing_tokenizer") from None
        if self._id_taken(corpus_id):
            raise make_error("COR_ID_EXISTS")
        directory = self.data_home / "corpora" / corpus_id
        if directory.exists():
            raise make_error("COR_ID_EXISTS")  # an unregistered leftover (STO-280 reports it)
        uid, now = str(uuid7()), utc_now()
        self._check_dir(directory)
        for name in CORPUS_SUBDIRS:
            private_dir(directory / name)  # SEC-220
        self._make_database(directory, uid, corpus_id, now, fact)
        record = CorpusRecord(uid, corpus_id, directory, "home", "active", now, now)
        self._insert_corpus_row(record)
        if sizing_tokenizer is None:
            self._notices.append(chars4_notice(None, corpus=corpus_id))
        return record

    def _make_database(
        self, directory: Path, uid: str, corpus_id: str, now: str, sizing_tokenizer: str
    ) -> None:
        migrator = Migrator("corpus")
        known = migrator.known()
        conn = migrator.open_for_write(
            directory / "corpus.db",
            self._snapshot(),
            backup_dir=directory / "migrations-backup",
        )
        try:
            with write_txn(
                conn, name="corpus_create", expected_version=known[-1].version if known else 0
            ):
                conn.executemany(
                    "INSERT INTO corpus_meta (key, value) VALUES (?, ?)",
                    [
                        ("corpus_uid", uid),
                        ("corpus_id", corpus_id),
                        ("created_at", now),
                        ("sizing_tokenizer", sizing_tokenizer),
                    ],
                )
        finally:
            conn.close()

    def _read_corpus_meta(self, directory: Path) -> dict[str, str] | None:
        """`corpus_uid`, `corpus_id` and `created_at` of the corpus at `directory`, read without
        writing; `None` when the directory holds no corpus of ours."""
        db_path = directory / "corpus.db"
        if not db_path.is_file():
            return None
        try:
            conn, _ = Migrator("corpus").open_for_read(db_path, self._snapshot())
        except RagError as err:
            if err.code == "STO_NOT_OUR_DB":
                return None
            raise
        try:
            rows = dict(conn.execute("SELECT key, value FROM corpus_meta").fetchall())
        except sqlite3.Error:
            return None
        finally:
            conn.close()
        if not all(key in rows for key in _META_KEYS):
            return None
        return {key: str(rows[key]) for key in _META_KEYS}

    def register(self, path: Path, *, as_id: str | None = None) -> CorpusRecord:
        """STO-015: add a row for the corpus at `path`. Nothing is written into the directory."""
        self._require_writable()
        directory = Path(os.path.abspath(path))
        if not directory.is_dir():
            raise make_error("STO_NOT_OUR_DB")
        self._check_dir(directory)
        meta = self._read_corpus_meta(directory)
        if meta is None:
            raise make_error("STO_NOT_OUR_DB")
        uid = meta["corpus_uid"]
        if any(r.corpus_uid == uid for r in self._all_rows()):
            raise make_error("STO_CORPUS_DUPLICATE_UID")
        if as_id is not None:
            final = validate_corpus_id(as_id)
        else:
            final = validate_corpus_id(meta["corpus_id"])
        if self._id_taken(final):
            raise make_error("COR_ID_EXISTS")
        now = utc_now()
        record = CorpusRecord(uid, final, directory, "external", "active", meta["created_at"], now)
        self._insert_corpus_row(record)
        return record

    def set_corpus_path(
        self,
        corpus_uid: str,
        new_path: Path,
        *,
        lease: LeaseToken,
        previous_path: Path | None = None,
    ) -> CorpusRecord:
        """Point the corpus's row at `new_path` (STO-155; used by restore and move, OPS-161).

        `new_path` is checked as `register` checks a path: a directory, the STO-013 rules, and a
        `corpus.db` whose `corpus_uid` is this corpus's (else `STO_NOT_OUR_DB`). The lease is
        required: the epoch raise is a content write of the holder (STO-053). `fence_check` on
        the old database runs before anything is written, so a stale lease raises `LeaseLost`
        and changes nothing (STO-197). Then the row's `path` and `location_kind` (`home` for a
        directory directly under `<data home>/corpora/`, else `external`) are committed, and,
        as the operation's last write, the old database's epoch is raised with the reason
        `relocated` in one lease-carrying transaction. Nothing else is written to either
        database; the old directory stays; `graph_generation` is unchanged.

        If the old database cannot be written at that last step, the registry already names
        the new path and the error is raised to the caller. The caller repairs it by calling
        again with `previous_path` set to the old directory (review R10-N2): the old database
        is the one at `previous_path` instead of the registry's path, the registry update
        writes the same row again, and the `relocated` raise is made there. `previous_path`
        must hold this corpus's database (else `STO_NOT_OUR_DB`) and the registry must name it
        or `new_path` (else `ValueError`, as for `previous_path` equal to `new_path`); both are
        checked before anything is written. A retry without `previous_path` cannot reach the
        old database: once the row names `new_path`, it would raise `relocated` in the new one.
        """
        self._require_writable()
        record = self._row(corpus_uid)
        directory = Path(os.path.abspath(new_path))
        if not directory.is_dir():
            raise make_error("STO_NOT_OUR_DB")
        self._check_dir(directory)
        meta = self._read_corpus_meta(directory)
        if meta is None or meta["corpus_uid"] != record.corpus_uid:
            raise make_error("STO_NOT_OUR_DB")
        old_record = record
        if previous_path is not None:
            previous = Path(os.path.abspath(previous_path))
            if _same_path(previous, directory):
                raise ValueError("previous_path names the new path")
            if not (_same_path(previous, record.path) or _same_path(directory, record.path)):
                raise ValueError("the registry names neither previous_path nor new_path")
            old_meta = self._read_corpus_meta(previous) if previous.is_dir() else None
            if old_meta is None or old_meta["corpus_uid"] != record.corpus_uid:
                raise make_error("STO_NOT_OUR_DB")
            old_record = replace(record, path=previous)
        # Report-only open: nothing is written before the fence check. The holder's acquire
        # (step 6) opened this database for writing, so it is already at the code's version.
        with SqliteCorpusStore.open(old_record, "read", self._cfg, migrate=False) as old:
            old.fence_check(lease)
        kind: LocationKind = (
            "home" if _same_path(directory.parent, self.data_home / "corpora") else "external"
        )
        with self._write("corpus_set_path") as conn:
            changed = conn.execute(
                "UPDATE corpora SET path = ?, location_kind = ? WHERE corpus_uid = ?",
                (str(directory), kind, record.corpus_uid),
            ).rowcount
        if changed == 0:
            raise make_error("COR_CORPUS_NOT_FOUND")
        with SqliteCorpusStore.open(old_record, "write", self._cfg) as old:
            with old.write(name="relocated", lease=lease, content=True) as txn:
                old.bump_epoch(txn, "relocated")
        log.info("corpus path changed: corpus_uid=%s location_kind=%s", record.corpus_uid, kind)
        return replace(record, path=directory, location_kind=kind)

    def set_state(self, corpus_uid: str, state: Literal["active", "deleting", "missing"]) -> None:
        with self._write("corpus_set_state") as conn:
            changed = conn.execute(
                "UPDATE corpora SET state = ? WHERE corpus_uid = ?", (state, corpus_uid)
            ).rowcount
        if changed == 0:
            raise make_error("COR_CORPUS_NOT_FOUND")

    def delete_corpus(self, corpus_uid: str) -> DeleteReport:
        """STO-017: state `deleting`, remove the directory, then delete the row and its
        `worker_leases` row in one transaction. A directory that cannot be removed leaves the
        row `deleting` and raises the file error."""
        self._require_writable()
        record = self._row(corpus_uid)
        self.set_state(record.corpus_uid, "deleting")
        freed = 0
        if record.path.exists():
            freed = _dir_bytes(record.path)
            self._remove_tree(record.path)
        with self._write("corpus_delete") as conn:
            conn.execute("DELETE FROM worker_leases WHERE corpus_uid = ?", (record.corpus_uid,))
            conn.execute("DELETE FROM corpora WHERE corpus_uid = ?", (record.corpus_uid,))
        return DeleteReport(record.corpus_uid, freed)

    @staticmethod
    def _remove_tree(path: Path) -> None:
        """Remove a directory, retrying a locked file as STO-140 does (STO-017)."""
        for attempt in range(REMOVE_RETRIES + 1):
            try:
                _rmtree(long_path(path), onexc=_clear_readonly)
                return
            except FileNotFoundError:
                return
            except OSError:
                if attempt == REMOVE_RETRIES or not path.exists():
                    if not path.exists():
                        return
                    log.warning("removing a corpus directory failed after %d retries", attempt)
                    raise
                _sleep(random.uniform(*REMOVE_DELAY_RANGE_S))

    # --- rediscovery -----------------------------------------------------------------------

    def rediscover_corpora(self) -> RediscoverReport:
        """STO-033: register every directory under `corpora/` that holds a valid `corpus.db`.

        One whose `corpus_uid` is registered elsewhere, or whose `corpus_id` is taken, is listed
        as `duplicate_uid` or `id_clash` and left alone. A registered external corpus whose
        directory is gone or holds no corpus is listed as lost and marked `missing`.
        """
        self._require_writable()
        registered: list[str] = []
        duplicate_uid: list[str] = []
        id_clash: list[str] = []
        lost: list[str] = []
        corpora = self.data_home / "corpora"
        entries = sorted(p for p in corpora.iterdir() if p.is_dir()) if corpora.is_dir() else []
        for entry in entries:
            meta = self._read_corpus_meta(entry)
            if meta is None:
                continue
            rows = self._all_rows()
            if any(_same_path(r.path, entry) and r.corpus_uid == meta["corpus_uid"] for r in rows):
                continue  # already known at this path
            if any(r.corpus_uid == meta["corpus_uid"] for r in rows):
                duplicate_uid.append(entry.name)
                continue
            if any(r.corpus_id == meta["corpus_id"] for r in rows):
                id_clash.append(entry.name)
                continue
            now = utc_now()
            kind: LocationKind = "home"
            record = CorpusRecord(
                meta["corpus_uid"],
                meta["corpus_id"],
                Path(os.path.abspath(entry)),
                kind,
                "active",
                meta["created_at"],
                now,
            )
            self._insert_corpus_row(record)
            registered.append(record.corpus_id)
        for row in self._all_rows():
            if row.location_kind == "external" and self._read_corpus_meta(row.path) is None:
                lost.append(str(row.path))
                if row.state == "active":
                    self.set_state(row.corpus_uid, "missing")
        return RediscoverReport(
            tuple(registered), tuple(duplicate_uid), tuple(id_clash), tuple(lost)
        )

    # --- approvals -------------------------------------------------------------------------

    def record_pending_approval(
        self,
        *,
        kind: Literal["tool_call", "consent", "cloud_permission", "download"],
        tool: str,
        parameters: dict,
        summary: str,
        requested_by: str,
    ) -> str:
        """Insert a `pending_approvals` row in state `pending` and return its id (D-102 a).
        Every later state change, and expiry on read, is in `storage/approvals.py` (STO-032)."""
        self._require_writable()
        parameters_json = _to_json(parameters)
        approval_id = new_id("ap")
        with self._write("approval_insert") as conn:
            conn.execute(
                "INSERT INTO pending_approvals (approval_id, kind, tool, parameters_json, summary,"
                " requested_at, requested_by, state) VALUES (?, ?, ?, ?, ?, ?, ?, 'pending')",
                (approval_id, kind, tool, parameters_json, summary, utc_now(), requested_by),
            )
        return approval_id
