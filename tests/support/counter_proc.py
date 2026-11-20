"""Child process for the counter-write probe (M0 plan Task 7, spec 02 open point 6).

    write <path> <n>   rewrite the 32-byte block at offset 128 n times with ordinary file I/O
    read <path> <n>    map the file read-only and check the four counters stay equal

The block holds four little-endian unsigned 64-bit counters, always written with one equal value.
The reader prints one JSON line when it sees the value n, or gives up after 60 s. It counts:

* `torn`: reads where the four counters differ (a 32-byte write seen half done);
* `word_regressions`: reads where one counter is lower than the same counter in an earlier read
  (the writer only counts up, so this means an 8-byte word was seen half done);
* `out_of_range`: counters above n or zero after the first write (a garbled word);
* `max_spread`: the largest difference between two counters of one read.
"""

from __future__ import annotations

import json
import mmap
import struct
import sys
import time

OFFSET = 128
BLOCK = struct.Struct("<4Q")


def write(path: str, n: int) -> None:
    with open(path, "r+b", buffering=0) as f:
        for value in range(1, n + 1):
            f.seek(OFFSET)
            f.write(BLOCK.pack(value, value, value, value))


def read(path: str, n: int) -> None:
    deadline = time.monotonic() + 60
    reads = torn = regressions = out_of_range = max_spread = 0
    previous = [0, 0, 0, 0]
    last = 0
    with open(path, "rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as view:
        print("ready", flush=True)
        while last != n and time.monotonic() < deadline:
            words = BLOCK.unpack_from(view, OFFSET)
            reads += 1
            spread = max(words) - min(words)
            if spread:
                torn += 1
                max_spread = max(max_spread, spread)
            if max(words) > n:
                out_of_range += 1
            if any(new < old for new, old in zip(words, previous, strict=True)):
                regressions += 1
            previous = [max(new, old) for new, old in zip(words, previous, strict=True)]
            last = max(last, max(words))
    result = {
        "reads": reads,
        "torn": torn,
        "word_regressions": regressions,
        "out_of_range": out_of_range,
        "max_spread": max_spread,
        "last": last,
    }
    print(json.dumps(result), flush=True)


if __name__ == "__main__":
    if sys.argv[1] == "write":
        write(sys.argv[2], int(sys.argv[3]))
    else:
        read(sys.argv[2], int(sys.argv[3]))
