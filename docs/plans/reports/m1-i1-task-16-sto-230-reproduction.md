# M1 I1 Task 16: STO-230 reader test checks an event, not a time (reproduction and planted faults)

Companion of `m1-i1-task-16-sto-230.md` (the rewrite committed in 6f0af3a). This record adds the
reproduction of the CI mechanism, the planted faults and the runs of a second implementer pass over
the same file; the test file was already committed unchanged when this pass ended, so this pass
commits only this record.

Test: `tests/storage/test_multiprocess.py::test_readers_not_blocked_by_holder__STO_230`.
Requirement: STO-230 (`docs/specs/02-storage.md` section 13): a reader "is not blocked by
the lease holder" and "never waits for a worker to be idle". The spec states no time.

## The failure and its mechanism

CI run 48497913529 (macOS, Python 3.13, serial pass): `assert result["max_ms"] <= 100`, "a
reader waited 291.55 ms". The old test measured the longest read (begin to last row) of
three reader processes while a worker ran short units (`count_units`, 0.1 s each). Two
weaknesses: a reader that was blocked would wait about one unit (close to the bound), and a
reader the scheduler descheduled for 100 ms on a loaded 3-core runner exceeds the bound with
no blocking at all.

Reproduction on this machine (18 cores, macOS, Python 3.13), old test with its assertion
replaced by a print of `max_ms`:

| Run | Result |
|---|---|
| 40 and 60 busy loops (`python3 -c "while True: pass"`), test at `nice -n 19`, 3 + 3 runs | `max_ms` 0.15 to 0.22 ms; no run over 100 ms |
| 200 busy loops, `nice -n 19`, 6 runs | 0.15 to 25.3 ms (outliers 4.6, 5.3, 25.3); no run over 100 ms |
| Delay injected at the suspected step: each reader runs 30,000 reads with no pause and the test stops reader 0 (`suspend_tree`) for 150 ms ten times, as a loaded runner can | reader 0 `max_ms` **169.26**; the other readers 0.22 and 0.34. The reader was never blocked by a lock: the 150 ms is the stop. The old assertion would have failed with "a reader waited 169.26 ms" |

CPU load alone did not push a read past 100 ms here (the macOS scheduler favours a process
that sleeps between short reads, and 18 cores are many), so the 291 ms is not reproduced by
load; the injected stop reproduces its mechanism (wall-clock time of a read includes any
descheduling) and shows the bound can fail with no blocking. All load processes were stopped
by a `trap` in the load script; `pgrep` showed none after each run.

## The new method

The holder is the lease-holder child of `tests/support/lease_kit.py` (`env.child()`), the
kit's `LeaseEnv` on a `lease_env` fixture of this file. No change to `tests/support`.

1. The test process enqueues a job, the child `acquire`s, `claim`s it and runs `unit_hold u1`,
   which answers `{"holding": "u1"}` from inside the unit's corpus write transaction.
2. `write_locked(corpus.db)` is true.
3. Three `mp_child read_corpus` processes (100 reads each, as before) run to completion,
   waited on with `wait_for(... all exited ..., timeout=READERS_WAIT_S)` (60 s `[CAL]`; a
   normal run takes about 2 s). A timeout fails with "timed out after 60.0 s waiting for the
   readers to finish while the holder holds the write lock". Every reader must report `reads`
   equal to 100 and `errors == 0`; `max_ms` is printed as diagnostic only. Readers are stopped
   in a `finally`.
4. `write_locked(corpus.db)` is still true (the holder never released while they read).
5. Only then the holder is sent `go` and its unit result is checked.

The file at the end also holds a further check that I did not write: see Deviations, item 1.

## Planted faults (scratch worktrees of HEAD, removed afterwards)

| Fault | Where | Test result |
|---|---|---|
| (a) readers blocked by the writer: `SqliteCorpusStore.read` first takes `BEGIN IMMEDIATE` on a second connection (1 s busy timeout) | `src/retrellysrag/storage/corpus.py` | FAIL after 60.5 s: "timed out after 60.0 s waiting for the readers to finish while the holder holds the write lock" (a clear failure, inside the 150 s marker) |
| (a2) `read_txn` uses `BEGIN IMMEDIATE` | `src/retrellysrag/storage/sqlite.py` | not a usable fault: it breaks the registry reads of the fixture ("attempt to write a readonly database") before the test body; not counted |
| (a3) corpus opened with `journal_mode = DELETE` | `src/retrellysrag/storage/sqlite.py` | first version of my test (only the reads while locked): **passed**. A rollback-journal writer holding only the RESERVED lock (small transaction, nothing spilled) does not block readers; they are blocked only at its commit. With the later check in the file (item 1 of Deviations: the commit while a reader holds a snapshot) it FAILS: the holder's commit ends `STO_DB_BUSY` and `holder.answer()` reports "child ended without a line (exit 1): STO_DB_BUSY ...", after 34 s |
| (b1) a holder that commits before it says `holding` | `tests/support/lease_holder.py` (`unit`) | FAIL at once: `assert write_locked(corpus_db)` is false |
| (b2) a holder that commits on its own 0.6 s after `holding` | `tests/support/lease_holder.py` | FAIL after 3 s: "the holder's write transaction ended while the readers read" |

Each guard of the new test and the fault that it fails on:

| Guard in the test | Mutant that fails it |
|---|---|
| `write_locked` before the readers | (b1) |
| `write_locked` after the readers | (b2) |
| `wait_for` on the readers, `errors == 0`, `reads == 100` | (a) |
| commit while a reader holds a snapshot (not mine) | (a3) |

## Runs

Python 3.13 unless stated; `-n` counts as in the commands.

| Command | Result |
|---|---|
| `uv run pytest --serial -n 0 -s tests/storage/test_multiprocess.py -k STO_230` (my version, with `serial`), 10 times | 10 passed, 2.7 to 2.95 s each |
| same, 6 times under 200 busy loops at `nice -n 19` | 6 passed (longest reads 0.15 to 37.67 ms, diagnostic) |
| `uv run pytest -n 8 tests/storage/test_multiprocess.py -q` (current file, no `serial` marker), 10 times | 10 passed (2 tests each), 3.17 to 3.57 s |
| `uv run ruff check` / `uv run ruff format --check` | pass / 280 files formatted |
| `uv run pytest` | 2138 passed (twice; 78.9 s) |
| `uv run pytest --serial` | 6 passed |
| `uv run --isolated --python 3.12 pytest --serial` | 6 passed |
| `uv run pytest --junitxml=... ; uv run pytest --serial --junitxml=... ; uv run python tools/test_budget.py <both> --total-limit 300` | 0 unmarked over budget, 78.9 s of 300 s. One earlier run of the parallel pass (another session had the machine at load average about 13) listed 4 unmarked tests of `tests/storage/test_lease_start_checks.py` at 2.1 to 2.6 s; a repeat on a quiet machine had none. Not touched by this task. |

The Python 3.12 run is `--serial` only, as the dispatch lists; the 3.12 parallel pass was not run.

## Deviations and assumptions

1. **The file was changed under me.** After my last full runs, `tests/storage/test_multiprocess.py`
   changed (modification time 23:56) while another Claude session was active in the tree (HEAD
   moved three commits, `src/retrellysrag/storage/usage.py` and several docs were modified by
   others). The added text is not mine: (i) the `@pytest.mark.serial` marker is removed, (ii) the
   docstring and the test gain a section in which the holder commits while the test process
   keeps a read snapshot open (the open reader still sees the old snapshot, the commit
   completes, `write_locked` is then false, a new read sees the row). I read it, ran it, and
   ran every planted fault above against it (the (a3) result needs it). I kept it and commit it
   with my work, since it makes the test stronger and passes. It contradicts the dispatch's
   "keep the marker that puts it in the serial pass": the test no longer runs in the serial pass
   (the serial pass is 6 tests). With no wall-clock assertion left it does not need `serial`
   under `.claude/rules/testing.md`; the coordinator should confirm that this is wanted.
2. The old test used a real worker (`worker_entry`); the new one uses the lease-holder child,
   which holds a corpus write transaction on purpose. The "holder is a worker process" aspect
   is covered by other tests; STO-230 is about the write lock.
3. The CI failure is not reproduced by CPU load on this machine; the mechanism is reproduced by
   an injected 150 ms stop (see above).
4. `READERS_WAIT_S` 60 s is `[CAL]`: about 30 times a normal run, and below the 150 s marker.
5. A fault that makes readers wait for the writer takes 60 s to fail (the wait bound), not
   seconds; a fault in which a reader errors at once fails fast on `errors == 0`.

## CH rows proposed

None: no plan, spec or kickoff text was changed.

## Files

- Changed: `tests/storage/test_multiprocess.py`.
- Created: this report.
