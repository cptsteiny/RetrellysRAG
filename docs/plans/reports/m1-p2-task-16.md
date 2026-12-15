# M1 P2 Task 16: the parser process pool

Plan: `docs/plans/2026-12-10-m1-p2-ingestion.md`, Task 16 (choice 4; Interfaces, `ingest/parse_pool.py`;
"Error boundaries", the parser-child rows; "Kill and resume tests", the parent-dies row). Review
unit U12. Two session limits cut the work: nothing had been written before the first, and the
second came after the full suite run. The work resumed both times from the files on disk.

## Handed-over items

| Item | How it is met | Test |
|---|---|---|
| Kickoff, Task 15 note: the child loads parsers through `parser_for`/`choose_parser` (SEC-305); a parser imports its library inside `parse` | `parse_child.run_request` calls `parsers.choose_parser` (pins, extras, the static imports of `_load_module`) for every format that is not a test fake. The choice's warnings come first in the result's warnings. No module in `src/` loads code from a path (see Deviation 1) | `test_inline_runner_matches_the_pool__ING_103` (a production child's `text` parse equals the in-process one); `test_crash_and_malformed_answer_fail_only_that_document__ING_103` (an unknown format gives `choose_parser`'s `ING_UNSUPPORTED_FORMAT` through the child); `tests/tools/test_supply_chain.py::test_runtime_never_installs_or_execs_fetched_code__SEC_305` still passes |
| U3 (Task 8): trees killed on Windows; the scrubbed environment | Every kill goes through `security.subproc.kill_tree` (the venv launcher and its interpreter). Every child gets `security.subproc.scrubbed_env()` | `test_timeout_fails_document_and_kills_tree__ING_103`, `test_close_leaves_no_child__ING_103`, `test_child_gets_scrubbed_environment__ING_103__SEC_090` |

## Files

Created:
- `src/retrellysrag/ingest/parse_pool.py`: `ParseRunner`, `ParsePool`, `InlineParseRunner`, `resolve_workers`, `answer_limit`, the Windows `_Job`.
- `src/retrellysrag/ingest/parse_child.py`: the frame protocol, the loop, the watchdog, the stdin reader and the memory limit.
- `tests/ingest/test_parse_pool.py`.
- `tests/support/parse_fakes.py`: the test parsers, and the child script in test mode.
- `tests/support/parse_pool_parent.py`: a child Python that runs a pool. It is not in the plan's file list (Deviation 5).

Changed: `tests/support/timing.py`, its parse-pool region only. It adds `PARSE_TIMEOUT_TEST_S`,
`PARSE_WATCHDOG_GRACE_S`, `PARSE_WATCHDOG_TEST_S`, `PARSE_GENEROUS_TIMEOUT_S`, `PROCESS_GONE_S` and
`PARSE_PARENT_GONE_S`, each with its reason.

No other file was touched. `tests/storage/test_worker.py` already lists
`retrellysrag/ingest/parse_pool.py` in `ALLOWED_LAUNCHES` (Task 8).

Names later tasks use:
- From `parse_pool`: `ParseRunner`, `ParsePool(workers=, timeout_s=, work_dir=, memory_limit_bytes=)`, `ParsePool.close`, the context manager, `ParsePool.workers`, `InlineParseRunner`, `resolve_workers`, `answer_limit`, `CHILD_CODES`, `START_TIMEOUT_S`.
- For Task 29: each error's `detail["cause"]`, one of `timeout`, `child_exited`, `exception`, `malformed_answer`, `answer_too_large` or `spawn_failed`. Only `spawn_failed` is the retry class of "Error boundaries".

## Requirements covered by passing tests

- ING-103, its pool clauses: the child pool and its size; the per-file limit; a crash, timeout or memory failure fails that document and never the job; children start with SEC-090's environment. ING-103's SEC-091 and SEC-092 clauses belong to the parser tasks (18 and 19).
- SEC-090, the parse child's side.

| Test | Requirement | Marker, local time |
|---|---|---|
| `test_child_gets_scrubbed_environment__ING_103__SEC_090` | SEC-090, ING-103 | slow, 0.1 s |
| `test_timeout_fails_document_and_kills_tree__ING_103` | ING-103 | slow, 2.2 s |
| `test_crash_and_malformed_answer_fail_only_that_document__ING_103` (8 failures in turn: `os._exit(3)`, `MemoryError`, not JSON, the wrong shape, a code a child may not send, nesting past the decoder's limit, a free-text exception name, `SystemExit`; then an unknown format) | ING-103 | slow, 0.7 s |
| `test_parser_output_cannot_reach_the_protocol__ING_103` | ING-103 | slow, 0.1 s |
| `test_answer_size_bound__ING_103` | ING-103 (choice 4's bound) | slow, 0.6 s |
| `test_child_memory_limit__ING_103` | ING-103 | slow, 0.2 s (macOS branch) |
| `test_spawn_failure_is_reported_apart__ING_103` | ING-103 ("Error boundaries", the spawn row) | slow, 0.1 s |
| `test_dead_idle_child_is_replaced__ING_103` | ING-103 | slow, 0.2 s |
| `test_close_leaves_no_child__ING_103` | ING-103 | slow, 0.4 s |
| `test_workers_default_cores_minus_one_at_most_four__ING_103` | ING-103 | none (starts no child), under 0.05 s |
| `test_workers_parse_at_once__ING_103` | ING-103 | slow, 0.2 s |
| `test_child_is_isolated_from_working_directory__ING_103__SEC_090` | ING-103, SEC-090 (choice 4's isolation) | slow, 0.2 s |
| `test_child_watchdog_ends_a_hung_request__ING_103` | ING-103 (choice 4's watchdog) | slow, 12.1 s |
| `test_child_exits_when_its_stdin_closes__ING_103` | ING-103 | slow, 0.2 s |
| `test_child_exits_when_parent_dies__ING_103` | ING-103 ("Kill and resume tests") | slow, 0.4 s |
| `test_inline_runner_matches_the_pool__ING_103` | ING-103 | slow, 0.1 s |

That is 16 test functions in `tests/ingest/test_parse_pool.py`. Seven of them go beyond the
plan's nine: parser output, spawn failure, the dead idle child, workers at once, the watchdog,
stdin's end and the inline runner. Each one tests a guard or a branch this task adds. No test is
`serial` or `process`: none holds a lease or runs the worker. Every test that starts a child is
`slow`.

## Red run (step 1)

The first run failed at collection, with an `ImportError` because `parse_child` did not exist.
That is only an API red. For a behaviour red I wrote a naive first cut of both modules:
- the environment inherited, no `-I`, no private directory;
- a blocking read with no timeout, no size bound;
- no watchdog and no stdin reader thread;
- `close` that only closed stdin.

The tests were run against it:

```
timeout 900 uv run pytest tests/ingest/test_parse_pool.py -n 4 -p no:randomly -q --timeout 40
14 failed, 1 passed, 2 errors in 48.59s   (exit 1)
```

Failures it showed, among others:
- `assert 4611686018427387904 == (64 * 1048576)` (no bound).
- `assert {'AI_AGENT', ...} == set()` (the environment was inherited).
- `DID NOT RAISE RagError` (spawn failure).
- `timed out after 8 s waiting for the busy child's tree after close`.
- `{64: 1} != {64: 4}` (the workers cap).
- `timed out after 6 s waiting for the orphaned parse child`.
- `subprocess.TimeoutExpired ... timed out after 20 seconds` (no watchdog).
- `Failed: Timeout (>40.0s)` (no parse timeout).
- `timed out after 8 s waiting for the child after test:memory_error` (no replacement).

The one pass was the memory test's macOS branch, which asserts that no limit exists. The two
errors were teardowns that met children the naive `close` left running. The guard table below
gives each guard's own behaviour red.

## Guards and branches

Every fault is a one-line change to the scratch copy of `src/`. Each was run in a scratch
worktree with the command below, and every planted fault failed its test.

```
git worktree add --detach <scratch>/wt16 HEAD   # the six files of this task copied in
cd <scratch>/wt16 && PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<scratch>/wt16/src:<scratch>/wt16 \
  <repo>/.venv/bin/python -m pytest -p no:randomly -n 0 -q --timeout 100 <test>
```

The faults were run through a script that plants each one, runs its tests and restores the
file. The unchanged baseline there gave `16 passed`, and the worktree was then removed.
Test-mode children import the scratch `src`, because `parse_fakes.py` puts its own tree's `src`
first. The pool-parent child takes the scratch tree from `PYTHONPATH`.

| # | Guard (named failure) | Fault planted | Test that fails | Result |
|---|---|---|---|---|
| F1 | `-I`: isolated child | `"-I"` removed from `_child_command` (one line for both forms) | `test_child_is_isolated_from_working_directory__ING_103__SEC_090` | `assert 0 == 1` (`sys.flags.isolated`) |
| F2 | Private working directory | `cwd=work_dir,` removed | the isolation test | the child's cwd is not under the work directory |
| F3 | Scrubbed environment | `env=scrubbed_env()` → `env=None` | `test_child_gets_scrubbed_environment__ING_103__SEC_090` | removed names present (`{'AI_AGENT', ...}`) |
| F4 | Timeout kills the whole tree | `kill_tree(child.proc.pid)` → `child.proc.kill()` | `test_timeout_fails_document_and_kills_tree__ING_103`, `test_close_leaves_no_child__ING_103` | 2 failed: `timed out after 8 s waiting for the timed-out child's tree` (the grandchild lives) |
| F5 | Per-file timeout | `reader.join(<deadline>)` → `reader.join()` | the timeout test | `('ING_PARSE_FAILED', 'child_exited') != ('ING_PARSE_TIMEOUT', 'timeout')`: only the child's watchdog ended it, at 12 s |
| F6 | Child watchdog | `os._exit(EXIT_WATCHDOG)` → `self._deadline = None` | `test_child_watchdog_ends_a_hung_request__ING_103` | `TimeoutExpired` after 20 s |
| F7 | Watchdog at `parse_timeout_s` + 10 s, not later (the spec's mutant: twice the grace) | `WATCHDOG_GRACE_S = 10.0` → `20.0` | the watchdog test | `TimeoutExpired` after 20 s |
| F8 | Exit at stdin's end, even inside a parse | `os._exit(EXIT_STDIN_CLOSED)` → `time.sleep(3600)` | `test_child_exits_when_its_stdin_closes__ING_103`, `test_child_exits_when_parent_dies__ING_103` | 2 failed: `TimeoutExpired` (6 s), orphan not gone in 6 s |
| F9 | A malformed answer retires the child | `self._retire(slot, child)` → `pass` in the malformed branch | `test_crash_and_malformed_answer_fail_only_that_document__ING_103` | `timed out after 8 s waiting for the child after test:not_json` |
| F10 | Size refused at the header, before decoding | `size > limit` → `size > limit * 1024` | `test_answer_size_bound__ING_103` | `DID NOT RAISE RagError` (64 MiB answer decoded) |
| F11 | Four times the input | `answer_limit` → `ANSWER_FLOOR_BYTES` | the size test | `assert 67108864 == (80 * 1048576)` |
| F12 | Nesting past the decoder's limit | `except RecursionError` → `except ZeroDivisionError` | the crash test | `RecursionError` escapes `parse` |
| F13 | Allow-list of child codes | `or code not in CHILD_CODES` removed | the crash test | `AssertionError: test:foreign_code` (`STO_DB_CORRUPT` passed through) |
| F14 | Exception name must be a name | the `_TYPE_NAME` check removed | the crash test | `AssertionError: test:bad_name` |
| F15 | `SystemExit` in a parser ends the child (`EXIT_ABORTED`) | `os._exit(EXIT_ABORTED)` → `pass` | the crash test | `AssertionError: test:system_exit`: the child stayed alive and silent until the 60 s timeout |
| F16 | fd 1 → stderr (a print cannot corrupt a frame) | `os.dup2(2, 1)` removed | `test_parser_output_cannot_reach_the_protocol__ING_103` | `ING_PARSE_FAILED` (malformed) |
| F17 | fd 0 → null device (a read cannot take a request) | `os.dup2(null, 0)` removed | the same test | `ING_PARSE_TIMEOUT` after 60 s (the parser blocked on the protocol pipe) |
| F18 | `close` kills every tree, a busy one too | the `_discard` loop → `pass` | `test_close_leaves_no_child__ING_103` | `timed out after 8 s waiting for the busy child's tree after close` |
| F19 | Leaving a `with` block closes | `__exit__` → `pass` | the close test | `timed out after 8 s waiting for the idle child after the with block` |
| F20 | A child killed while idle is replaced first | the `poll()` check → `if False:` | `test_dead_idle_child_is_replaced__ING_103` | `RagError: ING_PARSE_FAILED` |
| F21 | Spawn `OSError` is `spawn_failed` | `except OSError` → `except ValueError` | `test_spawn_failure_is_reported_apart__ING_103` | `FileNotFoundError` escapes |
| F22 | Ready handshake (a child that ends at start is `spawn_failed`) | `if not self._await_ready(child):` → `if False:` | the spawn test | `ING_PARSE_FAILED` with the cause `child_exited`, not `spawn_failed` |
| F23 | Auto workers at most 4 | `min(MAX_AUTO_WORKERS, ...)` removed | `test_workers_default_cores_minus_one_at_most_four__ING_103` | the mapping differs |
| F24 | `workers` children serve at once | `range(self.workers)` → `range(1)` | `test_workers_parse_at_once__ING_103` | one rendezvous fails after 30 s |
| F25 | Private directories removed | `shutil.rmtree(child.work_dir, ...)` → `pass` | the close test | the work directory is not empty |
| F26 | `InlineParseRunner` maps exceptions | `except Exception` → `except ZeroDivisionError` | `test_inline_runner_matches_the_pool__ING_103` | `FileNotFoundError` escapes |

Not runnable on this machine (macOS):

| Guard | Fault | Test that covers it on CI |
|---|---|---|
| Windows kill-on-close job object | `flags = 0x2000` → `flags = 0` | `test_child_exits_when_parent_dies__ING_103`. Its Windows branch suspends the parse child before the parent is killed, so only the job can end it. |
| Windows job memory limit | `flags \|= 0x100` removed | `test_child_memory_limit__ING_103`, Windows branch |
| Linux `RLIMIT_AS` | `_limit_memory` returns at once | `test_child_memory_limit__ING_103`, Linux branch: the probe's `rlimit_as` and the failed allocation |

These three faults were **not run**. Their branches run only on the Windows and Linux CI legs, so the
coordinator should treat them as open until a reviewer or CI shows the fault failing.

## Commands and results

| Command | Result |
|---|---|
| `uv run pytest tests/ingest/test_parse_pool.py -n 6 --timeout 90` | 16 passed in 12.8 s |
| `uv run pytest -n 6 tests/ingest/test_parse_pool.py tests/storage/test_worker.py::test_no_daemon_or_detached_process__MST_020 tests/tools/test_supply_chain.py tests/tools/test_timing_scan.py tests/ingest/parsers/test_registry.py` | 188 passed |
| `uv run pytest --suite pipeline` | 829 passed in 15.8 s |
| `uv run --isolated --python 3.12 pytest tests/ingest` | 374 passed in 14.0 s |
| `uv run pytest` (full, Python 3.13) | 3031 passed, **5 failed**. All 5 are in `tests/cli/test_secrets_test.py`, Task 33's file, in flight in this wave, for example `assert [] == ['secret.aws_...***** in use']`. None touches this task's files, and I did not fix them |
| `uv run pytest --serial` | not run: this task adds no `serial` test |
| `uv run ruff format --check` and `uv run ruff check` on the six files | 6 files already formatted; all checks passed |
| `uv run pytest tests/docs/test_publishable.py -n 0` (after this report was written) | 167 passed |

## Deviations and assumptions

1. **The test parsers' loader lives in test code, not in `parse_child.py`.**
   - Choice 4: "a file path loaded with `importlib.util.spec_from_file_location`".
   - SEC-305's scan (`tests/tools/test_supply_chain.py`, `_PATH_LOADERS`) flags that call anywhere in `src/`, and that scan is not this task's file to weaken.
   - So in test mode the pool starts the child as `python -I <first test file> <limits> [-- <more files>]`.
   - That file (`tests/support/parse_fakes.py`) imports the production loop and calls `parse_child.serve(argv, extra_parsers=FAKES)`. It loads any further files itself.
   - The constructor argument keeps the plan's name, `_test_parser_files`, and the production parent never passes it. The child loop, watchdog, limits and streams are the production code.
2. **No daemon threads.** The MST-020 scan forbids them in `src/`. `parse_child`'s watchdog and stdin reader, and the pool's answer readers, are ordinary threads.
   - Every way out of the child's loop ends the process with `os._exit`, so the child needs no daemon thread to exit.
   - A parent reader ends when its child answers or is killed.
3. **A start handshake.** The child sends `{"ready": true, "pid"}` once loaded, within `START_TIMEOUT_S` = 60 s `[CAL]`.
   - The parse timeout is measured from the request, after `ready`. ING-103's limit is per file, and a child's start-up is not the file's.
   - A child that ends or stays silent before `ready` is `spawn_failed`, the retry class of "Error boundaries".
4. **How Task 29 tells a spawn failure apart.** A spawn failure is `ING_PARSE_FAILED` with `detail["cause"] = "spawn_failed"`, not a new code or exception type. ING-352 names no code for it, and choice 13 adds none. Task 29 reads the cause to retry it.
5. **A child is replaced after every outcome but a good answer**, a well-formed error answer included. It is the simplest rule, and Review Focus 3 says "the pool replaces the child". Replacement happens at the next request, not at once.
6. **`workers` takes the `ingest.parse_workers` value.** 0 means automatic (`resolve_workers`), and a negative value is a `ValueError`.
7. **New file `tests/support/parse_pool_parent.py`**, the "child Python running a pool" of the plan's parent-dies test. The dispatch allowed a new support file.
8. **The memory limit on Linux is set by the child**, soft and hard, before it reports ready. A parser cannot raise it. `preexec_fn` is not thread-safe. macOS sets none, the stated gap of choice 4.
9. **The choice's warnings come first in `ParseResult.warnings`** (a pin not available, an extra passed over), so they are not lost in the child.
10. **The child's protocol streams are private copies**, and fds 0 and 1 point at the null device and at stderr. The plan does not name this. Without it a library's `print` corrupts an answer, and a read of stdin takes a request (F16, F17).
11. **`timeout_s` of 0** is accepted (CFG-102 allows 0) and times out every parse. A negative value is a `ValueError`.

## Spec questions

1. ING-103: "0 = cores minus one, at most 4". I read "at most 4" as a cap on the automatic value only, so a set value is the user's. Spec 12 gives the key no maximum.
2. Choice 4's `spec_from_file_location` against SEC-305's scan. Deviation 1 keeps both: the scan stays whole and the test route stays test-only. The plan's choice 4 could say so the next time the plan is edited. I changed no plan text.

## Not verified on this machine

The Windows branches are untested locally:
- `CREATE_NO_WINDOW | CREATE_SUSPENDED`, then the job assignment, then `psutil.Process.resume()`;
- the `ctypes` layout of `JOBOBJECT_EXTENDED_LIMIT_INFORMATION`;
- `python -I` under the uv venv launcher: whether the launcher's interpreter still finds the venv in isolated mode;
- the `__CF_USER_TEXT_ENCODING`-style names a platform adds. The environment test allows macOS's one, with its reason.

The Linux `RLIMIT_AS` branch is also untested locally. CI on all three systems is the first evidence for these.

## CH rows proposed

None: no plan, spec or kickoff text was changed.

## Not completed

Nothing in the task's scope, apart from the three planted faults that cannot run on macOS (table above).

## FB-U16

Fix round for review unit U12 (`docs/plans/reviews/m1-p2-u12-parse-pool.md`, findings U12-F1 to
U12-F10, as its Audit section states), against plan choice 4 as changed by CH-101. Files:
`src/retrellysrag/ingest/parse_pool.py`, `src/retrellysrag/ingest/parse_child.py`,
`tests/ingest/test_parse_pool.py`, `tests/support/parse_fakes.py`,
`tests/support/parse_pool_parent.py`, and the parse-pool region of `tests/support/timing.py`. No
other file was touched. A usage-limit stop cut the work once; it resumed from the files on disk.

### Findings, fixes and tests

| Finding | Fix | Test |
|---|---|---|
| U12-F1 (must-fix) | `parse_child.serve` sets `SIGALRM` to its default action. Each request arms `setitimer(ITIMER_REAL)` from the main thread at `timeout_s + WATCHDOG_GRACE_S + ALARM_LAG_S`, and disarms it after the answer. The kernel ends the child then, whether or not the GIL is held (POSIX). The thread watchdog stays as the first line. On Windows the pool's timeout and the job object end such a child | `test_parse_holding_the_gil_ends_at_the_bound__ING_103`, run once per fake. `test:regex` (`(a+)+$` on 60 `a` and a `b`) runs with stdin left open. `test:gil` (`sum(range(10**14))`) runs with stdin closed, as when the parent died. On POSIX the status is `-SIGALRM` within `PARSE_WATCHDOG_TEST_S + PROCESS_GONE_S` of the request, and at least `PARSE_ALARM_TEST_S`. On Windows the test goes through the pool: `ING_PARSE_TIMEOUT`, and the child is gone |
| U12-F2 | The pool starts each child with `start_new_session=True` on POSIX, so it leads its own session and process group. Every way the child ends itself goes through `parse_child._leave`: watchdog, stdin's end, protocol error, an aborted loop, a failed answer write. `_leave` first does `os.killpg(own group, SIGKILL)`, then sleeps 1 s so that kill lands before `os._exit`. It does this only when the child leads its group, so a child started by hand never kills its parent's group. The pool's kill also signals the group: `SIGSTOP` to the group, `kill_tree`, then `SIGKILL` to the group, which reaches members whose parent died and so are no longer in the tree | `test_child_exits_when_parent_dies__ING_103`: the parent helper now runs `test:sleep` with `test.grandchild`, and the whole marker tree is gone within `PARSE_PARENT_GONE_S`. `test_child_exits_when_its_stdin_closes__ING_103` and `test_child_watchdog_ends_a_hung_request__ING_103` also start a grandchild. They assert status `-SIGKILL` on POSIX (the group kill) and the tree gone. `test_kill_reaches_the_group_beyond_the_tree__ING_103`: `test:escape` with `test.same_group` leaves a group member whose parent has exited; the pool's timeout kill ends it |
| U12-F3 | The pool lock guards only the slots and the closed flag. `_retire` detaches the child under the lock and kills it outside; `close` collects under the lock, sets each child's `stop` flag, and kills outside. A child's stdout is read through its raw descriptor by `_PipeReader`, never through the buffered object. It polls every `READ_POLL_S` (`select.poll` on POSIX, `PeekNamedPipe` on Windows), reads only what is waiting, and raises `_Stopped` once its child's `stop` is set. A kill sets `stop`. Every join on a reader is bounded (`KILL_WAIT_S`). The pipes are closed once, by whichever finishes last: the killer, or the parse that held the child (the `busy` and `killed` flags under a per-child guard). A reader that has not left keeps its child held, so no one closes a descriptor under it | `test_escaped_pipe_holder_cannot_hang_the_pool__ING_103`. `test:escape` leaves a process in a new session, with no parent in the tree, that holds the answer pipe. The timed-out parse ends `ING_PARSE_TIMEOUT` within `PARSE_TIMEOUT_TEST_S + PROCESS_GONE_S` of the request. While the pool's `kill_tree` runs, `_child_pids()` (which takes the pool lock) answers. `close()` of a second pool with a busy child and an escapee returns within `PROCESS_GONE_S`; the busy parse ends `ING_PARSE_FAILED`, and on POSIX the escapee still runs |
| U12-F4 | `ANSWER_LIMIT_BYTES = 64 MiB` `[CAL]`, flat, whatever the input's size. `answer_limit`, `ANSWER_FLOOR_BYTES` and `ANSWER_INPUT_FACTOR` are gone. A larger answer is still `answer_too_large`, refused at the header. The body is read into one preallocated `bytearray`, at most `READ_CHUNK_BYTES` (1 MiB) per read. `_decode_answer` holds a module lock (`_DECODE_LOCK`), so the process decodes one answer at a time | `test_answer_size_bound__ING_103`: a 20 MiB input with a `64 MiB + 1` header is now `answer_too_large`. Exactly 64 MiB is read and decoded. The memory traced when decoding starts (the read's peak) is under 1.25 × 64 MiB. `test_answers_are_decoded_one_at_a_time__ING_103`: two workers answer together. The first decode waits inside `json.loads` until the second answer has reached `_decode_answer`, then gives it `PARSE_DECODE_OVERLAP_S` to start decoding too. At most one decode is ever running |
| U12-F5 | No code change: the deadline was already measured from the request | `test_timeout_fails_document_and_kills_tree__ING_103` spies on the request write (`parse_child.write_frame` as the pool calls it) and on the answer reader's first `join`, recording `now + timeout`. That point must be at most the request plus `PARSE_TIMEOUT_TEST_S + PARSE_DEADLINE_SLACK_S`. It is the wait the pool grants, computed and not waited, so a loaded runner's late wake-up does not move it |
| U12-F6 | `_decode_answer` maps every exception from decoding or shape-checking, `OverflowError` included, to `ValueError`, which the request maps to `ING_PARSE_FAILED`, cause `malformed_answer`; the child is retired | `test:overflow` (a 401-digit integer in `ocr_confidence`) is added to `CRASHES` in `test_crash_and_malformed_answer_fail_only_that_document__ING_103`, with cause `malformed_answer` and the child replaced |
| U12-F7 | No code change: these are new tests of the existing branches | `test_silent_or_wrong_start_is_spawn_failed__ING_103`, with `START_TIMEOUT_S` lowered by `monkeypatch` to `PARSE_START_TEST_S`. A silent script gives `spawn_failed` no sooner than the limit and within the limit plus `PROCESS_GONE_S`. A script whose first frame is `{"ready": false}` gives `spawn_failed` within `PROCESS_GONE_S`. Both children are gone and the pool has none |
| U12-F8 | No code change | `test_child_is_isolated_from_working_directory__ING_103__SEC_090`: the production child's command line, read with `psutil.Process(pid).cmdline()` (the venv launcher's on Windows), has `-I -m retrellysrag.ingest.parse_child` at positions 1 to 3 |
| U12-F9 | `serve` starts its `try` before the alarm's disposition, the memory limit, the private streams and both thread starts, so the `finally: _leave(EXIT_ABORTED)` covers each | `test_child_thread_start_failure_ends_the_child__ING_103`: a script patches `Thread.start` to raise for the `parse-stdin` thread, then calls `serve`. Stdin is left open and the script is not a group leader. It ends with `EXIT_ABORTED` within `PROCESS_GONE_S` |
| U12-F10 | `_direct_child` wraps the handshake in `try`/`except BaseException: procs.stop(proc); raise`. It also starts the child as the pool does (`start_new_session` on POSIX) | Planted handshake failure, below |

The new timings in `tests/support/timing.py`, each with its reason there: `PARSE_ALARM_LAG_S`
(2, a literal mirror of `parse_child.ALARM_LAG_S`), `PARSE_ALARM_TEST_S` (14 s),
`PARSE_START_TEST_S` (2), `PARSE_DEADLINE_SLACK_S` (0.5, a quarter of the 2 s that the
twice-the-limit mutant adds) and `PARSE_DECODE_OVERLAP_S` (1).

### Red run (on the code before the fix)

The tests and fakes were written first and run against the unchanged `src/`:

```
timeout 600 uv run pytest tests/ingest/test_parse_pool.py -q -n 8 -p no:randomly --timeout 120
10 failed, 12 passed in 62.00s   (exit 1)
```

| Test | Failure on the old code |
|---|---|
| `test_crash_and_malformed_answer_fail_only_that_document__ING_103` | `OverflowError: int too large to convert to float` escapes (F6) |
| `test_child_exits_when_parent_dies__ING_103` | `timed out after 6 s waiting for the orphaned parse tree`: the grandchild outlives the child (F2) |
| `test_escaped_pipe_holder_cannot_hang_the_pool__ING_103` | `the timed-out parse waited for the escapee` (F3) |
| `test_child_watchdog_ends_a_hung_request__ING_103`, `test_child_exits_when_its_stdin_closes__ING_103` | `assert 75 == -9` and `assert 0 == -9`: the child ends alone, not its group (F2) |
| `test_child_thread_start_failure_ends_the_child__ING_103` | `subprocess.TimeoutExpired ... timed out after 8 seconds`: the watchdog thread keeps the child alive (F9) |
| `test_parse_holding_the_gil_ends_at_the_bound__ING_103[test:gil-True]`, `[test:regex-False]` | `subprocess.TimeoutExpired ... timed out after 20 seconds`: neither guard runs while the GIL is held (F1) |
| `test_answer_size_bound__ING_103` | `('ING_PARSE_TIMEOUT', 'timeout') != ('ING_PARSE_FAILED', 'answer_too_large')`: the 20 MiB input still allowed 80 MiB, so the pool waited for the claimed body (F4) |
| `test_answers_are_decoded_one_at_a_time__ING_103` | `two answers were decoded at once`, `assert 2 == 1` (F4) |

Three tests passed on the old code, as expected: the timeout test's new bound (F5), the start
tests (F7) and the `-I` check (F8). Each test of existing behaviour is shown below to fail on a
planted fault. No process was left after the red run.

### Planted faults

Each fault is a one-line change to `src/` (P3c and P9 change two lines). Each was run in a
scratch worktree at HEAD with this task's six files copied in. A script planted each fault,
ran its tests and restored the file:

```
git worktree add --detach <scratch>/wt16 HEAD    # the six files copied in
cd <scratch>/wt16 && PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<scratch>/wt16/src:<scratch>/wt16 \
  <repo>/.venv/bin/python -m pytest -p no:randomly -n <0..4> -q --timeout 100 <tests>
```

The unchanged baseline there gave `23 passed in 28.73s`. Afterwards the worktree was removed
(`git worktree remove --force`). Every fault failed its tests.

| # | Guard | Fault | Test | Result |
|---|---|---|---|---|
| P1 | F1: the alarm is armed | `_arm_alarm`: `if _POSIX:` → `if False:` | `test_parse_holding_the_gil_ends_at_the_bound__ING_103` (both) | 2 failed: `TimeoutExpired` (20 s) |
| P1b | F1: the alarm at the bound plus the lag, not later | `ALARM_LAG_S = 2.0` → `12.0` | the same | 2 failed: `TimeoutExpired` |
| P1c | F1: `SIGALRM` at its default action, not a Python handler (which needs the GIL) | `signal.signal(SIGALRM, SIG_DFL)` → a handler calling `os._exit(99)` | the same | 2 failed: one `assert -9 == -SIGALRM`, the other `TimeoutExpired` (20 s) |
| P2 | F2: the child kills its group on every exit | `_leave`: the leader check → `if False:` | the parent-dies, watchdog and stdin tests | 3 failed: `orphaned parse tree` not gone in 6 s; `assert 75 == -9`; `assert 0 == -9` |
| P2b | F2: the child leads its own group | `start_new_session=not _WINDOWS` → `False` | the parent-dies test and `test_kill_reaches_the_group_beyond_the_tree__ING_103` | 2 failed: the orphaned tree and `the group member outside the tree` not gone |
| P2c | F2, F3: the pool's final group kill | `_signal_group(pid, signal.SIGKILL)` → `pass` | `test_kill_reaches_the_group_beyond_the_tree__ING_103` | `timed out after 8 s waiting for the group member outside the tree` |
| P2d | F2: the group kill lands before `os._exit` (macOS delivers it late) | the `time.sleep(1.0)` after `killpg` → `pass` | the watchdog and stdin tests | 2 failed: `assert 75 == -9`, `assert 0 == -9` |
| P3 | F3: the reader never blocks | `self._poll.poll(READ_POLL_S * 1000)` → `self._poll.poll(-1)` | `test_escaped_pipe_holder_cannot_hang_the_pool__ING_103` | `the timed-out parse waited for the escapee` |
| P3b | F3: a kill tells the reader to leave | `_kill`'s `child.stop.set()` → `pass` | the same | the same |
| P3c | F3: no kill under the pool lock | `_retire`: the `if mine: self._kill(child)` moved inside the `with self._lock:` block | the same (the `_child_pids()` probe inside `kill_tree`) | the probe waited `PROCESS_GONE_S` on the lock, so the timed-out parse missed its bound: `the timed-out parse waited for the escapee`. Before the probe was added this fault passed, so the probe was added and the fault run again |
| P4 | F4: the flat 64 MiB bound | `ANSWER_LIMIT_BYTES = 64 * 1024**2` → `80 * 1024**2` | `test_answer_size_bound__ING_103` | `DID NOT RAISE RagError` |
| P4b | F4: one decode at a time | `with _DECODE_LOCK:` → `if True:` | `test_answers_are_decoded_one_at_a_time__ING_103` | `two answers were decoded at once`, `assert 2 == 1` |
| P4c | F4: the body held once (reads of at most 1 MiB) | `READ_CHUNK_BYTES = 1024 * 1024` → `64 * 1024 * 1024` | the size test | `128 MiB held to read a 64 MiB answer` |
| P5 | F5: the wait is `timeout_s` from the request | `deadline = ... + self._timeout_s` → `... * 2` | `test_timeout_fails_document_and_kills_tree__ING_103` | `assert 14310.47 <= ((14306.47 + 2) + 0.5)` |
| P5b | F5: the same, the five-times mutant | `... * 5` | the same | `assert 14320.79 <= ((14310.79 + 2) + 0.5)` |
| P6 | F6: every decoding error is the child's | `except Exception as exc:` → `except RecursionError as exc:` | the crash test | `OverflowError: int too large to convert to float` escapes |
| P7a | F7: the start wait is bounded | `reader.join(START_TIMEOUT_S)` → `reader.join()` | `test_silent_or_wrong_start_is_spawn_failed__ING_103` | `silent.py: the start did not end` |
| P7b | F7: the first frame must be `{"ready": true}` | `... and hello.get("ready") is True, True` → `isinstance(hello, dict), True` | the same | `('ING_PARSE_TIMEOUT', 'timeout') != ('ING_PARSE_FAILED', 'spawn_failed')` |
| P8 | F8: `-I` in the production form | `[_interpreter(), "-I", ...]` → `[_interpreter(), *(["-I"] if test_files else []), ...]` | the isolation test | `At index 0 diff: '-m' != '-I'` |
| P9 | F9: thread starts inside the `try` | `try:` moved to after `reader.start()` | `test_child_thread_start_failure_ends_the_child__ING_103` | `TimeoutExpired ... after 8 seconds` |
| P10 | F10: `_direct_child` stops a child whose handshake fails | the child's ready frame `"ready": True` → `False` | `test_child_exits_when_its_stdin_closes__ING_103` | fails at the handshake assertion (`b'{"ready": false, ...}'`); a process listing afterwards found no `parse_fakes.py` child left |

Not runnable on this machine (macOS). Each is covered on CI only:

| Guard | What covers it on CI |
|---|---|
| The Windows reader (`PeekNamedPipe` polling, `_waiting_windows`) | Every pool test on Windows reads through it. `test_escaped_pipe_holder_cannot_hang_the_pool__ING_103` uses the escape fake's Windows form, which passes the handle by inheritance (`close_fds=False`) |
| The Windows branch of the GIL test (pool timeout) | `test_parse_holding_the_gil_ends_at_the_bound__ING_103` on Windows |
| The Windows branch of `test_kill_reaches_the_group_beyond_the_tree__ING_103` (the job ends the escapee at `close`) | that test on Windows |
| Linux: `setitimer` and `killpg` behave as on macOS | the POSIX tests on Linux |

### Guards without a failing test

- **The pipes are closed only by whoever is last done with the child.** These are the
  `busy`/`killed` flags. The race they prevent is a descriptor closed while a reader polls it,
  then reused by another `open`. No test could make that race happen on demand. A wrong close
  makes the reader see `POLLNVAL` or `EBADF` and treat it as the pipe's end, which no assertion
  can tell apart.
- **`_release` keeps a child held when its reader did not leave.** The reader leaves within
  `READ_POLL_S` of `stop`, so this branch never runs in a test. It is defensive.

### Other callers and paths of the changed code (step 6)

| Path | Test |
|---|---|
| `_kill` from `_retire` after a timeout | timeout test; escapee test |
| `_kill` from `_retire` after `child_exited`, `answer_too_large`, `malformed_answer` and an exception answer | crash test; size test |
| `_kill` from `_retire` after a failed start | spawn test; silent/wrong-start test |
| `_kill` from `close`, idle and busy | close test; escapee test (second part) |
| `_kill` of a child found dead while idle | `test_dead_idle_child_is_replaced__ING_103` |
| `_kill` in `_spawn` when the Windows job cannot take the child | no test (Windows only, as before) |
| `_leave`: watchdog | watchdog test |
| `_leave`: stdin's end | stdin test; parent-dies test |
| `_leave`: aborted loop | crash test (`test:system_exit`); thread-start test |
| `_leave`: protocol error; failed answer write | no test: they share `_leave` with the paths above |
| The direct-start helper `_direct_child` (the only one) and the parent helper `tests/support/parse_pool_parent.py` | both changed to match the production start (new session) and to start a grandchild |

Does a fix move the failure elsewhere? Yes, in two places:

- **The alarm ends the child alone.** A parse that holds the GIL, under a dead parent, whose
  parser has itself started processes, leaves those processes running after the alarm. This
  is the one exit path that does not kill the group (Deviation 2).
- **An escapee in a new session is not killed on POSIX.** The pool no longer waits for it, but
  it runs until it exits (Windows: until `close` ends the job). A compromised child can always
  do this; F3 asked only that the pool not hang.

The error classes at the boundary are unchanged. Only `spawn_failed` is the retry class, and
the silent and wrong-first-frame starts now map to it, tested. Every decoding failure, a
`MemoryError` while decoding included, is `malformed_answer`: fail the document, not retried.

### Commands and results

| Command | Result |
|---|---|
| `uv run ruff check` and `uv run ruff format --check` on the six files | All checks passed; 6 files already formatted |
| `timeout 900 uv run pytest tests/ingest/test_parse_pool.py tests/tools tests/storage/test_worker.py::test_no_daemon_or_detached_process__MST_020` | 527 passed in 29.45 s (the MST-020 scan, and SEC-305's in `tests/tools/test_supply_chain.py`, included) |
| `timeout 900 uv run --isolated --python 3.12 pytest tests/ingest/test_parse_pool.py` | 23 passed in 28.68 s |
| `uv run pytest tests/ingest/test_parse_pool.py -q -n 8` (random order), twice | 23 passed, 23 passed |
| `uv run pytest tests/docs/test_publishable.py -n 0` (after this section was written) | 167 passed in 7.15 s |
| The full suite and `--serial` | not run: other agents are working in the tree; per the dispatch, only this task's suites and the named checks |

The longest calls: the GIL tests take 14.1 s each and the watchdog test 12.1 s; every other test
here is under 2.6 s. All are `slow`, except the workers test, which starts no child. No daemon
thread and no `spec_from_file_location` were added to `src/`. `start_new_session` is
flagged by the MST-020 scan, but `parse_pool.py` is on its `ALLOWED_LAUNCHES` list.

### Deviations and assumptions

1. **The alarm comes `ALARM_LAG_S` = 2 s `[CAL]` after the watchdog's bound, not at it.**
   - The audit says "at the watchdog bound". If both fired at the same moment, the kernel's
     alarm would usually win, and the child would end alone. The watchdog's group kill (F2)
     would then be lost while the GIL is free.
   - With the lag, a free GIL ends the group at the bound, and a held GIL ends the child at the
     bound plus 2 s.
   - Plan choice 4 says the child "outlives a killed worker by at most the watchdog bound". With
     a GIL-holding parse that is now the bound plus `ALARM_LAG_S`. The coordinator may want that
     sentence to say so. I changed no plan text.
2. **The alarm's end kills the child alone.** The audit asks that every exit path, the child's
   own included, kill the group. `SIGALRM` at its default action is the kernel's exit, not the
   child's code, and nothing that runs without the GIL can kill the group. So in the case of
   Deviation 1 the processes the parser started outlive the child.
3. **On POSIX a child that ends itself has status `-SIGKILL`.** Its `EXIT_*` code is visible
   only on Windows or when the child does not lead its group. `os.killpg` on its own group then
   `os._exit(code)` raced on macOS, where the kill lands at the next system call, so `_leave`
   sleeps 1 s after `killpg`. The tests tell the paths apart by status (`-SIGKILL` for the
   group kill, `-SIGALRM` for the alarm) and by timing.
4. **`answer_limit()`, `ANSWER_FLOOR_BYTES` and `ANSWER_INPUT_FACTOR` are removed**, in favour
   of `ANSWER_LIMIT_BYTES` (CH-101's flat 64 MiB). This report's earlier list of "names later
   tasks use" named `answer_limit`; read `ANSWER_LIMIT_BYTES` instead. No other module used it.
5. **What "held once" covers.** The read holds the body once (a preallocated `bytearray`). The
   decode then makes a `str` copy (`json.loads` on bytes), so one 64 MiB garbage answer peaks
   at about 128 MiB before the decoder starts. The memory test measures the read only.
6. **The pool's last group `SIGKILL` comes after `kill_tree` has reaped the child.** If the
   group still has members, its id stays reserved. If it has none, the id could in principle
   name the group of a new process that was given the child's recycled pid in that instant,
   which needs a pid wrap-around. The `SIGSTOP` before `kill_tree` keeps the members from
   starting anything meanwhile. The group signals are sent only while `Popen` has not reaped
   the child.
7. **The request is still written to stdin through the buffered pipe.** A request is small and
   goes to a child whose stdin reader is running, so the write does not block in practice. A
   request larger than the pipe's buffer, to a child that does not read, would block before
   the deadline wait. This is not one of U12's findings.
8. **Each of the GIL fakes runs once.** `test:regex` runs with stdin left open, and `test:gil`
   with stdin closed (the parent gone). Each case shows the alarm, and together the two meet
   both clauses of the audit's exit test without running four 14-second tests.

### Items for the coordinator

- The MST-020 scan's `ALLOWED_LAUNCHES` reason for `parse_pool.py`
  (`tests/storage/test_worker.py`, not this round's file) could say that each child leads its
  own session and process group, which it kills at every exit, so the allowance for
  `start_new_session` is on purpose.
- Plan choice 4's "at most the watchdog bound" (Deviation 1).
- Only CI can show the Windows reader and the Windows branches of the new tests, and the Linux
  behaviour of `setitimer` and `killpg` in these tests.

### CH rows proposed

None: no plan, spec or kickoff text was changed.

### Not completed

Nothing in the round's scope is left undone. Only CI can verify the Windows and Linux rows above.
