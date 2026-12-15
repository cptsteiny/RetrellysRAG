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
