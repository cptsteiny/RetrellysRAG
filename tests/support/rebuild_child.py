"""Child processes for the rebuild and lease-start tests (M1 P1 plan Task 21).

    python -m tests.support.rebuild_child kill-after <data_home> <corpus_uid> <n>
    python -m tests.support.rebuild_child purge-hold <data_home> <corpus_uid> <content_sha256>

* `kill-after`: the worker loop with the `rebuild_keyword_index` handler on that corpus. After
  the `n`-th checkpoint commits it prints `committed <n>` and blocks on standard input, holding
  the job `running`, until the test kills its tree (STO-162).
* `purge-hold`: a real `WorkerLease` holder of the corpus purges the object with Task 22's
  `_after_move` seam replaced: once the object is moved aside it prints `moved` and blocks on
  standard input, before the row transaction, until the test kills its tree (STO-343).

Both read the user configuration the test wrote in the data home.
"""

from __future__ import annotations

import sys
from pathlib import Path

from retrellysrag.storage.jobs import SqliteJobQueue


def kill_after(data_home: Path, uid: str, n: int) -> None:
    from retrellysrag.storage.rebuild import rebuild_keyword_index_job
    from retrellysrag.storage.worker import run_worker
    from tests.support.store_fixtures import settings_for

    real = SqliteJobQueue.checkpoint
    count = [0]

    def checkpoint(self, *args, **kwargs):  # type: ignore[no-untyped-def]
        real(self, *args, **kwargs)
        count[0] += 1
        if count[0] == n:
            print(f"committed {n}", flush=True)
            sys.stdin.readline()

    SqliteJobQueue.checkpoint = checkpoint  # type: ignore[method-assign]
    run_worker(
        settings_for(data_home),
        kinds={"rebuild_keyword_index": rebuild_keyword_index_job},
        corpora=[uid],
        idle_exit_s=None,
    )


def purge_hold(data_home: Path, uid: str, digest: str) -> None:
    from retrellysrag.storage.corpus import SqliteCorpusStore
    from retrellysrag.storage.lease import WorkerLease
    from retrellysrag.storage.originals import DirOriginalsStore
    from tests.support.store_fixtures import make_registry

    registry, cfg = make_registry(data_home)
    lease = WorkerLease(registry, cfg, holder_kind="worker")
    result = lease.try_acquire(uid)
    if result.token is None:
        print(f"not acquired {result.state}", flush=True)
        return
    record = registry.get_corpus(uid)
    store = SqliteCorpusStore.open(record, "write", cfg)
    originals = DirOriginalsStore(store, record.path)

    def after_move() -> None:
        print("moved", flush=True)
        sys.stdin.readline()

    originals._after_move = after_move  # type: ignore[method-assign]
    originals.purge([digest], lease=result.token)


def main(argv: list[str]) -> None:
    command = argv[0]
    if command == "kill-after":
        kill_after(Path(argv[1]), argv[2], int(argv[3]))
    elif command == "purge-hold":
        purge_hold(Path(argv[1]), argv[2], argv[3])
    else:
        raise SystemExit(f"unknown command {command}")


if __name__ == "__main__":
    main(sys.argv[1:])
