"""The registry: corpus creation, registration, deletion, rediscovery, read-only (Task 14)."""

from __future__ import annotations

import json
import logging
import os
import shutil
import sqlite3
import sys
import time
from pathlib import Path

import pytest

from retrellysrag.model.errors import RagError
from retrellysrag.model.ids import ID_PATTERNS
from retrellysrag.model.records import CorpusRecord
from retrellysrag.storage import migrate, paths
from retrellysrag.storage import registry as registry_module
from retrellysrag.storage import sqlite as sqlite_module
from retrellysrag.storage.registry import SqliteRegistry, check_body_json
from tests.support.db_fixtures import config_service
from tests.support.store_fixtures import make_registry, read_only_file, settings_for, tree_digest


def _rows(db: Path, sql: str, params: tuple[object, ...] = ()) -> list[tuple]:
    conn = sqlite3.connect(db)
    try:
        return conn.execute(sql, params).fetchall()
    finally:
        conn.close()


def _code(exc_info: pytest.ExceptionInfo[RagError]) -> str:
    return exc_info.value.code


def _copy_corpus(record: CorpusRecord, target: Path) -> Path:
    shutil.copytree(record.path, target)
    return target


def test_create_and_delete_corpus__STO_017(
    data_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dirs: list[Path] = []
    files: list[Path] = []
    real_dir, real_file = paths.private_dir, migrate.private_file

    def spy_dir(path: Path) -> Path:
        dirs.append(Path(path))
        return real_dir(path)

    def spy_file(path: Path) -> Path:
        files.append(Path(path))
        return real_file(path)

    monkeypatch.setattr(paths, "private_dir", spy_dir)
    monkeypatch.setattr(migrate, "private_file", spy_file)
    monkeypatch.setattr(sqlite_module, "private_file", spy_file)

    reg, _ = make_registry(data_home)
    record = reg.create_corpus("alpha")
    assert record.corpus_id == "alpha"
    assert record.location_kind == "home" and record.state == "active"
    assert ID_PATTERNS["corpus_uid"].fullmatch(record.corpus_uid)
    assert record.path == data_home / "corpora" / "alpha"
    assert record.path in dirs and data_home in dirs
    assert record.path / "corpus.db" in files
    meta = dict(_rows(record.path / "corpus.db", "SELECT key, value FROM corpus_meta"))
    assert meta["corpus_uid"] == record.corpus_uid and meta["corpus_id"] == "alpha"
    highest = max(m.version for m in migrate.Migrator("corpus").known())
    assert "created_at" in meta and meta["schema_version"] == str(highest)

    # A failure before the row is written leaves a directory, never a row without one.
    def boom(self: SqliteRegistry, *args: object, **kwargs: object) -> None:
        raise RuntimeError("injected")

    with monkeypatch.context() as patch:
        patch.setattr(SqliteRegistry, "_insert_corpus_row", boom)
        with pytest.raises(RuntimeError):
            reg.create_corpus("beta")
    assert (data_home / "corpora" / "beta" / "corpus.db").exists()
    assert [r.corpus_id for r in reg.list_corpora()] == ["alpha"]

    # Deletion: state `deleting` while the directory goes, then row and lease row together.
    conn = sqlite3.connect(data_home / "registry.db")
    conn.execute(
        "INSERT INTO worker_leases (corpus_uid, generation) VALUES (?, 3)", (record.corpus_uid,)
    )
    conn.commit()
    conn.close()
    seen: list[str] = []
    real_rmtree = registry_module._rmtree

    def watching(path: Path, *args: object, **kwargs: object) -> None:
        seen.append(reg.get_corpus(record.corpus_uid).state)
        real_rmtree(path, *args, **kwargs)

    monkeypatch.setattr(registry_module, "_rmtree", watching)
    report = reg.delete_corpus(record.corpus_uid)
    assert seen == ["deleting"]
    assert report.corpus_uid == record.corpus_uid and report.bytes_freed > 0
    assert not record.path.exists()
    assert reg.list_corpora() == []
    assert _rows(data_home / "registry.db", "SELECT count(*) FROM worker_leases") == [(0,)]


def test_delete_retries_a_locked_file__STO_017(
    data_home: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    reg, _ = make_registry(data_home)
    record = reg.create_corpus("alpha")
    real_rmtree = registry_module._rmtree
    calls = {"n": 0}

    def flaky(path: Path, *args: object, **kwargs: object) -> None:
        calls["n"] += 1
        if calls["n"] <= 2:
            raise PermissionError("locked")
        real_rmtree(path, *args, **kwargs)

    monkeypatch.setattr(registry_module, "_rmtree", flaky)
    monkeypatch.setattr(registry_module, "_sleep", lambda s: None)
    with caplog.at_level(logging.WARNING):
        reg.delete_corpus(record.corpus_uid)
    assert calls["n"] == 3 and not record.path.exists()
    assert str(record.path) not in caplog.text

    # A directory that never goes leaves the row in `deleting`.
    other = reg.create_corpus("gamma")

    def stuck(path: Path, *args: object, **kwargs: object) -> None:
        raise PermissionError("locked")

    monkeypatch.setattr(registry_module, "_rmtree", stuck)
    with pytest.raises(PermissionError):
        reg.delete_corpus(other.corpus_uid)
    assert reg.get_corpus("gamma").state == "deleting"


BAD_IDS = ["", "A", "-a", "a_b", "a" * 49, "all", "default", "none", "é"]


def test_corpus_id_form_and_reserved_words__STO_017(data_home: Path) -> None:
    """A refused id never touches the database, so one registry serves every case."""
    reg, _ = make_registry(data_home)
    for bad in BAD_IDS:
        with pytest.raises(RagError) as exc_info:
            reg.create_corpus(bad)
        assert _code(exc_info) == "COR_ID_INVALID", bad
    assert not (data_home / "corpora").exists() or not any((data_home / "corpora").iterdir())
    assert reg.list_corpora() == []


def test_register_external_corpus__STO_015(data_home: Path, tmp_path: Path) -> None:
    other_home = tmp_path / "other home é"
    reg_a, _ = make_registry(other_home)
    source = reg_a.create_corpus("alpha")
    external = _copy_corpus(source, tmp_path / "external corpus é")
    reg, _ = make_registry(data_home)

    before = tree_digest(external)
    record = reg.register(external)
    assert record.location_kind == "external" and record.corpus_id == "alpha"
    assert record.corpus_uid == source.corpus_uid and record.path == external
    assert tree_digest(external) == before
    assert sorted(p.name for p in external.iterdir()) == sorted(
        p.name for p in source.path.iterdir()
    )

    # No text column of the corpus database holds an absolute path.
    db = sqlite3.connect(external / "corpus.db")
    try:
        tables = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        for table in tables:
            for row in db.execute(f"SELECT * FROM {table}"):  # noqa: S608
                for value in row:
                    if isinstance(value, str):
                        assert str(external) not in value
                        assert str(source.path) not in value
    finally:
        db.close()

    with pytest.raises(RagError) as exc_info:
        reg.register(external, as_id="elsewhere")
    assert _code(exc_info) == "STO_CORPUS_DUPLICATE_UID"


def test_register_taken_id_needs_as_id__STO_015(data_home: Path, tmp_path: Path) -> None:
    reg_a, _ = make_registry(tmp_path / "home a é")
    external = _copy_corpus(reg_a.create_corpus("alpha"), tmp_path / "ext é")
    reg, _ = make_registry(data_home)
    reg.create_corpus("alpha")  # another corpus, another uid

    with pytest.raises(RagError) as exc_info:
        reg.register(external)
    assert _code(exc_info) == "COR_ID_EXISTS"
    with pytest.raises(RagError) as exc_info:
        reg.register(external, as_id="alpha")
    assert _code(exc_info) == "COR_ID_EXISTS"
    with pytest.raises(RagError) as exc_info:
        reg.register(external, as_id="Bad Id")
    assert _code(exc_info) == "COR_ID_INVALID"

    before = tree_digest(external)
    record = reg.register(external, as_id="alpha-two")
    assert record.corpus_id == "alpha-two"
    assert tree_digest(external) == before
    meta = dict(_rows(external / "corpus.db", "SELECT key, value FROM corpus_meta"))
    assert meta["corpus_id"] == "alpha"  # the as_id lives in the registry row only


def test_register_refuses_a_directory_that_is_not_a_corpus__STO_015(
    data_home: Path, tmp_path: Path
) -> None:
    reg, _ = make_registry(data_home)
    empty = tmp_path / "empty dir"
    empty.mkdir()
    with pytest.raises(RagError) as exc_info:
        reg.register(empty)
    assert _code(exc_info) == "STO_NOT_OUR_DB"
    assert list(empty.iterdir()) == []
    foreign = tmp_path / "foreign dir"
    foreign.mkdir()
    conn = sqlite3.connect(foreign / "corpus.db")
    conn.execute("CREATE TABLE t (a)")
    conn.commit()
    conn.close()
    with pytest.raises(RagError) as exc_info:
        reg.register(foreign)
    assert _code(exc_info) == "STO_NOT_OUR_DB"


def test_missing_path_marks_missing__STO_016(data_home: Path, tmp_path: Path) -> None:
    reg_a, _ = make_registry(tmp_path / "home a é")
    external = _copy_corpus(reg_a.create_corpus("alpha"), tmp_path / "odd name é")
    reg, _ = make_registry(data_home)
    record = reg.register(external, as_id="renamed")
    # The directory name differs from the id: the row's path is authoritative.
    assert reg.corpus_dir(record.corpus_uid) == external
    assert reg.get_corpus("renamed").state == "active"
    assert reg.pending_notices() == []

    moved = tmp_path / "moved away"
    external.rename(moved)
    found = reg.get_corpus("renamed")
    assert found.state == "missing"
    notices = reg.pending_notices()
    assert [n.code for n in notices] == ["STO_CORPUS_PATH_MISSING"]
    assert notices[0].corpus == "renamed"
    assert [r.corpus_id for r in reg.list_corpora()] == ["renamed"]  # never removed
    assert reg.pending_notices() == []  # drained

    moved.rename(external)  # restoring the directory makes it usable again
    assert reg.get_corpus("renamed").state == "active"


def test_registry_write_bound_and_json_check__STO_030(
    data_home: Path, caplog: pytest.LogCaptureFixture
) -> None:
    reg, _ = make_registry(data_home)
    with caplog.at_level(logging.WARNING):
        with reg._write("slow_statement_name"):
            time.sleep(0.15)
    assert "slow_statement_name" in caplog.text
    caplog.clear()
    with caplog.at_level(logging.WARNING):
        with reg._write("quick_statement_name"):
            pass
    assert "quick_statement_name" not in caplog.text

    assert check_body_json('{"a": 1}') == '{"a": 1}'
    with pytest.raises(ValueError):
        check_body_json("{not json")
    # A parameter object that is not JSON is refused before any write.
    with pytest.raises(ValueError):
        reg.record_pending_approval(
            kind="consent", tool="t", parameters={"x": {1, 2}}, summary="s", requested_by="cli"
        )
    assert _rows(data_home / "registry.db", "SELECT count(*) FROM pending_approvals") == [(0,)]


def test_rediscover_corpora__STO_033(data_home: Path, tmp_path: Path) -> None:
    reg, _ = make_registry(data_home)
    one = reg.create_corpus("one")
    two = reg.create_corpus("two")
    external = _copy_corpus(
        make_registry(tmp_path / "ext home é")[0].create_corpus("ext"), tmp_path / "ext é"
    )
    reg.register(external)
    # A registered external corpus whose directory has gone is reported lost.
    shutil.rmtree(external)

    for suffix in ("", "-wal", "-shm"):
        (data_home / f"registry.db{suffix}").unlink(missing_ok=True)
    reg2, _ = make_registry(data_home)
    assert reg2.list_corpora() == []
    report = reg2.rediscover_corpora()
    assert sorted(report.registered) == ["one", "two"]
    assert report.duplicate_uid == () and report.id_clash == ()
    got = {r.corpus_id: r for r in reg2.list_corpora()}
    assert got["one"].corpus_uid == one.corpus_uid and got["one"].location_kind == "home"
    assert got["two"].corpus_uid == two.corpus_uid

    # A second run finds nothing new: both are already registered at their paths.
    again = reg2.rediscover_corpora()
    assert again.registered == () and again.duplicate_uid == () and again.id_clash == ()


def test_rediscover_lists_lost_external__STO_033(data_home: Path, tmp_path: Path) -> None:
    reg, _ = make_registry(data_home)
    external = _copy_corpus(
        make_registry(tmp_path / "ext home é")[0].create_corpus("ext"), tmp_path / "ext é"
    )
    record = reg.register(external)
    shutil.rmtree(external)
    report = reg.rediscover_corpora()
    assert report.lost_external == (str(external),)
    assert reg.get_corpus(record.corpus_uid).state == "missing"
    assert [r.corpus_id for r in reg.list_corpora()] == ["ext"]


def test_rediscover_duplicate_uid_and_id_clash__STO_033(data_home: Path, tmp_path: Path) -> None:
    reg, _ = make_registry(data_home)
    one = reg.create_corpus("one")
    # A copy of a registered corpus under another name: same uid.
    _copy_corpus(one, data_home / "corpora" / "one-copy")
    # A different corpus whose id is taken: build it elsewhere, then place it under `corpora/`.
    clash_source = make_registry(tmp_path / "clash home é")[0].create_corpus("one")
    _copy_corpus(clash_source, data_home / "corpora" / "one-clash")
    # A directory that is not a corpus is ignored.
    (data_home / "corpora" / "stray").mkdir()
    report = reg.rediscover_corpora()
    assert report.duplicate_uid == ("one-copy",)
    assert report.id_clash == ("one-clash",)
    assert report.registered == ()
    assert [r.corpus_id for r in reg.list_corpora()] == ["one"]


@pytest.mark.skipif(
    sys.platform != "win32" and hasattr(os, "geteuid") and os.geteuid() == 0,
    reason="root ignores file modes",
)
def test_readonly_registry__STO_034(data_home: Path) -> None:
    reg, _ = make_registry(data_home)
    record = reg.create_corpus("alpha")
    db = data_home / "registry.db"
    with read_only_file(db):
        ro, _ = make_registry(data_home)
        assert ro.readonly() is True
        assert [r.corpus_id for r in ro.list_corpora()] == ["alpha"]
        assert ro.get_corpus("alpha").corpus_uid == record.corpus_uid
        with pytest.raises(RagError) as exc_info:
            ro.create_corpus("beta")
        assert _code(exc_info) == "STO_REGISTRY_READONLY"
        assert not (data_home / "corpora" / "beta").exists()
        with pytest.raises(RagError) as exc_info:
            ro.record_pending_approval(
                kind="consent", tool="t", parameters={}, summary="s", requested_by="cli"
            )
        assert _code(exc_info) == "STO_REGISTRY_READONLY"
        with pytest.raises(RagError) as exc_info:
            ro.set_state(record.corpus_uid, "missing")
        assert _code(exc_info) == "STO_REGISTRY_READONLY"
    assert make_registry(data_home)[0].readonly() is False


def test_record_pending_approval_inserts_a_row__D_102(data_home: Path) -> None:
    reg, _ = make_registry(data_home)
    approval = reg.record_pending_approval(
        kind="tool_call",
        tool="corpus_delete",
        parameters={"corpus": "é", "n": 1},
        summary="Delete the corpus",
        requested_by="agent",
    )
    assert ID_PATTERNS["approval_id"].fullmatch(approval)
    (row,) = _rows(
        data_home / "registry.db",
        "SELECT approval_id, kind, tool, parameters_json, summary, state, requested_by,"
        " requested_at, decided_at FROM pending_approvals",
    )
    assert row[0] == approval and row[1] == "tool_call" and row[2] == "corpus_delete"
    assert json.loads(row[3]) == {"corpus": "é", "n": 1}
    assert row[5] == "pending" and row[6] == "agent" and row[8] is None
    assert row[7].endswith("Z")


def test_create_corpus_refuses_a_corpus_directory_in_a_synced_folder__STO_234(
    data_home: Path, tmp_path: Path
) -> None:
    """A new corpus directory is checked at creation (STO-013): when `corpora` resolves into a
    synced folder, `create_corpus` refuses, though the data home itself passed its check."""
    reg, _ = make_registry(data_home)
    synced = tmp_path / "Dropbox" / "corpora"
    synced.mkdir(parents=True)
    corpora = data_home / "corpora"
    if corpora.exists():
        corpora.rmdir()
    try:
        corpora.symlink_to(synced, target_is_directory=True)
    except OSError:
        pytest.skip("creating a directory symbolic link needs a privilege this account lacks")
    with pytest.raises(RagError) as refused:
        reg.create_corpus("alpha")
    assert refused.value.code == "STO_PATH_SYNCED"
    assert reg.list_corpora() == []


def test_registry_refuses_a_synced_or_network_path__STO_234(
    data_home: Path, tmp_path: Path
) -> None:
    """The data home at open and an external corpus at registration are checked (STO-013):
    a synced folder is refused unless `data.allow_unsafe_paths` says otherwise, and nothing is
    created in a refused folder."""
    synced = tmp_path / "Dropbox" / "home"
    cfg = config_service(synced)
    with pytest.raises(RagError) as refused:
        SqliteRegistry(settings_for(synced), cfg)
    assert refused.value.code == "STO_PATH_SYNCED"
    assert not (synced / "registry.db").exists()
    allowed, _ = make_registry(synced, data__allow_unsafe_paths=True)
    assert allowed.list_corpora() == []

    reg, _ = make_registry(data_home)
    record = reg.create_corpus("alpha")
    external = _copy_corpus(record, tmp_path / "OneDrive" / "ext é")
    with pytest.raises(RagError) as register_refused:
        reg.register(external)
    assert register_refused.value.code == "STO_PATH_SYNCED"
    assert reg.list_corpora() == [record]
    assert make_registry(tmp_path / "home two", data__allow_unsafe_paths=True)[0].register(external)
