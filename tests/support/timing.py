"""The test timings: one place for the lease and worker timings tests use (spec 16 RDM-224 (1),
I1 plan choice 4).

`data.worker.heartbeat_s`, `data.worker.lapse_s` and `data.worker.election_poll_s` are
integer keys (spec 12), and the lapse is at least `LAPSE_FACTOR` heartbeats (STO-199,
CFG-103), so the test values are heartbeat 1 s, lapse 3 s and election poll 1 s. The worker's
`idle_exit_s` argument takes `IDLE_EXIT_S`. The production defaults of spec 02 do not change:
these values reach a test only through its configuration (`worker_overrides`,
`timed_registry`, `worker_toml`) or the worker's argument.

`tests/tools/test_timing_scan.py` fails when a test outside this file sets one of these keys,
or passes `idle_exit_s`, as a literal number. A test that needs another value names it here
(`RACE_LAPSE_S`, the invalid values of the validation tests) with the reason.
"""

from __future__ import annotations

from pathlib import Path

from retrellysrag.config.service import ConfigService
from retrellysrag.storage.registry import SqliteRegistry
from tests.support.store_fixtures import make_registry

HEARTBEAT_S = 1  # data.worker.heartbeat_s: the smallest whole second
LAPSE_FACTOR = 3  # STO-199 [CAL]: the lapse is at least this many heartbeats (CFG-103)
LAPSE_S = LAPSE_FACTOR * HEARTBEAT_S  # data.worker.lapse_s: 3 s
ELECTION_POLL_S = 1  # data.worker.election_poll_s: the worker's tick
IDLE_EXIT_S = 0.5  # [CAL] run_worker(idle_exit_s=...): the loop ends this long after its work
MARGIN_S = LAPSE_S - HEARTBEAT_S  # STO-198: a holder renews before a write past this age

# A lapse far beyond a test's run, so no holder can be taken over as stalled while the test
# races live holders (the three-process race of STO-193 runs 20 s).
RACE_LAPSE_S = 60

# Named invalid values for the validation tests of STO-199 and CFG-103.
NEGATIVE_S = -1  # below every timing key's range
INVALID_LAPSE_S = LAPSE_S - 1  # with HEARTBEAT_S: one second short of the rule


def lapse_below_rule(heartbeat_s: int) -> int:
    """The largest lapse that breaks STO-199 against `heartbeat_s`."""
    return LAPSE_FACTOR * heartbeat_s - 1


def heartbeat_above_rule(lapse_s: int) -> int:
    """The smallest heartbeat that breaks STO-199 against `lapse_s`."""
    return lapse_s // LAPSE_FACTOR + 1


def idle_exit_after(polls: int) -> float:
    """An `idle_exit_s` that outlasts `polls` election polls: for a loop that must try a lease
    again at a later poll before it may go idle."""
    return polls * ELECTION_POLL_S + IDLE_EXIT_S


def worker_overrides(**changes: object) -> dict[str, object]:
    """The test timings as `make_registry` overrides (`__` for `.`), with `changes` applied on
    top (keys such as `lapse_s=RACE_LAPSE_S`, without the `data__worker__` prefix)."""
    values: dict[str, object] = {
        "heartbeat_s": HEARTBEAT_S,
        "lapse_s": LAPSE_S,
        "election_poll_s": ELECTION_POLL_S,
    }
    unknown = set(changes) - set(values)
    if unknown:
        raise KeyError(f"not a timing key: {sorted(unknown)}")
    values.update(changes)
    return {f"data__worker__{key}": value for key, value in values.items()}


def timed_registry(data_home: Path, **overrides: object) -> tuple[SqliteRegistry, ConfigService]:
    """`make_registry` with the test timings written into the data home's configuration;
    `overrides` are other user values (`__` for `.`)."""
    return make_registry(data_home, **worker_overrides(), **overrides)


def apply_timings(cfg: ConfigService, **changes: object) -> None:
    """Write the test timings (with `changes`) into an existing configuration's user layer,
    heartbeat first so the lapse rule holds at every write."""
    for key, value in worker_overrides(**changes).items():
        cfg.write_user(key.replace("__", "."), value, actor="test")


def worker_toml(**changes: object) -> str:
    """The test timings as a `[data.worker]` table of `config.toml`."""
    lines = ["[data.worker]"]
    for key, value in worker_overrides(**changes).items():
        lines.append(f"{key.removeprefix('data__worker__')} = {value}")
    return "\n".join(lines) + "\n"


# --- The parse pool (M1 P2 Task 16, ING-103; plan choice 4) ---------------------------------------
# `ingest.limits.parse_timeout_s` in the tests that need a parse to time out or a child's watchdog
# to fire: short, so a test waits little, and still far above a plain parse once the child has
# reported ready (the pool's start handshake keeps the child's start-up out of the limit).
PARSE_TIMEOUT_TEST_S = 2
# The child's watchdog grace of plan choice 4 (`parse_timeout_s` plus 10 s [CAL]), written here
# as a literal so a change to the product's grace fails the watchdog test.
PARSE_WATCHDOG_GRACE_S = 10
PARSE_WATCHDOG_TEST_S = PARSE_TIMEOUT_TEST_S + PARSE_WATCHDOG_GRACE_S  # the watchdog's bound: 12 s
# `parse_timeout_s` in every other parse-pool test: a plain parse on a loaded hosted runner must
# never reach it.
PARSE_GENEROUS_TIMEOUT_S = 60
# How long a process that has ended or been killed may take to leave the process table on a
# loaded hosted runner (Windows showed 1.5 s writes and 3.4 s gaps in I1).
PROCESS_GONE_S = 8
# A parse child whose parent died is gone within this (stdin's end on POSIX, the job object on
# Windows). It is below PARSE_WATCHDOG_TEST_S, so the watchdog alone cannot meet it: each of
# those two guards is shown on its own.
PARSE_PARENT_GONE_S = 6
# The child's lag of its POSIX alarm behind the watchdog thread (`parse_child.ALARM_LAG_S`,
# [CAL]), written here as a literal like the grace: the thread watchdog ends the child's whole
# process group at the bound, and the kernel's alarm ends a child whose parse holds the GIL this
# long after it (U12-F1, U12-F2).
PARSE_ALARM_LAG_S = 2
PARSE_ALARM_TEST_S = PARSE_WATCHDOG_TEST_S + PARSE_ALARM_LAG_S  # the alarm's bound: 14 s
# `parse_pool.START_TIMEOUT_S` in the start-handshake tests (U12-F7): short, so a silent child
# costs little; a test child that is not silent writes its first frame long before it.
PARSE_START_TEST_S = 2
# The pool computes its wait (`deadline - now`) one line before a spy on the reader's `join`
# reads the clock; this bounds that gap. It is a quarter of the shortest mutant the timeout test
# must fail (twice `PARSE_TIMEOUT_TEST_S`, which adds 2 s) (U12-F5).
PARSE_DEADLINE_SLACK_S = 0.5
# Answers are decoded one at a time (U12-F4): a decoder that has seen the second answer arrive
# waits this long for it to start decoding too. A thread that has reached `_decode_answer` starts
# its decode within microseconds when nothing holds it back.
PARSE_DECODE_OVERLAP_S = 1
# `parse_pool.KILL_WAIT_S` in the tests that hold a reader thread inside its pipe (U12-R1, U12-R2):
# how long the pool waits for a reader to leave before the parse returns without it. Short, so a
# held reader costs the test little; the pool's rule (the pipes stay open until the reader has
# left) does not depend on it.
PARSE_READER_WAIT_TEST_S = 0.5
# A reader thread slow to leave its pipe once told to (U12-R2): it stays this long after its read.
# Far below `parse_pool.KILL_WAIT_S` (10 s), which the pool waits for it, and far above the kill
# of a child, so a parse that did not wait for its reader would return while it is still there.
PARSE_READER_LINGER_S = 1
