"""Worker process for the multi-process tests (M0 plan Task 19).

    python -m tests.support.worker_entry --data-home D [--corpus ID]... [--idle-exit S|never]
        [--yield]

It is `retrellysrag.storage.worker.main` with the test job kinds of `tests.support.job_kinds`.
It prints `started` first and, when the loop ends, one JSON line with `reason` and `jobs_run`.
"""

from __future__ import annotations

import sys
from pathlib import Path

from retrellysrag.storage.worker import main
from tests.support.job_kinds import make_kinds


def _data_home(argv: list[str]) -> Path:
    return Path(argv[argv.index("--data-home") + 1])


if __name__ == "__main__":
    arguments = sys.argv[1:]
    print("started", flush=True)
    sys.exit(main(arguments, kinds=make_kinds(_data_home(arguments))))
