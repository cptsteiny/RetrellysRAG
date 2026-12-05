# M1 P1 fix batch FB-13b (end of phase)

Plan: `docs/plans/2026-11-29-m1-p1-storage-core.md`. Specs as committed at e4ed4db. Nothing is
committed; no push, no CI run. Another agent (FB-13a) worked in the same tree; none of its files
were edited. The six items each have a test written first and a red run, quoted below. Raw
outputs of the red, mutant and demo runs were kept in the session scratchpad while working.

## Files changed

| File | Item | Change |
|---|---|---|
| `src/retrellysrag/storage/settings.py` | 1 | `set` and `unset` read the corpus layer from the stored rows in their own transaction (`_layered`); `unset` compares the load with and without the row; the "effective value unchanged" skip is gone; `effective` must be a `ConfigSnapshot` (else `TypeError`) |
| `src/retrellysrag/config/corpus_layer.py` | 1, 2 | `corpus_layer(..., log=False)` for a write's check; `check_corpus_write` checks the allowed layers before parsing the value |
| `src/retrellysrag/config/resolver.py` | 1 | `ConfigSnapshot.with_corpus(layer, *, log=True)`: `log=False` logs no ignored key (a check, not a load) |
| `src/retrellysrag/storage/vecfile.py` | 3 | `_append` calls `fsync_file` after the row and id writes, before `_write_counters`; module docstring |
| `src/retrellysrag/storage/sqlite.py` | 4, 5 | `inspect_database` and `probe_through_wal` pass the path to the translation; `_connection_path` renamed `connection_path` (public, for the callers below) |
| `src/retrellysrag/storage/migrate.py` | 5 | `_initialize` passes the path; `_script_error` keeps `STO_DB_READONLY` (with the file and, for a corpus, its id) instead of turning it into `STO_MIGRATION_FAILED`; `_corpus_id_of` |
| `src/retrellysrag/storage/originals.py` | 5 | `_storage_error(..., path=, corpus_id=)`; `recover_moved` passes the corpus database |
| `src/retrellysrag/storage/maintenance.py` | 5 | `_incremental_vacuum` passes the connection's file and the corpus id |
| `src/retrellysrag/storage/copy.py` | 5 | `copy_consistent` passes the destination file |
| `tests/config/test_corpus_layer.py` | 1, 2 | 4 new tests (6 cases) |
| `tests/storage/test_purge_superseded_holder.py` | 1 (FB9-F1) | 1 new test (2 cases) |
| `tests/storage/test_vecfile.py` | 3 | 1 new test |
| `tests/storage/test_db_readonly.py` | 4, 5 | 5 new tests |
| `tests/storage/test_slots.py` | 6 | `test_cpu_heavy_limit_across_corpora__STO_163`: bound counted from the slot being free |
| `tests/storage/test_lease.py` | 6 | `test_three_process_race__STO_193`: `lapse_s = 60` for the race; failure message lists the events |
| `docs/plans/reports/m1-p1-fb-13b.md` | | this report |

## Item 1: FB-8 (FB7-R3-1, FB7-R3-3) and FB9-F1

**Change.** `CorpusSettings.set` and `unset` no longer trust a view from the caller for the
corpus layer. Inside the write transaction they read the `corpus_settings` rows and the facts,
build the layer (`corpus_layer`, logging off) and put it over the user layer of `effective`
(`ConfigSnapshot.with_corpus`, replacing any corpus layer the snapshot holds). `set` passes that
view to `check_corpus_write`. `unset` builds the layer with and without the row and refuses with
`CFG_VALUE_INVALID` when the layer without it ignores a row the layer with it applies (the
reviewer's suggested fix). That removes the skip of FB7-R3-3 and also settles FB7-R3-2's effect
(the value below is no longer validated as a corpus write). The refusal's `detail.expected` is
the `expected` text of the key's broken rules, or a sentence naming the rows that would be
ignored.

**Tests** (`tests/config/test_corpus_layer.py`):

- `test_set_and_unset_check_the_stored_rows_whatever_view_is_passed__CFG_103__CFG_120[none, user_snapshot, stale_corpus_layer]`: FB7-R3-1 (a), (b), and a snapshot whose corpus layer predates the `low` row. Unset of `high` and `set high = 20` are refused, nothing written, no epoch; allowed writes still pass.
- `test_unset_takes_the_layer_below_from_the_snapshot_without_its_corpus_layer__CFG_103__CFG_013`: FB7-R3-1 (c). Refused with the narrow user snapshot, with or without its corpus layer; a view that is not a `ConfigSnapshot` raises `TypeError` for `unset` and `set`; allowed with a roomy user layer.
- `test_unset_allowed_while_rows_the_load_already_ignores_stay_ignored__CFG_103__CFG_013`: FB7-R3-3. A broken pair blocks neither an unrelated unset or set, nor the removal of its own rows; FB7-R3-4's case (the old `low` applies after the unset) is shown.

**Red run** (working tree before the change; `settings.py` and the config modules were as at HEAD), `timeout 300 uv run pytest tests/config/test_corpus_layer.py -q -p no:cacheprovider -k "stored_rows or layer_below or already_ignores or CFG_251"`: `5 failed, 3 passed`. The four FB-8 failures were `Failed: DID NOT RAISE RagError` (the unsets and sets that break the pair went through without a full snapshot); the fifth is item 2's. The already-ignored test passed on the old code, as expected (it guards the skip's removal); its red run is a mutant: `newly = _ignored(after) - {canonical}` (refuse when any row is ignored after removal) fails exactly that test (`1 failed, 30 passed`). A second mutant, using the caller's corpus layer when the snapshot has one (no re-read), fails 4 tests (`[stale_corpus_layer]`, the layer-below test, and the two FB-7 unset tests).

**FB9-F1.** `tests/storage/test_purge_superseded_holder.py::test_recover_moved_moves_under_the_write_lock__STO_143[put_back, deleted]`, the reviewer's probe adapted to the current code: the purged state is written under `lease=A, content=True` and the `originals` row is deleted (FB-14's guards), the thread's error is captured and reported, and the object's presence is asserted at the end. It passes on the current code. Red run on mutant D3 (`_restore` moves or deletes after its transaction commits) in a scratch worktree at HEAD with the new test copied in: `2 failed` (`Failed: DID NOT RAISE OperationalError` in both cases: another connection took the write lock during the move).

## Item 2: CFG-251, layers before the value

**Change.** `check_corpus_write` raises `CFG_KEY_NOT_WRITABLE` (reason `layer`, `layer: corpus`, `allowed_layers`) for a key whose layers lack `corpus` before it parses the value. The detail matches what `KeyRegistry.validate` gives for the same case.

**Test.** `test_layer_checked_before_the_value__CFG_251[not json, "text", 1]` for `t6.user_only` (no corpus layer) and `budgets.t6.cap` (barred prefix).

**Red run** (same command as item 1): `test_layer_checked_before_the_value__CFG_251[not json]` failed with `assert 'CFG_VALUE_INVALID' == 'CFG_KEY_NOT_WRITABLE'`. The other two values passed already: `validate` checks the layer before the value, so only text that is not JSON showed the wrong order.

## Item 3: RF11-N1, rows and ids durable before the counters

**Change.** `_append` calls `fsync_file(fh.fileno())` (the full sync of STO-140) after writing the rows and ids and before the three counter writes. A failed sync raises `OSError` inside the mutation step, which the existing handler logs and swallows: no counter is written, the delta serves the rows.

**Test.** `tests/storage/test_vecfile.py::test_append_syncs_rows_and_ids_before_its_counters__STO_111__STO_117`, as spec 02's "Torn appends" text asks: with `_write_at` and `fsync_file` recorded, a sync comes after the row and id writes and before the write at offset 160; a sync that raises (EIO, then ENOSPC) leaves the counters as they were and writes no counter; search matches the brute-force scan with the new rows served from the delta; the lease-start checks (`vector_file_checks`) find the file in step (no rebuild queued) and append the rows.

**Red run** (vecfile.py as at HEAD), `timeout 300 uv run pytest tests/storage/test_vecfile.py -q -p no:cacheprovider -k syncs_rows`: `1 failed`, `AssertionError: [('write', 6656), ('write', 528544), ('write', 160), ('write', 128), ('write', 160)]` (no sync at all before the counters).

The prompt asked to test "that a torn append with zero rows cannot pass the lease-start checks or be served". A power cut cannot be produced in a test; with the sync in place a torn append with zero rows cannot arise, so the test asserts the ordering that guarantees it, plus the failure path (a failed sync publishes nothing, the rows are served from the delta, the checks pass the file honestly). The lease-start check itself was not changed (no row-norm check); spec 02 now states the guarantee as the write order.

## Item 4: R1-F6, registry in a read-only directory

**Finding today.** Since the `STO_DB_READONLY` fix the start no longer fails with a raw error: `inspect_database` translated the refusal, but without a path, so the message said `a database file`.

**Change.** `inspect_database` (and `probe_through_wal`, same pattern) pass the database path to the translation, so `readonly_file_label` names the directory when the three files are writable or absent and the directory is not (STO-288).

**Test.** `tests/storage/test_db_readonly.py::test_registry_in_a_readonly_directory_fails_at_start_with_its_code__STO_288__STO_034`: registry created, siblings absent (asserted), data home made read-only; opening the registry raises `STO_DB_READONLY`, not retryable, naming `directory <data home name>`, no path. Where `os.access` says the directory is still writable (Windows, where Python reports directories writable whatever the attribute), the registry opens and takes a write. After the directory is writable again the registry opens and lists the corpus. Skipped for root only, as the file's other mode tests.

**Red run** (sqlite.py as at HEAD), `timeout 300 uv run pytest tests/storage/test_db_readonly.py -q -p no:cacheprovider -k "readonly_directory or names_its_file or logs_its_file or migration_script"`: `5 failed`; this test: `AssertionError: The write to a database file was refused ...`, `assert 'a database file' == 'directory data home é'`.

## Item 5: `STO_DB_READONLY` callers without a path; migration scripts

**Change.** `originals` (the fence read of `recover_moved`), `maintenance` (`_incremental_vacuum`), `copy` (`VACUUM INTO`, naming the destination file) and `migrate` (`_initialize`, `_script_error`) pass the file and, for a corpus database, its id. `_script_error` returns `STO_DB_READONLY` for a read-only refusal (as it already did for `STO_DISK_FULL`), so a migration on a read-only file is not reported as a broken script.

**Tests** (`tests/storage/test_db_readonly.py`), each with a real SQLite refusal (`PRAGMA query_only = ON`, which raises code 8) except the originals one (its fence read is a read, so the error is injected):

- `test_maintenance_vacuum_refused_names_its_file__STO_288`: names `corpus.db of corpus alpha`.
- `test_copy_refused_names_its_file__STO_288`: names `alpha-copy.db`; no destination left.
- `test_originals_fence_read_refused_logs_its_file__STO_288__STO_289`: one error log naming `corpus.db of corpus alpha`, no path.
- `test_migration_script_refused_raises_db_readonly__STO_288__STO_253`: `STO_DB_READONLY` naming `corpus.db of corpus alpha`, rolled back, `user_version` unchanged.

**Red run** (same command as item 4): the four failed with `assert 'a database file' == 'corpus.db of corpus alpha'` (maintenance), `assert 'a database file' == 'alpha-copy.db'` (copy), the log line `STO_DB_READONLY: The write to a database file was refused ...` (originals), and `('STO_MIGRATION_FAILED', False) == ('STO_DB_READONLY', False)` (migration).

`originals.put`'s `translate(exc, busy=False)` was left alone: it translates an `OSError` of a file write, which is never a read-only database refusal (`_is_readonly` looks at `sqlite3.Error` only).

## Item 6: the two CI flakes (Windows, Python 3.12)

Logs read with `gh run view <id> --log-failed` (no CI run started).

### `test_cpu_heavy_limit_across_corpora__STO_163` (run 47353999293)

**Diagnosis.** The failing assertion timed the waiting job's start from the return of `stop()` on the killed holder: `(695.343 - 687.234) <= 4.0`, 8.1 s. `stop()` waits until the killed process tree has exited, and the waiting worker tries the slot before each claim, every tick (0.5 s here). What remains is the release of the dead process's lock on `locks/cpu-heavy-0.lock`: on POSIX it is immediate, but Windows documents that when a process ends with a region locked "the time it takes for the operating system to unlock these locks depends upon available system resources" (LockFileEx, Remarks). The run's log also shows a write transaction of the test taking 1.43 s against its 1 s bound: a loaded runner. Demonstration, in a scratch worktree at HEAD: the HEAD test with the test process holding the slot for 6 s after the kill (standing in for a late release) fails the same way (`assert (983962.98 - 983956.43) <= (2.0 + 2.0)`); the new test passes under the same delay.

**Change.** The bound now counts from the moment the slot is free: after the kill the test asks `CpuHeavySlots.available()` (take and give back at once) every 50 ms until it first says free, and then stops asking, so it cannot keep the worker out; if the worker takes the slot first, the bound counts from the last time the slot was seen held. The bound is `election_poll_s + 3 s` (2 s, plus the 0.5 s tick, plus a margin for the claim and the test's read on a 2-core runner), against 4 s before. The overall wait is 60 s with a liveness check of the surviving worker. What the test proves is unchanged: only one heavy job runs, the free job runs meanwhile, and the waiting job starts promptly once the dead holder's slot is free. A mutant worker that, after finding no slot, does not try again for 7 s fails the new test (`assert (983995.51 - 983982.84) <= (2.0 + 3.0)`).

### `test_three_process_race__STO_193` (run 47352929143)

**Diagnosis.** The failure was `assert all(e[3] for e in events)`: in at least one acquisition the registry row read just after `try_acquire` returned `acquired` named another holder or generation. Nothing writes another holder's `holder_id` and `generation` except an acquire, and while a live process holds `worker.lock` another process can take the lease only at step 5: the holder's `heartbeat_at` older than `lapse_s` (3 s in this fixture), or (STO-342) a released row older than `lapse_s`, which a race that never leaves the corpus free for 3 s does not produce. So a holder's heartbeat went more than 3 s without a write while it held, and a racer took over, legitimately (spec 02 step 5; the fence decides every write, STO-197). On a 2-core Windows runner, three processes write `registry.db` in a tight loop, and the heartbeat's registry write waits on that lock; the acquire's own step 6 waits on the corpus database too. The log has no more detail (the assertion printed no events). Demonstration in a scratch worktree at HEAD: a holder stalled 4.5 s after step 6 with its heartbeat writes stalled gives exactly the CI failure (`assert False` at that line); the new test passes under the same stall.

**Change.** The race sets `data.worker.lapse_s = 60` in the data home's configuration before the children start, far beyond the 20 s race, so no takeover of a stalled holder can occur; the generation, interval-overlap and spy checks are unchanged. The inconsistent-row assertion now prints the events. That the test still catches two holders: a mutant that treats a heartbeat older than 0.05 s as lapsed fails it (`AssertionError: two processes held the lease at once`). Lapse-based takeovers keep their own tests (STO-191, STO-342).

## Commands and results

All on macOS. Exit status printed for each.

| Command | Result |
|---|---|
| `timeout 1700 uv run pytest -q -p no:cacheprovider` (3.13, shared tree, FB-13a's work uncommitted) | `1 failed, 1775 passed, 3 deselected`, exit 1. The failure is `tests/storage/test_rebuild.py::test_keyword_rebuild_keeps_changes_between_units__STO_283__STO_093` (`assert 154 in set()` for `prefix : newprefixword`), in FB-13a's area (index text of changed prefixes), not mine: see the next two rows |
| `timeout 1700 uv run --isolated --python 3.12 pytest -q -p no:cacheprovider` (shared tree) | `1 failed, 1775 passed, 3 deselected`, exit 1; the same single test |
| Scratch worktree at 055fffe with only my 15 files copied in: `uv run --isolated pytest tests/storage/test_rebuild.py`, then `timeout 1700 uv run --isolated --python 3.13 pytest -q -p no:cacheprovider` | `26 passed`; whole suite `1749 passed, 3 deselected`, exit 0 |
| After FB-13a was committed (2494c8b, HEAD 30f816c), shared tree: `timeout 900 uv run pytest -q -p no:cacheprovider tests/storage/test_rebuild.py tests/config tests/storage/test_db_readonly.py tests/storage/test_vecfile.py tests/storage/test_purge_superseded_holder.py tests/storage/test_slots.py tests/storage/test_lease.py tests/storage/test_migrate.py tests/storage/test_copy.py tests/storage/test_maintenance.py tests/storage/test_originals.py` | `458 passed`, exit 0 (the `test_rebuild` failure is gone with FB-13a's committed code) |
| `uv run ruff check --no-cache` (whole tree) | `All checks passed!`, exit 0 |
| `uv run ruff format --check` (whole tree) | `250 files already formatted`, exit 0 |
| `uv run ruff format` and `uv run ruff check --no-cache` on my 15 files | 3 reformatted, then all checks passed, exit 0 |

The whole suite was not rerun on 3.12 after FB-13a's commit; the coordinator's pre-commit run covers that.

## Requirement IDs covered by passing tests

CFG-103, CFG-120, CFG-013 (FB-8); CFG-251; STO-143 (FB9-F1); STO-111, STO-117 (torn appends); STO-288, STO-034, STO-289, STO-253 (read-only); STO-163, STO-193 (hardened).

## Deviations and assumptions

1. **`effective` without a snapshot.** Spec 12 CFG-120: "Every writer validates a write before it applies it, so an invalid value is never written." The corpus rows are now always the stored ones. The user layer is not in the corpus database, so with `effective=None` the registry defaults stand in for it, as before; a P6 writer must pass its user snapshot. A view that is not a `ConfigSnapshot` is now refused with `TypeError` (the reviewer's minimum fix), since it cannot give the layer below.
2. **Logging during a check.** CFG-354 logs ignored keys when a layer is loaded. A write's check reads the layer without loading it, so `corpus_layer` and `with_corpus` gained a `log` flag, off for the check; otherwise every write would repeat the warnings of rows it did not touch.
3. **Unset refusal detail.** The refusal of an unset is `CFG_VALUE_INVALID` with `detail.expected` from the broken rules (`t6.pair.low is at most t6.pair.high`), as `set` gives; when no rule of the key names the affected rows (a validator of another key), a sentence naming those rows.
4. **Migration read-only class.** STO-288 names "a write to a corpus database or to `registry.db` that SQLite refuses with `SQLITE_READONLY`"; a migration script is such a write, so `_script_error` now keeps `STO_DB_READONLY`, as the dispatch asked. The corpus id in its message is read from `corpus_meta` when the table exists.
5. **`connection_path`.** `sqlite._connection_path` became public (`connection_path`) so `migrate` and `maintenance` can name the file without importing a private name.
6. **Item 4 reading.** The dispatch says to map the start failure to `STO_DB_READONLY` naming the directory. R1-F6's suggested alternative (open read-only so queries still run, STO-034) was not taken: with the `-shm` absent and the directory read-only, SQLite refuses even the first read of the open, so the read path would fail the same way.
7. **Item 3 scope.** The write order is the fix; no row-norm check was added to the lease-start checks.

## Not done

- No Windows or Linux run (CI is paused). The item 6 diagnoses rest on the CI logs, the code paths and macOS demonstrations, not on a Windows reproduction.
