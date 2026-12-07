# M1 P1 review R8: vector files (Task 18)

Unit: plan `docs/plans/2026-11-29-m1-p1-storage-core.md`, Task 18, commit 2ba2b17. Implementer
report: `docs/plans/reports/m1-p1-task-18.md`. Standard: spec 02 section 8 (STO-107, STO-110 to
STO-125), STO-195, STO-198, STO-230, STO-288, STO-343, D-051, choice 2, and the plan's error
boundaries.

Probes ran under `tests/_review_r8/` on macOS, Python 3.13 (15 probes; directory deleted).
They target code new in this commit (`vecfile.py` does not exist at 2ba2b17~1), so a red run
against the parent commit would prove nothing. Each probe was paired with a control or an
exact assertion of the failure instead.

Summary: 1 must-fix (CI red, test defect), 2 should-fix (major), 4 minor or notes.

## Must-fix

### R8-F1: the Windows "alive" variant of test (e) releases A's handle before B's sweep runs (CI red)

| Field | Content |
|---|---|
| Severity | major (CI red on Windows 3.12 and 3.13, run 47142512846; plan Review Focus 3's `.tmp` sharing-error branch is never exercised) |
| Status | confirmed (probe P5 on macOS with `lsof`, and exact reasoning) |
| Requirement | STO-113 (2), STO-116, STO-343; plan Task 18 test (e) |
| Where | `tests/storage/test_vecfile.py:1708` (`go` sent before the branch at 1713); `src/retrellysrag/storage/vecfile.py:1274-1276` (handle closed on `FileWritesStopped`) |
| Scenario | The test resumes A, waits for `lost?`, then sends `go` (line 1708) and waits for `stopped` (1709). A's re-check finds `os_lock_held` false, raises `FileWritesStopped`, and the handler closes `fh` before re-raising, so A has no handle on its `.tmp` when it reports `stopped`. Only then does the Windows-only "alive" branch run B's checks (1717). With no open handle, Windows lets B's `sweep_leftovers` delete the file, and `assert tmp.exists()` (1718) fails. |
| Evidence | Probe P5 followed the same sequence and listed A's open files with `lsof -p`. The `.tmp` was open after `between` (True), still open after A found its loss and before `go` (True), and closed after `stopped` (False), with A still alive. So `vecfile` keeps the handle open between batches, as STO-113 (1) requires ("written through one handle opened once"), and closes it only when the attempt stops. STO-113 (2) requires that close: "a false re-check stops the attempt, which closes its handle and leaves the file to the sweep". The code is right and the test is wrong. Nothing else deletes the file: B's `vector_file_checks` -> `sweep_leftovers` -> `_unlink` succeeds because no handle remains. The plan's text for the variant ("A is resumed and left alive with its handle open") requires A to stay stalled inside `_between_batches`, which means before `go`. |
| Suggested fix | Restructure the alive branch. After `lost?` is true, do not send `go`. Wait for B to hold the lock, run the checks (A's `.tmp` is kept, one warning), call `sweep_leftovers` (listed in `kept`) and run B's own rebuild. Then send `go`, assert `stopped`, the unchanged SHA-256 and `renames? == []`, and check that the next sweep removes A's file. Keep the killed variant as it is. Do not change `vecfile`. |

## Should-fix

### R8-F2: a search's rebuild request waits on the lease holder's write lock (deviation 3)

| Field | Content |
|---|---|
| Severity | major |
| Status | confirmed (probe P1 and control) |
| Requirement | STO-230 ("is not blocked by the lease holder and never waits for a worker to be idle"), STO-055 (the no-wait write), STO-052; plan Task 18 deviation 3 |
| Where | `src/retrellysrag/storage/embeddings.py:450-470` (`_request_rebuild`); `src/retrellysrag/storage/vecfile.py:552` (`store.write(name="job.enqueue")`, an ordinary `BEGIN IMMEDIATE`) |
| Scenario | A search finds the file unusable (invalid header, odd `seq`, missing) or the delta above `delta_max_rows`, and no rebuild job is pending. The query thread then opens a second corpus connection in **write** mode and runs an ordinary write transaction while the caller's read transaction is still open. If the holder is inside any write transaction, the query thread waits up to `data.sqlite.busy_timeout_ms` (30,000 by default) plus STO-055's three retries. A document commit or propagation is exempt from the 1 s bound and can hold the lock that long. The write-mode open also migrates with `wait=True`, which can wait up to 60 s on `migrate.lock`, and it runs `private_dir` on every corpus subdirectory, all on the query path. After an odd-`seq` crash every search makes this request until a job is queued, so each query can stall. |
| Evidence | P1: a valid file was built, its magic corrupted, and a raw connection held `BEGIN IMMEDIATE` for 3 s. `search_dense` took 3.09 s, the length of the hold. Control: the same held writer with a valid file returned in under 1 s. |
| Suggested fix | Make the request a no-wait write (STO-055: `busy_timeout` 0, given up silently on `SQLITE_BUSY`, retried at the next search, since the pending check already deduplicates). Reuse one write connection per store rather than opening one per request, or open it with the no-wait read-path open so it never migrates or waits on `migrate.lock`. Add a test that holds a writer and bounds the search's latency. |

### R8-F3: after a power cut, reused `embedding_id`s at or below `high_water` are in neither the file nor the delta

| Field | Content |
|---|---|
| Severity | major |
| Status | confirmed by simulation (probe P8). The torn-append variant is unverified (exact reasoning; an OS writeback order cannot be forced in a test). |
| Requirement | STO-117 ("Search is therefore correct while the file ... after a power cut under `synchronous = NORMAL`, runs ahead of SQLite"), STO-120, STO-121; the `0002_m1.sql` comment that relies on AUTOINCREMENT |
| Where | `src/retrellysrag/storage/vecfile.py:1445-1485` (`vector_file_checks` has no check that the file is ahead of SQLite); `vecfile.py:928-973` (append, no ordering barrier) |
| Scenario | (a) An embed batch commits (WAL tail not yet synced under `NORMAL`) and its append reaches the vector file, setting `high_water` to H. A power cut loses the WAL tail, including the `sqlite_sequence` raise, but the vector-file pages had already been written back. After restart, new rows for **other** chunks get `embedding_id`s at or below H. The delta (`> H`) skips them. The file rows at those positions hold the lost commit's ids, which confirmation drops. The new chunks are invisible to dense search until some unrelated rebuild. (b) Torn append: the counter pages persist but the row or id pages do not. The ids read as 0, are dropped at confirmation, and the live rows at or below `high_water` are missing in the same way. |
| Evidence | P8 built a file, appended rows 101 to 110, then deleted those rows and lowered `sqlite_sequence` (as a lost WAL tail would). It then committed chunks 500 to 509, which reused the ids. Querying with chunk 500's vector: brute force top 5 `[500, 7, 67, 30, 38]`, `search_dense` `[7, 67, 30, 38, 51]`. Nothing in this unit detects this state, and the header and `seq` are valid. |
| Suggested fix | In `vector_file_checks` (acquire step 6), compare the file with SQLite. If `high_water` exceeds `sqlite_sequence.seq` for `embeddings`, raise `seq` to `high_water` (so ids are never reused) and enqueue a rebuild. Also check that every non-orphan row with `embedding_id <= high_water` has its id in the id array, and enqueue a rebuild (and treat the file as unusable) when one is missing. This covers both (a) and (b). If deferred, give it a requirement and place it with Task 21's step 6. |

## Minor and notes

### R8-F4: a search whose snapshot predates a replace, publish and tombstone misses the id

| Field | Content |
|---|---|
| Severity | minor |
| Status | confirmed (probe P7) |
| Requirement | STO-052 (one snapshot per query), STO-121, STO-109 and TIR-063 |
| Where | `src/retrellysrag/storage/vecfile.py:771-788` (a `-1` written after the snapshot excludes the row), `vecfile.py:813` (the `high_water` test passes the old row) |
| Scenario | A query's read transaction starts. Another connection replaces chunk X (STO-109), and the holder publishes and tombstones X's old file row. The query then reads the newer counters: X's old row is `-1` and X's new row holds the new vector. Confirmation keeps X's snapshot row (`embedding_id <= high_water`) but rescoring only reaches it through a file candidate. If the new vector scores low, X is absent although its snapshot vector is the top hit. The result mixes two states. |
| Evidence | P7: X was the snapshot's top-1. After replacing X with `-q`, publishing and tombstoning from a second connection, the old snapshot's `search_dense` top 5 lacked X. The window is one read transaction (at most about 2 s). |
| Suggested fix | When the counters' `epoch` is above the snapshot's epoch (the file is ahead of the query), fall back to the SQLite scan for that query (rare, bounded window). Otherwise, state in spec 02 that exactness holds against the newer of the snapshot and the file. |

### R8-F5: a second rebuild of one space in one process renames over the current generation

| Field | Content |
|---|---|
| Severity | minor (latent: needs two concurrent `rebuild` calls of one space in one process) |
| Status | confirmed (probe P6) |
| Requirement | STO-116 ("A file is never overwritten ... while current"), STO-113 (4) |
| Where | `src/retrellysrag/storage/vecfile.py:1222, 1267-1271` (`generation` taken from the first snapshot; `replace_with_retry` overwrites an existing target) |
| Scenario | Thread 1's rebuild stalls between batches. Thread 2 (its own store) rebuilds and swaps to generation 2. Thread 1 resumes and renames its `.tmp` onto `<fp>.2.vec`, now the current file, and only then fails at the swap with `RuntimeError`. On POSIX the current file's bytes change under its name. On Windows the replace fails on a mapped file. |
| Evidence | P6: SHA-256 of `<fp>.2.vec` changed; thread 1 raised `RuntimeError: the space's file generation changed during the rebuild`. Search stays correct here (the stray file is self-consistent and STO-117 confirms), but the invariant is broken. Task 21's single runner per corpus plus `enqueue_rebuild`'s dedupe probably prevent it today. |
| Suggested fix | Inside the rename's mutation step, re-read `file_generation` and refuse (as `FileWritesStopped` or an error that removes the `.tmp`) when it is no longer `generation - 1`, or when the target already exists and is at or below the current generation. |

### R8-F6: the rebuild disk-full boundary has no test (verified correct by probe)

| Field | Content |
|---|---|
| Severity | minor (test gap; the plan's "Error boundaries" rule requires each boundary to be tested) |
| Status | confirmed (probes P2 and P2b pass: behaviour correct, untested in the suite) |
| Requirement | STO-288, STO-113; plan Error boundaries ("Rebuild jobs, `STO_DISK_FULL`"); implementer report "Not completed" |
| Where | `src/retrellysrag/storage/vecfile.py:1283-1290` |
| Scenario | `ENOSPC` from a batch write (P2) or from `fsync_file` (P2b) raises `RagError` `STO_DISK_FULL` and removes the attempt's `.tmp`. One untested residue: `_remove_own_tmp` runs `fence_check`, which may itself fail on a full disk (the verifier's heartbeat write). That `RagError` is not caught (only `LeaseLost` is), so `STO_DISK_FULL` still surfaces but the `.tmp` is left for `sweep_leftovers`. That outcome is acceptable but should be stated. |
| Evidence | P2 and P2b passed. |
| Suggested fix | Add P2 and P2b as `test_rebuild_disk_full_removes_tmp__STO_113__STO_288`. |

### R8-F7 (note): float16 storage ranks by the dot product of the stored value, not by cosine

| Field | Content |
|---|---|
| Severity | note (wording versus behaviour; touches D-051's consequences, so the user decides) |
| Status | confirmed (probe P4) |
| Requirement | STO-121 ("true top `k` by cosine over all non-orphan stored vectors"), D-051 (normalize in float32, then cast) |
| Where | `src/retrellysrag/storage/vecfile.py:521-524, 817, 872` (scores are `float32(stored f16) @ q` with no re-normalization) |
| Scenario | After the float16 cast, stored norms range from 0.99980 to 1.00021. The dot product and the cosine order near-ties differently. |
| Evidence | P4: 3,000 stored float16 vectors, 500 queries. The top-10 order by dot product differed from the order by cosine on 10 queries (2 %). The plan's brute-force reference is the dot product too, so the tests cannot see this. |
| Suggested fix | Either state in spec 02 (and STO-121) that scores are the dot product of the query with the stored value as float32, or divide by the stored norm at rescoring and keep the file rows normalized. The second changes STO-113's byte-for-byte test. |

### R8-F8 (note): deviation 9, the contract suite never reaches the file path

The contract's `FP = "c" * 64` cannot name a vector file (MOD-240: 16 hex). `rebuild` refuses it
with `ValueError`, and the contract binding has default `sqlite_scan_rows`, so its three search
tests exercise only STO-125's SQLite scan. The file path is well covered by `test_vecfile.py`:
STO-121 brute force across append, tombstone and swap, plus a randomized probe (P3, 6 seeds × 40
mixed operations of add, replace, orphan, publish, lagging tombstone, rebuild and stale-id sweep,
each followed by 3 searches with random `k` and `allowed`) that matched brute force every time.
A second `VectorIndex` implementation would get no file-path contract coverage. Suggested
(optional): give the contract a 16-hex `FP` and `sqlite_scan_rows = 0` in a binding that holds
`worker.lock`, or record the gap.

## Checked and found sound

- **Brief R5-F6:** `write_lock` is an `RLock`. No mutation step calls `release`, the verifier or a database write while holding it. `fence_check` (whose `LeaseLost` can run `_drop`) runs before the lock in `_mutation_step`, and `_remove_own_tmp` runs outside it. `_free_lock` enters `hold_writes_for_release`, so a free waits for one step.
- **Brief R5-F8 / Task 8 deviations 2, 8, 9:** every holder write calls `fence_check` (verifier renewal, STO-198) and re-checks `os_lock_held` under the write lock before each append, tombstone, rename and unlink. `publish`, `tombstone`, `rebuild` and `delete_space` gate on `run_due_os_lock_hooks` plus `file_writes_allowed`, and the step-6 checks gate on `os_lock_held`. `sweep_below_current` takes no lock, as the plan says.
- **Brief R1-F8:** `rebuild_batch_rows`, `search_block_rows` and `max_open_vector_files` are clamped to at least 1 where read, and `row_estimate` clamps too.
- **Brief:** `PENDING_METHODS` is gone (no reference in `src` or `tests`).
- **The seq protocol:** three writes in the right order through unbuffered `seek` and `write`. `read_counters` accepts only equal, even `seq`. `_sane` refuses out-of-range counters. A killed writer leaves `seq` odd, and readers fall back.
- **Append:** the whole delta in `embedding_id` order, re-filtered under the lock against the current `high_water`. Capacity overflow writes nothing and enqueues. Rows committed during an append get higher ids (AUTOINCREMENT, serialized writers), so none falls below the new `high_water`; F3 is the exception.
- **Rebuild:** per-attempt `O_EXCL` name of the right form, one handle, a re-check before each batch, header then `fsync_file`, the rename as a mutation step, `fsync_dir`, and a fenced swap with the `generation` reason. Reading batches in separate snapshots is safe because rows at or below the first snapshot's `high` can only disappear (no orphan is revived; `_insert` deletes and re-inserts). Deviation 4 (`FileWritesStopped` when writes are not allowed at the start) is right: a `RebuildReport` for an unwritten file would let the job succeed.
- **Exact search:** the repeat condition, `allowed` filtering in the file blocks and the delta, the `high_water` drop in `_confirm`, duplicate ids, tombstone lag, and the `every_row` exit. P3 found no mismatch.
- **Deviation 6:** the tombstone rule keeps exactly the last current row of a replaced-then-published id. Positions follow `embedding_id`, so the last is the current one.
- **Deviation 2:** the `jobs` row matches `SqliteJobQueue.enqueue`'s for a `free` job without consent, and the check and the insert are one transaction.
- **Collectors:** `sweep_below_current` never touches a file at or above the current generation. `sweep_leftovers` removes files above it and `.tmp` files as unlink steps and keeps a file on a sharing error. `CACHE.drop_path` runs before an unlink in this process.
- **Mapping cache:** a new generation replaces and closes the old entry, the LRU limit holds, `on_epoch_change` only marks entries, and `forget_corpus` drops them.
- **Logs:** corpus uid, fingerprint, errno and file name only. No path, query or document text.

## Audit

Coordinator, 2026-12-03.

| Finding | Outcome |
|---|---|
| R8-F1 Windows test sends `go` too early | Confirmed (lsof probe). Fix now: batch FB-11 reorders the test; code unchanged |
| R8-F2 search's rebuild request can block the query | Confirmed (probe). Fix now (FB-11): no-wait request |
| R8-F3 ids reused at or below `high_water` after a power cut | Confirmed (simulation). Fix now (FB-11): file checked against SQLite at lease start |
| R8-F4 old snapshot misses a replaced chunk | FB-11 checks spec 02's read rules; fix if a requirement is broken, else documented |
| R8-F5 two concurrent rebuilds in one process | Fix now (FB-11): per-space rebuild lock |
| R8-F6 rebuild disk-full path untested | FB-11 adds the test |
| R8-F7 float16 ranks by dot product, not exact cosine | Owner, 2026-12-03: keep the code; the end-of-P1 spec clarification rewords STO-100 and STO-121: the score is the dot product of the query with the stored vector as float32, which equals cosine up to float16 rounding. D-051 unchanged |
| R8-F8 contract suite never searches a file | Accepted: covered by `test_vecfile.py` and the randomized probe |

## Re-review of FB-11

Commit 4df173b (`vecfile.py`, `embeddings.py`, `test_vecfile.py`); report
`docs/plans/reports/m1-p1-fb-11.md`. Reviewer, 2026-12-04. macOS only.

Red runs: the commit's `test_vecfile.py` copied into a scratch worktree at 4df173b~1. The F2 to
F5 tests fail there (9 failed: `never_waits`, `never_fails[corrupt, migrating]`,
`ahead_of_sqlite[reused, torn, ahead]`, `moves_ahead[replace, orphan]`, `serialised`). The F3
control and the two F6 cases pass there, as expected. I checked F6 by mutation: with
`_remove_own_tmp` removed from the failure path, both cases fail. `never_fails[corrupt]` fails
before the fix only because the `_open_nowait` seam is missing. Green: `test_vecfile.py` plus
`test_protocols.py` passed on 3.13 (161 passed) at 4df173b, and `test_vecfile.py` passed on 3.12
(51 passed). I ran two probes under `tests/_review_rf11/` in a scratch worktree, then deleted
them and removed the worktrees.

Summary: 0 must-fix, 3 minor. F1 to F6 are fixed as the audit assigned them.

### RF11-N1: a torn append whose vector pages are lost passes the new checks

| Field | Content |
|---|---|
| Severity | minor (half of R8-F3 (b) not covered; needs a power cut that writes back the counters page but not the row pages) |
| Status | confirmed (probe P1, simulation) |
| Requirement | STO-117 ("after a power cut ... runs ahead of SQLite"), STO-121; R8-F3 (b) "the row **or** id pages do not" |
| Where | `src/retrellysrag/storage/vecfile.py:1612-1647` (`_ahead_of_sqlite` reads the id array only); `vecfile.py:1068-1077` (append writes rows, ids, counters with no ordering barrier) |
| Scenario | An append of rows 101 to 110 reaches the disk with its ids and counters, but the vector pages read as zero. At lease start, `_ahead_of_sqlite` finds every live `chunk_seq` in the id array and the epoch is not ahead, so the file passes. The zero rows score 0 at candidate selection. Their chunks are at or below `high_water`, so they are not in the delta either. Dense search misses them until an unrelated rebuild. |
| Evidence | P1: build 100 rows, publish 101 to 110, zero the 10 rows' vector bytes, `CACHE.clear()`, then run `vector_file_checks`. Result: `enqueued=()`, `tombstoned=0`. With chunk 105's stored vector as the query, brute force gave `[105, 35, 3, 8, 4]` and `search_dense` gave `[35, 3, 8, 4, 60]`. |
| Suggested fix | Either `fsync_file` the rows and ids before the counter writes of an append (one fsync per publish), or have the checks read back the norms of the rows above the last rebuilt `high_water` and invalidate the file when one is zero. Or record the residual in spec 02 (STO-117) at the end-of-P1 clarification. |

### RF11-N2: counters' `epoch` can move backwards between two writer threads, reopening R8-F4

| Field | Content |
|---|---|
| Severity | minor (latent: needs two threads of one holder writing one file; no production caller of `publish` or `tombstone` exists yet, and Task 21's runner is meant to be the single writer) |
| Status | confirmed (probe P2) |
| Requirement | STO-052, STO-117, STO-121; the invariant the F4 fix relies on: the counters' `epoch` is at least the epoch of every change the file reflects |
| Where | `vecfile.py:1049` (append reads the epoch before the mutation step), `vecfile.py:1076` (writes it unconditionally); `vecfile.py:1139` (tombstone, same pattern); `vecfile.py:965` (the F4 test) |
| Scenario | Thread X's `publish` reads its delta and epoch E, then waits for the file-write lock. Meanwhile another connection orphans chunk T (epoch E+1), and thread Y's `tombstone` writes -1 for T with counters epoch E+1. X then appends and writes counters epoch E. A query whose snapshot is at E sees `counters.epoch == snapshot_epoch` and uses the file, but T's row is already tombstoned. T is live in the snapshot and is missing from the result. |
| Evidence | P2: snapshot epoch 5, counters epoch 5 after both writes. The snapshot's top hit 80 is absent from `search_dense`'s `[53, 79, 154, 39, 205]`. |
| Suggested fix | Write `max(c.epoch, epoch)` in `_append` and `_tombstone`, using the counters read under the lock. That keeps the epoch monotonic whatever the thread order. |

### RF11-N3: the new lease-start steps and the search fallback are not in spec 02 and not on the clarification list

| Field | Content |
|---|---|
| Severity | minor (documentation; behaviour stated nowhere in the spec) |
| Status | confirmed (reading) |
| Requirement | Spec 02 section 13 acquire step 6 (line 368: the vector-file steps are rebuild if `seq` odd, tombstone, sweep, append); STO-111 (mutation steps: "the rows, ids and counters of one append; one tombstone; one rename; one unlink"); section 8 step 1 |
| Where | `vecfile.py:1694-1708` (sequence raise, ahead check, `_invalidate` writing an odd `seq`); `vecfile.py:965-972` (a file newer than the snapshot is not used) |
| Scenario | FB-11 adds three lease-start actions: raise `sqlite_sequence` for `embeddings`, test whether the file is ahead of SQLite, and make the file unusable with an odd `seq`. That last write is a new kind of mutation step. FB-11 also adds a search rule: counters newer than the snapshot mean SQLite rows are scored. The R8 audit table records no end-of-P1 spec clarification for R8-F3 or R8-F4, unlike R8-F7. A later reader of spec 02 would not expect `seq` to be made odd deliberately, or searches to skip a valid file. |
| Evidence | `grep` of `docs/` finds R8-F3 and R8-F4 only in this review and the FB-11 report. |
| Suggested fix | Add R8-F3 and R8-F4 to the end-of-P1 spec clarification: acquire step 6 gains the sequence raise and the ahead check, STO-111 lists the invalidation counter write as a mutation step, and section 8 step 1 states the snapshot-epoch rule. |

### Checked and found sound

- **R8-F1 (test (e) on Windows):** the alive branch now runs B's checks, B's sweep and B's rebuild while A is still stalled in `go.wait()` with its one handle open. Python's `os.open` on Windows shares read and write but not delete, so B's unlink gets a sharing error and the file is kept. `go` is sent only after that. Every wait is a condition wait: `wait_for` on `lost?` and on `os_lock_held(token)`, `take("stopped")`, and a `wait_for` over repeated sweeps (15 s). The only fixed delays are the polling intervals. A frees `worker.lock` from its heartbeat thread while its main thread is outside any mutation step, so B can take the lock on a 2-core runner. With no space file yet, the new F3 checks do nothing in this test. The killed variant is unchanged. The Windows branch still has its first real run in CI.
- **R8-F2:** `request_rebuild_nowait` uses `open_for_write(wait=False, migrate=False, budget_s=0)`: no migration, no `migrate.lock` wait, no `private_dir` pass. It then runs one autocommit `INSERT ... WHERE NOT EXISTS` through `nowait_write` (`busy_timeout` 0), so the dedupe holds across processes. Errors map as follows: busy or `MigrationDeferred` at debug; other `RagError`, `sqlite3.Error` or `OSError` at warning; the search always answers. STO-053 allows job enqueue and no-wait writes from any process. The test's 0.5 s bound (busy timeout 3 s) passed on macOS. A slow Windows open is the only foreseeable flake, and the 3 s timeout would still tell a real wait apart.
- **R8-F3:** check (a) has no false positive in normal running: every counter write records an epoch read from committed SQLite, and the epoch only rises (STO-150). Check (b) has none either: rows are never revived (`_insert` deletes and re-inserts, `copy_vector` inserts), and a rebuild's batches can only lose rows at or below `high`. `_raise_sequence` writes only when the sequence is low, as a fenced holder write; `sqlite_sequence` is not a visible table. After `_invalidate`, readers fall back through `read_counters` and the next checks enqueue again (dedupe).
- **R8-F4:** every embeddings change raises the epoch (STO-151, guarded from M1). The append and the tombstone read their epoch at or after the commit they reflect. A rebuilt file's older epoch is shielded by the swap, because a snapshot before the swap maps the old generation. So the comparison catches the reviewed case. RF11-N2 is the one gap.
- **R8-F5:** one `threading.Lock` per (corpus, fingerprint), taken around the whole rebuild. No path that holds the write lock or the release hook takes it, and the hooks that `_rebuild` runs never rebuild, so there is no deadlock. The test is deterministic: the second rebuild cannot finish while the first is gated.
- **R8-F6:** the test bites under mutation, as checked above. The residue in deviation 8 is stated.
- **Concurrency invariants unchanged:** vector files are written only through `_mutation_step` (fence, write lock, `os_lock_held` re-check). The odd/even `seq` protocol is unchanged, and `_invalidate` leaves `seq` odd under the same lock. `high_water` is re-filtered under the lock in `_append`.

**Verdict: R8 can close.** No must-fix. N1 and N3 go to the end-of-P1 spec clarification (or a small fix). N2 is a one-line monotonic-epoch fix that should land before Task 21 adds a second writer thread.

### Audit of the FB-11 re-review (coordinator, 2026-12-04)

| Finding | Outcome |
|---|---|
| RF11-N1 lease-start check reads ids only; a torn append with zero rows passes | Defer to the end of P1: fix batch FB-13 adds a write order (rows synced before counters) or a row-norm check, and the end-of-P1 spec clarification states the guarantee in spec 02 |
| RF11-N2 `_append`/`_tombstone` epoch read before the write lock can go backwards | Fix now, before Task 21: given to the implementer fixing the macOS CI failure (report m1-p1-fb-11-ci.md); checked when that fix is verified |
| RF11-N3 spec 02 does not describe FB-11's additions (id-sequence raise, file-ahead check, deliberate odd `seq`, search skips a newer file) | Defer to the end-of-P1 spec clarification |

R8 is closed. CI 47283858974 failed on macOS in `test_resumed_lock_owner_append_leaves_file_correct__STO_343__STO_195`; that failure is handled as its own fix (m1-p1-fb-11-ci.md) and does not reopen R8 unless its root cause is in FB-11's code.
