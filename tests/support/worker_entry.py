"""Worker process for the multi-process tests (M0 plan Task 19).

    python -m tests.support.worker_entry --data-home D [--corpus ID]... [--idle-exit S|never]
        [--yield] [--pass-log FILE]

It is `retrellysrag.storage.worker.main` with the test job kinds of `tests.support.job_kinds`.
It prints `started` first and, when the loop ends, one JSON line with `reason` and `jobs_run`.
`--pass-log FILE` (this entry's own option) appends one line `start end` per pass of the loop
(`_Runner._step`), on the wall clock, so a test in another process can count the passes (I1
plan choice 5) where a bound in seconds would also count a loaded runner's slow passes.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

from retrellysrag.storage import worker
from retrellysrag.storage.worker import main
from tests.support.job_kinds import make_kinds


def _data_home(argv: list[str]) -> Path:
    return Path(argv[argv.index("--data-home") + 1])


def _log_passes(path: Path) -> None:
    """Append each pass of the loop to `path` as `start end` (seconds since the epoch)."""
    real = worker._Runner._step

    def logged(runner: worker._Runner, state: worker._Corpus) -> object:
        start = time.time()
        try:
            return real(runner, state)
        finally:
            with path.open("a", encoding="utf-8") as out:
                out.write(f"{start!r} {time.time()!r}\n")

    worker._Runner._step = logged  # type: ignore[method-assign,assignment]


def read_pass_log(path: Path) -> list[tuple[float, float]]:
    """The passes a `--pass-log` file holds, (start, end); a line still being written is left
    out."""
    if not path.exists():
        return []
    lines = path.read_text(encoding="utf-8").split("\n")[:-1]
    return [(float(a), float(b)) for a, b in (line.split() for line in lines)]


if __name__ == "__main__":
    arguments = sys.argv[1:]
    if "--pass-log" in arguments:
        at = arguments.index("--pass-log")
        _log_passes(Path(arguments[at + 1]))
        del arguments[at : at + 2]
    print("started", flush=True)
    sys.exit(main(arguments, kinds=make_kinds(_data_home(arguments))))
