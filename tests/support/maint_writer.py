"""Child process for the copy test (M0 plan Task 20).

    python -m tests.support.maint_writer <data_home> <corpus_id>

It opens the corpus for writing, prints `ready`, then writes one dead letter and raises the
epoch in each transaction until standard input is closed. It prints the number of
transactions it committed and exits.
"""

from __future__ import annotations

import sys
import threading
from pathlib import Path

from retrellysrag.storage.corpus import SqliteCorpusStore
from tests.support.store_fixtures import make_registry

NOW = "2026-11-20T10:00:00.000Z"


def main(data_home: str, corpus_id: str) -> None:
    registry, cfg = make_registry(Path(data_home))
    store = SqliteCorpusStore.open(registry.get_corpus(corpus_id), "write", cfg)
    stop = threading.Event()

    def watch_stdin() -> None:
        sys.stdin.read()
        stop.set()

    threading.Thread(target=watch_stdin, daemon=True).start()
    print("ready", flush=True)
    done = 0
    while not stop.is_set():
        with store.write(name="writer") as txn:
            txn.execute(
                "INSERT INTO dead_letters (kind, subject, step, error_code, message, first_seen_at,"
                " last_seen_at) VALUES ('document', ?, 'parse', 'X', 'm', ?, ?)",
                (f"s{done}", NOW, NOW),
            )
            store.bump_epoch(txn, "ingest")
        done += 1
    store.close()
    print(done, flush=True)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
