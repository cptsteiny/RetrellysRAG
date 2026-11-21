"""Child process for the epoch tests (M0 plan Task 14).

bump <data_home> <corpus_id> <reason>
    open the corpus for writing, raise its epoch once, print "bumped <epoch>"
"""

from __future__ import annotations

import sys
from pathlib import Path

from retrellysrag.storage.corpus import SqliteCorpusStore
from tests.support.store_fixtures import make_registry


def main(argv: list[str]) -> None:
    if argv[0] != "bump":
        raise SystemExit(f"unknown command {argv[0]}")
    data_home, corpus_id, reason = Path(argv[1]), argv[2], argv[3]
    registry, cfg = make_registry(data_home)
    store = SqliteCorpusStore.open(registry.get_corpus(corpus_id), "write", cfg)
    try:
        with store.write(name="child_bump") as txn:
            epoch = store.bump_epoch(txn, reason)
    finally:
        store.close()
    print(f"bumped {epoch}", flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
