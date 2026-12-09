"""A lease after a takeover from a stalled holder (M1 P1 plan Task 8; STO-342, SR-11).

Release writes `worker_leases.released_at`. At acquire step 4, a released row whose
`released_at` is older than `lapse_s` while `worker.lock` is still held goes to step 5, whose
transaction re-checks the row. The timings are those of `tests/support/timing.py`; the children
and the environment come from `tests/support/lease_kit.py`, whose `close` resumes and stops
every child's tree. Waits are condition waits measured from the row's own stamps.
"""

from __future__ import annotations

import re
import sqlite3
import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from retrellysrag.model.errors import RagError
from retrellysrag.model.ids import uuid7
from retrellysrag.model.timefmt import parse_utc_text, utc_now
from retrellysrag.storage import lease as lease_module
from retrellysrag.storage.jobs import LeaseToken
from retrellysrag.storage.lease import AcquireResult, WorkerLease
from retrellysrag.storage.migrate import Migrator
from retrellysrag.storage.oslock import lock_for
from retrellysrag.storage.registry import SqliteRegistry
from tests.support import timing
from tests.support.db_fixtures import config_service
from tests.support.lease_kit import Child, LeaseEnv, lease_env
from tests.support.procs import stop
from tests.support.schema_fixtures import m0_scripts
from tests.support.store_fixtures import read_only_file, settings_for

UTC_TEXT = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z")


class Env(LeaseEnv):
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


@pytest.fixture
def env(data_home: Path) -> Iterator[Env]:
    yield from lease_env(data_home, Env)


# --- Release writes released_at --------------------------------------------------------------


@pytest.mark.process
def test_release_writes_released_at__STO_342(env: Env) -> None:
    lease = env.lease()
    token = lease.try_acquire(env.uid).token
    assert token is not None
    assert env.row()["released_at"] is None  # null until a release
    # The stamp is the release's own time: between a clock read before the release (less the
    # millisecond the text form drops) and one after the row is read, however slow the runner.
    before = datetime.now(UTC) - timedelta(milliseconds=1)
    lease.release(token)
    row = env.row()
    after = datetime.now(UTC)
    assert row["holder_id"] is None and row["heartbeat_at"] is None
    released = row["released_at"]
    assert isinstance(released, str) and UTC_TEXT.fullmatch(released)  # master section 5
    assert before <= parse_utc_text(released) <= after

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

    # Every try while the released row is younger than lapse_s is refused and changes nothing
    # (this test holds the former "newer than the lapse" test, audit item :344).
    deadline = time.monotonic() + 20
    result = first
    while result.state == "held_elsewhere" and time.monotonic() < deadline:
        assert env.row() == released_row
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
    assert timing.LAPSE_S - 0.5 <= waited < 15.0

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
    env.wait_row_older(timing.LAPSE_S + 0.3, field="released_at")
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
    env.wait_row_older(timing.LAPSE_S + 0.3, field="released_at")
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

    def refused() -> None:
        result = c.try_acquire(env.uid)
        if result.token is not None:
            env.keep(c, result)
        assert result == AcquireResult("held_elsewhere", None)
        assert env.row() == before

    for _ in range(3):  # a null released_at is never old
        refused()
    # Nor once every stamp the row holds is past the lapse: its heartbeat_at, A's last beat.
    env.wait_row_older(timing.LAPSE_S + 0.3)
    refused()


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
