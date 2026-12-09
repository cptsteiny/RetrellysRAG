"""The machine-wide limit on `cpu-heavy` jobs (M0 plan Task 18; spec 02 STO-163, D-050).

Each holder is a `tests.support.slots_holder` child whose whole tree is stopped in the `procs`
fixture. The two-worker test takes its timings from `tests/support/timing.py`, with an
election poll of `POLL_S` (below).
"""

from __future__ import annotations

import subprocess
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from retrellysrag.model.records import CorpusRecord
from retrellysrag.storage.corpus import SqliteCorpusStore, set_lease_verifier
from retrellysrag.storage.jobs import SqliteJobQueue
from retrellysrag.storage.slots import CpuHeavySlots
from tests.support import timing
from tests.support.procs import read_line, run_py, stop
from tests.support.store_fixtures import make_corpus, make_registry

# The two-worker test's election poll: twice the test value, so its bound (`POLL_S` plus a
# 1 s margin) is still failed by a worker that tries a freed slot only every `2 * POLL_S`
# (review FB13b-F3); at the test value of 1 s that mutant's 2 s would equal the bound.
POLL_S = 2 * timing.ELECTION_POLL_S
CLAIM_MARGIN_S = 1.0  # [CAL] the worker's claim and this test's read, after the poll


def _holder(data_home: Path, count: int = 1) -> tuple[subprocess.Popen[str], list[int]]:
    proc = run_py("slots_holder", str(data_home), str(count))
    words = read_line(proc).split()
    assert words[0] == "ready"
    return proc, [int(w) for w in words[1:] if w != "none"]


@pytest.fixture
def procs() -> Iterator[list[subprocess.Popen[str]]]:
    started: list[subprocess.Popen[str]] = []
    try:
        yield started
    finally:
        stop(*started)


@pytest.mark.process
def test_try_take_none_while_another_process_holds_the_slot__STO_163(
    data_home: Path, procs: list[subprocess.Popen[str]]
) -> None:
    """A slot another process holds is not free; once that process is killed the slot is free
    at once, without any release call of ours: the operating system frees its lock."""
    _, cfg = make_registry(data_home)
    proc, taken = _holder(data_home)
    procs.append(proc)
    assert taken == [0]
    slots = CpuHeavySlots(data_home, cfg)
    assert slots.try_take() is None
    stop(proc)  # killed, the whole tree: on Windows the venv launcher's child holds the slot
    assert slots.try_take() == 0
    slots.release(0)


def test_slot_files_and_count_follow_the_config__STO_163(data_home: Path) -> None:
    _, cfg = make_registry(data_home, data__worker__max_cpu_heavy_jobs=2)
    slots = CpuHeavySlots(data_home, cfg)
    assert slots.try_take() == 0
    assert slots.try_take() == 1
    assert slots.try_take() is None
    assert sorted(p.name for p in (data_home / "locks").glob("cpu-heavy-*.lock")) == [
        "cpu-heavy-0.lock",
        "cpu-heavy-1.lock",
    ]
    slots.release(0)
    assert slots.try_take() == 0  # the first free slot
    slots.release(0)
    slots.release(1)


def test_two_objects_of_one_process_share_the_limit__STO_163(data_home: Path) -> None:
    """The default is one slot (`data.worker.max_cpu_heavy_jobs` = 1), shared by every
    `CpuHeavySlots` of the process."""
    _, cfg = make_registry(data_home)
    first, second = CpuHeavySlots(data_home, cfg), CpuHeavySlots(data_home, cfg)
    assert first.try_take() == 0
    assert first.try_take() is None  # one slot by default
    assert second.try_take() is None
    assert not second.available()
    first.release(0)
    assert second.try_take() == 0
    second.release(0)
    second.release(0)  # a second release changes nothing
    assert first.try_take() == 0
    first.release(0)


@pytest.mark.process
def test_available_does_not_keep_a_slot__STO_163(
    data_home: Path, procs: list[subprocess.Popen[str]]
) -> None:
    _, cfg = make_registry(data_home)
    slots = CpuHeavySlots(data_home, cfg)
    assert slots.available()
    assert slots.available()
    proc, taken = _holder(data_home)
    procs.append(proc)
    assert taken == [0]
    assert not slots.available()


@pytest.mark.process
def test_slots_are_independent_of_the_corpus__STO_163(
    data_home: Path, procs: list[subprocess.Popen[str]]
) -> None:
    """Slots live in the data home, so a process on any corpus sees the same limit."""
    registry, cfg = make_registry(data_home)
    make_corpus(registry, "alpha")
    make_corpus(registry, "beta")
    proc, _ = _holder(data_home)
    procs.append(proc)
    assert CpuHeavySlots(data_home, cfg).try_take() is None


class _Env:
    def __init__(self, data_home: Path) -> None:
        self.registry, self.cfg = make_registry(data_home)
        self.record = make_corpus(self.registry, "alpha")
        self.store = SqliteCorpusStore.open(self.record, "write", self.cfg)
        self.slots = CpuHeavySlots(data_home, self.cfg)
        self.queue = SqliteJobQueue(self.store, self.cfg, slots=self.slots)


@pytest.fixture
def env(data_home: Path) -> Iterator[_Env]:
    e = _Env(data_home)
    try:
        yield e
    finally:
        e.store.close()


def _codes(record: object) -> list[str]:
    return [n.code for n in record.notices]  # type: ignore[attr-defined]


@pytest.mark.process
def test_get_carries_wait_notice_while_no_slot_is_free__STO_163(
    env: _Env, data_home: Path, procs: list[subprocess.Popen[str]]
) -> None:
    heavy = env.queue.enqueue("t", {}, "cpu-heavy")
    light = env.queue.enqueue("t", {}, "free")
    assert _codes(env.queue.get(heavy.job_id)) == []  # a slot is free
    proc, _ = _holder(data_home)
    procs.append(proc)
    waiting = env.queue.get(heavy.job_id)
    assert _codes(waiting) == ["STO_CPU_HEAVY_WAIT"]
    assert waiting.notices[0].corpus == env.record.corpus_id
    assert _codes(env.queue.get(light.job_id)) == []  # other classes are not limited
    stop(proc)
    assert _codes(env.queue.get(heavy.job_id)) == []  # the slot is free again


def test_wait_notice_only_on_a_queued_job__STO_163(env: _Env, data_home: Path) -> None:
    from retrellysrag.storage.jobs import LeaseToken

    heavy = env.queue.enqueue("t", {}, "cpu-heavy")
    token = LeaseToken(env.record.corpus_uid, "wk_test", 1)
    env.queue.requeue_orphaned(token)  # acquire step 6: the token's generation is the fence's
    set_lease_verifier(lambda tok: True)  # the claim is a lease-carrying write (STO-197)
    assert env.slots.try_take() == 0  # this process holds the slot
    try:
        assert _codes(env.queue.get(heavy.job_id)) == ["STO_CPU_HEAVY_WAIT"]
        claimed = env.queue.claim_next(token)
        assert claimed is not None and claimed.state == "running"
        assert _codes(env.queue.get(heavy.job_id)) == []
    finally:
        env.slots.release(0)
        set_lease_verifier(None)


@pytest.mark.process
def test_queue_without_slots_never_adds_the_notice__STO_163(
    env: _Env, data_home: Path, procs: list[subprocess.Popen[str]]
) -> None:
    proc, _ = _holder(data_home)
    procs.append(proc)
    plain = SqliteJobQueue(env.store, env.cfg)
    heavy = plain.enqueue("t", {}, "cpu-heavy")
    assert plain.get(heavy.job_id).notices == ()


# --- two corpora, two worker processes (the entry is tests/support/worker_entry.py) -----------


@pytest.mark.process
@pytest.mark.slow
def test_cpu_heavy_limit_across_corpora__STO_163(
    data_home: Path, procs: list[subprocess.Popen[str]]
) -> None:
    registry, cfg = make_registry(data_home, **timing.worker_overrides(election_poll_s=POLL_S))
    records: dict[str, CorpusRecord] = {
        name: make_corpus(registry, name) for name in ("alpha", "beta")
    }
    stores = {name: SqliteCorpusStore.open(rec, "write", cfg) for name, rec in records.items()}
    slots = CpuHeavySlots(data_home, cfg)
    queues = {name: SqliteJobQueue(store, cfg, slots=slots) for name, store in stores.items()}
    try:
        heavy = {
            name: queue.enqueue("count_units", {"units": 5, "sleep_s": 1}, "cpu-heavy").job_id
            for name, queue in queues.items()
        }
        for rec in records.values():
            procs.append(
                run_py(
                    "worker_entry",
                    "--data-home",
                    str(data_home),
                    "--corpus",
                    rec.corpus_id,
                    "--idle-exit",
                    "never",
                )
            )

        killed: list[subprocess.Popen[str]] = []

        def poll(predicate, timeout: float):  # type: ignore[no-untyped-def]
            deadline = time.monotonic() + timeout
            while True:
                for proc in procs:
                    if proc not in killed:
                        assert proc.poll() is None, "a worker process ended early"
                states = {n: queues[n].get(heavy[n]) for n in queues}
                if predicate(states) or time.monotonic() > deadline:
                    return states
                time.sleep(0.2)

        states = poll(lambda s: any(j.state == "running" for j in s.values()), 30)
        running = [n for n, j in states.items() if j.state == "running"]
        assert len(running) == 1
        other = "beta" if running[0] == "alpha" else "alpha"
        # Only one runs at a time; the other waits with the notice. The free job below is the
        # counted pass (I1 plan choice 5): the waiting worker claims it, which it does only in
        # a pass that skipped its own heavy job, created earlier at the same priority, so the
        # heavy job still `queued` after that claim shows the limit, with no fixed wait.
        states = {n: queues[n].get(heavy[n]) for n in queues}
        assert states[running[0]].state == "running"
        assert states[other].state == "queued"
        assert [n.code for n in states[other].notices] == ["STO_CPU_HEAVY_WAIT"]
        # A job of another class on the waiting corpus runs meanwhile.
        light = queues[other].enqueue("count_units", {"units": 1, "sleep_s": 0.1}, "free")
        deadline = time.monotonic() + 30
        while queues[other].get(light.job_id).state != "succeeded":
            assert time.monotonic() < deadline, "the free job did not run"
            time.sleep(0.2)
        assert queues[other].get(heavy[other]).state == "queued"
        assert queues[running[0]].get(heavy[running[0]]).state == "running"
        # Kill the process that runs the heavy job: the other job starts within election_poll_s
        # of the slot being free. The operating system frees a dead process's lock: at once on
        # POSIX; on Windows "the time it takes ... depends upon available system resources"
        # (LockFileEx, Remarks), once 8 s on a hosted runner (CI run 47353999293). So the bound
        # counts from when this process first finds the slot free (`available` takes it and
        # gives it back at once, and is then not asked again, so it cannot keep the worker
        # out), or, if the worker takes it first, from the last time the slot was seen held.
        index = 0 if running[0] == "alpha" else 1
        survivor = procs[1 - index]
        killed.append(procs[index])
        stop(procs[index])
        last_held = time.monotonic()
        free_at: float | None = None
        deadline = last_held + 60
        while queues[other].get(heavy[other]).state != "running":
            assert survivor.poll() is None, "a worker process ended early"
            assert time.monotonic() < deadline, "the waiting job never started"
            if free_at is None:
                if slots.available():
                    free_at = time.monotonic()
                else:
                    last_held = time.monotonic()
            time.sleep(0.05)
        seen = time.monotonic()
        # election_poll_s plus a margin for the worker's claim and this test's read; counted
        # from `free_at`, no release delay is in it, so a worker that tries a freed slot only
        # every 2 * election_poll_s fails it (review FB13b-F3). When the worker takes the slot
        # before this process sees it free, `available()` keeps seeing it held (by the new
        # holder), so that branch only checks the job starts soon after: a weaker check, kept
        # because counting from `stop()` would bring the Windows release delay back.
        assert seen - (last_held if free_at is None else free_at) <= POLL_S + CLAIM_MARGIN_S
    finally:
        for store in stores.values():
            store.close()
