"""The migration runner (M0 plan Task 12; MST-120, STO-250 to STO-255).

Databases live under the `data_home` fixture path (a space and an `é`). Fixture script sets are
in `tests/storage/fixtures/`.
"""

from __future__ import annotations

import errno
import hashlib
import logging
import math
import os
import sqlite3
import time
from pathlib import Path

import pytest

from retrellysrag.model.errors import RagError
from retrellysrag.storage import migrate
from retrellysrag.storage.migrate import Migrator
from retrellysrag.storage.sqlite import APPLICATION_ID, DbKind
from tests.support.db_fixtures import FIXTURES, scripts, snapshot
from tests.support.procs import finish, read_line, run_py, send_line, stop

KINDS: tuple[DbKind, ...] = ("corpus", "registry", "querylog")


def _paths(data_home: Path) -> tuple[Path, Path]:
    corpus = data_home / "corpora" / "c é1"
    corpus.mkdir(parents=True, exist_ok=True)
    return corpus / "corpus.db", corpus / "migrations-backup"


def _version(path: Path) -> int:
    conn = sqlite3.connect(path)
    try:
        return int(conn.execute("PRAGMA user_version").fetchone()[0])
    finally:
        conn.close()


def _version_after_kill(path: Path, timeout_s: float = 5.0) -> int:
    """`_version`, retried while Windows still holds the killed process's file handles.

    On Windows a killed process's handles can outlive `wait()` briefly, and SQLite's own
    retry on sharing violations is short, so the first open may fail with a disk I/O error.
    """
    deadline = time.monotonic() + timeout_s
    while True:
        try:
            return _version(path)
        except sqlite3.OperationalError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.1)


def _rows(path: Path, sql: str) -> list[tuple[object, ...]]:
    conn = sqlite3.connect(path)
    try:
        return [tuple(r) for r in conn.execute(sql).fetchall()]
    finally:
        conn.close()


def _meta(path: Path, key: str) -> str | None:
    rows = _rows(path, f"SELECT value FROM corpus_meta WHERE key = '{key}'")
    return None if not rows else str(rows[0][0])


def _at_version(tmp_path: Path, data_home: Path, fixture: str, *names: str) -> tuple[Path, Path]:
    """A corpus database migrated with only `names` of a fixture set, and closed."""
    path, backups = _paths(data_home)
    cfg = snapshot(data_home)
    Migrator("corpus", scripts(tmp_path, fixture, *names)).open_for_write(
        path, cfg, backup_dir=backups
    ).close()
    return path, backups


def test_foreign_file_refused_empty_initialized__STO_250(tmp_path: Path, data_home: Path) -> None:
    path, backups = _paths(data_home)
    cfg = snapshot(data_home)
    migrator = Migrator("corpus", scripts(tmp_path, "migrations_basic"))
    # Another application_id, and no application_id with a table: refused, bytes unchanged.
    for app_id in (12345, 0):
        foreign = path.with_name(f"foreign-{app_id}.db")
        conn = sqlite3.connect(foreign)
        conn.execute(f"PRAGMA application_id = {app_id}")
        conn.execute("CREATE TABLE other (a INTEGER)")
        conn.commit()
        conn.close()
        before = foreign.read_bytes()
        with pytest.raises(RagError) as info:
            migrator.open_for_write(foreign, cfg, backup_dir=backups)
        assert info.value.code == "STO_NOT_OUR_DB" and info.value.retryable is False
        with pytest.raises(RagError) as info:
            migrator.open_for_read(foreign, cfg)
        assert info.value.code == "STO_NOT_OUR_DB"
        assert foreign.read_bytes() == before
    # A database of another kind is not ours either.
    other_kind = path.with_name("registry.db")
    Migrator("registry", scripts(tmp_path, "migrations_basic")).open_for_write(
        other_kind, cfg, backup_dir=backups
    ).close()
    with pytest.raises(RagError) as info:
        migrator.open_for_write(other_kind, cfg, backup_dir=backups)
    assert info.value.code == "STO_NOT_OUR_DB"
    # An empty file and a missing file are initialized.
    for name, create in (("empty.db", True), ("missing.db", False)):
        target = path.with_name(name)
        if create:
            target.write_bytes(b"")
        conn = migrator.open_for_write(target, cfg, backup_dir=backups)
        try:
            assert conn.execute("PRAGMA application_id").fetchone()[0] == APPLICATION_ID["corpus"]
            assert conn.execute("PRAGMA user_version").fetchone()[0] == 3
            assert conn.execute("PRAGMA auto_vacuum").fetchone()[0] == 2  # INCREMENTAL
            assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        finally:
            conn.close()
    # A fresh database has no earlier version to copy (nothing existed before version 1).
    assert not backups.exists()


def test_numbered_scripts_and_schema_migrations__STO_251(tmp_path: Path, data_home: Path) -> None:
    path, backups = _paths(data_home)
    cfg = snapshot(data_home)
    folder = scripts(tmp_path, "migrations_basic", "0001", "0002")
    migrator = Migrator("corpus", folder)
    assert [m.version for m in migrator.known()] == [1, 2]
    conn = migrator.open_for_write(path, cfg, backup_dir=backups)
    conn.close()
    assert [m.version for m in migrator.applied] == [1, 2]
    assert migrator.current_version(path) == 2
    rows = _rows(
        path, "SELECT version, name, script_sha256, app_version FROM schema_migrations ORDER BY 1"
    )
    assert [(r[0], r[1]) for r in rows] == [(1, "base"), (2, "add_u")]
    for version, _, digest, app_version in rows:
        (script,) = folder.glob(f"{version:04d}_*.sql")
        assert digest == hashlib.sha256(script.read_bytes()).hexdigest()
        assert app_version
    assert _meta(path, "schema_version") == "2"
    # Reopening a current database applies nothing.
    again = Migrator("corpus", folder)
    again.open_for_write(path, cfg, backup_dir=backups).close()
    assert again.applied == []
    # An applied script is never edited.
    edited = folder / "0001_base.sql"
    edited.write_text(edited.read_text(encoding="utf-8") + "\n-- edited\n", encoding="utf-8")
    with pytest.raises(RagError) as info:
        again.open_for_write(path, cfg, backup_dir=backups)
    assert info.value.code == "STO_MIGRATION_FAILED"
    assert "0001_base.sql" in info.value.message


def test_hash_ignores_line_ending_conversion__STO_251(tmp_path: Path, data_home: Path) -> None:
    path, backups = _paths(data_home)
    cfg = snapshot(data_home)
    folder = scripts(tmp_path, "migrations_basic", "0001")
    Migrator("corpus", folder).open_for_write(path, cfg, backup_dir=backups).close()
    script = folder / "0001_base.sql"
    script.write_bytes(script.read_bytes().replace(b"\n", b"\r\n"))  # a Windows checkout
    Migrator("corpus", folder).open_for_write(path, cfg, backup_dir=backups).close()


def test_numbering_gap_or_stray_file_refused__STO_251(tmp_path: Path) -> None:
    with pytest.raises(RagError) as info:
        Migrator("corpus", scripts(tmp_path, "migrations_gap")).known()
    assert info.value.code == "STO_MIGRATION_FAILED"
    folder = scripts(tmp_path, "migrations_basic", "0001")
    (folder / "0001_base_down.sql.txt").write_text("DROP TABLE t;", encoding="utf-8")
    with pytest.raises(RagError):
        Migrator("corpus", folder).known()


def test_min_compatible_version_follows_additive__STO_252(tmp_path: Path, data_home: Path) -> None:
    path, backups = _paths(data_home)
    cfg = snapshot(data_home)
    folder = scripts(tmp_path, "migrations_basic")
    migrator = Migrator("corpus", folder)
    assert [m.additive for m in migrator.known()] == [True, True, False]
    Migrator("corpus", scripts(tmp_path, "migrations_basic", "0001", "0002")).open_for_write(
        path, cfg, backup_dir=backups
    ).close()
    assert _meta(path, "min_compatible_version") == "1"  # additive scripts keep it
    migrator.open_for_write(path, cfg, backup_dir=backups).close()
    assert _meta(path, "min_compatible_version") == "3"  # a non-additive script sets its number


def test_newer_database_readonly_or_refused__STO_252(tmp_path: Path, data_home: Path) -> None:
    path, backups = _paths(data_home)
    cfg = snapshot(data_home)
    Migrator("corpus", scripts(tmp_path, "migrations_basic")).open_for_write(
        path, cfg, backup_dir=backups
    ).close()  # user_version 3
    old_code = Migrator("corpus", scripts(tmp_path, "migrations_basic", "0001", "0002"))

    def set_min_compatible(value: int) -> None:
        raw = sqlite3.connect(path)
        raw.execute(
            f"UPDATE corpus_meta SET value = '{value}' WHERE key = 'min_compatible_version'"
        )
        raw.commit()
        raw.close()

    # min_compatible_version 2 is not above what the code knows: read-only with a notice.
    set_min_compatible(2)
    before = path.read_bytes()
    conn, notices = old_code.open_for_read(path, cfg)
    try:
        assert [n.code for n in notices] == ["STO_SCHEMA_NEWER_READONLY"]
        with pytest.raises(sqlite3.OperationalError):
            conn.execute("CREATE TABLE z (a INTEGER)")
        assert conn.execute("SELECT count(*) FROM t").fetchone()[0] == 0
    finally:
        conn.close()
    with pytest.raises(RagError) as info:  # a write needs the schema the code knows
        old_code.open_for_write(path, cfg, backup_dir=backups)
    assert info.value.code == "STO_SCHEMA_TOO_NEW"
    assert path.read_bytes() == before
    # min_compatible_version 3 is above it: refused, not retryable, nothing written.
    set_min_compatible(3)
    before = path.read_bytes()
    for opener in (
        lambda: old_code.open_for_read(path, cfg),
        lambda: old_code.open_for_write(path, cfg, backup_dir=backups),
    ):
        with pytest.raises(RagError) as info:
            opener()
        assert info.value.code == "STO_SCHEMA_TOO_NEW"
        assert info.value.retryable is False
    assert path.read_bytes() == before
    assert not backups.exists()
    # A current database opens for reading with no notice.
    current = Migrator("corpus", scripts(tmp_path, "migrations_basic"))
    conn, notices = current.open_for_read(path, cfg)
    conn.close()
    assert notices == []


def test_migration_lock_space_backup_and_failure__STO_253(
    tmp_path: Path, data_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = snapshot(data_home, data__migrations__keep_backups=1)
    path, backups = _at_version(tmp_path, data_home, "migrations_basic", "0001")
    folder = scripts(tmp_path, "migrations_basic")
    assert _version(path) == 1
    # A read-only open never migrates and never makes a copy.
    conn, _ = Migrator("corpus", folder).open_for_read(path, cfg)
    conn.close()
    assert _version(path) == 1 and not backups.exists()
    # Free space below 1.2 times the size: STO_MIGRATION_NO_SPACE (retryable), nothing changed.
    size = path.stat().st_size
    monkeypatch.setattr(migrate, "free_bytes", lambda _d: int(size * 1.1))
    with pytest.raises(RagError) as info:
        Migrator("corpus", folder).open_for_write(path, cfg, backup_dir=backups)
    assert info.value.code == "STO_MIGRATION_NO_SPACE" and info.value.retryable is True
    assert _version(path) == 1 and not backups.exists()
    monkeypatch.undo()
    # Migrating 1 -> 2 leaves `corpus.db.v1.bak`, a copy as it was before the scripts.
    two = Migrator("corpus", scripts(tmp_path, "migrations_basic", "0001", "0002"))
    two.open_for_write(path, cfg, backup_dir=backups).close()
    first = backups / "corpus.db.v1.bak"
    assert first.exists() and _version(first) == 1
    assert _rows(first, "SELECT name FROM sqlite_master WHERE name = 'u'") == []  # before 0002
    # 2 -> 3 adds v2; keep_backups = 1 leaves only the newest copy.
    Migrator("corpus", folder).open_for_write(path, cfg, backup_dir=backups).close()
    assert sorted(p.name for p in backups.iterdir()) == ["corpus.db.v2.bak"]
    assert _version(backups / "corpus.db.v2.bak") == 2


def test_failing_script_keeps_last_good_version_and_backup__STO_253(
    tmp_path: Path, data_home: Path
) -> None:
    cfg = snapshot(data_home)
    path, backups = _at_version(tmp_path, data_home, "migrations_failing", "0001")
    migrator = Migrator("corpus", scripts(tmp_path, "migrations_failing"))
    with pytest.raises(RagError) as info:
        migrator.open_for_write(path, cfg, backup_dir=backups)
    err = info.value
    assert err.code == "STO_MIGRATION_FAILED" and err.retryable is False
    assert "0002_breaks.sql" in err.message
    assert _version(path) == 1
    assert _rows(path, "SELECT name FROM sqlite_master WHERE name = 'half'") == []  # rolled back
    assert [r[0] for r in _rows(path, "SELECT version FROM schema_migrations")] == [1]
    assert (backups / "corpus.db.v1.bak").exists()
    path.unlink()  # on Windows this fails if a connection was left open
    Path(str(path) + "-wal").unlink(missing_ok=True)
    Path(str(path) + "-shm").unlink(missing_ok=True)


@pytest.mark.process
def test_two_processes_one_migrates__STO_253(tmp_path: Path, data_home: Path) -> None:
    path, backups = _at_version(tmp_path, data_home, "migrations_basic", "0001")
    folder = scripts(tmp_path, "migrations_basic")
    args = ("open", str(data_home), "corpus", str(folder), str(path), str(backups), "0.3")
    first, second = run_py("migrate_proc", *args), run_py("migrate_proc", *args)
    try:
        assert read_line(first) == "ready" and read_line(second) == "ready"
        send_line(first)
        send_line(second)
        lines = sorted([read_line(first), read_line(second)])
        finish(first)
        finish(second)
    finally:
        stop(first, second)
    # One process applied both scripts; the other waited on migrate.lock and found it current.
    assert lines == ["done 0 3", "done 2 3"]
    assert _version(path) == 3
    assert sorted(p.name for p in backups.iterdir()) == ["corpus.db.v1.bak"]
    assert [r[0] for r in _rows(path, "SELECT version FROM schema_migrations")] == [1, 2, 3]


@pytest.mark.process
def test_kill_between_scripts_resumes__STO_253(tmp_path: Path, data_home: Path) -> None:
    """Review Focus 5: a process killed after script 2 committed and before script 3 began."""
    path, backups = _at_version(tmp_path, data_home, "migrations_basic", "0001")
    folder = scripts(tmp_path, "migrations_basic")
    proc = run_py(
        "migrate_proc", "stop-after", str(data_home), "corpus", str(folder), str(path),
        str(backups), "2",
    )  # fmt: skip
    try:
        assert read_line(proc) == "applied 2"
        proc.kill()
        proc.wait(timeout=30)
    finally:
        stop(proc)
    assert _version_after_kill(path) == 2
    assert (backups / "corpus.db.v1.bak").exists()
    assert _rows(path, "SELECT name FROM sqlite_master WHERE name = 'w'") == []
    # The next write-open finishes script 3, and only that one.
    cfg = snapshot(data_home)
    migrator = Migrator("corpus", folder)
    migrator.open_for_write(path, cfg, backup_dir=backups).close()
    assert [m.version for m in migrator.applied] == [3]
    assert _version(path) == 3
    assert _rows(path, "SELECT name FROM sqlite_master WHERE name = 'w'") == [("w",)]


def test_virtual_table_migration_declares_rebuild__STO_255(tmp_path: Path, data_home: Path) -> None:
    path, backups = _paths(data_home)
    cfg = snapshot(data_home)
    with pytest.raises(RagError) as info:
        Migrator("corpus", scripts(tmp_path, "migrations_fts_undeclared")).known()
    assert info.value.code == "STO_MIGRATION_FAILED"
    assert "0002_fts.sql" in info.value.message
    migrator = Migrator("corpus", scripts(tmp_path, "migrations_fts_rebuild"))
    assert [m.rebuilds_fts for m in migrator.known()] == [None, True]
    conn = migrator.open_for_write(path, cfg, backup_dir=backups)
    try:
        # The runner asks for the rebuild and runs none: the new index is empty.
        assert [m.version for m in migrator.pending_rebuilds] == [2]
        assert conn.execute("SELECT count(*) FROM chunk_fts").fetchone()[0] == 0
    finally:
        conn.close()


def test_forward_only_numbered_with_backup__MST_120(tmp_path: Path, data_home: Path) -> None:
    package = Path(migrate.__file__).resolve().parent / "migrations"
    for kind in KINDS:
        known = Migrator(kind).known()
        assert [m.version for m in known] == list(range(1, len(known) + 1))  # from 0001, no gap
        folder = package / kind
        names = [p.name for p in folder.iterdir()] if folder.is_dir() else []
        assert not [n for n in names if "down" in n.lower() or "rollback" in n.lower()]
    for fixture in sorted(FIXTURES.glob("migrations_*")):
        assert not [p for p in fixture.iterdir() if "down" in p.name.lower()]
    # A write-open copies the database before the first pending script.
    path, backups = _at_version(tmp_path, data_home, "migrations_basic", "0001")
    cfg = snapshot(data_home)
    Migrator("corpus", scripts(tmp_path, "migrations_basic")).open_for_write(
        path, cfg, backup_dir=backups
    ).close()
    copy = backups / "corpus.db.v1.bak"
    assert copy.exists() and _version(copy) == 1
    assert _rows(copy, "SELECT name FROM sqlite_master WHERE name = 'u'") == []


@pytest.mark.parametrize("kind", ["registry", "querylog"])
def test_registry_and_querylog_use_the_same_runner__STO_251(
    tmp_path: Path, data_home: Path, kind: DbKind
) -> None:
    name = "registry.db" if kind == "registry" else "queries.db"
    path = data_home / name
    data_home.mkdir(parents=True, exist_ok=True)
    cfg = snapshot(data_home)
    folder = scripts(tmp_path, "migrations_basic")
    conn = Migrator(kind, folder).open_for_write(path, cfg, backup_dir=data_home / "backups")
    try:
        assert conn.execute("PRAGMA application_id").fetchone()[0] == APPLICATION_ID[kind]
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 3
        value = conn.execute(
            f"SELECT value FROM {kind}_meta WHERE key = 'min_compatible_version'"
        ).fetchone()[0]
        assert value == "3"
    finally:
        conn.close()


# --- Review fixes (M0 review R1-F2, R1-F9, R3-F8) ------------------------------------------------


def _kind_paths(data_home: Path, kind: DbKind) -> tuple[Path, Path]:
    """Where storage keeps a database of `kind` and its migration copies (spec 02 section 2)."""
    if kind == "corpus":
        return _paths(data_home)
    data_home.mkdir(parents=True, exist_ok=True)
    return data_home / "registry.db", data_home / "backups"


def _kind_at_v1(tmp_path: Path, data_home: Path, kind: DbKind) -> tuple[Path, Path]:
    path, backups = _kind_paths(data_home, kind)
    Migrator(kind, scripts(tmp_path, "migrations_basic", "0001")).open_for_write(
        path, snapshot(data_home), backup_dir=backups
    ).close()
    return path, backups


def _integrity(path: Path) -> str:
    return str(_rows(path, "PRAGMA integrity_check")[0][0])


@pytest.mark.parametrize("kind", ["corpus", "registry"])
@pytest.mark.parametrize("leftover", ["partial", "random"])
def test_leftover_partial_backup_is_replaced__STO_253(
    tmp_path: Path, data_home: Path, kind: DbKind, leftover: str
) -> None:
    """R1-F2: a killed copy leaves `<final>.tmp`; the next write-open removes it and migrates."""
    path, backups = _kind_at_v1(tmp_path, data_home, kind)
    backups.mkdir(parents=True, exist_ok=True)
    temp = backups / f"{path.name}.v1.bak.tmp"
    raw = path.read_bytes()
    temp.write_bytes(
        raw[: len(raw) // 2] + b"\x00" * 100 if leftover == "partial" else os.urandom(9000)
    )
    migrator = Migrator(kind, scripts(tmp_path, "migrations_basic"))
    migrator.open_for_write(path, snapshot(data_home), backup_dir=backups).close()
    assert [m.version for m in migrator.applied] == [2, 3]
    assert _version(path) == 3
    final = backups / f"{path.name}.v1.bak"
    assert _version(final) == 1 and _integrity(final) == "ok"
    assert not temp.exists()


def _fail_copy(monkeypatch: pytest.MonkeyPatch, exc: BaseException) -> None:
    def copy(_source: sqlite3.Connection, _target: sqlite3.Connection) -> None:
        raise exc

    monkeypatch.setattr(migrate, "_copy_database", copy)


@pytest.mark.parametrize("kind", ["corpus", "registry"])
def test_backup_copy_errors_name_the_backup__STO_253(
    tmp_path: Path, data_home: Path, monkeypatch: pytest.MonkeyPatch, kind: DbKind
) -> None:
    """R1-F2: a copy error is `STO_MIGRATION_NO_SPACE` on a full disk, else
    `STO_MIGRATION_FAILED` naming the backup file, never `STO_DB_CORRUPT` for a healthy source.
    The source is unchanged and no partial copy is kept."""
    path, backups = _kind_at_v1(tmp_path, data_home, kind)
    folder = scripts(tmp_path, "migrations_basic")
    cfg = snapshot(data_home)
    before = path.read_bytes()
    cases: list[tuple[BaseException, str]] = [
        (sqlite3.OperationalError("database or disk is full"), "STO_MIGRATION_NO_SPACE"),
        (OSError(errno.ENOSPC, "No space left on device"), "STO_MIGRATION_NO_SPACE"),
        # SQLite's message for a bad target is the one it gives for a bad source.
        (sqlite3.DatabaseError("file is not a database"), "STO_MIGRATION_FAILED"),
        (sqlite3.OperationalError("disk I/O error"), "STO_MIGRATION_FAILED"),
    ]
    for exc, code in cases:
        _fail_copy(monkeypatch, exc)
        with pytest.raises(RagError) as info:
            Migrator(kind, folder).open_for_write(path, cfg, backup_dir=backups)
        assert info.value.code == code, exc
        if code == "STO_MIGRATION_FAILED":
            assert f"{path.name}.v1.bak" in info.value.message
            assert info.value.retryable is False
        else:
            assert info.value.retryable is True
        assert path.read_bytes() == before and _version(path) == 1
        assert sorted(p.name for p in backups.iterdir()) == []
        monkeypatch.undo()
    # With the fault gone the same database migrates.
    Migrator(kind, folder).open_for_write(path, cfg, backup_dir=backups).close()
    assert _version(path) == 3


def test_backup_copy_error_on_corrupt_source_is_db_corrupt__STO_253(
    tmp_path: Path, data_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R1-F2: only when `quick_check` of the source then fails is the error `STO_DB_CORRUPT`."""
    path, backups = _at_version(tmp_path, data_home, "migrations_basic", "0001")
    raw = sqlite3.connect(path)
    raw.executemany("INSERT INTO t (body) VALUES (?)", [("x" * 300,) for _ in range(400)])
    raw.commit()
    raw.close()
    data = bytearray(path.read_bytes())
    page = 4096
    assert len(data) > 8 * page
    data[3 * page : len(data) - page] = b"\xa5" * (len(data) - 4 * page)  # pages 4 onward
    path.write_bytes(bytes(data))
    _fail_copy(monkeypatch, sqlite3.DatabaseError("database disk image is malformed"))
    with pytest.raises(RagError) as info:
        Migrator("corpus", scripts(tmp_path, "migrations_basic")).open_for_write(
            path, snapshot(data_home), backup_dir=backups
        )
    assert info.value.code == "STO_DB_CORRUPT"
    assert path.read_bytes() == bytes(data)


def test_leftover_temp_that_cannot_be_removed__STO_253(
    tmp_path: Path,
    data_home: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """R1-F2: removal follows the file retry rule (STO-140); a leftover temporary file that
    still cannot be removed is `STO_MIGRATION_FAILED` naming it, and the source is unchanged."""
    path, backups = _at_version(tmp_path, data_home, "migrations_basic", "0001")
    backups.mkdir(parents=True, exist_ok=True)
    temp = backups / "corpus.db.v1.bak.tmp"
    temp.write_bytes(b"partial")
    before = path.read_bytes()
    folder = scripts(tmp_path, "migrations_basic")
    cfg = snapshot(data_home)
    real_unlink = migrate._unlink
    calls: list[str] = []
    sleeps: list[float] = []
    monkeypatch.setattr(migrate, "_sleep", sleeps.append)

    def held(target: object) -> None:
        if Path(str(target)).name == temp.name:
            calls.append(temp.name)
            raise PermissionError(13, "The process cannot access the file")
        real_unlink(target)  # type: ignore[arg-type]

    monkeypatch.setattr(migrate, "_unlink", held)
    caplog.set_level(logging.WARNING, logger="retrellysrag.storage.migrate")
    with pytest.raises(RagError) as info:
        Migrator("corpus", folder).open_for_write(path, cfg, backup_dir=backups)
    assert info.value.code == "STO_MIGRATION_FAILED"
    assert "corpus.db.v1.bak.tmp" in info.value.message
    assert len(calls) == 6 and len(sleeps) == 5  # one try and 5 retries [CAL]
    assert all(0.05 <= s <= 0.2 for s in sleeps)
    assert any(r.levelno == logging.WARNING for r in caplog.records)
    assert path.read_bytes() == before and _version(path) == 1
    assert temp.exists()
    # A sharing error that clears within the retries does not stop the migration.
    calls.clear()

    def flaky(target: object) -> None:
        if Path(str(target)).name == temp.name and len(calls) < 2:
            calls.append(temp.name)
            raise PermissionError(13, "The process cannot access the file")
        real_unlink(target)  # type: ignore[arg-type]

    monkeypatch.setattr(migrate, "_unlink", flaky)
    Migrator("corpus", folder).open_for_write(path, cfg, backup_dir=backups).close()
    assert _version(path) == 3 and not temp.exists()


def _fk_db(tmp_path: Path, data_home: Path, fixture: str) -> tuple[Path, Path, Path]:
    """A corpus database at version 1 of `fixture`, with parents 1 and 2 and their children."""
    path, backups = _at_version(tmp_path, data_home, fixture, "0001")
    raw = sqlite3.connect(path)
    raw.execute("PRAGMA foreign_keys = ON")
    raw.executemany("INSERT INTO parent (id, state) VALUES (?, ?)", [(1, "a"), (2, "b")])
    raw.executemany(
        "INSERT INTO child (id, parent_id, note) VALUES (?, ?, ?)",
        [(10, 1, "one"), (20, 2, "two"), (21, 2, "two bis")],
    )
    raw.commit()
    raw.close()
    return path, backups, scripts(tmp_path, fixture)


def test_foreign_keys_off_rebuild_keeps_children__STO_251__STO_253(
    tmp_path: Path, data_home: Path
) -> None:
    """R1-F9, STO-257: a script declaring `-- foreign_keys: off` rebuilds a referenced table;
    the child rows are kept, the check passes and foreign keys are on again afterwards."""
    path, backups, folder = _fk_db(tmp_path, data_home, "migrations_fk_rebuild")
    migrator = Migrator("corpus", folder)
    assert [m.foreign_keys_off for m in migrator.known()] == [False, True]
    conn = migrator.open_for_write(path, snapshot(data_home), backup_dir=backups)
    try:
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 2
        assert conn.execute("SELECT id, parent_id, note FROM child ORDER BY id").fetchall() == [
            (10, 1, "one"),
            (20, 2, "two"),
            (21, 2, "two bis"),
        ]
        conn.execute("INSERT INTO parent (id, state) VALUES (3, 'c')")  # the widened CHECK
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        # The foreign key still binds the rebuilt table.
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO child (id, parent_id) VALUES (99, 42)")
    finally:
        conn.close()


def test_foreign_keys_on_by_default_refuses_rebuild__STO_251(
    tmp_path: Path, data_home: Path
) -> None:
    """Without the header the same rebuild runs with foreign keys on and fails (R1-F9 probe)."""
    path, backups, folder = _fk_db(tmp_path, data_home, "migrations_fk_rebuild")
    script = folder / "0002_widen_parent.sql"
    script.write_text(
        script.read_text(encoding="utf-8").replace("-- foreign_keys: off\n", ""),
        encoding="utf-8",
    )
    assert [m.foreign_keys_off for m in Migrator("corpus", folder).known()] == [False, False]
    with pytest.raises(RagError) as info:
        Migrator("corpus", folder).open_for_write(path, snapshot(data_home), backup_dir=backups)
    assert info.value.code == "STO_MIGRATION_FAILED"
    assert _version(path) == 1


def test_foreign_keys_off_dangling_reference_refused__STO_253(
    tmp_path: Path, data_home: Path
) -> None:
    """R1-F9: `PRAGMA foreign_key_check` before `COMMIT` refuses a dangling reference; the
    script rolls back, naming the first violation, and the database stays at version 1."""
    path, backups, folder = _fk_db(tmp_path, data_home, "migrations_fk_dangling")
    with pytest.raises(RagError) as info:
        Migrator("corpus", folder).open_for_write(path, snapshot(data_home), backup_dir=backups)
    err = info.value
    assert err.code == "STO_MIGRATION_FAILED" and err.retryable is False
    assert "0002_drop_parent_rows.sql" in err.message
    assert "child" in err.message and "parent" in err.message
    violation = (err.detail or {})["violation"]
    assert violation == {"table": "child", "rowid": 20, "parent": "parent"}
    assert _version(path) == 1
    assert _rows(path, "SELECT id FROM parent ORDER BY id") == [(1,), (2,)]
    assert _rows(path, "SELECT count(*) FROM child") == [(3,)]
    assert _rows(path, "SELECT name FROM sqlite_master WHERE name = 'parent_new'") == []
    # A later write-open runs with foreign keys on: the connection does not keep them off.
    conn = Migrator("corpus", scripts(tmp_path, "migrations_fk_dangling", "0001")).open_for_write(
        path, snapshot(data_home), backup_dir=backups
    )
    try:
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    finally:
        conn.close()


def test_foreign_keys_back_on_after_failed_script__STO_253(
    tmp_path: Path, data_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The runner turns foreign keys on again on the same connection after a rollback."""
    path, backups, folder = _fk_db(tmp_path, data_home, "migrations_fk_dangling")
    seen: list[int] = []
    real_close = migrate._close_after_failure

    def watch(conn: sqlite3.Connection) -> None:
        seen.append(int(conn.execute("PRAGMA foreign_keys").fetchone()[0]))
        real_close(conn)

    monkeypatch.setattr(migrate, "_close_after_failure", watch)
    with pytest.raises(RagError):
        Migrator("corpus", folder).open_for_write(path, snapshot(data_home), backup_dir=backups)
    assert seen == [1]


def test_migration_logs_counts_and_space_factor_pinned__STO_253(
    tmp_path: Path,
    data_home: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """R3-F8: free space of exactly 1.2 times the size passes, 1.19 times is
    `STO_MIGRATION_NO_SPACE`; a migration logs its counts at info, with no path."""
    path, backups = _at_version(tmp_path, data_home, "migrations_basic", "0001")
    assert not Path(str(path) + "-wal").exists()
    size = path.stat().st_size
    folder = scripts(tmp_path, "migrations_basic")
    cfg = snapshot(data_home)
    monkeypatch.setattr(migrate, "free_bytes", lambda _d: math.ceil(size * 1.19))
    with pytest.raises(RagError) as info:
        Migrator("corpus", folder).open_for_write(path, cfg, backup_dir=backups)
    assert info.value.code == "STO_MIGRATION_NO_SPACE"
    monkeypatch.setattr(migrate, "free_bytes", lambda _d: math.ceil(size * 1.2))
    caplog.set_level(logging.INFO, logger="retrellysrag.storage.migrate")
    Migrator("corpus", folder).open_for_write(path, cfg, backup_dir=backups).close()
    assert _version(path) == 3
    infos = [r for r in caplog.records if r.levelno == logging.INFO]
    assert len(infos) == 1
    text = infos[0].getMessage()
    assert "from version 1 to 3" in text and "(2 scripts)" in text
    for part in (str(data_home), str(path), path.name, "c é1"):
        assert part not in text
