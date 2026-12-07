# M0 review R3: test quality

Scope: whether the tests that name each M0 requirement really verify it. Plan: `docs/plans/2026-11-20-m0-foundation.md`. Sample: 72 IDs from every area. It includes every ID whose tests came from Tasks 2, 3, 12 and 13, where the implementer reported writing code before tests, and leans toward crash safety, fencing, approval, error privacy, supply chain, migrations and D-101 identifiers.

Method: for each ID, I read the requirement (and any decision it implements) and the named test, then judged whether every clause is asserted, whether a broken clause would fail the test, how fragile the test is, and whether it checks the spec or the implementation's own choices. Mutation probes ran under `tests/_review_r3/` (deleted afterwards). No project file was changed.

Verdicts: `strong` (every testable clause asserted and a mutant fails), `partial` (some clause untested or weakly tested), `weak` (the test can pass with the requirement broken in its main clause), `misses` (a clause is neither tested nor met).

## Sampled IDs

| ID | Verdict | Reason |
|---|---|---|
| MST-020 | partial | The AST scan flags only detach flags and daemon threads. A plain `subprocess.Popen` of a worker that outlives its parent is not flagged (R3-F15). |
| MST-022 | strong | The scan of the installed environment fails on any denied or unknown licence and is checked against a planted denied distribution. |
| MST-032 | strong | Takeover on exit (step 3) and on lapse (step 5), generations 1 to 4, and the stalled holder seeing the loss are all asserted across processes. |
| MST-033 | strong | A queued job outlives its enqueuing process. The running-job case is covered by the RDM-103 test. |
| MST-050 | strong | Wheels for each system in the lock, macOS minimum at most 14, and CI matrix on all three systems. |
| MST-061 | strong | Golden IDs. I recomputed all 11 independently from D-101 and every one matched. |
| MST-062 | strong | The signature excludes version and position, and each field changes the ID. |
| MST-083 | strong | Once per session, per corpus, per `key_extra`; a new session sees the notice again. |
| MST-100 | strong | Every catalog error code has the four wire fields with the right types. |
| MST-120 | strong | No down scripts, numbered from 0001 with no gap, copy made before the first pending script. |
| MST-143 | strong | AST scan of `src/` with planted violations that must be found. |
| DAT-001 | strong | Every identifier form of master section 5 is parsed from the spec and checked against a sample and its negatives. |
| DAT-002 | strong | No `corpus_uid` column, every foreign key targets a local table, `source_id` depends on the `corpus_uid`. |
| DAT-003 | partial | Schema nullability only. "A producer never guesses" and the parser-fixture clause have no test, and no later milestone owns them (R3-F5). |
| DAT-004 | strong | Format, conversion to UTC, round trip, and rejection of naive or malformed timestamps. |
| STO-002 | partial | Only the version branch is mutated. The FTS5 and `RETURNING` probe can be deleted and the test still passes (R3-F2, confirmed). |
| STO-050 | strong | Every pragma on both connection modes for all three database kinds; values from configuration; a read never creates the file. |
| STO-051 | strong | `BEGIN IMMEDIATE`, rollback, warning on a slow write, never upgrading a read. Note: the 1 s default bound is not pinned (tests pass `bound_s`). |
| STO-052 | strong | One snapshot per transaction, overrun logged with the query id, no abort. Note: the 2 s default is not pinned. |
| STO-053 | strong | No token, a foreign token, a stale or mismatched token and a released token are all refused; the allowed exceptions pass; the verifier re-reads the registry. |
| STO-055 | strong | Three retries with 50 to 250 ms delays, `STO_DB_BUSY` retryable, WAL and SHM kept, no-wait write gives up silently and restores the timeout. |
| STO-056 | strong | Both a higher and a lower `user_version` are refused, with nothing written. |
| STO-071 | strong | UPDATE, DELETE and bulk DELETE are refused by the trigger. |
| STO-072 | strong | The count is per hash and per `stored` state, and there is no stored column. |
| STO-075 | strong | Compressed with zlib, level from configuration, placement mismatches detected. |
| STO-140 | strong | A crash before the replace leaves nothing at the final name; an existing object is kept; sharing errors are retried; fsync order is checked. |
| STO-151 | strong | Same transaction, a single raise with the first reason (as the spec says), refused outside a write transaction. |
| STO-162 | strong | The SQL fence is tested with the verifier forced to true. Mutant probe P7 (generation dropped from the WHERE) fails the test. |
| STO-163 | partial | Only release by killing the process is tested. Release when the job finishes, pauses or is preempted is never exercised (R3-F3, confirmed). |
| STO-190 | strong | Generation is 1 + max(jobs) with no row; step 1; held elsewhere; release keeps the row; failing hooks give the lease back. |
| STO-193 | strong | Three processes race; generations are contiguous; intervals do not overlap; a spy confirms only the lock library opens `worker.lock`. |
| STO-194 | strong | `STO_NO_WORKER` when there is no row, after release, and after a lapse; the running job stays running until recovered. |
| STO-195 | partial | The stall happens between units, not inside one. Across processes the old holder is stopped by the registry verifier and never reaches the SQL fence (R3-F11). The fence itself is covered by STO-162. |
| STO-196 | strong | A then B then C: C gets generation 3, old tokens write nothing, the row survives release. |
| STO-250 | strong | Foreign, no-ID-with-tables and other-kind files are refused with bytes unchanged; empty and missing files are initialised. |
| STO-251 | strong | Script SHA-256 recorded, an edited script refused, gaps and stray files refused, same runner for all three databases. |
| STO-252 | strong | Read-only with the notice, refusal, `min_compatible_version` for additive and non-additive scripts, bytes unchanged. |
| STO-253 | partial | Lock, space, backup, rotation, failure and two processes are tested. "Log counts at info" is untested, and the 1.2 factor is not pinned at its boundary (R3-F8). |
| STO-255 | partial | The rebuild request is recorded, but no test checks that a job is enqueued or that lexical search reports itself unavailable, and STO-255 sits only in M0 (R3-F6). |
| STO-257 | strong | The migration-to-test registry is complete, and a planted untested migration is reported. |
| STO-270 | strong | For what M0 can check: file location, no foreign keys, deleting the file loses only history. The snapshot and export clauses belong to spec 13. |
| STO-271 | strong | One retry, then the entry is dropped and counted; never raises; timing bound; no text in the log. |
| STO-272 | strong | No marker left in the file or WAL after DELETE or redaction; reader blocking gives `wal_pending`, and a retry clears it. |
| STO-288 | misses | A job whose write hits `STO_DISK_FULL` ends `failed`, not `paused` with `pause_reason = 'disk'`. The code does not do this and no test checks it (R3-F1, confirmed). |
| SEC-300 | strong | Hashes, wheels, `no-build`; failing fixtures; `main` exit codes. |
| SEC-301 | strong | 31 licence-expression cases, the policy lists, the order of licence sources, a denied distribution. |
| SEC-302 | partial | Coverage of direct dependencies and field types is tested. The required entries for `cryptography`, `keyring` and `lxml` are absent and nothing checks them (R3-F7). |
| SEC-303 | partial | The test pins the literal date `2026-11-13`, not the 7-day rule, so the next correct refresh will fail it (R3-F12). |
| SEC-304 | strong | HIGH with a fix blocks; no fix, MODERATE, unscored and old-branch fixes do not; CVSS maths; paging. |
| SEC-305 | partial | The AST scan misses `runpy.run_path`, `importlib.util.spec_from_file_location` with `exec_module`, and `sys.path` insertion (R3-F13, confirmed). |
| MOD-250 | strong | Wheels for cp312 and cp313 on each system; marker and tag unit tests. |
| MOD-251 | strong | Absent from the lock, on the deny list, import scan with planted violations. |
| MOD-253 | strong | The runtime closure is walked, and each installed member passes the licence policy. |
| TIR-280 | strong | Every registered name is normalised and scanned; a planted bad name per scan. |
| TIR-282 | strong | Lock and deny-list check; the source scan is shared with MST-143. |
| API-032 | strong | Exact body keys, the four fields, `detail` only when set, one line. |
| API-034 | partial | Messages are bounded and do not echo values. An unknown parameter whose name is a path is echoed into the message (R3-F14, confirmed). |
| API-036 | strong | The same key across tools, per corpus, per ruling and per deprecated item; a new session repeats it. |
| API-070 | strong | Byte layout, wrong tool or parameters, version byte, tampering, length, paging completeness. |
| PLG-300 | strong | Each exit code 0 to 4 pinned to a specific cause, both in process and as a child process. |
| PLG-313 | partial | No `--yes` flag or environment variable; empty and `n` answers decline. `estimate_only` and `inspect_only` are never tested, and dry run is checked only without a terminal (R3-F10). |
| PLG-902 | strong | Flags equal parameters plus global flags; forbidden names absent across the whole parser tree. |
| PLG-905 | strong | Part A: pending, exit 3, nothing done; a real pseudo-terminal answering `y` runs the action on POSIX and Windows. |
| PLG-906 | strong | `--json` equals the engine's wire output, stdout is one line, codes 0 to 4. |
| CFG-032 | partial | The check is a name heuristic (`credential`, `api_key`) over the test registry. In M0 it is effectively vacuous (R3-F17). |
| CFG-045 | strong | Lock path, old file kept on failure, no `.tmp` left behind; the lost-update case is in CFG-911 with two processes. |
| CFG-052 | strong | The argument and the variable; fails closed; the notice does not show the value. The file key is deferred to M1, as spec 12 states. |
| CFG-351 | partial | The unreadable-file case is skipped on Windows (R3-F16). |
| RDM-001 | strong | Runs on the repository, and output matches the spec's own script byte for byte. |
| RDM-002 | strong | Each prefix covers 1 to 999 with no gap; a planted gap is reported. |
| RDM-003 | strong | Every `parts` row of the map is named in open point 6. |
| RDM-004 | partial | Only ISO dates and four effort phrases are caught. "By March 2027" or "two weeks" pass (R3-F18). |
| RDM-005 | strong | The plan's head contains the M0 "A user can" paragraph verbatim. |
| RDM-006 | strong | Parity with the spec's own script on every fixture and on the repository. |
| RDM-100 | partial | Relies on the trace check, which also counts module and class docstrings and helper-function names (R3-F9). Today all 219 M0 IDs are in test names. |
| RDM-101 | partial | The scope check treats every `data.*` key as M0, so an M1 `data.*` key passes (R3-F19, confirmed). |
| RDM-102 | strong | The harness runs unskipped; a skip detector is checked against a planted skip. |
| RDM-103 | strong | A worker is killed mid-job; a second process finishes it; each unit commits once; at most one unit ran twice. |
| RDM-104 | partial | Substring checks on `ci.yml`. A `--report-only` or `\|\| true` added to a gate, or a commented-out step, would still pass (R3-F20). |
| RDM-105 | strong | Names, docstrings and markers are found; comments are ignored; exit codes. (The broader counting rule is R3-F9.) |
| RDM-200 | strong | No ID is outside every range; a planted case is detected. |
| RDM-201 | strong | SHA-256 snapshot of each "A user can" paragraph and each exit-criteria row. |
| RDM-202 | strong | The milestone headings are exactly M0 to M7. |
| RDM-203 | weak | The cell check `"::" in cells[2] or cells[2]` is true for any non-empty text. 19 of 219 map rows name a wrong file or a test that does not exist (R3-F4, confirmed). |
| RDM-210 | strong | All 17 specs approved, plan approved, kickoff exists. |

Counts: 72 IDs. 51 strong, 19 partial, 1 weak, 1 misses.

## Findings

### R3-F1
- **Severity:** major
- **Status:** confirmed
- **Requirement:** STO-288, "a job in progress is paused with `pause_reason = 'disk'` and does not retry until `resume`".
- **Where:** `tests/storage/test_sqlite.py:297` (`test_disk_full_rolls_back__STO_288`); `src/retrellysrag/storage/worker.py:408`.
- **Scenario:** A job handler's write raises `STO_DISK_FULL`. The worker's `except RagError` branch turns it into `JobOutcome("failed", ...)`. The job ends `failed` and can never be resumed. The named test checks only the rollback at transaction level.
- **Evidence:** Probe P2 ran `run_worker` with a handler that raises `STO_DISK_FULL`; final state was `failed`, `pause_reason` `None`. Searching `src/` finds no code that writes `pause_reason = 'disk'`.
- **Suggested fix:** Add a worker test in which a handler raises `make_error("STO_DISK_FULL")`. Assert `state == "paused"` and `pause_reason == "disk"`, that the next `run_worker` does not claim it, and that it runs after `set_control(job_id, "resume")`. The code then needs a `STO_DISK_FULL` branch in `_Runner._run`.

### R3-F2
- **Severity:** major
- **Status:** confirmed
- **Requirement:** STO-002, "requires SQLite 3.43 or later ... with FTS5, and `RETURNING`".
- **Where:** `tests/storage/test_sqlite.py:52`.
- **Scenario:** Remove `or not _features_present()` from `check_sqlite`. A SQLite build without FTS5 is then accepted, and the M1 keyword index fails later with an obscure error.
- **Evidence:** Probe P1 replaced `check_sqlite` with a version-only check, and the named test passed.
- **Suggested fix:** Monkeypatch `sq._features_present` to return `False` with a version of 3.50.0, and assert `STO_SQLITE_UNSUITABLE`. Separately, assert `_features_present()` is true on the managed interpreter.

### R3-F3
- **Severity:** major
- **Status:** confirmed
- **Requirement:** STO-163, "The slot is released when the job leaves `running` (finish, pause, preemption, lease loss)".
- **Where:** `tests/storage/test_slots.py:197`. No test runs a `cpu-heavy` job through the worker to completion.
- **Scenario:** Remove the release in `_claim_and_run`'s `finally` block. The process keeps the slot after its first `cpu-heavy` job, and every later `cpu-heavy` job on the machine waits until that process exits. The named test kills the holder before its 5 s job finishes, so it never sees this.
- **Evidence:** Probe P3. With the real code, two `cpu-heavy` jobs in one worker both succeeded. With `CpuHeavySlots.release` made a no-op, the second stayed `queued`. No test in `tests/` drives a `cpu-heavy` job through `run_worker`.
- **Suggested fix:** An in-process `run_worker` test with two queued `cpu-heavy` jobs (one unit each). Assert both reach `succeeded` before the idle exit. Add one variant where the first job is paused, and one where it is preempted at a checkpoint.

### R3-F4
- **Severity:** major (the test cannot fail for that clause)
- **Status:** confirmed
- **Requirement:** RDM-203, and the plan text for this test: "every row names a task and a test".
- **Where:** `tests/docs/test_roadmap_rules.py:135`, the assertion `"::" in cells[2] or cells[2]`.
- **Scenario:** A map row names a test file or test function that does not exist. The test still passes, so the map cannot be used to audit coverage.
- **Evidence:** Checking every row against `tests/`, 19 rows are wrong. Five name a function that exists nowhere (renamed): STO-013, STO-231, STO-288, API-015, API-070. Fourteen point to the wrong file: MOD-253, SEC-300, PLG-200, PLG-325, CFG-007, CFG-008, CFG-042, CFG-043, CFG-110, CFG-112, CFG-351, CFG-354, CFG-355, CFG-912.
- **Suggested fix:** For each row, parse `path::name`, then assert `tests/<path>` exists and its AST holds a function `name` whose name carries the row's ID. Then correct the 19 rows. Doing that edits the plan, which needs the coordinator.

### R3-F5
- **Severity:** major (clause untested; a placement issue rather than a code defect)
- **Status:** confirmed
- **Requirement:** DAT-003, "A producer never guesses. Each parser fixture that supplies a value asserts the field is not null."
- **Where:** `tests/storage/test_schema.py:424`.
- **Scenario:** M0 has no producer or parser, so only schema nullability is tested. DAT-003 sits only in M0 (roadmap `DAT 001-009 M0`), so the trace check will never ask M1's parser fixtures to name it. A parser that writes `''` or a guessed value would not be caught.
- **Evidence:** Roadmap map row `DAT | 001 | 009 | M0`. No `parts` marker, and nothing in open point 6.
- **Suggested fix:** Ask the owner to mark DAT-003 as arriving in parts and to give the producer clause an M1 test, per the "deferred work needs a milestone" rule. The M1 parser-fixture tests should then name DAT-003.

### R3-F6
- **Severity:** major (clause untested; placement)
- **Status:** confirmed
- **Requirement:** STO-255, "A rebuild is enqueued as a job, never run in the opening transaction, and lexical search reports itself unavailable until it ends."
- **Where:** `tests/storage/test_migrate.py:338`.
- **Scenario:** The test checks only `Migrator.pending_rebuilds`. Nothing enqueues the job (the Task 12 report says "the caller enqueues"), and no caller exists in M0. STO-255 is placed wholly in M0 (spec 02 section 21), so the M1 code that should enqueue the rebuild and report lexical search unavailable has no requirement forcing a test.
- **Evidence:** `SqliteCorpusStore.open` (`src/retrellysrag/storage/corpus.py:193`) never reads `pending_rebuilds`. Searching `src/` for `pending_rebuilds` finds only `migrate.py`.
- **Suggested fix:** Either test now that opening a corpus with a pending rebuild enqueues a job (kind named by spec 02 or 04), or have the owner split STO-255 so the enqueue and unavailability clauses get an M1 test.

### R3-F7
- **Severity:** major
- **Status:** confirmed
- **Requirement:** SEC-302, "The register includes the dependencies this spec relies on: `cryptography` ..., `keyring` ..., `tomlkit` ... and `lxml`."
- **Where:** `tests/tools/test_supply_chain.py:165`.
- **Scenario:** The register has `tomlkit` but no `cryptography`, `keyring` or `lxml`, and no test checks for them. (`cryptography` is already in the lock through `mcp`.) The Task 3 report flags this as open.
- **Evidence:** `supply-chain/register.toml` sections: mcp, filelock, psutil, tomlkit, pytest, pytest-timeout, jsonschema, ruff, pywinpty.
- **Suggested fix:** Assert `{"cryptography", "keyring", "tomlkit", "lxml"} <= set(register)` and that each entry's licence passes the policy, after the owner records the entries. Or ask the owner to place that clause before the M1 plan, as its own text suggests.

### R3-F8
- **Severity:** major (a logging clause is untested; low impact)
- **Status:** confirmed
- **Requirement:** STO-253 step (5), "Log counts at info", and step (2), "at least 1.2 times the database size".
- **Where:** `tests/storage/test_migrate.py:241`.
- **Scenario:** The info log can be removed, and the space factor changed to anything between 1.1 and the real free space, without failing the test. The test sets free space to 1.1× the size and then, after `monkeypatch.undo()`, uses the machine's real free space.
- **Evidence:** No `caplog` in `test_migrate.py`. The STO-289 test checks only `STO_MIGRATION_FAILED` at error level.
- **Suggested fix:** Use `caplog` at INFO and assert one record naming the number of scripts applied, with no path in it. Set `free_bytes` to exactly 1.2× the size and assert the migration proceeds; set it to 1.19× and assert `STO_MIGRATION_NO_SPACE`.

### R3-F9
- **Severity:** minor
- **Status:** confirmed
- **Requirement:** RDM-100, "at least one passing test whose name carries its ID", with RDM-105.
- **Where:** `tools/trace_check.py:51` (module and class docstrings) and `:49` (any function name, not only `test_*`).
- **Scenario:** A test could be deleted while the module docstring (for example "STO-190 to STO-196, STO-053") or a helper or fixture name still carries the ID. The trace check would then still report the ID as tested.
- **Evidence:** A strict count (only `test_*` names and `pytest.mark.req`) finds all 219 M0 IDs today, so there is no live gap. The rule is looser than RDM-100 says.
- **Suggested fix:** In `named_ids`, count function names and docstrings only for functions named `test_*` (and their classes' `Test*`). Add a trace-check test showing a module docstring alone does not count.

### R3-F10
- **Severity:** minor
- **Status:** confirmed
- **Requirement:** PLG-313, "A dry run, `estimate_only` and `inspect_only` call asks nothing (API-097)".
- **Where:** `tests/cli/test_approval.py:222`.
- **Scenario:** Removing `estimate_only` or `inspect_only` from `_DRY_FLAGS` (`src/retrellysrag/engine/approval.py:27`) passes every test. The dry run is checked only without a terminal, where "asks nothing" cannot be told apart from "takes the pending path quietly".
- **Evidence:** Only `dry_run` appears in the fixture tools and the approval tests.
- **Suggested fix:** Parametrise over the three flags (add them to `t_gate`). Run each under `PtyChild` and assert the child exits 0 without ever printing `PROMPT` and without a pending row.

### R3-F11
- **Severity:** minor
- **Status:** confirmed
- **Requirement:** STO-195, "A test stalls a holder in the middle of a unit".
- **Where:** `tests/storage/test_lease.py:488`.
- **Scenario:** Child A is suspended between commands, not inside a unit. On resume, its `unit u2` is stopped by the registry verifier before the transaction starts, so the cross-process test never exercises the SQL generation fence. If the verifier's cached look (0.5 s) were lengthened or the re-check removed, the fence would carry the load untested across processes. The STO-162 unit test covers the fence in a single process.
- **Evidence:** `lease_holder.unit` calls `queue.checkpoint`, then `store.write(content=True)`, then `_verify_lease`, then `LeaseLost`.
- **Suggested fix:** Add a child command that passes the verifier, then blocks (for example on stdin) inside `checkpoint` before the fenced UPDATE. Suspend A there, let B take over and finish, then release A and assert the digest is unchanged.

### R3-F12
- **Severity:** minor (fragile; tests a value, not the rule)
- **Status:** confirmed
- **Requirement:** SEC-303, "A release younger than 7 days is not adopted".
- **Where:** `tests/tools/test_lock_checks.py:126`, `assert exclude_newer == "2026-11-13T00:00:00Z"`.
- **Scenario:** The next correct lock refresh fails this test until someone edits the literal. A refresh that sets `exclude-newer` to the refresh date itself (no 7-day margin) passes once the literal is updated.
- **Evidence:** The test body.
- **Suggested fix:** Record the refresh date in the lock or README, and assert `exclude-newer <= refresh_date - 7 days`, plus agreement between pyproject and the lock. Drop the literal.

### R3-F13
- **Severity:** minor
- **Status:** confirmed
- **Requirement:** SEC-305, "never `exec`s or imports code fetched from the network or the data home".
- **Where:** `tests/tools/test_supply_chain.py:538` (the `scan_runtime_code_loading` helper).
- **Scenario:** `runpy.run_path(home/'plugin.py')`, `importlib.util.spec_from_file_location(...)` with `exec_module`, and `sys.path.insert(0, home)` followed by an import all pass the scan.
- **Evidence:** Probe P5: all three planted modules produced `[]`.
- **Suggested fix:** Flag `runpy.*`, `spec_from_file_location`, `exec_module`, `load_module`, `SourceFileLoader` and `sys.path.insert` or `append` with a non-literal argument. Add each to the `violations` fixture.

### R3-F14
- **Severity:** minor
- **Status:** confirmed
- **Requirement:** API-034, "`message` ... holds no ... file system path". (API-012 says the message names the parameter, so the two specs pull in opposite directions.)
- **Where:** `tests/api/test_envelope.py:113`.
- **Scenario:** A caller sends a parameter whose name is a path. The message says "The parameter /home/someone/secret.txt is not accepted by this tool." The test's unknown-parameter case uses the name `bogus`.
- **Evidence:** Probe P4 printed that message.
- **Suggested fix:** Add a call whose unknown key holds `/` or `\`, and assert the message holds neither. In `validate.py`, show such a name only in `detail`, or replace it (for example "(a name with a path)"). The owner may need to settle API-012 against API-034.

### R3-F15
- **Severity:** minor
- **Status:** confirmed
- **Requirement:** MST-020, "No resident daemon".
- **Where:** `tests/storage/test_worker.py:540`.
- **Scenario:** The likeliest regression, a server doing `subprocess.Popen([... "worker"])` with no detach flags, is not flagged, yet the child outlives the server on POSIX. The test also does not assert that `SRC` holds modules, so a wrong path passes vacuously.
- **Evidence:** `violations()` flags only `fork`, `setsid`, `start_new_session`, `creationflags` and daemon threads.
- **Suggested fix:** Flag any `subprocess.Popen` or `subprocess.run` in `src/` whose arguments mention `worker` or `retrellysrag`, or allow-list the known call sites. Add `assert flagged` (non-empty file set).

### R3-F16
- **Severity:** minor (skips on a system the exit criteria need)
- **Status:** confirmed
- **Requirement:** CFG-351, "A `config.toml` that cannot be read for permission reasons is treated as unparseable".
- **Where:** `tests/config/test_resolver.py:157` (the plan map wrongly says `test_userfile.py`).
- **Scenario:** On Windows the only test of the unreadable branch is skipped, so a Windows-specific exception type (for example a sharing violation raised as `OSError` with `winerror` 32) is never checked.
- **Evidence:** `@pytest.mark.skipif(sys.platform == "win32", ...)`.
- **Suggested fix:** Add a portable variant that monkeypatches the user-file reader to raise `PermissionError`, and another raising `OSError(winerror=32)`. Keep the `chmod 0` test as the POSIX check.

### R3-F17
- **Severity:** minor
- **Status:** confirmed
- **Requirement:** CFG-032, "No code path ... writes a credential value to `config.toml`".
- **Where:** `tests/config/test_userfile.py:47`.
- **Scenario:** The only guard is that no key name contains `credential` or `api_key`. A key named `...token`, `...secret` or `...password` that accepts a raw value would pass.
- **Evidence:** The test body.
- **Suggested fix:** Over `default_registry()` (not only the test registry), assert no key name matches `token|secret|password|api_?key|credential` unless its type is the reference type. Write a value shaped like a secret (`sk-ant-...`) to every writable text key and assert the file never contains it. (CFG-123 does the full scan from M1.)

### R3-F18
- **Severity:** minor
- **Status:** confirmed
- **Requirement:** RDM-004, "no date of delivery and no effort figure".
- **Where:** `tests/docs/test_roadmap_rules.py:110`.
- **Scenario:** "Delivered by March 2027", "Q2 2027", "two weeks" or "3 days" in spec 16 pass the test.
- **Evidence:** The regex matches only `YYYY-MM-DD`, and the phrase list has four entries.
- **Suggested fix:** Also reject month names followed by a year, `Q[1-4] \d{4}`, and `\b\d+\s*(day|week|month|sprint)s?\b`.

### R3-F19
- **Severity:** minor
- **Status:** confirmed
- **Requirement:** RDM-101, no capability of a later milestone.
- **Where:** `tests/test_milestone_scope.py:37` (`_M0_KEY_PREFIXES = ("data.",)`).
- **Scenario:** An M1 key such as `data.keyword.trigram` (spec 12 section 13 puts "the other `data.*`" keys in M1) could be added to the registry without failing the test.
- **Evidence:** Probe P8: `later_keys(KeyRegistry([KeySpec("data.keyword.trigram", ...)])) == []`.
- **Suggested fix:** Compare against the explicit list of M0 keys (the `data.*` keys of spec 02's M0 parts, parsed from spec 12's key table or kept as a fixture), not a prefix.

### R3-F20
- **Severity:** minor
- **Status:** confirmed
- **Requirement:** RDM-104 and RDM-105 ("CI runs it for the milestone being completed"; completion check 6, "without `--report-only`").
- **Where:** `tests/tools/test_ci_workflow.py:10`.
- **Scenario:** Several regressions all pass the test:
  - adding `--report-only` to the trace-check step (the substring `tools/trace_check.py --milestone M0` still matches);
  - appending `|| true` to any gate;
  - commenting a step out (`# run: ...`);
  - moving the supply-chain gates out of the job that must pass.
- **Evidence:** The test checks substrings only. Commit c30288d removed `--report-only`, but nothing guards against it coming back.
- **Suggested fix:** Parse `ci.yml` as YAML. For each `run:` of the gates, assert it equals `uv run python <script>` with no `--report-only` and no `||`. Assert the steps sit in jobs without `if:` or `continue-on-error`.

## Checked and sound

- **Fencing.** The SQL fence of STO-162 is tested with the lease verifier forced to accept every token, so the fence alone decides. Probe P7 dropped `lease_generation` from the fenced UPDATE, and the named test failed (`DID NOT RAISE LeaseLost`). The STO-190 and STO-193 to STO-196 tests use real processes, suspension and kill, and check the registry row and a digest of every table.
- **Crash recovery.** The RDM-103 test kills the whole process tree mid-job. It checks each unit committed exactly once (the primary key would refuse a second commit), at most one unit ran twice, `crash_resumes == 1` and the run report. Its timing margins (a 0.3 s unit, a 0.1 s poll) look safe on 2-CPU runners.
- **D-101 identifiers.** I recomputed all 11 golden values from the D-101 text alone, and every one matched. The test also hand-builds bytes for `source_id` and `chunk_id`. A note for the owner: for `artifact_id` with no item key, the encoding includes a JSON `null` field rather than omitting it. D-101 does not say which, and the golden freezes `null`. A decision entry would make this explicit before the first release.
- **Approval.** PLG-905 part A uses a real pseudo-terminal on POSIX and `pywinpty` on Windows, with every read under a deadline. RDM-102 fails if any harness test skips.
- **Migrations (Task 12).** Despite the code-first order, the tests mostly target spec clauses: foreign-file refusal with bytes unchanged, read-only versus refused, a kill between scripts, two processes racing. The implementer's mutation list in the report agrees with what I read.
- **Query log (Task 13).** The STO-272 tests read the raw file and WAL bytes for the marker. STO-271 measures the two busy waits and never raises.
- **Supply chain (Task 3).** The licence logic is driven by 31 cases. The source scans first assert that `src/` holds modules, and planted violations must be found, so they cannot pass vacuously.
- **Spec tools (Task 2).** `spec_check` is checked byte for byte against the spec's own script on every fixture and on the repository. That is independent of the code, despite the code-first order.
- **Trace check.** All 219 M0 IDs are named by a `test_*` function name, not only by docstrings (see R3-F9 for the looser rule).
- **Platform skips.** Only these named or related M0 tests skip on a supported system:
  - CFG-351 on Windows (R3-F16).
  - STO-235 on Windows (the spec says the step does nothing there).
  - STO-034 when running as root.
  - The STO-012 real-cloud-folder case, which is manual by design.
