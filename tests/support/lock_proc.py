"""Child process for the lock tests (M0 plan Task 7).

race <lock_path> <log_path> <rounds>   acquire, log enter/exit, release, in a loop
hold <lock_path> [reopen]              take the lock, print "held", wait for stdin to close
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

from retrellysrag.storage.oslock import lock_for


def race(lock_path: Path, log_path: Path, rounds: int) -> None:
    lock = lock_for(lock_path)
    pid = os.getpid()
    print("ready", flush=True)
    sys.stdin.readline()  # all racers start together
    with open(log_path, "a", encoding="utf-8") as log:
        for _ in range(rounds):
            if not lock.acquire(60):
                raise SystemExit("lock not acquired in 60 s")
            log.write(f"{pid},enter\n")
            log.flush()
            end = (
                time.perf_counter() + 0.0002
            )  # stay inside long enough for a second holder to show
            while time.perf_counter() < end:
                pass
            log.write(f"{pid},exit\n")
            log.flush()
            lock.release()


def hold(lock_path: Path, reopen: bool) -> None:
    lock = lock_for(lock_path)
    if not lock.acquire(30):
        raise SystemExit("lock not acquired in 30 s")
    if reopen:
        # The pitfall of STO-193 (b): closing another handle to the file.
        with open(lock_path, "rb"):
            pass
        os.close(os.open(lock_path, os.O_RDONLY))
    print("held", flush=True)
    sys.stdin.read()
    lock.release()


def main(argv: list[str]) -> None:
    command = argv[0]
    if command == "race":
        race(Path(argv[1]), Path(argv[2]), int(argv[3]))
    elif command == "hold":
        hold(Path(argv[1]), len(argv) > 2 and argv[2] == "reopen")
    else:
        raise SystemExit(f"unknown command {command}")


if __name__ == "__main__":
    main(sys.argv[1:])
