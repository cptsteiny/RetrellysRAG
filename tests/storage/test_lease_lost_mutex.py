"""A lost lease is given up even while the lease mutex is busy (M1 P1 fix batch FB-14,
review R10-N6; spec 02 STO-195, STO-111).

One `WorkerLease` serves several corpora (the worker, P6's server). While one thread holds
the lease's mutex (an acquire of another corpus, whose step 6 may wait on a busy database), the
heartbeat of a corpus whose lease was taken cannot give it up at once. It must do so as soon as
the mutex is free, not leave `worker.lock` held until the next call into the lease.

`heartbeat_s = 1`, `lapse_s = 3`. Every helper thread is ended in a `finally`.
"""

from __future__ import annotations

import sqlite3
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from retrellysrag.storage.corpus import set_lease_verifier
from retrellysrag.storage.jobs import LeaseToken
from retrellysrag.storage.lease import WorkerLease
from retrellysrag.storage.oslock import lock_for
from tests.support.procs import wait_for
from tests.support.store_fixtures import make_registry


class MutexHolder:
    """A thread that holds the lease's mutex until `let_go` (an acquire in progress)."""

    def __init__(self, lease: WorkerLease) -> None:
        self._holding = threading.Event()
        self._go = threading.Event()
        self.thread = threading.Thread(target=self._run, args=(lease,), name="mutex-holder")
        self.thread.start()
        assert self._holding.wait(30), "the mutex was not taken"

    def _run(self, lease: WorkerLease) -> None:
        with lease._mutex:  # noqa: SLF001 - stands in for `try_acquire` of another corpus
            self._holding.set()
            self._go.wait(120)

    def let_go(self) -> None:
        self._go.set()
        self.thread.join(30)
        assert not self.thread.is_alive()


class LEnv:
    def __init__(self, data_home: Path) -> None:
        self.data_home = data_home
        self.registry, self.cfg = make_registry(
            data_home,
            data__worker__heartbeat_s=1,
            data__worker__lapse_s=3,
            data__worker__election_poll_s=2,
        )
        self.uid = self.registry.create_corpus("alpha").corpus_uid
        self.lease = WorkerLease(self.registry, self.cfg, holder_kind="server")
        result = self.lease.try_acquire(self.uid)
        assert result.state == "acquired" and result.token is not None
        self.token: LeaseToken = result.token

    def lock_held(self) -> bool:
        return lock_for(self.registry.corpus_dir(self.uid) / "worker.lock").held

    def take_over(self) -> None:
        """Another holder takes the row (what a step-5 successor's registry write does)."""
        conn = sqlite3.connect(self.data_home / "registry.db", timeout=30)
        try:
            conn.execute(
                "UPDATE worker_leases SET holder_id = 'successor', generation = generation + 1"
                " WHERE corpus_uid = ?",
                (self.uid,),
            )
            conn.commit()
        finally:
            conn.close()


@pytest.fixture
def lenv(data_home: Path) -> Iterator[LEnv]:
    env = LEnv(data_home)
    try:
        yield env
    finally:
        try:
            env.lease.release(env.token)
        except Exception:  # noqa: BLE001 - lost already
            pass
        set_lease_verifier(None)


@pytest.mark.process
@pytest.mark.timeout(120)
def test_lost_lease_freed_once_the_mutex_is_free__STO_195__STO_111(lenv: LEnv) -> None:
    """R10-N6: the heartbeat finds the lease taken while another thread holds the mutex; once
    the mutex is free, `worker.lock` is freed within a heartbeat, with no other call into the
    lease."""
    assert lenv.lock_held()
    holder = MutexHolder(lenv.lease)
    try:
        lenv.take_over()
        wait_for(lambda: lenv.lease.lost(lenv.token), timeout=30, what="the loss to be seen")
        time.sleep(2.5)  # more than two heartbeats: the heartbeat's own tries are over
        assert lenv.lock_held()  # the mutex is still busy: nothing could give it up yet
    finally:
        holder.let_go()
    wait_for(lambda: not lenv.lock_held(), timeout=10, what="worker.lock to be freed")


@pytest.mark.process
@pytest.mark.timeout(120)
def test_release_while_the_heartbeat_waits_for_the_mutex__STO_195(lenv: LEnv) -> None:
    """The thread that holds the mutex releases the lost lease itself: the release does not
    wait on the heartbeat's retries (it ends them) and frees `worker.lock`."""
    lease, token = lenv.lease, lenv.token
    done = threading.Event()
    lost_seen = threading.Event()
    took: list[float] = []

    def holder() -> None:
        with lease._mutex:  # noqa: SLF001
            wait_for(lambda: lease.lost(token), timeout=30, what="the loss to be seen")
            time.sleep(2.5)  # the heartbeat now retries the give-up
            lost_seen.set()
            started = time.monotonic()
            lease.release(token)
            took.append(time.monotonic() - started)
        done.set()

    thread = threading.Thread(target=holder, name="releasing-holder")
    thread.start()
    try:
        lenv.take_over()
        assert lost_seen.wait(60)
        assert done.wait(60)
    finally:
        thread.join(60)
    assert took and took[0] < 4.0  # below the 5 s join limit: the retries ended at once
    assert not lenv.lock_held()
