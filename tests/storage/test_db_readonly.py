"""`STO_DB_READONLY`: a write that SQLite refuses as read-only (STO-288, STO-289, STO-287).

The read-only `-wal` and `-shm` files that opening a read-only `registry.db` leaves behind were
found in M1 Task 23: once the main file is writable again, registry writes failed with a raw
`sqlite3.OperationalError`. Modes differ by platform (POSIX mode bits, the read-only attribute
on Windows), so every test makes its files read-only through `os.chmod` and clears them the
same way; none is skipped on a platform (a root user ignores modes, which the one test that
depends on a refusal by the operating system says).
"""

from __future__ import annotations

import logging
import os
import re
import sqlite3
import stat
import sys
from pathlib import Path

import pytest

from retrellysrag.model.errors import RagError
from retrellysrag.storage import sqlite as sqlite_module
from retrellysrag.storage.corpus import SqliteCorpusStore
from retrellysrag.storage.sqlite import translate
from tests.support.store_fixtures import make_registry, read_only_file

_ROOT = sys.platform != "win32" and hasattr(os, "geteuid") and os.geteuid() == 0
_PATHLIKE = re.compile(r"[/\\~]|\b[A-Za-z]:")


def _readonly_error(code: int = 8) -> sqlite3.OperationalError:
    exc = sqlite3.OperationalError("attempt to write a readonly database")
    exc.sqlite_errorcode = code  # type: ignore[attr-defined]
    return exc


def _mode_of(path: Path) -> int:
    return path.stat().st_mode


def _make_writable(path: Path) -> None:
    os.chmod(path, _mode_of(path) | stat.S_IWRITE | stat.S_IREAD)


def _make_read_only(path: Path) -> None:
    os.chmod(path, stat.S_IREAD)


def _siblings(db: Path) -> list[Path]:
    return [db.with_name(db.name + suffix) for suffix in ("-wal", "-shm")]


# --- the catalogue and the translation ---------------------------------------------------------


@pytest.mark.parametrize("code", [8, 8 | (2 << 8), 8 | (5 << 8), 8 | (6 << 8)], ids=str)
def test_every_sqlite_readonly_code_translates__STO_288(code: int) -> None:
    err = translate(_readonly_error(code))
    assert err is not None
    assert (err.code, err.retryable) == ("STO_DB_READONLY", False)
    assert not _PATHLIKE.search(err.message)
    # With no path to look at, the message still says what happened.
    assert "a database file" in err.message


def test_readonly_text_without_a_code_translates__STO_288() -> None:
    """Older drivers carry no `sqlite_errorcode`: the message decides, as for the other codes."""
    err = translate(sqlite3.OperationalError("attempt to write a readonly database"))
    assert err is not None and err.code == "STO_DB_READONLY"


def _db_with_siblings(tmp_path: Path, name: str = "registry.db") -> Path:
    db = tmp_path / name
    db.write_bytes(b"")
    for side in _siblings(db):
        side.write_bytes(b"")
    return db


def _named(message: str) -> str:
    """The file the message names: what stands between `The write to` and `was refused`."""
    found = re.fullmatch(r"The write to (.+) was refused as read-only and rolled back\.", message)
    assert found, message
    return found.group(1)


def _label(db: Path, corpus_id: str | None = None) -> str:
    err = translate(_readonly_error(), path=db, corpus_id=corpus_id)
    assert err is not None and err.code == "STO_DB_READONLY"
    assert not _PATHLIKE.search(err.message), err.message
    assert str(db.parent) not in err.message
    return err.message


@pytest.mark.skipif(_ROOT, reason="root ignores file modes")
@pytest.mark.parametrize(
    ("read_only", "named"),
    [
        (("",), "registry.db"),
        (("", "-wal", "-shm"), "registry.db"),  # the main file comes first
        (("-wal",), "registry.db-wal"),  # Task 23: only the siblings are read-only
        (("-shm",), "registry.db-shm"),
        (("-wal", "-shm"), "registry.db-wal"),  # the `-wal` comes before the `-shm`
    ],
    ids=["main", "all-three", "wal", "shm", "wal-and-shm"],
)
def test_message_names_the_first_unwritable_file__STO_288(
    tmp_path: Path, read_only: tuple[str, ...], named: str
) -> None:
    db = _db_with_siblings(tmp_path)
    targets = [db.with_name(db.name + suffix) for suffix in read_only]
    for target in targets:
        _make_read_only(target)
    try:
        message = _label(db)
    finally:
        for target in targets:
            _make_writable(target)
    assert _named(message) == named, message


def test_message_names_the_directory_when_every_file_can_be_written__STO_288(
    tmp_path: Path,
) -> None:
    """All three files writable or absent, the directory not: the directory is named (on a
    platform where a read-only directory stops the process, which `os.access` says)."""
    folder = tmp_path / "locked"
    folder.mkdir()
    db = folder / "registry.db"
    db.write_bytes(b"")  # `-wal` and `-shm` are absent
    os.chmod(folder, stat.S_IREAD | stat.S_IEXEC)
    try:
        directory_blocks = not os.access(folder, os.W_OK | os.X_OK)
        message = _label(db)
    finally:
        os.chmod(folder, stat.S_IRWXU)
    if directory_blocks:
        assert _named(message) == "directory locked", message
    else:  # the platform lets the process write there (Windows directories, root)
        assert _named(message) == "registry.db", message


def test_message_names_the_main_file_when_nothing_is_unwritable__STO_288(tmp_path: Path) -> None:
    db = _db_with_siblings(tmp_path)
    assert _named(_label(db)) == "registry.db"


def test_message_names_the_corpus_with_its_file__STO_288(tmp_path: Path) -> None:
    db = _db_with_siblings(tmp_path, "corpus.db")
    message = _label(db, corpus_id="alpha")
    assert _named(message) == "corpus.db of corpus alpha", message
    if not _ROOT:
        _make_read_only(db.with_name("corpus.db-wal"))
        try:
            message = _label(db, corpus_id="alpha")
        finally:
            _make_writable(db.with_name("corpus.db-wal"))
        assert _named(message) == "corpus.db-wal of corpus alpha", message


def test_readonly_is_logged_once_at_error__STO_289(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.WARNING, logger="retrellysrag.storage.sqlite")
    translate(_readonly_error())
    records = [r for r in caplog.records if "STO_DB_READONLY" in r.getMessage()]
    assert [r.levelno for r in records] == [logging.ERROR]


# --- a corpus write that SQLite refuses --------------------------------------------------------


def test_corpus_write_refused_as_readonly_raises_and_writes_nothing__STO_288(
    data_home: Path,
) -> None:
    registry, cfg = make_registry(data_home)
    record = registry.create_corpus("alpha")
    store = SqliteCorpusStore.open(record, "write", cfg)
    try:
        conn = store._connection()  # noqa: SLF001
        before = conn.execute("SELECT count(*) FROM sources").fetchone()[0]
        conn.execute("PRAGMA query_only = ON").fetchall()  # SQLite now refuses every write
        try:
            with pytest.raises(RagError) as exc_info:
                with store.write(name="refused") as txn:
                    txn.execute(
                        "INSERT INTO sources (source_id, canonical_uri, uri_kind, status,"
                        " first_seen_at) VALUES ('s1', 'u', 'file', 'active', 'now')"
                    )
        finally:
            conn.execute("PRAGMA query_only = OFF").fetchall()
        err = exc_info.value
        assert (err.code, err.retryable) == ("STO_DB_READONLY", False)
        assert "corpus.db" in err.message and "alpha" in err.message
        assert not _PATHLIKE.search(err.message), err.message
        assert str(data_home) not in err.message
        assert conn.execute("SELECT count(*) FROM sources").fetchone()[0] == before
        assert not conn.in_transaction
    finally:
        store.close()


# --- the registry after a read-only window (Task 23) ------------------------------------------


@pytest.mark.skipif(_ROOT, reason="root ignores file modes")
def test_registry_write_after_a_readonly_window_succeeds__STO_288__STO_034(
    data_home: Path,
) -> None:
    """The reproduction of Task 23: a read-only open leaves `-wal` and `-shm` read-only; once
    the main file is writable again a write must not fail with a raw SQLite error. Storage
    makes the siblings writable again, so the write succeeds."""
    registry, _ = make_registry(data_home)
    record = registry.create_corpus("alpha")
    db = data_home / "registry.db"
    with read_only_file(db):
        ro, _ = make_registry(data_home)
        assert ro.readonly()
        assert [r.corpus_id for r in ro.list_corpora()] == ["alpha"]
    # The window is over. Whatever the platform left behind, the registry takes a write now.
    again, _ = make_registry(data_home)
    assert not again.readonly()
    again.set_state(record.corpus_uid, "missing")
    conn = sqlite3.connect(db)
    try:
        assert conn.execute("SELECT state FROM corpora").fetchone() == ("missing",)
    finally:
        conn.close()


@pytest.mark.skipif(_ROOT, reason="root ignores file modes")
def test_sibling_that_cannot_be_made_writable_raises_db_readonly__STO_288(
    data_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """When storage cannot change a sibling's mode (another owner), the write either succeeds
    (the platform left nothing read-only) or fails with `STO_DB_READONLY` naming the sibling;
    never with a raw SQLite error."""
    registry, _ = make_registry(data_home)
    record = registry.create_corpus("alpha")
    db = data_home / "registry.db"
    with read_only_file(db):
        ro, _ = make_registry(data_home)
        ro.list_corpora()

    def refuse(path: object, mode: int, *args: object, **kwargs: object) -> None:
        raise PermissionError("not the owner")

    monkeypatch.setattr(sqlite_module, "_chmod", refuse)
    left = [s for s in _siblings(db) if s.exists() and not os.access(s, os.W_OK)]
    try:
        again, _ = make_registry(data_home)
        try:
            again.set_state(record.corpus_uid, "missing")
        except RagError as err:
            assert left, "a write failed although nothing was read-only"
            assert err.code == "STO_DB_READONLY"
            assert any(s.name in err.message for s in left), err.message
            assert not _PATHLIKE.search(err.message), err.message
            state = "active"  # nothing was written
        else:
            assert not left, "a write succeeded past a read-only sibling"
            state = "missing"
    finally:
        monkeypatch.undo()
        for side in _siblings(db):
            if side.exists():
                _make_writable(side)
    conn = sqlite3.connect(db)
    try:
        assert conn.execute("SELECT state FROM corpora").fetchone() == (state,)
    finally:
        conn.close()


def test_a_write_in_a_read_transaction_is_not_a_readonly_file__STO_051__STO_288(
    data_home: Path,
) -> None:
    """SQLite refuses a write inside a read transaction (the connection is `query_only`); that
    is the caller's mistake, not a read-only file, so it stays the raw error."""
    registry, cfg = make_registry(data_home)
    store = SqliteCorpusStore.open(registry.create_corpus("alpha"), "write", cfg)
    try:
        with pytest.raises(sqlite3.OperationalError):
            with store.read() as txn:
                txn.execute("DELETE FROM sources")
    finally:
        store.close()


# --- a registry in a read-only directory (R1-F6) ----------------------------------------------


@pytest.mark.skipif(_ROOT, reason="root ignores file modes")
def test_registry_in_a_readonly_directory_fails_at_start_with_its_code__STO_288__STO_034(
    data_home: Path,
) -> None:
    """R1-F6: `registry.db` is writable, its `-wal` and `-shm` are absent and the data home
    cannot be written, so SQLite cannot create them, and even the first read of the open is
    refused. The process fails at start with `STO_DB_READONLY` naming the directory, never a
    raw SQLite error. Where a read-only directory does not stop the process (Windows, which
    `os.access` says), the registry opens and takes a write."""
    registry, _ = make_registry(data_home)
    record = registry.create_corpus("alpha")
    db = data_home / "registry.db"
    assert [side for side in _siblings(db) if side.exists()] == []  # the last close removed them
    mode = data_home.stat().st_mode
    os.chmod(data_home, stat.S_IREAD | stat.S_IEXEC)
    try:
        blocks = not os.access(data_home, os.W_OK | os.X_OK)
        if blocks:
            with pytest.raises(RagError) as exc_info:
                make_registry(data_home)
            err = exc_info.value
            assert (err.code, err.retryable) == ("STO_DB_READONLY", False)
            assert _named(err.message) == f"directory {data_home.name}", err.message
            assert not _PATHLIKE.search(err.message), err.message
        else:
            again, _ = make_registry(data_home)
            again.set_state(record.corpus_uid, "missing")
    finally:
        os.chmod(data_home, mode | stat.S_IWRITE)
    # Writable again: the registry opens and answers.
    reopened, _ = make_registry(data_home)
    assert [r.corpus_id for r in reopened.list_corpora()] == ["alpha"]


# --- callers of `translate` outside the open and the transactions name their file -------------


def _query_only(store: SqliteCorpusStore) -> sqlite3.Connection:
    conn = store._connection()  # noqa: SLF001
    conn.execute("PRAGMA query_only = ON").fetchall()  # SQLite now refuses every write
    return conn


def test_maintenance_vacuum_refused_names_its_file__STO_288(data_home: Path) -> None:
    """`PRAGMA incremental_vacuum` refused by SQLite: `STO_DB_READONLY` naming `corpus.db` of
    its corpus, not "a database file"."""
    from retrellysrag.storage import maintenance

    registry, cfg = make_registry(data_home)
    store = SqliteCorpusStore.open(registry.create_corpus("alpha"), "write", cfg)
    try:
        conn = _query_only(store)
        try:
            with pytest.raises(RagError) as exc_info:
                maintenance._incremental_vacuum(store)  # noqa: SLF001
        finally:
            conn.execute("PRAGMA query_only = OFF").fetchall()
        assert exc_info.value.code == "STO_DB_READONLY"
        assert _named(exc_info.value.message) == "corpus.db of corpus alpha"
    finally:
        store.close()


def test_copy_refused_names_its_file__STO_288(data_home: Path, tmp_path: Path) -> None:
    """`VACUUM INTO` refused by SQLite: `STO_DB_READONLY` naming the copy's file."""
    from retrellysrag.storage.copy import CopyOptions, copy_consistent

    registry, cfg = make_registry(data_home)
    store = SqliteCorpusStore.open(registry.create_corpus("alpha"), "write", cfg)
    dest = tmp_path / "copies" / "alpha-copy.db"
    try:
        conn = _query_only(store)
        try:
            with pytest.raises(RagError) as exc_info:
                copy_consistent(store, dest, CopyOptions())
        finally:
            conn.execute("PRAGMA query_only = OFF").fetchall()
        assert exc_info.value.code == "STO_DB_READONLY"
        assert _named(exc_info.value.message) == "alpha-copy.db"
        assert not dest.exists()
    finally:
        store.close()


def test_originals_fence_read_refused_logs_its_file__STO_288__STO_289(
    data_home: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """`recover_moved` translates a raw error of its fence read with the storage rules; a
    read-only refusal is logged (STO-289) naming `corpus.db` of its corpus."""
    from retrellysrag.storage.originals import DirOriginalsStore
    from tests.support.maint_fixtures import Token

    registry, cfg = make_registry(data_home)
    record = registry.create_corpus("alpha")
    store = SqliteCorpusStore.open(record, "write", cfg)
    try:

        def refused(_lease: object) -> None:
            raise _readonly_error()

        monkeypatch.setattr(store, "fence_check", refused)
        caplog.set_level(logging.ERROR, logger="retrellysrag.storage")
        token = Token(record.corpus_uid, "holder", 1)
        assert DirOriginalsStore(store, record.path).recover_moved(token) == 0  # type: ignore[arg-type]
        messages = [r.getMessage() for r in caplog.records if "STO_DB_READONLY" in r.getMessage()]
        assert len(messages) == 1
        assert "corpus.db of corpus alpha" in messages[0], messages
        assert not _PATHLIKE.search(messages[0]), messages
    finally:
        store.close()


def test_migration_script_refused_raises_db_readonly__STO_288__STO_253(data_home: Path) -> None:
    """A migration script that SQLite refuses as read-only is `STO_DB_READONLY` naming the
    file, not `STO_MIGRATION_FAILED` (the script is not at fault); it is rolled back."""
    from retrellysrag.storage.migrate import Migrator

    registry, cfg = make_registry(data_home)
    record = registry.create_corpus("alpha")
    migrator = Migrator("corpus")
    script = migrator.known()[-1]
    conn = sqlite3.connect(record.path / "corpus.db", isolation_level=None)
    try:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        conn.execute("PRAGMA query_only = ON").fetchall()
        with pytest.raises(RagError) as exc_info:
            migrator._apply_script(conn, script)  # noqa: SLF001
        err = exc_info.value
        assert (err.code, err.retryable) == ("STO_DB_READONLY", False)
        assert _named(err.message) == "corpus.db of corpus alpha"
        assert not conn.in_transaction
        assert conn.execute("PRAGMA user_version").fetchone()[0] == version
    finally:
        conn.close()
