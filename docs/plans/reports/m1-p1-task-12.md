# M1 P1 Task 12: Pending-approval rules (report)

Plan: `docs/plans/2026-11-29-m1-p1-storage-core.md`, Task 12. Requirement: STO-032 (with
STO-034 and the SR-11 version check of spec 02 section 14, STO-253). Not committed.

## Files

| File | Change |
|---|---|
| `src/retrellysrag/storage/approvals.py` | New: `REGISTRY_VERSION_NEEDED = 1`, `ApprovalState`, `FailReason`, `ApprovalRow`, `get_approval`, `effective_state`, `decide`, `fail`, `expire`, `finish`, private `_cas`, `_cutoff`, `_result_json` |
| `src/retrellysrag/storage/registry.py` | Docstrings only: the `record_pending_approval` docstring and the module docstring's bullet for it now point to `approvals.py` |
| `tests/storage/test_approvals.py` | New: 10 tests |
| `tests/support/approval_proc.py` | New: the child of the race test (`python -m tests.support.approval_proc <data_home> <by> <approval_id>...`) |

## What was built

- Every state change is one `BEGIN IMMEDIATE` registry transaction (`SqliteRegistry._write`)
  holding one `UPDATE pending_approvals SET state = ?, ... WHERE approval_id = ? AND state = ?
  [AND ...]`; True when `rowcount == 1`.
  - `decide(to="approved"|"denied")` from `pending`, with `AND requested_at >= :cutoff`
    (cutoff = `now - ttl_hours`, as UTC text; the fixed-width text form orders as time does).
    `now` and `ttl_hours` are required keyword arguments.
  - `fail(reason=...)` from `pending`; `result_json = {"reason": <reason>}`.
  - `expire` from `pending`, with `AND requested_at < :cutoff`.
  - `finish(to="done"|"failed", result=...)` from `approved`; writes `result_json`.
- `effective_state(row, now, ttl_hours)`: `expired` for a `pending` row when `requested_at <
  now - ttl_hours` (that is, `now` strictly after `requested_at + ttl_hours`), else the stored
  state. The boundary instant is the same in `effective_state`, `decide` and `expire`.
- Every function that takes the registry calls `registry.require_version(REGISTRY_VERSION_NEEDED)`
  first (SR-11), as Task 8's `lease.py` does. `effective_state` takes a row, not a registry, so
  it has no version check.
- Arguments are checked before any write and raise `ValueError` (a programming error): `to` not
  in the allowed pair, an unknown fail reason, a `now` not in the UTC text form, a `ttl_hours`
  that is not a non-negative `int`, a `result` that is not JSON (including NaN).

## Error classes at the boundary (tested)

| Error | Class | Test |
|---|---|---|
| Compare-and-set changes zero rows (already decided, expired, gone, wrong source state) | return False, change nothing; caller reads `get_approval` | `test_decide_is_compare_and_set`, `test_pending_to_failed_reasons`, `test_expired_request_cannot_be_approved`, `test_finish_moves_only_an_approved_request` |
| Read-only registry | `STO_REGISTRY_READONLY` before any write; `get_approval` still reads (STO-034) | `test_readonly_registry_refuses_approval_writes__STO_032__STO_034` |
| `STO_DB_BUSY` after STO-055's retries | raised, retryable; nothing written; the same call run again decides once (CAS keeps the retry safe) | `test_busy_registry_raises_retryable_and_a_retry_is_safe__STO_032` |
| Registry below `REGISTRY_VERSION_NEEDED` | `STO_SCHEMA_TOO_NEW` before any read or write (SR-11) | `test_approvals_check_the_registry_version_first__STO_032__STO_253` |
| Bad argument | `ValueError` (programming error), nothing written | `test_invalid_arguments_write_nothing__STO_032` |

## Red run (step 1)

All tests are of new code (no M0 behaviour is under test), so the red run is the import
failure the plan names in step 2:

```
$ timeout 300 uv run pytest tests/storage/test_approvals.py -q -p no:cacheprovider
ERROR collecting tests/storage/test_approvals.py
tests/storage/test_approvals.py:21: in <module>
    from retrellysrag.storage.approvals import (
E   ModuleNotFoundError: No module named 'retrellysrag.storage.approvals'
ERROR tests/storage/test_approvals.py
!!!!!!!!!!!!!!!!!!!! Interrupted: 1 error during collection !!!!!!!!!!!!!!!!!!!!
1 error in 0.03s
exit 2
```

Because an import failure says nothing about whether each test checks its rule, each rule was
also broken on purpose in the finished `approvals.py` (copy saved, mutation applied, tests run,
copy restored; `diff` confirmed the restore):

| Mutation | Result |
|---|---|
| WHERE without the state compare (`(state = ? OR 1)`) | 6 failed, among them `test_two_processes_approve_one_request_once__STO_032`: `assert 2 == 1` (`len(['child-a', 'child-b'])`): both children reported True |
| `decide` without the `requested_at >= cutoff` term | `test_expired_request_cannot_be_approved__STO_032` failed: `True = decide(..., to='approved', now='2026-12-05T07:07:58.974Z', ttl_hours=72)` |
| `effective_state` with `<=` in place of `<` (boundary) | `test_expiry_derived_on_read__STO_032` failed: `'expired' == 'pending'` at exactly 72 h |
| `fail` without its `require_version` call | `test_approvals_check_the_registry_version_first__STO_032__STO_253` failed: `DID NOT RAISE RagError` |

## Commands and results

| Command | Result |
|---|---|
| `timeout 600 uv run pytest tests/storage/test_approvals.py tests/storage/test_registry.py -q -p no:cacheprovider` | exit 0, 34 passed (Python 3.13) |
| `timeout 600 uv run --isolated --python 3.12 pytest tests/storage/test_approvals.py tests/storage/test_registry.py -q -p no:cacheprovider` | exit 0, 34 passed |
| The race test alone, 5 runs | exit 0 each |
| `uv run ruff check` on the four files | exit 0 |
| `uv run ruff format` on the four files (then `--check`) | exit 0, all formatted |
| `timeout 600 uv run pytest -q -p no:cacheprovider -x -n 0` (whole suite, Python 3.13, with the other agents' uncommitted work in the tree) | exit 0, 1400 passed, 3 deselected, 356 s |

## Deviations and assumptions

1. **`decided_at` of `decide` and `expire` is the `now` argument**, not a fresh clock read. The
   plan says "Each sets `decided_at` (UTC now)". `decide` and `expire` already take the caller's
   `now` to judge expiry, so writing the same instant keeps the judged time and the recorded time
   one value (and lets tests pass a synthetic `now`). `fail` and `finish` take no `now` and use
   `utc_now()`.
2. **`finish` overwrites `decided_at` and `decided_by`**, as the plan says ("Each sets
   `decided_at` ... and `decided_by`"; OPS-083: "then `done` or `failed` with `result_json` and
   `decided_by = cli_approve`"). The approval instant is therefore not kept in the row after
   `finish`; OPS-086's audit events (P3) record each change.
3. **The module docstring of `registry.py`** also said "The compare-and-set rules of STO-032
   arrive in M1"; it now points to `approvals.py` too. The plan's file table says "the
   `record_pending_approval` docstring points to `approvals.py`; nothing else". Both are
   docstrings about that method; no code in `registry.py` changed.
4. **Argument checks** (`ValueError` for a bad `to`, reason, `now`, `ttl_hours` or `result`) are
   not in the plan's text. They run before any write and add no behaviour for valid input.
   `ttl_hours = 0` is allowed (a request expires the instant after it is made).
5. **A malformed `requested_at` stored in a row** makes `effective_state` compare text with the
   cutoff (no parse). Rows are written only by `record_pending_approval` with `utc_now()`, so the
   fixed-width form holds.
6. **`expire`'s `by`**: the plan's signature has it; OPS-084 names the writers (`startup`, the
   lease holder's daily sweep, `doctor --apply`, `retrellys approve`); the value is the caller's.

## Not done here (by the plan)

OPS-080's identical-request reuse, OPS-084's sweep callers, audit events (OPS-086), the error
codes `OPS_APPROVAL_EXPIRED` and the terminal flow of `retrellys approve` are P3.

## What only CI can confirm

- The race test on Windows and Linux (two child processes contending on `BEGIN IMMEDIATE`;
  the children are stopped with `stop()`, tree and all, in a `finally`).
- The read-only test on Windows (the read-only attribute through `read_only_file`).
- The busy test's `timeout=0` holder connection on Windows.
