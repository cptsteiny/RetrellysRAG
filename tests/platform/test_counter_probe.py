"""Platform probe: is a 32-byte counter write seen whole by a mapped reader?

M0 plan Task 7; STO-111. The plan asks the test to fail on a torn
read; it does not, because torn reads occur (see the Task 7 report). The result is recorded with
the test report (`record_property`) and printed, so the CI log of each system holds it.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from tests.support.procs import finish, read_line, run_py, stop

ROUNDS = 100_000


@pytest.mark.probe
def test_counter_write_visible_atomically_probe__STO_111(
    data_home: Path, record_property: pytest.RecordProperty
) -> None:
    data_home.mkdir(parents=True)
    path = data_home / "counters.bin"
    path.write_bytes(bytes(4096))
    reader = run_py("counter_proc", "read", str(path), str(ROUNDS))
    writer = None
    try:
        assert read_line(reader) == "ready"
        writer = run_py("counter_proc", "write", str(path), str(ROUNDS))
        finish(writer, timeout=100)
        out, _ = finish(reader, timeout=100)
    finally:
        stop(*(p for p in (reader, writer) if p is not None))

    result = json.loads(out.strip().splitlines()[-1])
    result["platform"] = sys.platform
    result["rounds"] = ROUNDS
    record_property("counter_write_probe", json.dumps(result))
    print(f"counter write probe: {json.dumps(result)}")
    # Guaranteed on every system: the reader sees the final value, and no 8-byte counter is ever
    # seen half done or garbled (the writer only counts up).
    assert result["last"] == ROUNDS, "the reader never saw the final counter value"
    assert result["word_regressions"] == 0, f"an 8-byte counter was seen half done: {result}"
    assert result["out_of_range"] == 0, f"a garbled counter was seen: {result}"
    # The measurement is consistent with itself: the reader read, and a spread was seen exactly
    # when a read was torn. (The seq protocol that makes a torn block harmless to a vector-file
    # reader is tested by `tests/storage/test_vecfile.py`, STO-111.)
    assert result["reads"] > 0, f"the reader read nothing: {result}"
    assert (result["torn"] == 0) == (result["max_spread"] == 0), result
    # `result["torn"]` (the four counters differing in one read) is recorded, not asserted: a
    # 32-byte write is not atomic to a concurrent mapped reader (see the report of Task 7).
