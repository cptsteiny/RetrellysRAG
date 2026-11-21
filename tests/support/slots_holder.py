"""Child process for the slot tests (M0 plan Task 18).

    python -m tests.support.slots_holder <data_home> [<count>]

It takes `count` slots (default 1) of `CpuHeavySlots`, prints `ready <slot> <slot>...` (the slot
numbers taken, or `none`), then waits for the end of standard input and exits, which releases
the slots. A test may also kill it: the operating system frees the locks (STO-163).
"""

from __future__ import annotations

import sys
from pathlib import Path

from retrellysrag.storage.slots import CpuHeavySlots
from tests.support.store_fixtures import make_registry


def main() -> None:
    data_home = Path(sys.argv[1])
    count = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    _, cfg = make_registry(data_home)
    slots = CpuHeavySlots(data_home, cfg)
    taken = [slots.try_take() for _ in range(count)]
    names = [str(n) for n in taken if n is not None]
    print("ready " + (" ".join(names) if names else "none"), flush=True)
    for _ in sys.stdin:
        pass
    for n in taken:
        if n is not None:
            slots.release(n)


if __name__ == "__main__":
    main()
