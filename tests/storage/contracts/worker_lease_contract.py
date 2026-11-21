"""Contract of the `WorkerLease` protocol (STO-190 to STO-196, MST-031, MST-032).

A subclass provides the fixtures `worker_lease` (a lease with no hooks set) and `corpus_uid`
(a registered corpus that nobody holds).
"""

from __future__ import annotations

import pytest

from retrellysrag.storage.lease import AcquireResult, LeaseStatus


class WorkerLeaseContract:
    def test_acquire_hold_release_and_acquire_again__STO_190(
        self, worker_lease, corpus_uid
    ) -> None:  # type: ignore[no-untyped-def]
        first = worker_lease.try_acquire(corpus_uid)
        assert isinstance(first, AcquireResult) and first.state == "acquired"
        assert first.token is not None and first.token.corpus_uid == corpus_uid
        assert first.token.holder_id == worker_lease.holder_id
        try:
            again = worker_lease.try_acquire(corpus_uid)
            assert again.state == "held" and again.token == first.token
            assert worker_lease.lost(first.token) is False
        finally:
            worker_lease.release(first.token)
        second = worker_lease.try_acquire(corpus_uid)
        try:
            assert second.state == "acquired"
            assert second.token.generation == first.token.generation + 1  # STO-196
        finally:
            worker_lease.release(second.token)

    def test_status_names_the_holder__STO_194(self, worker_lease, corpus_uid) -> None:  # type: ignore[no-untyped-def]
        none = worker_lease.status(corpus_uid)
        assert isinstance(none, LeaseStatus)
        assert none.holder_id is None
        assert [n.code for n in none.notices] == ["STO_NO_WORKER"]
        token = worker_lease.try_acquire(corpus_uid).token
        try:
            held = worker_lease.status(corpus_uid)
            assert held.holder_id == worker_lease.holder_id
            assert held.generation == token.generation and held.notices == ()
        finally:
            worker_lease.release(token)

    def test_hooks_run_when_the_lease_is_taken__STO_190(self, worker_lease, corpus_uid) -> None:  # type: ignore[no-untyped-def]
        seen: list[object] = []
        worker_lease.on_acquire.append(seen.append)
        token = worker_lease.try_acquire(corpus_uid).token
        try:
            assert seen == [token]
            worker_lease.try_acquire(corpus_uid)  # held: the hooks do not run again
            assert seen == [token]
        finally:
            worker_lease.release(token)

    def test_a_failing_hook_gives_the_lease_back__STO_190(self, worker_lease, corpus_uid) -> None:  # type: ignore[no-untyped-def]
        def boom(token: object) -> None:
            raise RuntimeError("hook failed")

        worker_lease.on_acquire.append(boom)
        with pytest.raises(RuntimeError):
            worker_lease.try_acquire(corpus_uid)
        assert worker_lease.status(corpus_uid).holder_id is None

    def test_release_hooks_see_a_valid_token__STO_190(self, worker_lease, corpus_uid) -> None:  # type: ignore[no-untyped-def]
        released: list[object] = []
        worker_lease.on_release.append(released.append)
        token = worker_lease.try_acquire(corpus_uid).token
        worker_lease.release(token)
        assert released == [token]

    def test_a_yield_request_needs_a_holder__STO_191(self, worker_lease, corpus_uid) -> None:  # type: ignore[no-untyped-def]
        worker_lease.request_yield(corpus_uid)  # no holder: nothing to ask, no error
        token = worker_lease.try_acquire(corpus_uid).token
        try:
            assert worker_lease.yield_requested(token) is False
        finally:
            worker_lease.release(token)
