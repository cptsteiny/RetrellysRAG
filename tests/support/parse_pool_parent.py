"""A child Python that runs a parse pool and hangs in one parse (ING-103's parent-dies test).

`python -m tests.support.parse_pool_parent <work dir> <marker dir>`: starts a one-worker pool with
the test parsers (`tests/support/parse_fakes.py`), parses one plain file so the child is up,
prints one JSON line (`pid`: this interpreter, `children`: the pool's child pids), then parses
`test:sleep` with `test.grandchild`, which starts a process of its own, hangs and writes its
marker (the parse child's whole tree). The test kills this process and watches that tree.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from retrellysrag.ingest.formats import ParseOptions
from retrellysrag.ingest.parse_pool import ParsePool
from tests.support import parse_fakes
from tests.support.timing import PARSE_GENEROUS_TIMEOUT_S


def main(work_dir: Path, marker_dir: Path) -> None:
    pool = ParsePool(
        workers=1,
        timeout_s=PARSE_GENEROUS_TIMEOUT_S,
        work_dir=work_dir,
        _test_parser_files=[parse_fakes.THIS_FILE],
    )
    plain = work_dir / "plain.txt"
    plain.write_text("warm up\n", encoding="utf-8")
    pool.parse("text", plain, ParseOptions())
    print(json.dumps({"pid": os.getpid(), "children": pool._child_pids()}), flush=True)
    options = ParseOptions(settings={"test.marker_dir": str(marker_dir), "test.grandchild": True})
    pool.parse("test:sleep", plain, options)  # hangs until this process is killed
    print("returned", flush=True)


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
