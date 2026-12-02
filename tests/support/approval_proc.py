"""Child process for the pending-approval race test (M1 P1 plan Task 12, STO-032).

    python -m tests.support.approval_proc <data_home> <by> <approval_id>...

It builds the registry, prints `ready`, waits for one line on standard input, then calls
`decide(..., to="approved", by=<by>, now=<UTC now>, ttl_hours=72)` for each id in order and
prints one JSON line mapping each id to its result.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from retrellysrag.model.timefmt import utc_now
from retrellysrag.storage.approvals import decide
from tests.support.store_fixtures import make_registry


def main(argv: list[str]) -> None:
    data_home, by, *ids = argv
    registry, _ = make_registry(Path(data_home))
    print("ready", flush=True)
    sys.stdin.readline()
    results = {
        approval_id: decide(
            registry, approval_id, to="approved", by=by, now=utc_now(), ttl_hours=72
        )
        for approval_id in ids
    }
    print(json.dumps(results), flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
