# M1 P2 U12 review: the parser process pool (Task 16)

Unit: Task 16 of `docs/plans/2026-12-10-m1-p2-ingestion.md` (choice 4 as changed by CH-096; the
U12 row of the review-unit table; "Error boundaries", the parser-child rows; Review Focus 3),
commit e4c653d (`src/retrellysrag/ingest/parse_pool.py`, `src/retrellysrag/ingest/parse_child.py`,
`tests/ingest/test_parse_pool.py`, `tests/support/parse_fakes.py`,
`tests/support/parse_pool_parent.py`, the parse-pool region of `tests/support/timing.py`). Report:
`docs/plans/reports/m1-p2-task-16.md`. Requirements: ING-103, SEC-090 (SEC-091 and SEC-092 are
the parser tasks'), with SEC-220 and SEC-305 where the pool touches them; D-112.

Method: read the specs, the decision log's binding rules for tests (D-112), the plan's Task 16,
choice 4, "Error boundaries" and the U12 row, every `docs/plans/m*-lessons.md` row on timing and
processes, `.claude/rules/testing.md`, the code and the tests in full, and
`security/subproc.py` (`kill_tree`, `scrubbed_env`) and `ingest/blocks.py` (`from_json`). Probes
ran under `tests/_review_u12/` (removed afterwards) with
`uv run pytest tests/_review_u12 -n 4 -p no:randomly -s -q --timeout 120` (5 passed, each pass
confirming a defect) and again with `-n 0` to read their output. Planted faults ran in a scratch
worktree at HEAD (removed afterwards) with the implementer's command form
(`PYTHONPATH=<wt>/src:<wt> <repo>/.venv/bin/python -m pytest -p no:randomly -n 0 -q --timeout 100
<tests>`); the 10.24 s duration of the timeout test there shows the worktree's code was the code
under test. All probes ran on macOS; the commit has not been pushed, so no CI run covers the
Windows and Linux branches yet.

Counts: 1 must-fix, 6 should-fix, 3 minor.

## Findings

### U12-F1 (must-fix): a parse that holds the GIL defeats both the watchdog and the stdin exit; the child outlives a killed worker on macOS and Linux

| Field | Content |
|---|---|
| ID | U12-F1 |
| Severity | must-fix |
| Status | confirmed (probe) |
| Requirement | ING-103; plan choice 4 ("the child has its own watchdog ... and exits when its stdin closes, so it never outlives a killed worker"); Review Focus 3 ("no child outlives the job or a killed worker") |
| Where | `src/retrellysrag/ingest/parse_child.py:176-214` (the watchdog and the stdin reader are Python threads), `parse_child.py:253-255` |
| Scenario | Both guards are Python threads, so each needs the GIL to run. A parser call that stays inside C code holding the GIL (catastrophic backtracking in `re`, which never releases the GIL; a builtin loop such as `sum` over a large range; many C-extension calls) blocks both threads. While the worker is alive its own timeout kills the child (`kill_tree`). When the worker is killed (the case the two guards exist for), nothing ends the child on POSIX: it runs at full CPU until the C call returns, which for a backtracking regex on a hostile document is effectively never. On Windows the job object's kill-on-close covers it. |
| Evidence | Probe `test_probe_gil_holding_parse_outlives_watchdog_and_stdin`, two fakes in a direct child (`timeout_s = 2`, watchdog bound 12 s): `test:regex` (`re.match(r"(a+)+$", "a" * 60 + "b")`) and `test:gil` (`sum(range(10**14))`). For both, the child was still running 17 s into the request with stdin open (watchdog did not fire) and still running 6 s after its stdin was closed (the reader did not exit). Both cases passed the "still alive" assertions. |
| Suggested fix | Give the child a deadline the kernel enforces without the GIL: on POSIX arm `signal.setitimer(ITIMER_REAL, timeout_s + WATCHDOG_GRACE_S)` per request from the main thread with `SIGALRM` left at its default action (the kernel ends the process), and disarm after the answer; keep the thread watchdog as a second line. On Linux also consider `PR_SET_PDEATHSIG` (mind that it fires on the death of the spawning thread, not process). Exit test: the two probe fakes in a direct child with stdin left open; the child is gone within `PARSE_WATCHDOG_TEST_S` plus `PROCESS_GONE_S` on every system (the Windows branch through the pool and its job), and the test fails with the itimer removed. |

### U12-F2 (should-fix): on macOS and Linux a parse child's own children outlive it when it exits at stdin's end or by its watchdog

| Field | Content |
|---|---|
| ID | U12-F2 |
| Severity | should-fix |
| Status | confirmed (probe) |
| Requirement | ING-103; plan choice 4 and Review Focus 3 ("no child outlives the job or a killed worker") |
| Where | `src/retrellysrag/ingest/parse_child.py:201`, `:211`, `:213`, `:265`, `:268` (each exit is `os._exit` of the child alone); `src/retrellysrag/ingest/parse_pool.py:461-469` (no new session or process group) |
| Scenario | A parser starts a helper process (a converter, a sub-interpreter, `multiprocessing` workers). The worker is killed. The parse child sees its stdin end and calls `os._exit(EXIT_STDIN_CLOSED)`; its children are reparented to init and keep running. The same holds for the watchdog exit. The pool's own timeout and `close` paths are fine (`kill_tree`), and Windows is covered by the job object, so the gap is POSIX plus a dead parent. `test_child_exits_when_parent_dies__ING_103` uses `test:sleep` without `test.grandchild`, so it cannot see this. |
| Evidence | Probe `test_probe_grandchild_survives_stdin_close`: a direct child runs `test:sleep` with `test.grandchild`; its stdin is closed; it exits with `EXIT_STDIN_CLOSED` within 6 s; 2 s later the grandchild (one pid printed) is still running and not a zombie. |
| Suggested fix | Start each child in its own session on POSIX (`start_new_session=True`) and have every exit path of the child end its group first (`os.killpg(0, SIGKILL)` reaches the child too, so do it last); the pool may also `killpg` as a backstop to `kill_tree`. Exit test: the parent-dies test with `test.grandchild` set, asserting the whole marker tree is gone within `PARSE_PARENT_GONE_S`, failing when the group kill is removed. |

### U12-F3 (should-fix): a process that leaves the tree while holding the answer pipe turns a timeout into a hang of the whole pool

| Field | Content |
|---|---|
| ID | U12-F3 |
| Severity | should-fix |
| Status | confirmed (probe) |
| Requirement | ING-103 ("a crash, timeout or memory failure fails that document ... never the job"; the per-file limit); plan choice 4 (a compromised child must not harm the parent) |
| Where | `src/retrellysrag/ingest/parse_pool.py:403-405` (timeout calls `_retire` under the pool lock), `parse_pool.py:522-527` (`pipe.close()` on `stdout`), `parse_pool.py:303-316` (the reader blocks in `BufferedReader.read`) |
| Scenario | The child's protocol stream is a dup of fd 1 (`parse_child._private_streams`). A process forked from the child without `exec` keeps every fd; if it also leaves the tree (`setsid` and a second fork, as any daemonizing helper does, or a compromised child on purpose), `kill_tree` cannot find it, so the pipe's write end stays open and the reader thread stays blocked inside `BufferedReader.read`, which holds the reader object's lock. On timeout `_kill` calls `stdout.close()`, which waits for that same lock, while `_retire` holds the pool lock. So the timed-out `parse` does not return until the escaped process exits; every other slot's spawn, retire and `close()` wait on the pool lock meanwhile; and the blocked reader is a non-daemon thread, so it would also hold the worker process open at interpreter exit. |
| Evidence | Probe `test_probe_escaped_process_hangs_retire` (POSIX): a fake forks, the fork calls `setsid`, forks again and sleeps 20 s, the child then hangs. With `timeout_s = 2` the parse returned `ING_PARSE_TIMEOUT` after 20.08 s, and a call to `pool._child_pids()` (which takes the pool lock) 6 s into the parse did not return within 2 s. With an escapee that never exits, the parse and `close()` never return. |
| Suggested fix | Never close a pipe a live reader still reads, and never wait on a child's pipes under the pool lock: read the raw fd with `os.read` behind `select`/`poll` with a stop flag on POSIX (on Windows, `PeekNamedPipe` polling or `CancelSynchronousIo` on the reader thread), kill outside the lock, and bound every reader thread's life. Exit test: the probe as a test; the parse ends `ING_PARSE_TIMEOUT` within `PARSE_TIMEOUT_TEST_S` plus `PROCESS_GONE_S`, `_child_pids()` answers at once meanwhile, and `close()` returns while the escapee still runs. |

### U12-F4 (should-fix): the answer bound limits bytes, not the parent's memory; decoding amplifies about 22 to 25 times

| Field | Content |
|---|---|
| ID | U12-F4 |
| Severity | should-fix |
| Status | confirmed (probe) |
| Requirement | ING-103 (a memory failure fails the document, never the job); plan choice 4 (answer "at most `max(64 MiB, 4 × input size)`", "JSON (not pickle) keeps a compromised child from running code in the parent"; "keeps four workers within 16 GB") |
| Where | `src/retrellysrag/ingest/parse_pool.py:131-133` (`answer_limit`), `parse_pool.py:313` (`read_exact` keeps the parts and the joined body: twice the body), `parse_pool.py:160` (`json.loads` of the whole body before any shape check) |
| Scenario | A compromised or broken child answers with a body within the bound made of small containers, for example `[[],[],...]`. The parent reads it (two copies), then `json.loads` builds every container before `_decode_answer` sees that the top level is not an object. At the 64 MiB floor that is about 1.4 to 1.6 GiB in the parent per answer; for a 100 MiB input (`ingest.limits.max_file_bytes`) the bound is 400 MiB and decoding needs about 9 to 10 GiB. Four workers can do it at once. The worker, not the document, then fails with `MemoryError` or the system swaps, against the 16 GB baseline the plan's rationale names. |
| Evidence | Measured with `tracemalloc` on 8 MiB bodies (a scratch script, scaled down to spare the machine): `[[],...]` peaked at 180 MiB (22.6 times the body), `[{},...]` at 201 MiB (25.2 times). Decoding is linear in the body, so the 64 MiB and 400 MiB figures follow. |
| Suggested fix | Bound what decoding can allocate, not only the bytes: for example count the structural tokens (`[`, `{`, `,`, `:` outside strings) in one pass and refuse past a cap tied to the bound, or decode with a size-aware decoder; read into one preallocated `bytearray` (`readinto`) so the body is held once. The cap is a `[CAL]` value the coordinator may want in the plan. Exit test: a fake answering 64 MiB of `[],` within the byte bound is refused (`malformed_answer` or `answer_too_large`) with the parent's `tracemalloc` peak under a stated multiple of the bound, and the test fails with the cap removed. |

### U12-F5 (should-fix): the timeout test has no upper bound; a pool that waits five times `parse_timeout_s` passes it

| Field | Content |
|---|---|
| ID | U12-F5 |
| Severity | should-fix |
| Status | confirmed (planted fault) |
| Requirement | ING-103 (the per-file limit `ingest.limits.parse_timeout_s`); D-112; `.claude/rules/testing.md` ("a bound ... must still fail on a mutant that breaks the spec's bound, for example twice the stated interval") |
| Where | `tests/ingest/test_parse_pool.py:160-181` (only `elapsed >= PARSE_TIMEOUT_TEST_S - WINDOWS_TICK_S`); `src/retrellysrag/ingest/parse_pool.py:396` |
| Scenario | The test checks the error code and a lower bound. Any deadline below the child's own watchdog (12 s) still ends in `ING_PARSE_TIMEOUT`, so a pool that waits up to almost six times the configured limit passes. With the production limit of 300 s that mutant lets a hung parser hold a worker slot for 25 minutes. Fault F5 of the report (`join()` with no limit) is caught only because the watchdog then answers first with a different cause. |
| Evidence | Scratch worktree, one-line fault `deadline = time.monotonic() + self._timeout_s * 5`: `test_timeout_fails_document_and_kills_tree__ING_103` passed in 10.24 s (`2 passed` together with the F8 fault below). |
| Suggested fix | Assert the wait the pool grants, not only the outcome: spy on the reader's `join` (wrap `parse_pool.threading.Thread`) and assert its timeout is at most `timeout_s` measured from the request, or drive `parse_pool.time.monotonic` with a fake clock. Exit test: the `* 2` and `* 5` mutants fail. |

### U12-F6 (should-fix): an answer with a huge integer in a number field escapes as `OverflowError`, not `ING_PARSE_FAILED` with `malformed_answer`

| Field | Content |
|---|---|
| ID | U12-F6 |
| Severity | should-fix |
| Status | confirmed (probe) |
| Requirement | ING-103; plan "Error boundaries" (an answer "of the wrong shape": fail the document, `ING_PARSE_FAILED`, the child replaced); `ParseRunner.parse` raises `ING_PARSE_*` as a `RagError` |
| Where | `src/retrellysrag/ingest/parse_pool.py:159-168` (catches `RecursionError` and lets only `ValueError` reach the caller's handler at `:416`); the cause is `src/retrellysrag/ingest/blocks.py` `_float` (`math.isfinite` on an `int` past the float range raises `OverflowError`) |
| Scenario | A child answers with a 400-digit integer literal in any float field (`ocr_confidence`, a region coordinate, a box). `json.loads` gives a Python `int`; `_float` calls `math.isfinite`, which raises `OverflowError`; it is neither `ValueError` nor `RecursionError`, so it leaves `ParsePool.parse` raw. The document is then failed by Task 27's catch-all as `ING_DOCUMENT_FAILED` and counts toward the 25-document job streak, instead of `ING_PARSE_FAILED`, and the child is not retired. A parser of our own can produce it too: `to_json` accepts any `int`. |
| Evidence | Probe `test_probe_overflow_escapes_decode`: a valid answer decodes; the same answer with `ocr_confidence` set to `1` followed by 400 zeros raises `OverflowError` from `parse_pool._decode_answer`. |
| Suggested fix | Every failure to decode or shape-check the child's bytes is the child's: map any `Exception` from `_decode_answer` to `malformed_answer` (or at least add `OverflowError` and `TypeError`), and have `blocks._float` raise `ValueError` for an integer outside the float range. Exit test: a fake forging that answer gives `("ING_PARSE_FAILED", "malformed_answer")` and the child is replaced; it fails with the mapping removed. |

### U12-F7 (should-fix): the "silent before ready" branch of the start handshake has no test

| Field | Content |
|---|---|
| ID | U12-F7 |
| Severity | should-fix |
| Status | confirmed (exact reasoning) |
| Requirement | ING-103; plan "Error boundaries" (the spawn row, retried by Task 29); D-112 and `.claude/rules/testing.md` ("every guard or branch the code adds for a named ... failure has a test that fails when that guard alone is removed") |
| Where | `src/retrellysrag/ingest/parse_pool.py:485-502` (`reader.join(START_TIMEOUT_S)`, the `ready is True` check); `tests/ingest/test_parse_pool.py:300-321` |
| Scenario | The module docstring names two start failures: a child that "ends or stays silent before it reports ready". The spawn test covers only a child that exits (`sys.exit(5)`). No test has a child that stays alive and sends nothing, or sends a frame that is not `{"ready": true}`. The fault `reader.join(START_TIMEOUT_S)` to `reader.join()` makes a silent child hang the caller for ever, and dropping the `hello.get("ready") is True` check accepts any first frame; no test fails on either. |
| Evidence | Reading: the only child scripts that reach `_await_ready` in the tests are `parse_fakes.py` (sends ready) and `broken.py` (exits), so neither branch is reached. |
| Suggested fix | Add a case with a script that sleeps without writing and `START_TIMEOUT_S` lowered through `monkeypatch` (it is read at call time), expecting `spawn_failed` within the lowered limit plus `PROCESS_GONE_S` and no child left; and one whose first frame is `{"ready": false}`. Exit test: both faults above fail it. |

### U12-F8 (minor): `-I` is checked only in the test form of the command; the production form can lose it with every test passing

| Field | Content |
|---|---|
| ID | U12-F8 |
| Severity | minor |
| Status | confirmed (planted fault) |
| Requirement | ING-103, SEC-090; plan choice 4 (`python -I -m retrellysrag.ingest.parse_child`) |
| Where | `src/retrellysrag/ingest/parse_pool.py:148`; `tests/ingest/test_parse_pool.py:455-463` |
| Scenario | The isolation test's production half plants `json.py` and a `retrellysrag/` package in the parent's working directory and `PYTHONPATH`; the scrubbed environment and the private working directory already keep both out, so that half passes without `-I`. The flag assertions run only in the test form (the probe fake). A change that keeps `-I` for the test form only passes the whole file. The impact is defence in depth (user site, `PYTHON*` variables a future change might pass), hence minor. |
| Evidence | Scratch worktree, fault `return [_interpreter(), *(["-I"] if test_files else []), *entry, *limits, *rest]`: `test_child_is_isolated_from_working_directory__ING_103__SEC_090` passed. |
| Suggested fix | In the production half, assert `-I` in the running child's command line (`psutil.Process(pid).cmdline()`; on Windows the launcher's), or assert `_child_command` of the production form exactly. Exit test: the fault above fails. |

### U12-F9 (minor): a failure to start the child's second thread leaves the non-daemon watchdog running; the child never exits

| Field | Content |
|---|---|
| ID | U12-F9 |
| Severity | minor |
| Status | confirmed (probe) |
| Requirement | ING-103; plan choice 4; the report's claim (deviation 2) that "every way out of the child's loop ends the process with `os._exit`" |
| Where | `src/retrellysrag/ingest/parse_child.py:249-256` (`_limit_memory`, `_private_streams` and both `Thread.start` calls are before the `try` whose `finally` calls `os._exit`) |
| Scenario | Under the Linux `RLIMIT_AS` limit, or a thread limit, `Thread.start` of the stdin reader raises `RuntimeError: can't start new thread` after the watchdog thread has started. The exception leaves `serve`, interpreter shutdown joins the watchdog, which waits on its condition for ever. With the parent alive the 60 s handshake ends it (`spawn_failed`); with the parent dead it is an orphan with no stdin reader. |
| Evidence | Scratch script: `threading.Thread.start` patched to raise on its second call, then `parse_child.serve([...])` with stdin at EOF; the process was still running 8 s later (the traceback on stderr shows the raised error). |
| Suggested fix | Start both threads (and set up the streams) inside the `try`, so the `finally: os._exit(EXIT_ABORTED)` covers them. Exit test: the same patched start in a child script ends with `EXIT_ABORTED` within `PROCESS_GONE_S`. |

### U12-F10 (minor): `_direct_child` starts a process and asserts the handshake with no clean-up on failure

| Field | Content |
|---|---|
| ID | U12-F10 |
| Severity | minor |
| Status | confirmed (exact reasoning) |
| Requirement | `.claude/rules/testing.md` ("every test that starts a process stops it in a `finally` or fixture, tree and all") |
| Where | `tests/ingest/test_parse_pool.py:477-495` |
| Scenario | If the ready frame is missing or wrong (the code under test broken, a slow import on a runner), the `assert` raises before the caller's `try` begins, so the child started by `Popen` is never stopped; on Windows its launcher tree stays, and it holds the test's `tmp_path`. |
| Evidence | Reading: `_direct_child` returns `proc` only after the assertion; the callers' `try ... finally: procs.stop(proc)` starts after it returns. |
| Suggested fix | Wrap the handshake in `try`/`except BaseException: procs.stop(proc); raise`. Exit test: none needed beyond review; a planted handshake failure leaves no process. |

## Judgements asked for

- **Choice 4's test path.** `_test_parser_files` is a private constructor keyword; nothing in
  `src/` passes it (no other module constructs `ParsePool` yet), no configuration key or
  environment variable reaches it, and `parse_child.main` always passes `extra_parsers={}`. The
  test file is run as a script under `-I` and is not part of the package. A production caller can
  reach the test path only by passing the keyword on purpose. Sound; Task 27 and Task 29 should
  keep the keyword out of any `**kwargs` plumbing from configuration.
- **The start handshake and `spawn_failed`.** An `OSError` at spawn or job assignment and a child
  that exits before ready both give `ING_PARSE_FAILED` with `detail["cause"] = "spawn_failed"`,
  tested. The silent and wrong-frame branches are not (U12-F7). A child killed by `close` during
  the handshake also reports `spawn_failed`, which Task 29 will retry after the pool is closed;
  Task 29 should check `closed` before retrying.
- **No daemon threads; `os._exit` on exit.** No daemon thread in either module. Every exit from
  the loop is `os._exit`, except a failure before the `try` (U12-F9). The guards themselves need
  the GIL (U12-F1).
- **"At most 4".** ING-103 writes "(`ingest.parse_workers`, 0 = cores minus one, at most 4
  `[CAL]`)". The clause can be read either way. For the implementer's reading: spec 03's key table
  and spec 12's row give the key no maximum, and the cap sits next to the automatic rule. Against
  it: plan choice 4 sizes memory for "four workers within 16 GB", and a set value of 16 means 16
  children of up to 2 GiB each. The words do not settle it. The reading is defensible, but the
  coordinator should state it in ING-103 (a spec clarification with a CH row) or add a maximum to
  the key.
- **The three planted faults not run locally.** Each test branch asserts the behaviour, so CI
  would catch each fault once the commit is pushed:
  - Windows kill-on-close (`flags = 0x2000` to `0`). `test_child_exits_when_parent_dies__ING_103`
    suspends the parse child's whole tree (`procs.suspend_tree` on the launcher) before killing
    the parent. A suspended child cannot read its stdin or run its watchdog, so only the job can
    end it within `PARSE_PARENT_GONE_S`. The memory flag stays set under this fault, so it
    isolates kill-on-close.
  - Windows memory limit (`0x100` removed). The 1.5 GiB `bytearray` then succeeds on a hosted
    runner, and `_parse_error` fails with "DID NOT RAISE".
  - Linux `RLIMIT_AS` (`_limit_memory` returns at once). `probe["rlimit_as"] == limit` fails
    first.

  They stay open until a CI run on Windows and Linux shows them failing, as the report says. As
  of this review e4c653d has not been pushed.
- **Test hygiene.** Every test that starts a child is `slow`. Timings come from
  `tests/support/timing.py`, with reasons. The watchdog test's upper bound (`proc.wait(12 + 8)`)
  fails the twice-the-grace mutant. Lower bounds allow one Windows tick. Processes are stopped in
  a `finally` or the `make_pool` teardown, except in `_direct_child` (U12-F10). The timeout test
  lacks an upper bound (U12-F5).

## Checked and found sound

- The scrubbed environment (`env=scrubbed_env()`) and its test. The planted names cover a secret
  word, a provider-style name, `PYTHONPATH` and a project variable. The macOS-added name is
  allowed with its reason. The SEC-121 offline flags are asserted.
- The private working directory, created through `private_dir` (SEC-220, mode `0700` asserted on
  POSIX) and removed after every kill and at `close`. Stderr goes to the null device.
- The timeout path: measured from the request, after the ready handshake. It raises
  `ING_PARSE_TIMEOUT` with cause `timeout`, kills the tree through `kill_tree` (each process
  suspended before its children are read), and the next request starts a new child. The test
  includes a grandchild.
- Crash and malformed-answer handling for the eight forged answers: exit, `MemoryError`, not
  JSON, wrong shape, a foreign code, deep nesting (`RecursionError` mapped), a free-text exception
  name, `SystemExit`. Each fails only that document, and the child is replaced. The stale-frame
  design of the forged fakes proves replacement. `CHILD_CODES` is an allow-list. The exception
  name is a bounded identifier. No path or document text enters `detail`.
- The size bound is refused at the header, before any body is read or decoded. The header-only
  case hangs the child, so a pool that read on would time out. Four times the input is asserted
  at the exact boundary.
- The private protocol streams: fd 0 points at the null device and fd 1 at stderr, so a parser's
  print or stdin read cannot touch a frame (faults F16 and F17 of the report).
- `close` kills a busy child's tree as well as idle ones. The `with` block closes after a caller
  exception. A parse after `close` raises `RuntimeError`. A dead idle child is replaced without
  failing the document.
- Workers: `resolve_workers` rejects negative values, the automatic value is cores minus one
  capped at 4, and two children parse at once (rendezvous).
- The Windows `_Job` layout: `JOBOBJECT_BASIC_LIMIT_INFORMATION`, `IO_COUNTERS` and
  `JOBOBJECT_EXTENDED_LIMIT_INFORMATION` match the Windows SDK field order and types. The flags
  `0x2000` and `0x100`, information class 9, and the `OpenProcess` access rights for
  `AssignProcessToJobObject` are correct. The handle is not inheritable. The process starts
  suspended (`CREATE_SUSPENDED | CREATE_NO_WINDOW`, operator precedence correct), so the venv
  launcher joins the job before it can start the real interpreter. A failed assignment kills the
  child and reports `spawn_failed`.
- The memory-limit test's three branches, and the stated macOS gap. On Linux the hard limit is
  never raised above an existing hard limit.
- `InlineParseRunner` gives the same result and codes as a production child for `text`, an
  unknown format and a missing file.
- The report's 26 planted faults are recorded with the fault, the command and the result. The
  test names it cites exist (16 functions).

## Audit

| Finding | Outcome |
|---|---|
| U12-F1 | Fix now, in FB-U16: on POSIX a per-request `setitimer` with `SIGALRM` at its default action ends a child whose parse holds the GIL, at the watchdog bound. While the GIL is held, a child whose parent died lives at most to that bound; plan choice 4 says so (CH-101) |
| U12-F2 | Fix now, in FB-U16: each child starts in its own session on POSIX, and every exit path, the child's own included, kills its process group |
| U12-F3 | Fix now, in FB-U16: no blocking close or join under the pool lock; the tree is killed by group and the reader is joined with a bound |
| U12-F4 | Fix now, in FB-U16: the answer is capped at a flat 64 MiB `[CAL]` (a larger one is `ING_PARSE_FAILED`, cause `answer_too_large`) and answers are decoded one at a time, so the parent's peak stays near one decoded answer; plan choice 4 changed (CH-101) |
| U12-F5 to U12-F10 | Fix now, in FB-U16 |
| "At most 4" | The reading stands (the cap is on the automatic value); spec 03 ING-103 gets a clarifying clause once the spec edit in flight is committed |

## Re-review of FB-U16

Unit: fix round FB-U16, commit 36dbe6d (`ingest/parse_pool.py`, `ingest/parse_child.py`,
`tests/ingest/test_parse_pool.py`, `tests/support/parse_fakes.py`,
`tests/support/parse_pool_parent.py`, the parse-pool region of `tests/support/timing.py`), against
the Audit above and plan choice 4 as changed by CH-101 and CH-105. Report: the FB-U16 section of
`docs/plans/reports/m1-p2-task-16.md`. The reviewed files are unchanged at the time of writing.

Method: read the diff, the report's FB-U16 section with its eight deviations, choice 4 and Task 16
of the plan, ING-103, `security/subproc.py` (`kill_tree`), and both modules and the tests in full.
All probes and planted faults ran in one uniquely named scratch worktree at HEAD (removed
afterwards), with `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<wt>/src:<wt> <repo>/.venv/bin/python -m
pytest -p no:randomly -p no:cacheprovider -q --timeout 120 <tests>`. Probe tests lived only under
`tests/_review_u12rr/` of that worktree. A planted fault in `ANSWER_LIMIT_BYTES` failed the size
test there, so the worktree's code was the code under test. The baseline gave `23 passed in
28.67s` (`-n 4`). No `parse_child` or fake process was left afterwards. macOS only; Python 3.13,
plus one 3.12 run (below).

Counts: 0 blocker, 1 major (U12-R1), 4 minor (U12-R2 to U12-R5; U12-R5 unverified).

### The first round's findings, checked

Each fix is in place. Each test was rerun here against its planted fault, one change at a time.
Every fault below failed its test.

| Finding | Fixed | Planted fault and result (this review) |
|---|---|---|
| U12-F1 | Yes: per-request `setitimer` with `SIGALRM` at `SIG_DFL`, `ALARM_LAG_S` after the watchdog's bound | `_arm_alarm` body under `if False:`: both GIL cases fail (`TimeoutExpired`). `SIGALRM` given a Python handler: both fail |
| U12-F2 | Yes: new session per child; `_leave` kills the group; the pool signals the group | `_leave`'s leader check `if False:`: the parent-dies, watchdog and stdin tests fail. `start_new_session=False`: the parent-dies and group tests fail. Final group `SIGKILL` replaced by `pass`: the group test fails. `_leave`'s `time.sleep(1.0)` replaced by `pass`: the watchdog and stdin tests fail |
| U12-F3 | Yes: polled raw reads, a stop flag, kills outside the pool lock | `poll(-1)`; `_kill` without `child.stop.set()`; `_retire` killing inside the lock: the escapee test fails on each |
| U12-F4 | Yes: flat 64 MiB, one buffer, one decode at a time | `with _DECODE_LOCK:` replaced by `if True:`: the decode test fails. `READ_CHUNK_BYTES` set to 64 MiB: the size test fails |
| U12-F5 | Yes (test only) | Deadline `* 2`: fails (`assert ... <= ... + 2 + 0.5`). Early-timeout mutants (`* 0.75`, `* 0.5`, `- 0.9`) also fail, on the lower bound |
| U12-F6 | Yes | `except Exception` narrowed to `except RecursionError`: the crash test fails (`OverflowError`) |
| U12-F7 | Yes (tests only) | `reader.join()` with no limit; any dict accepted as ready: the start test fails on each |
| U12-F8 | Yes (test only) | `-I` only in the test form: the isolation test fails |
| U12-F9 | Yes | `try:` moved below `reader.start()` (the implementer's two-line form): the thread-start test fails (`TimeoutExpired`, 8 s) |
| U12-F10 | Yes: `_direct_child` stops the child on a failed handshake | By reading; the report's P10 run covers it |

### U12-R1 (major): the two guards of deviation 7 have no failing test, and a cheap test exists for each

| Field | Content |
|---|---|
| ID | U12-R1 |
| Severity | major |
| Status | confirmed (planted faults and probes) |
| Requirement | ING-103 (U12-F3's fix); D-112; `.claude/rules/testing.md` ("every guard or branch the code adds for a named race or failure has a test that fails when that guard alone is removed") |
| Where | `src/retrellysrag/ingest/parse_pool.py:702` (`close_now = not child.busy` in `_kill`), `parse_pool.py:676` (`_release` keeps the pipes when the reader did not leave); report, "Guards without a failing test" |
| Scenario | The design depends on one rule: a child's pipes are closed once, by whoever finishes last, never while a reader polls them. A closed descriptor can be reused by the next `open` in the process, for example a SQLite file opened by the lease thread. A reader that still polls that number would then read the wrong file. The report says no test can produce the race. A white-box test can check the rule directly instead of waiting for the race. |
| Evidence | Fault A, `_kill`'s `close_now = not child.busy` replaced by `close_now = True`: the whole file passes (`23 passed in 28.51s`). Fault B, `_release`'s `if not reader_left:` replaced by `if False:`: the whole file passes (`23 passed in 28.55s`). Two probes, each about 1.5 to 2.5 s, pass on HEAD. Each wraps `_read_answer` (which descriptors have a reader inside) and `_close_pipes` (records each close, a second close, and a close under a live reader). The first probe runs a timeout of `test:sleep` and `close()` during a busy parse; it fails under fault A. The second runs a timeout of `test:escape` (an escapee holds the pipe, so the reader sees no hang-up), with `KILL_WAIT_S` lowered to 0.5 s and the reader's stop flag wrapped so the reader notices it only when the test lets go; it fails under fault B. A first form of the second probe used `test:sleep` and passed under fault B: the killed child's hang-up let the reader leave on its own, so an escapee is needed. |
| Suggested fix | Add both probes as `slow` tests in `tests/ingest/test_parse_pool.py`, with their checks: each child's pipes closed exactly once, never while a reader of that descriptor is inside `_read_answer`, and left open while a reader has not left. Exit test: faults A and B each fail one of them. |

### U12-R2 (minor): an exception other than `_RequestFailed` in `parse` leaves the child in its slot with a live reader; the next document times out

| Field | Content |
|---|---|
| ID | U12-R2 |
| Severity | minor |
| Status | confirmed (probe) |
| Requirement | ING-103 ("a crash, timeout ... fails that document"); the module docstring ("no reader ever holds a closed descriptor") |
| Where | `src/retrellysrag/ingest/parse_pool.py:471-479` (`reader_left = True` by default; only `_RequestFailed` is handled); `parse_pool.py:649` (`_await_ready`'s `reader.start()`, outside any handler) |
| Scenario | A `KeyboardInterrupt` or `SystemExit` (a signal handler in the caller's thread) arrives while `parse` waits in `reader.join`. The `finally` calls `_release(child, reader_left=True)`: the child becomes idle in its slot, not killed, still parsing the interrupted document, with its reader thread still in the pipe. If the caller goes on, the next document on that slot goes to a child still busy with the old parse. It waits the full `parse_timeout_s` (300 s in production) and fails `ING_PARSE_TIMEOUT`, though it was not at fault. Two readers then share one pipe: when the old answer arrives late, either reader may take it, so one document's result could be decoded as another's. If the caller instead closes the pool, `_kill` sees `busy` false and closes the pipes at once, while the stale reader may still be polling them. A `RuntimeError` from `reader.start()` in `_await_ready` (a thread limit) is similar: the child stays in its slot marked busy, and its unread ready frame is taken as the next request's answer (`malformed_answer`). No caller exists yet (Task 27). |
| Evidence | Probe: `parse_pool.threading.Thread.join` raises `KeyboardInterrupt` once for the `parse-answer` thread during `test:sleep` (pool timeout 2 s). Afterwards `_child_pids()` still lists the child, one `parse-answer` thread is alive, and the next `parse("text", ...)` ends `ING_PARSE_TIMEOUT` (cause `timeout`) after 2.02 s. The two-reader mix-up and the close under the stale reader follow by reading; they were not run. |
| Suggested fix | In `parse`, and around `_await_ready` in `_ready_child`, handle `BaseException` apart from `_RequestFailed`: set `child.stop`, `_retire` the child, join the reader with `KILL_WAIT_S`, call `_release` with the true `reader_left`, then re-raise. Exit test: the probe asserts the child is gone from its slot, no `parse-answer` thread is left, and the next `text` parse succeeds; it fails on HEAD. |

### U12-R3 (minor): the group `SIGKILL` is sent after `kill_tree` has reaped the child; deviation 6's safeguard does not hold

| Field | Content |
|---|---|
| ID | U12-R3 |
| Severity | minor |
| Status | confirmed (probe) |
| Requirement | ING-103; plan choice 4 (CH-101, the group kill); report deviation 6 ("The group signals are sent only while `Popen` has not reaped the child") |
| Where | `src/retrellysrag/ingest/parse_pool.py:691-699`; `src/retrellysrag/security/subproc.py:94` (`psutil.wait_procs` reaps a child of ours, as its docstring says) |
| Scenario | `group` is computed from `child.proc.returncode`, which only `Popen` sets. `kill_tree` reaps the child through `psutil`, so `returncode` stays `None` and the final `os.killpg(pid, SIGKILL)` runs after the pid is free. If no member of the group is left, the number is free as a pid and as a group id. A process given that pid in the same moment, and made a group leader, would be killed. One candidate is a parse child that another slot is starting with `start_new_session=True`, in another thread. This needs the pid counter to wrap in that window, so the risk is low. But the report states a safeguard that the code does not provide. Conversely, a child that `_ready_child` finds dead has been reaped by `poll()`, so `group` is false and no group kill is sent. Processes a parser left in that group (their group id is still reserved while they live) are not killed. |
| Evidence | Probe: `_signal_group` wrapped to call `os.waitpid(pid, WNOHANG)` first, on a timeout of `test:sleep`. Recorded: `SIGSTOP` with `unreaped (0, 0)`, then `SIGKILL` with `already reaped` (`ChildProcessError`). |
| Suggested fix | Send the group kill while the child is still unreaped (a zombie still holds its pid and its group id): `SIGSTOP` the group, suspend and collect the tree, `SIGKILL` the group, kill the collected tree, then wait. That means splitting `kill_tree` into a collect step and a kill-and-wait step, or giving it a hook before its wait. Then correct deviation 6's text. Exit test: the probe above asserts the group `SIGKILL` is sent while `waitpid(pid, WNOHANG)` still reports the child unreaped; it fails on HEAD. |

### U12-R4 (minor): Task 16 of the plan still states the old answer bound

| Field | Content |
|---|---|
| ID | U12-R4 |
| Severity | minor |
| Status | confirmed (reading) |
| Requirement | Plan choice 4 as changed by CH-101 (a flat 64 MiB); `docs/README.md` conventions (living documents say what is true now) |
| Where | `docs/plans/2026-12-10-m1-p2-ingestion.md:1496` |
| Scenario | Task 16's test list says `test_answer_size_bound__ING_103` refuses "an answer over `max(64 MiB, 4 × input)`". Choice 4, the code and the test now use a flat 64 MiB. A later task or reviewer reading Task 16 would expect a bound that grows with the input. |
| Evidence | `grep` finds the old form only in that line. |
| Suggested fix | Edit the bullet in place to "an answer over 64 MiB `[CAL]`, whatever the input's size (CH-101)" and add a CH row. Exit test: none beyond review. |

### U12-R5 (minor, unverified): two tests need the escape fake's two nested process starts to finish inside the 2 s parse timeout

| Field | Content |
|---|---|
| ID | U12-R5 |
| Severity | minor |
| Status | unverified (measured on macOS only) |
| Requirement | `.claude/rules/testing.md` (nothing that flakes on a loaded runner; a failure seen only in CI) |
| Where | `tests/ingest/test_parse_pool.py:855-871` and `:908-917`; `tests/support/parse_fakes.py:174-204` |
| Scenario | `test_escaped_pipe_holder_cannot_hang_the_pool__ING_103` (first part) and `test_kill_reaches_the_group_beyond_the_tree__ING_103` use `timeout_s = PARSE_TIMEOUT_TEST_S` (2 s), counted from the request. Within that time the fake must start an intermediate Python, which starts the escapee Python. Each start on Windows is a venv launcher plus an interpreter. The fake then waits for a ready file and writes its marker. If that takes over 2 s, the pool kills the child first and no marker is written. The first test then fails after 60 s waiting for the escapee; the second fails `assert escapees`. |
| Evidence | Probe: request-to-marker time of `test:escape` on this Mac, three runs: 0.17, 0.16 and 0.16 s. All the timing-sensitive tests also passed here with 36 CPU-bound processes on 18 cores. Windows times were not measured; four interpreter starts on a loaded hosted Windows runner may come near 2 s. |
| Suggested fix | Do the escape setup under a generous timeout and use the short one only for the hang. For example, a first `test:escape_setup` request with `pool._timeout_s` set to `PARSE_GENEROUS_TIMEOUT_S`, then the hanging request at `PARSE_TIMEOUT_TEST_S`; or a fake that sets up at its first request and hangs at its second. What settles it: the call durations of these two tests in a Windows CI run. |

### Asked for, and found sound

- **Non-blocking readers.** On POSIX, `os.read` runs only after `poll` reports the descriptor
  ready, so it never blocks on a pipe with one reader. A hang-up or `POLLNVAL` is read as the
  pipe's end, and the stop flag is checked before every poll. On Windows, `PeekNamedPipe`'s
  argument types match the API, `msvcrt.get_osfhandle` gives the handle, and `os.read` asks for no
  more than is waiting. A failed peek (writers gone) or `EBADF` is the pipe's end.
  `select.poll`, `signal.SIGSTOP`, `os.killpg`, `os.getpgrp` and `signal.setitimer` are reached
  only on POSIX branches. The annotation `select.poll | None` is not evaluated (postponed
  annotations), so the module imports on Windows.
- **Kills outside the pool lock.** `_retire` and `close` detach children under the lock and kill
  them outside it; each child is killed by exactly one caller. The one exception is the Windows
  job-assignment failure in `_spawn`. It kills a suspended process under the lock, but the waits
  are bounded and the path is rare; the module docstring's "no kill ... under it" should note it.
- **Pipes closed once.** The `busy`/`killed` handshake under `child.guard` gives exactly one close
  in every ordering of `_kill` and `_release`. A child whose reader is left behind is never in a
  slot. Proven by the U12-R1 probes, apart from the interrupt case of U12-R2.
- **No hang without bound.** Every join and wait is bounded (`START_TIMEOUT_S`, the deadline,
  `KILL_WAIT_S`, `kill_tree`'s 5 s). The request write (deviation 7) is a few hundred bytes to a
  child whose stdin reader runs between requests. It could block only with a request larger than
  the pipe's buffer, which the pool does not build.
- **The alarm's margin.** The alarm is armed after the watchdog and 2 s later. While the GIL is
  free, the watchdog wakes within milliseconds. Under 2x CPU oversubscription the watchdog,
  stdin, GIL, escapee, group, timeout, start and decode tests passed (`9 passed`). With
  `ALARM_LAG_S = 0` the watchdog test still passed, so the 2 s value is a `[CAL]` margin no test
  pins. Its sign and the GIL bound are pinned (P1b; the GIL test's lower bound). Plan choice 4
  matches the code (CH-105).
- **The orphaned group.** Killing the group's leader does not send the group `SIGHUP` and
  `SIGCONT` (the leader's parent is in another session). Checked on macOS: a `SIGSTOP`ped member
  stays stopped after its leader is killed. The kernel condition on Linux is the same.
- **`_leave`'s group kill and 1 s sleep.** The kill is sent only when the child leads its group.
  On Linux the group exit is fixed as `SIGKILL` before `os._exit`. On macOS the sleep lets the
  late delivery land (P2d fails without it). The sleep costs at most 1 s, only on a path where
  the child ends itself.
- **Deep nesting in a non-main thread.** The 200,000-deep answer decoded in a thread at the
  default stack size gives `RecursionError`, mapped to `malformed_answer`, on Python 3.13.18 and
  3.12.16 (macOS). No crash.
- **Windows branches, by reading.** The job layout and the suspended start are unchanged from the
  first review. If the venv launcher puts itself in a job of its own that allows silent
  breakaway, the documented nested-job rule says the interpreter breaks away only up to the
  pool's job, which does not allow breakaway, so it stays in the pool's job. This is not
  verified on Windows; CI's memory-limit and parent-dies tests on Windows would show a failure. The escape fake's Windows form passes the pipe by handle inheritance (`close_fds=False`)
  and keeps the escapee in the pool's job. The status helper (`_ended_by_itself`) expects the
  plain exit codes on Windows. The `cmdline()` check reads the launcher's arguments, which carry
  `-I -m retrellysrag.ingest.parse_child`. Nothing found that CI would trip on first, apart from
  U12-R5.
- **Test hygiene.** Every test that starts a process is `slow`, and stops it in a `finally` or
  the `make_pool` teardown. The new timings are named in `tests/support/timing.py` with reasons.
  The timeout's upper bound is measured from the request write (spy) and is computed rather
  than waited, so load does not move it. The parent-dies bound is measured from the kill. No
  test was deleted. Every test the report names exists, and each has a planted-fault record.

## Audit of the FB-U16 re-review

U12-F1 to U12-F10 are closed.

| Finding | Outcome |
|---|---|
| U12-R1 | Fix now, in FB-U16b (the second round on U12): the reviewer's two probes become tests, each failing its guard's fault |
| U12-R2 | Fix now, in FB-U16b: an exception that is not an `Exception` while `parse` waits, and a thread-start failure in `_await_ready`, retire the child and leave its slot clean; the next document is unaffected |
| U12-R3 | Fix now, in FB-U16b: the group kill is sent before the wait that reaps the child |
| U12-R4 | Fixed by the coordinator: Task 16's test line names the flat 64 MiB bound (CH-101) |
| U12-R5 | Fix now, in FB-U16b: the two tests take a timeout that leaves a loaded Windows runner room, and still fail their faults; CI at C2 checks the Windows legs |
| Docstring | FB-U16b names the one bounded kill under the lock (the Windows job-assignment failure) in the module docstring |

## Audit of FB-U16b

FB-U16b (`9100ab3`) fixes U12-R1, R2, R3, R5 and the docstring item against the invariant, with cases C1 to C14 written first (`docs/plans/reports/m1-p2-task-16.md`, FB-U16b). The pipes of a killed child are closed once, by whichever of `_kill`, `_release` and the reader is last done with it (`_settle`). `parse` and `_ready_child` retire the child on any `BaseException`. The group is killed before the reap.

| Point the report raises | Decision |
|---|---|
| A three-party close instead of the suggested join plus `reader_left` | Accepted: it keeps the invariant without a wait that can block, and faults FA and FB prove both halves |
| The tree-and-group kill stays in `parse_pool.py`, not a split of `security/subproc.py` | Accepted: it is a local use of `kill_tree`, and MST-020's scan already sees the pool's launches |
| No `os.waitid` (missing on macOS 3.12); a `psutil` handle taken at spawn instead | Accepted |
| Four guards have no failing test, among them `_settle`'s `not child.closed` | Accepted: each has its reason in the report. `not child.closed` is defence in depth, since each party settles a child at most once |
| The timeout test still starts one grandchild inside its 2 s timeout | Kept for now: Windows CI at C2 shows whether it holds. If it flakes there, set it up outside the timeout, as R5 did for the escape tests |
| A second interrupt during the cleanup itself can still escape | Accepted: a second Ctrl-C during the cleanup asks to stop at once. The process ends, and with it the pool's children (the group and, on Windows, the job) |

Next: a short re-review of FB-U16b against C1 to C14. A new must-fix there goes to the owner.

## Re-review of FB-U16b

Unit: fix round FB-U16b, commit 9100ab3 (`ingest/parse_pool.py`, `tests/ingest/test_parse_pool.py`,
`tests/support/parse_fakes.py`, the parse-pool region of `tests/support/timing.py`), against the
invariant and cases C1 to C14 in the FB-U16b section of `docs/plans/reports/m1-p2-task-16.md`,
the audit of the FB-U16 re-review and of FB-U16b above, plan choice 4 (CH-101, CH-105) and
ING-103. The reviewed files are unchanged at the time of writing.

Method: read the diff, the report's FB-U16b section, `parse_pool.py`, `parse_child.py` and
`security/subproc.py` in full, and every new or changed test. Probes and planted faults ran in a
scratch worktree at HEAD, one fault at a time from a saved copy of `parse_pool.py`, with
`PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<wt>/src:<wt> <repo>/.venv/bin/python -m pytest -p
no:randomly -p no:cacheprovider --timeout 120`. One probe also ran in a second worktree at the
commit before 9100ab3. Probe tests lived only under `tests/_review_u16b/` of the scratch worktree.
Both worktrees were removed, and `pgrep` found no `parse_child` or `parse_fakes` process
afterwards. macOS, Python 3.13 only.

Counts: 0 must-fix, 1 should-fix (U12-S1), 2 minor (U12-S2, U12-S3).

### The cases, checked

| # | Test that proves it | Planted fault rerun here, and result |
|---|---|---|
| C1 | every parse test (`_assert_plain` after each failure case) | base case |
| C2 | timeout test; slow reader `[timeout]`; reader still in the pipe; group before reap | FB (`and not child.reading` dropped): still-in-the-pipe fails. FN (child reaped before the group `SIGKILL`): group-before-reap fails |
| C3, C4, C6 | the crash test | not rerun (P6 unchanged since the FB-U16 re-review) |
| C5 | size bound | not rerun (P4 unchanged) |
| C7 | spawn failure; silent or wrong start | not rerun (P7a, P7b unchanged) |
| C8 | start failure `[parse-ready]`, `[parse-answer]` | in the 12-test baseline; not planted here (FE2, FF2, FU in the report) |
| C9 | interrupt (three cases); slow reader `[interrupt]` | FE (`except BaseException` → `except Exception` in `parse`): 3 failed (two interrupt cases and the slow-reader case), 1 passed (`[parse-ready]`, which FF covers) |
| C10 | late reader (`..._retired_reads_nothing`) | FD (`if child.closed` → `if False`): fails, `the late reader read a closed pipe` |
| C11 | escapee; reader still in the pipe | not rerun (FI to FL unchanged in form) |
| C12 | close during a parse | FA (`_kill` closes the pipes itself): fails. FC (`not child.busy` dropped): fails, `parse_inside: True` |
| C13 | dead idle; group before reap (second part) | FO (`_has_ended` → `proc.poll() is not None`): fails after 8 s, member not gone |
| C14 | the first round's tests | not rerun |
| (all) | reader settles on leaving | FR (`_reader_main`'s `_settle` → `pass`): close-during and still-in-the-pipe fail |
| (none) | `_settle`'s `not child.closed` | FV: `35 passed`, as the report states |

Baseline of the twelve invariant items: `12 passed in 4.61s` (`-n 4`). Each rerun fault failed its
test, so the report's records hold where checked. Two cases sit outside the table and the tests:
an exception between the group `SIGSTOP` and the group `SIGKILL` (U12-S1), and an interrupt in
`_ready_child` after the new child is placed but before its ready handshake (U12-S2).

### U12-S1 (should-fix): an error from one subtree's kill skips the group `SIGKILL`; the child and its group are left stopped, alive and out of every slot

| Field | Content |
|---|---|
| ID | U12-S1 |
| Severity | should-fix (a regression this round brought in) |
| Status | confirmed (probe, red on HEAD, green on the commit before 9100ab3) |
| Requirement | ING-103 (a timeout or crash kills the child's tree); plan choice 4 (CH-101, the group kill); the invariant ("retired: its whole process group and tree gone") |
| Where | `src/retrellysrag/ingest/parse_pool.py:519-527` (`_kill_child_tree`: `SIGSTOP`, the `kill_tree` loop, then the group `SIGKILL`, with no `try`/`finally`); `parse_pool.py:786-789` (`_kill` catches `psutil.Error` after the whole function); `src/retrellysrag/security/subproc.py:78-79` (`kill_tree` lets `AccessDenied` and any other `psutil.Error` but `NoSuchProcess` propagate, before it kills anything) |
| Scenario | A parse child times out while a process under it cannot be signalled by the pool (for example a program that set all its user ids, such as `sudo` running a command; a compromised parser can arrange this). `_kill_child_tree` sends `SIGSTOP` to the group, then `kill_tree` on that subtree raises `AccessDenied` from `suspend()`. The loop ends there: later subtrees are not killed (and processes already suspended by `kill_tree` stay suspended), and the group `SIGKILL` on line 526 is never sent. `_kill` logs a warning, closes the pipes, waits `KILL_WAIT_S` (10 s) for a child that is stopped, logs again, and removes the directory. The child, with its memory (up to the 2 GB limit), stays alive and stopped, with every member of its group, until something sends `SIGCONT` or `SIGKILL`; an own-session process in a later subtree keeps running. Before this round the group `SIGKILL` came after `kill_tree`'s `try`/`except`, so it was sent whatever `kill_tree` raised. |
| Evidence | Probe (`timeout_s=2`, `test:sleep` with `test.grandchild`, `parse_pool.kill_tree` made to raise `psutil.AccessDenied`, `KILL_WAIT_S` 0.5 s): after the `ING_PARSE_TIMEOUT`, both pids read `stopped` (`{<child>: 'stopped', <grandchild>: 'stopped'}`); the probe fails on HEAD. The same probe at the commit before 9100ab3: both `gone`, the probe passes. The planted error is the one `kill_tree`'s docstring says it raises. A setuid program whose real user id is still ours (`/usr/bin/top` on macOS) was checked and can be suspended, so the real trigger needs a process that changed its real user id too; that narrows it, hence should-fix, not must-fix. |
| Suggested fix | In `_kill_child_tree`, kill each subtree in its own `try`/`except psutil.Error` (log and go on), and send the group `SIGKILL` in a `finally`, so it is sent whatever the tree kill raised; let `_kill` see the first error afterwards if a warning is wanted. Exit test: the probe above as a `slow` test (a `kill_tree` that raises for one subtree; the child and its in-group grandchild are gone within `PROCESS_GONE_S`), failing on HEAD. |

### U12-S2 (minor): an interrupt while a dead idle child is killed leaves the new child in its slot without its ready handshake; the next document fails `malformed_answer`

| Field | Content |
|---|---|
| ID | U12-S2 |
| Severity | minor |
| Status | confirmed (probe) |
| Requirement | ING-103; the invariant ("whichever way a `parse` call ends", "an exception or interrupt in the parent at any point"); C9, C13 |
| Where | `src/retrellysrag/ingest/parse_pool.py:685-693` (the new child is spawned and put in the slot under the lock, then `self._kill(dead)` runs outside any handler); the handler begins only at `parse_pool.py:699` |
| Scenario | An idle child dies (killed from outside, or by its memory limit between documents). The next `parse` finds it dead, spawns a new child into the slot, then kills the dead one. An interrupt or `SystemExit` raised while that kill runs (its waits, `wait_procs` up to `KILL_WAIT_S`, `proc.wait`, the directory's removal) escapes before the `try` at line 699. The new child stays in its slot, marked `busy`, with its ready frame unread and no `_release`. The next document on that slot gets the stale `{"ready": true}` frame as its answer and fails `ING_PARSE_FAILED`, cause `malformed_answer`, though it was not at fault; that retires the child, so the slot heals after one lost document. If `close` comes first instead, the child is killed while `busy`, and its pipes are never closed by the pool (garbage collection closes them later). The dead child's kill may also be left half done (that part is a second interrupt during cleanup, already accepted). |
| Evidence | Probe: one `text` parse, the idle child killed with `psutil` (not reaped), `ParsePool._kill` made to raise `KeyboardInterrupt` on its first call (the dead child). `parse` raised `KeyboardInterrupt`; the next `parse("text", ...)` ended `ING_PARSE_FAILED` with `{'format_id': 'text', 'cause': 'malformed_answer'}`. |
| Suggested fix | Kill the dead child before the new child is spawned (both outside the lock, the slot left empty meanwhile), or bring `self._kill(dead)` inside the `try` at line 699 so the new child is retired and released on any `BaseException`. Exit test: the probe as a `slow` test asserting the next document parses, failing on HEAD. |

### U12-S3 (minor): on POSIX, a child whose pid is no longer its own is still killed by that number

| Field | Content |
|---|---|
| ID | U12-S3 |
| Severity | minor |
| Status | confirmed (probe that the call is made; a reuse in that instant was not produced) |
| Requirement | U12-R3 and the module docstring ("the group kill cannot reach a process that took that number since"); ING-103 |
| Where | `src/retrellysrag/ingest/parse_pool.py:787` with `:516-518` (`group=False` falls to `kill_tree(pid)`); `parse_pool.py:490-494` (`_unreaped` is false exactly when the handle says the pid is freed or reused) |
| Scenario | On POSIX, `_unreaped` is false only when the child's pid is no longer the child's (another reaper took it: a host that sets `SIGCHLD` to `SIG_IGN`, a library calling `os.wait`, or, in the test suite, `kill_tree` from the test). The pool then skips the group kill, rightly, but calls `kill_tree(pid)` on the bare number, which builds a fresh `psutil.Process(pid)` with no identity check. If the number was taken by another process meanwhile, that process and its whole tree are suspended and killed. The `handle` that already knows the pid is not the child's is not used. No production reaper exists in `src/` today, so the risk is small, but the code's own docstring claims the reuse safety that this branch lacks. |
| Evidence | Probe on `test_dead_idle_child_is_replaced__ING_103`'s steps with `parse_pool.kill_tree` spied: `kill_tree calls: [(<child>, False)]`, that is, `kill_tree` was called on the child's pid after it had been reaped (`psutil.pid_exists` false). |
| Suggested fix | On POSIX, when `_unreaped` is false, kill nothing by number: the child is gone and its pid is not ours to signal (optionally kill `child.handle.children()` only while `child.handle.is_running()`, which checks the identity). Exit test: the probe above asserts no `kill_tree` call on a pid that `psutil.pid_exists` reports free, failing on HEAD. |

### Checked and found sound

- **`_settle` under every ordering of `_kill`, `_release` and `_reader_main`.** Each party moves
  its flag once per killed child: one kill (`_retire` and `close` hand each child to exactly one
  killer through the slot under the pool lock), one release by the one parse that holds it
  (`_ready_child`'s failure path releases and re-raises outside `parse`'s inner `try`, so no
  second release), and one reader exit (readers of one child run one after another: an exchange
  returns normally only after `is_alive()` is false, and every abnormal exit retires the child).
  The close condition is read and `closed` set under the guard, so exactly one party closes, and
  only when no parse holds the child and no reader is inside. A killed child is never made busy
  again (it is out of its slot before the kill). FV's `not child.closed` is defence in depth, as
  the report says; dropping it passes all 35 tests here too.
- **No reader left polling a pipe nobody closes.** A reader never blocks: `poll` with
  `READ_POLL_S`, the stop flag checked each turn. Every path that leaves a reader behind sets
  `stop` first (`_stop_reader` on a timeout or any exception, `close` for a busy child). A reader
  whose thread starts after its child is retired (an interrupt inside `Thread.start`) sees
  `closed` under the guard and never touches the descriptor (FD fails the late-reader test). A
  reader that was told to leave but outlives `KILL_WAIT_S` closes the pipes itself when it is
  last (FR).
- **Thread-start failure.** `reader.start()` raising leaves `reading` false, `_stop_reader`'s
  `join` raises `RuntimeError`, which is swallowed, and the retire and release close the pipes
  once. An interrupt that lands after the thread has started but before `_started` is set is the
  late-reader case above.
- **The group kill before the reap (POSIX).** `_kill` reaps (`proc.wait`) only after
  `_kill_child_tree` has sent the group `SIGKILL` while the child's pid still names its group
  (FN fails). The child leads its session, so it cannot change its group and the group
  `SIGKILL` reaches it. Grandchildren in `below` cannot be reaped by the stopped child, so their
  pids stay theirs until `kill_tree` reaches them (unless the child set `SIGCHLD` to `SIG_IGN`;
  a deliberate race in a few microseconds, not pursued).
- **The `psutil` handle.** Taken right after `Popen`, when the unwaited child's pid cannot be
  reused. `is_running` is true for a zombie and false once the pid is freed or taken (psutil
  7.2.2 compares the start time); `_has_ended` short-circuits on that before `status()`, which
  has no reuse check. A dead idle child is found without reaping it, and its group is killed
  (FO fails). Only the number-based fallback of U12-S3 ignores what the handle knows.
- **Windows path.** Unchanged in substance: `group` is false, so `kill_tree(pid)` kills the
  launcher's tree as before, `_has_ended` uses `poll`, and the job assignment failure is the one
  bounded kill under the lock, now named in the docstring. Not run here.
- **Short timeouts and process starts.** The escapee and group tests set up under
  `PARSE_GENEROUS_TIMEOUT_S` and time out a `test:sleep` with no process start; the tree test
  kills through `close`; `test:linger` runs under the generous timeout. No new test starts two
  interpreters inside a 2 s timeout. The timeout test's one grandchild start inside 2 s is the
  kept item of the FB-U16b audit.
- **Test cost and hygiene.** Every new test starts a child and is `slow`; each stops what it
  starts in a `finally` or the `make_pool` teardown. `KILL_WAIT_S` is lowered through
  `monkeypatch` to `PARSE_READER_WAIT_TEST_S`, a named timing; the 1 s linger in `_PipeWatch`
  simulates a slow reader and is not an assertion. The twelve invariant items ran in 4.6 s on 4
  workers.

## Audit of the FB-U16b re-review

No must-fix. Every case C1 to C14 holds, and the `_settle` state machine holds in every ordering. The coordinator fixed the three findings directly, test first (FB-U16c, `docs/plans/reports/m1-p2-task-16.md`).

| Finding | Decision |
|---|---|
| U12-S1 (should-fix): a subtree kill error skipped the group `SIGKILL` | Confirmed (a regression of FB-U16b). Fixed: the group kill is in a `finally`, and each subtree's error is caught on its own. The per-subtree catch has no failing test, for the reason in the report |
| U12-S2 (minor): an interrupt while a dead idle child is killed left the new child without its ready handshake | Confirmed. Fixed: the new child is retired on any `BaseException` from that kill |
| U12-S3 (minor): a reaped child's pid was killed by number | Confirmed. Fixed: nothing is killed by a number the handle no longer vouches for |

U12 is closed. Its Windows paths (the job object, the timeout test's one grandchild start inside 2 s) stay open until Windows CI runs at C2.
