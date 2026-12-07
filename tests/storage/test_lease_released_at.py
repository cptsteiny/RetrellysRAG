"""A lease after a takeover from a stalled holder (M1 P1 plan Task 8; STO-342, SR-11).

Release writes `worker_leases.released_at`. At acquire step 4, a released row whose
`released_at` is older than `lapse_s` while `worker.lock` is still held goes to step 5, whose
transaction re-checks the row. Process tests use `heartbeat_s = 1`, `lapse_s = 3` and
`election_poll_s = 2` in the data home's `config.toml`. The children are
`tests.support.lease_holder`; every child's tree is resumed and stopped in the fixture's
`finally`. Timing assertions wait with `wait_for` and margins of seconds.
"""

from __future__ import annotations

import json
import re
import sqlite3
import subprocess
import time
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import psutil
import pytest

from retrellysrag.model.errors import RagError
from retrellysrag.model.ids import uuid7
from retrellysrag.model.timefmt import parse_utc_text, utc_now
from retrellysrag.storage import lease as lease_module
from retrellysrag.storage.corpus import set_lease_verifier
from retrellysrag.storage.jobs import LeaseToken
from retrellysrag.storage.lease import AcquireResult, WorkerLease
from retrellysrag.storage.migrate import Migrator
from retrellysrag.storage.oslock import lock_for
from retrellysrag.storage.registry import SqliteRegistry
from tests.support.db_fixtures import config_service
from tests.support.procs import read_line, resume_tree, send_line, stop, suspend_tree, wait_for
from tests.support.procs import run_py as start_child
from tests.support.schema_fixtures import m0_scripts
from tests.support.store_fixtures import make_registry, read_only_file, settings_for

LAPSE_S = 3.0
UTC_TEXT = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z")


class Child:
    """A `tests.support.lease_holder` process."""

    def __init__(self, env: Env) -> None:
        self.proc: subprocess.Popen[str] = start_child("lease_holder", str(env.data_home), env.uid)
        env.children.append(self)
        self.suspended = False
        assert read_line(self.proc) == "ready"

    def ask(self, command: str) -> dict:
        send_line(self.proc, command)
        return json.loads(read_line(self.proc))

    def suspend(self) -> None:
        suspend_tree(self.proc.pid)  # the whole tree: the venv launcher on Windows
        self.suspended = True

    def resume(self) -> None:
        if self.suspended:
            resume_tree(self.proc.pid)
            self.suspended = False

    def wait_until(self, command: str, field: str, value: object, timeout: float = 15.0) -> dict:
        deadline = time.monotonic() + timeout
        while True:
            answer = self.ask(command)
            if answer[field] == value or time.monotonic() > deadline:
                return answer
            time.sleep(0.2)


class Env:
    def __init__(self, data_home: Path) -> None:
        self.data_home = data_home
        self.registry, self.cfg = make_registry(
            data_home,
            data__worker__heartbeat_s=1,
            data__worker__lapse_s=int(LAPSE_S),
            data__worker__election_poll_s=2,
        )
        self.record = self.registry.create_corpus("alpha")
        self.uid = self.record.corpus_uid
        self.children: list[Child] = []
        self.held: list[tuple[WorkerLease, LeaseToken]] = []

    def lease(self) -> WorkerLease:
        return WorkerLease(self.registry, self.cfg, holder_kind="server")

    def child(self) -> Child:
        return Child(self)

    def keep(self, lease: WorkerLease, result: AcquireResult) -> LeaseToken:
        assert result.state == "acquired" and result.token is not None, result
        self.held.append((lease, result.token))
        return result.token

    def row(self) -> dict:
        conn = sqlite3.connect(self.data_home / "registry.db", timeout=30)
        conn.row_factory = sqlite3.Row
        try:
            found = conn.execute(
                "SELECT * FROM worker_leases WHERE corpus_uid = ?", (self.uid,)
            ).fetchone()
        finally:
            conn.close()
        assert found is not None
        return dict(found)

    def sql(self, sql: str, params: tuple = ()) -> None:
        conn = sqlite3.connect(self.data_home / "registry.db", timeout=30)
        try:
            conn.execute(sql, params)
            conn.commit()
        finally:
            conn.close()

    def fence(self) -> int:
        conn = sqlite3.connect(
            f"file:{(self.record.path / 'corpus.db').as_posix()}?mode=ro", uri=True, timeout=30
        )
        try:
            return int(
                conn.execute(
                    "SELECT CAST(value AS INTEGER) FROM corpus_meta WHERE key = 'lease_generation'"
                ).fetchone()[0]
            )
        finally:
            conn.close()

    def stalled_then_released(self) -> tuple[Child, dict]:
        """A acquires (generation 1, `worker.lock`) and is suspended; B takes over by step 5
        once A's heartbeat lapses (generation 2, no lock) and exits cleanly. Returns A and the
        released row."""
        a = self.child()
        assert a.ask("acquire")["generation"] == 1
        a.suspend()
        b = self.child()
        taken = b.ask("acquire_wait 25")
        assert (taken["state"], taken["generation"]) == ("acquired", 2)
        assert self.row()["holds_os_lock"] == 0
        assert b.ask("release")["ok"] is True
        stop(b.proc)  # B's process ends: a clean exit
        row = self.row()
        assert row["holder_id"] is None and row["generation"] == 2
        assert row["released_at"] is not None
        return a, row

    def close(self) -> None:
        for child in self.children:
            try:
                child.resume()
            except psutil.Error:
                pass
        for lease, token in self.held:
            try:
                lease.release(token)
            except Exception:  # noqa: BLE001
                pass
        for child in self.children:
            stop(child.proc)


@pytest.fixture
def env(data_home: Path) -> Iterator[Env]:
    e = Env(data_home)
    try:
        yield e
    finally:
        e.close()
        set_lease_verifier(None)


def _age_s(text: str) -> float:
    return (datetime.now(UTC) - parse_utc_text(text)).total_seconds()


# --- Release writes released_at --------------------------------------------------------------


@pytest.mark.process
def test_release_writes_released_at__STO_342(env: Env) -> None:
    lease = env.lease()
    token = lease.try_acquire(env.uid).token
    assert token is not None
    assert env.row()["released_at"] is None  # null until a release
    lease.release(token)
    row = env.row()
    assert row["holder_id"] is None and row["heartbeat_at"] is None
    released = row["released_at"]
    assert isinstance(released, str) and UTC_TEXT.fullmatch(released)  # master section 5
    assert abs(_age_s(released)) < 2.0

    # A release whose row was taken by another holder writes nothing, released_at included.
    again = lease.try_acquire(env.uid).token
    assert again is not None
    env.sql(
        "UPDATE worker_leases SET holder_id = 'wk_usurper', generation = generation + 1,"
        " heartbeat_at = ? WHERE corpus_uid = ?",
        (utc_now(), env.uid),
    )
    time.sleep(0.01)  # a release now would write a different millisecond
    lease.release(again)
    row = env.row()
    assert row["holder_id"] == "wk_usurper" and row["released_at"] == released


# --- STO-342: a takeover after the clean exit of a stalled holder's successor ----------------


@pytest.mark.process
@pytest.mark.slow
@pytest.mark.timeout(120)
def test_takeover_after_clean_exit_of_a_stalled_holders_successor__STO_342(env: Env) -> None:
    a, released_row = env.stalled_then_released()
    c = env.lease()
    first = c.try_acquire(env.uid)  # step 4: released, but not yet older than lapse_s
    assert first == AcquireResult("held_elsewhere", None)
    assert env.row() == released_row

    deadline = time.monotonic() + 20
    result = first
    while result.state == "held_elsewhere" and time.monotonic() < deadline:
        time.sleep(0.2)
        result = c.try_acquire(env.uid)
    token = env.keep(c, result)
    row = env.row()
    assert (row["holder_id"], row["generation"], row["holds_os_lock"]) == (c.holder_id, 3, 0)
    assert token.generation == 3 and env.fence() == 3
    assert lease_module.os_lock_held(token) is False
    assert lease_module.file_writes_allowed(token) is False
    waited = (
        parse_utc_text(row["acquired_at"]) - parse_utc_text(released_row["released_at"])
    ).total_seconds()
    assert LAPSE_S - 0.5 <= waited < 15.0

    a.resume()
    assert a.ask("write")["result"] == "LeaseLost"  # fenced: generation 1 is long gone
    assert a.wait_until("lost?", "lost", True)["lost"] is True
    assert a.wait_until("locked?", "locked", False)["locked"] is False  # it gave the lock up
    row = env.row()
    assert (row["holder_id"], row["generation"]) == (c.holder_id, 3)  # C stays holder
    c.release(token)
    assert env.row()["holder_id"] is None


@pytest.mark.process
@pytest.mark.slow
@pytest.mark.timeout(120)
def test_step_5_rechecks_a_released_row__STO_342(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    _a, released_row = env.stalled_then_released()
    wait_for(
        lambda: _age_s(released_row["released_at"]) > LAPSE_S + 0.3,
        timeout=15,
        what="the released row to pass the lapse time",
    )
    d = env.child()
    c = env.lease()
    real = c._corpus_values
    answers: list[dict] = []

    def d_wins_first(corpus_uid: str) -> tuple[int, int]:
        if not answers:  # read before C's step-5 transaction: D takes the lease meanwhile
            answers.append(d.ask("acquire"))
        return real(corpus_uid)

    monkeypatch.setattr(c, "_corpus_values", d_wins_first)
    result = c.try_acquire(env.uid)
    assert answers and (answers[0]["state"], answers[0]["generation"]) == ("acquired", 3)
    assert result == AcquireResult("held_elsewhere", None)  # the re-read found D, fresh
    row = env.row()
    assert (row["holder_id"], row["generation"]) == (answers[0]["holder_id"], 3)
    assert row["holds_os_lock"] == 0  # D took over without the lock (A still holds it)
    assert env.fence() == 3  # D's step 6; C issued no number, so none was issued twice


@pytest.mark.process
@pytest.mark.slow
@pytest.mark.timeout(120)
def test_step_5_rechecks_the_released_at_age__STO_342(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    """STO-342: step 5's transaction re-checks that the row is still released and *still that
    old*. Between C's step 4 (the released row is older than `lapse_s`) and C's step-5
    transaction, another process takes the lease and releases it again: a fresh `released_at`
    and a higher generation. C must return `held_elsewhere` and change nothing (R5-F3)."""
    _a, released_row = env.stalled_then_released()
    wait_for(
        lambda: _age_s(released_row["released_at"]) > LAPSE_S + 0.3,
        timeout=15,
        what="the released row to pass the lapse time",
    )
    c = env.lease()
    real = c._corpus_values
    rereleased: list[dict] = []

    def released_again_first(corpus_uid: str) -> tuple[int, int]:
        if not rereleased:  # read before C's step-5 transaction
            env.sql(
                "UPDATE worker_leases SET generation = generation + 1, released_at = ?"
                " WHERE corpus_uid = ?",
                (utc_now(), env.uid),
            )
            rereleased.append(env.row())
        return real(corpus_uid)

    monkeypatch.setattr(c, "_corpus_values", released_again_first)
    result = c.try_acquire(env.uid)
    assert rereleased, "step 5 was never reached"
    assert result == AcquireResult("held_elsewhere", None)
    row = env.row()
    assert row == rereleased[0]  # unchanged by C
    assert row["holder_id"] is None and row["generation"] == 3


@pytest.mark.process
@pytest.mark.slow
@pytest.mark.timeout(120)
def test_released_row_without_released_at_stays_held__STO_342(env: Env) -> None:
    a = env.child()
    assert a.ask("acquire")["generation"] == 1
    a.suspend()
    # A process that took the lock and has not written the row yet, or a row released before
    # the M1 migration: no holder and no released_at.
    env.sql(
        "UPDATE worker_leases SET holder_id = NULL, released_at = NULL WHERE corpus_uid = ?",
        (env.uid,),
    )
    before = env.row()
    c = env.lease()
    deadline = time.monotonic() + 2 * LAPSE_S
    tries = 0
    while time.monotonic() < deadline:
        result = c.try_acquire(env.uid)
        if result.token is not None:
            env.keep(c, result)
        assert result == AcquireResult("held_elsewhere", None)
        tries += 1
        time.sleep(0.2)
    assert tries >= 10
    assert env.row() == before


@pytest.mark.process
@pytest.mark.slow
@pytest.mark.timeout(120)
def test_released_row_newer_than_lapse_is_not_taken__STO_342(env: Env) -> None:
    env.stalled_then_released()
    c = env.lease()
    deadline = time.monotonic() + 2 * LAPSE_S
    tries = 0
    while time.monotonic() < deadline:
        env.sql(
            "UPDATE worker_leases SET released_at = ? WHERE corpus_uid = ?", (utc_now(), env.uid)
        )
        result = c.try_acquire(env.uid)
        if result.token is not None:
            env.keep(c, result)
        assert result == AcquireResult("held_elsewhere", None)
        tries += 1
        time.sleep(0.2)
    assert tries >= 10
    row = env.row()
    assert row["holder_id"] is None and row["generation"] == 2


# --- SR-11: the lease needs the M1 registry ----------------------------------------------------


def test_lease_refused_on_a_registry_below_its_version__STO_342(
    data_home: Path, tmp_path: Path
) -> None:
    """A read-only registry one version behind (no `released_at`): every lease operation is
    refused with `STO_SCHEMA_TOO_NEW` before it reads or writes anything (SR-11)."""
    cfg = config_service(data_home)
    corpus_dir = data_home / "corpora" / "c1"
    corpus_dir.mkdir(parents=True)
    uid = str(uuid7())
    now = utc_now()
    conn = Migrator("corpus").open_for_write(
        corpus_dir / "corpus.db", cfg.snapshot(), backup_dir=corpus_dir / "migrations-backup"
    )
    try:
        conn.executemany(
            "INSERT INTO corpus_meta (key, value) VALUES (?, ?)",
            [("corpus_uid", uid), ("corpus_id", "c1"), ("created_at", now)],
        )
    finally:
        conn.close()
    registry_db = data_home / "registry.db"
    conn = Migrator("registry", m0_scripts("registry", tmp_path)).open_for_write(
        registry_db, cfg.snapshot(), backup_dir=data_home / "backups"
    )
    try:
        conn.execute(
            "INSERT INTO corpora (corpus_uid, corpus_id, path, location_kind, state, created_at,"
            " registered_at) VALUES (?, 'c1', ?, 'home', 'active', ?, ?)",
            (uid, str(corpus_dir), now, now),
        )
    finally:
        conn.close()
    with read_only_file(registry_db):
        registry = SqliteRegistry(settings_for(data_home), cfg)
        assert registry.readonly()
        lease = WorkerLease(registry, cfg, holder_kind="server")
        calls = [
            lambda: lease.try_acquire(uid),
            lambda: lease.request_yield(uid),
            lambda: lease.status(uid),
            lambda: lease.release(LeaseToken(uid, lease.holder_id, 1)),
        ]
        for call in calls:
            with pytest.raises(RagError) as info:
                call()
            assert info.value.code == "STO_SCHEMA_TOO_NEW"
        assert lock_for(corpus_dir / "worker.lock").held is False
        conn = sqlite3.connect(f"file:{registry_db.as_posix()}?mode=ro", uri=True)
        try:
            assert conn.execute("SELECT count(*) FROM worker_leases").fetchone()[0] == 0
        finally:
            conn.close()
    assert lease_module.REGISTRY_VERSION_NEEDED == 2
