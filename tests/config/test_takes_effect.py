"""When a changed key takes effect (M0 plan Task 9; CFG-007, CFG-008, CFG-919)."""

from __future__ import annotations

from pathlib import Path

import pytest

from retrellysrag.config.registry import default_registry
from retrellysrag.config.service import ConfigService
from retrellysrag.model.notices import NoticeLog


def _svc(data_home: Path) -> ConfigService:
    return ConfigService(data_home / "config.toml", default_registry(), NoticeLog())


def test_takes_effect_points__CFG_919(data_home: Path) -> None:
    """A `job` key changed while a job runs: the running job keeps its snapshot (CFG-006)."""
    svc = _svc(data_home)
    running_job = svc.snapshot()  # a job takes one snapshot when it starts
    assert running_job.get("data.text.compression_level") == 6
    svc.write_user("data.text.compression_level", 1, actor="t")
    assert running_job.get("data.text.compression_level") == 6
    assert svc.snapshot().get("data.text.compression_level") == 1  # the next job


def test_takes_effect_connection__CFG_919(data_home: Path) -> None:
    from retrellysrag.storage.sqlite import connect

    svc = _svc(data_home)
    db = data_home / "registry.db"
    data_home.mkdir(parents=True, exist_ok=True)
    first = connect(db, "registry", mode="write", cfg=svc.snapshot())
    before = first.execute("PRAGMA busy_timeout").fetchone()[0]
    svc.write_user("data.sqlite.busy_timeout_ms", before + 1234, actor="t")
    assert first.execute("PRAGMA busy_timeout").fetchone()[0] == before
    second = connect(db, "registry", mode="write", cfg=svc.snapshot())
    assert second.execute("PRAGMA busy_timeout").fetchone()[0] == before + 1234
    second.close()
    first.close()


@pytest.mark.slow
@pytest.mark.timeout(90)
def test_takes_effect_restart_worker__CFG_919(data_home: Path) -> None:
    """`data.worker.heartbeat_s` is read once when a worker loop starts: a later write is not
    used by the running loop (its lease keeps beating every second), a new loop would use it."""
    import sqlite3
    import threading
    import time

    from retrellysrag.storage.corpus import SqliteCorpusStore
    from retrellysrag.storage.jobs import SqliteJobQueue
    from retrellysrag.storage.worker import run_worker
    from tests.support import timing
    from tests.support.job_kinds import make_kinds
    from tests.support.procs import wait_for
    from tests.support.store_fixtures import make_registry, settings_for

    # A lapse of RACE_LAPSE_S lets the heartbeat be raised to `slow_beat` under STO-199.
    slow_beat = timing.RACE_LAPSE_S // timing.LAPSE_FACTOR
    registry, cfg = make_registry(data_home, **timing.worker_overrides(lapse_s=timing.RACE_LAPSE_S))
    record = registry.create_corpus("alpha")
    with SqliteCorpusStore.open(record, "write", cfg) as store:
        SqliteJobQueue(store, cfg).enqueue("count_units", {"units": 1, "sleep_s": 0}, "free")
    stop = threading.Event()
    done: list[object] = []
    thread = threading.Thread(
        target=lambda: done.append(
            run_worker(
                settings_for(data_home), kinds=make_kinds(data_home), idle_exit_s=None, stop=stop
            )
        ),
        name="test-worker",
    )

    def beat() -> str | None:
        conn = sqlite3.connect(
            f"file:{(data_home / 'registry.db').as_posix()}?mode=ro", uri=True, timeout=30
        )
        try:
            row = conn.execute("SELECT heartbeat_at FROM worker_leases").fetchone()
        finally:
            conn.close()
        return None if row is None else row[0]

    thread.start()
    try:
        deadline = time.monotonic() + 30
        while beat() is None:
            assert time.monotonic() < deadline, "the worker never took the lease"
            time.sleep(0.1)
        cfg.write_user("data.worker.heartbeat_s", slow_beat, actor="t")  # while the loop runs
        assert cfg.snapshot().get("data.worker.heartbeat_s") == slow_beat
        seen = {beat()}
        # With the old value (1 s) the lease beats three more times within a few seconds; a loop
        # that had taken `slow_beat` would beat at most once in the time allowed here.

        def three_new_beats() -> bool:
            seen.add(beat())
            return len(seen) >= 4

        wait_for(
            three_new_beats,
            timeout=slow_beat * 0.75,
            what="three beats at the old interval after the write",
        )
    finally:
        stop.set()
        thread.join(30)
    assert not thread.is_alive()
