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
