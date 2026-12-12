# M1 P2 FB-U5: fix batch for review unit U5 (Task 10, schema and queue)

Task: fixes U5-F1 to U5-F4 of `docs/plans/reviews/m1-p2-u5-schema-queue.md`. Not committed.

## Findings and how each was met

| Finding | Change | Test |
|---|---|---|
| U5-F1 | Test only. The contract test of `unit_details` now holds done units `doc:1:record:x` and `x:record:9` (the prefix after the start); `unit_details(job, "record:")` must not return them, and `"doc:"` and `"x:"` return exactly their own unit. The old `"doc:"` empty-result assertion became `"none:"`, because a `doc:` unit now exists. | `test_unit_details_by_prefix__STO_162` (contract, run as `TestJobQueueDefault`) |
| U5-F2 | Test only. Same lease generation, current lease: `finish(succeeded)` then `finish(failed)` raises `LeaseLost`, state, result and error code stay; a job requeued by preemption (`requeue`) then `finish` raises `LeaseLost` and stays `queued`. SQLite-specific: the run report stays the first one (no `second` key). | `test_a_job_that_is_not_running_under_the_lease_cannot_finish__STO_164` (contract); `test_a_second_finish_keeps_the_first_report__STO_164__STO_168` (`tests/storage/test_jobs_ingest.py`) |
| U5-F3 | `resume` of a `paused` job now sets `approval_id = NULL` with `wait_for = NULL`. Spec check: STO-160 and OPS-017 never say `approval_id` is kept on a `JobQueue.resume`. OPS-017 sends a `consent` resume through `set_consent_wait` and `settle_consent`, not this primitive, and STO-160's `settle_consent(approved)` and the `expected` null rule want no stale id. | `test_resume_of_a_consent_wait_clears_its_fields__STO_160__STO_164` (contract) |
| U5-F4 | `enqueue_in` logs at debug ("job row written in the caller's transaction"); `enqueue` keeps its info line (it commits its own transaction). | `test_enqueue_in_logs_no_info_before_the_commit__STO_160` (`tests/storage/test_jobs_ingest.py`): a rolled-back `enqueue_in` leaves no record at info or above from `retrellysrag.storage.jobs`; `enqueue` leaves an info record naming the job |

Files changed: `src/retrellysrag/storage/jobs.py`, `tests/storage/contracts/job_queue_contract.py`, `tests/storage/test_jobs_ingest.py`. `tests/storage/test_jobs.py` untouched.

## Red run (step 1)

Run in a scratch worktree on the unfixed `src` (HEAD) with the new tests copied in:
`2 failed, 215 passed`.

- `tests/storage/test_protocols.py::TestJobQueueDefault::test_resume_of_a_consent_wait_clears_its_fields__STO_160__STO_164`: `AssertionError` (`approval_id` still the stored id after `resume`).
- `tests/storage/test_jobs_ingest.py::test_enqueue_in_logs_no_info_before_the_commit__STO_160`: `assert not [<LogRecord: retrellysrag.storage.jobs, 20, ... jobs.py, 427, "job enqueued: corpus_uid=%s job_id=%s kind=%s">]`.

F1 and F2 test code that already exists in `src` (the code was right; the tests lacked power), so those tests pass on HEAD and are shown by the planted faults below.

## Planted faults (scratch worktree, fixed `src` plus one change; main `.venv` with `PYTHONPATH` set to the worktree's `src`)

Command in each: `python -m pytest -n 0 tests/storage/test_protocols.py tests/storage/test_jobs_ingest.py tests/storage/test_jobs.py`. Clean: `247 passed`.

| Fault (one line in `src/retrellysrag/storage/jobs.py`) | Result | Failing tests |
|---|---|---|
| F1: `substr(unit_key, 1, length(?)) = ?` replaced by `(instr(unit_key, ?) > 0 OR ? = '')` | 1 failed, 246 passed | `test_unit_details_by_prefix__STO_162` |
| F2 (M31): in `finish`, `control = self._running_control(...)` replaced by `control = "none"` | 3 failed, 244 passed | `test_a_job_that_is_not_running_under_the_lease_cannot_finish__STO_164`, `test_a_second_finish_keeps_the_first_report__STO_164__STO_168`, `test_pause_reason_lifecycle__STO_164` (the last was the only one before) |
| F3: `approval_id = NULL` removed from `resume` | 1 failed, 246 passed | `test_resume_of_a_consent_wait_clears_its_fields__STO_160__STO_164` |
| F4: the `enqueue_in` line back at `log.info` | 1 failed, 246 passed | `test_enqueue_in_logs_no_info_before_the_commit__STO_160` |

The scratch worktree is removed.

## Other paths of the changed code (step 6)

- `resume` has one caller path (`JobQueue.resume`); its `running` branch (a withdrawn pause) does not touch `wait_for` or `approval_id`, and a `running` job has none. Covered by `test_pause_cancel_resume__STO_164` in `tests/storage/test_jobs.py` (passing).
- The cancel paths (`_cancel`, line 648; the `set_control` cancel of a paused job, line 992) clear `wait_for` but not `approval_id`. The dispatch asked for `resume` only, and a cancelled job is final, so a stale `approval_id` there blocks no `set_consent_wait` (the compare-and-set needs `paused`). I did not change them. Spec 02 STO-160's `denied` outcome through `settle_consent` (P3) is the path that must clear it.
- `enqueue_in`'s log: `enqueue` is the only other writer of the same row; unchanged.
- `finish`'s guard: `requeue` and `_cancel` share `_running_control`; `requeue` after a final state is covered by the other `requeue` tests of `test_jobs.py`. The fix moves no failure to another case.

## Commands and results

- `uv run pytest --suite storage-core`: 833 passed.
- `uv run pytest --suite storage-process`: 184 passed.
- `uv run pytest -n 0 tests/storage/test_protocols.py tests/storage/test_jobs_ingest.py tests/docs/test_publishable.py`: 384 passed (run after `ruff format`).
- `uv run ruff check src/retrellysrag/storage tests/storage`: clean; `uv run ruff format --check` on the same: clean.
- Python 3.13.18. The full parallel run, `--serial` and 3.12 were not run: other agents work in the tree (the coordinator runs them).

## Deviations and assumptions

- U5-F3 reads STO-164 and STO-160 as leaving `approval_id` on `resume` unspecified; I clear it, as the dispatch said. No spec text changes.
- New tests add no process, timing key or marker: all in process, well under 1 s.

## CH rows proposed

None: no plan, spec or kickoff text changed.
