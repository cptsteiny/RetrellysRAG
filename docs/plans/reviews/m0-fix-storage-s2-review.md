# M0 review fix, storage unit S2: re-review

Commit under review: `6bfa07a` (migrations, SQLite layer, STO-199, STO-287 hint). Findings it
set out to fix: R1-F2 (blocker), R1-F9 (`m0-r1-storage-concurrency.md`), R3-F2, R3-F8
(`m0-r3-test-quality.md`), the STO-287 hint and the new STO-199 rule. Report:
`docs/plans/reports/m0-review-fix-storage-s2.md`.

Standard: spec 02 (re-approved 2026-11-21) STO-002, STO-051, STO-056, STO-250 to STO-257,
STO-287 to STO-289, section 20, STO-199; spec 12 CFG-103, CFG-110, CFG-120, CFG-121.

The reviewed files (`storage/migrate.py`, `storage/sqlite.py`, `storage/codes.py`,
`config/*`) are identical in the working tree and in `6bfa07a`; the uncommitted S1 changes
touch none of them.

Result: R1-F2, R1-F9, R3-F2, R3-F8, STO-287 and STO-199 are fixed. No blocker or major
finding. Three minor findings, all confirmed by probes.

## S2-F1 A healthy source that cannot be opened for a moment is reported `STO_DB_CORRUPT`

| Field | Content |
|---|---|
| ID | S2-F1 |
| Severity | minor |
| Status | confirmed |
| Requirement | STO-253 step 3 ("`STO_DB_CORRUPT` only if a `PRAGMA quick_check` of the source then fails"); STO-288 (`STO_DB_CORRUPT` for `SQLITE_CORRUPT` or `SQLITE_NOTADB`); spec 02 open point 10 (c) (Windows: a disk I/O error on the first open after a killed process) |
| Where | `src/retrellysrag/storage/sqlite.py:131-146` (`quick_check_ok` returns `False` for every `sqlite3.Error` that is not busy); used at `src/retrellysrag/storage/migrate.py:578` |
| Scenario | The copy fails with a transient error, and the source cannot be opened at that moment either. For example, on Windows a migration is retried right after a killed attempt: the dead process's handles still exist, so the copy and the check both fail with `disk I/O error` (open point 10 (c)). `quick_check` never runs, `quick_check_ok` returns `False`, and the runner raises `STO_DB_CORRUPT`, logs it at error, and its hint sends the person to restore from a snapshot, which loses every change since that snapshot. The database is healthy. |
| Evidence | Probe `test_probe_transiently_unreadable_healthy_source_reported_corrupt`: the copy seam makes the source unreadable (`chmod 0`) and raises `OperationalError("disk I/O error")`. Result: `STO_DB_CORRUPT`. After the mode is restored, `PRAGMA quick_check` of the source returns `ok`. |
| Suggested fix | Return "corrupt" only when `quick_check` runs and returns something other than `ok`, or raises `SQLITE_CORRUPT` or `SQLITE_NOTADB` (`_is_corrupt`). Report any other failure to open or check as `STO_MIGRATION_FAILED` naming the backup. Add the case to `test_backup_copy_errors_name_the_backup__STO_253`. |

## S2-F2 An unset is checked against STO-199 only before the lock, so a concurrent write can leave the pair broken

| Field | Content |
|---|---|
| ID | S2-F2 |
| Severity | minor |
| Status | confirmed |
| Requirement | CFG-120 (every writer validates before it applies; the coordinator extended this to `unset`), CFG-103, STO-199; CFG-124 (the owner's rules are checked again on the file as it is now, as `write` does under the lock) |
| Where | `src/retrellysrag/config/service.py:240-245` (the unset rule check uses `self.snapshot()` before the file lock is taken); `service.py:334-335` (`_check_result` for an unset checks only that the key is gone) |
| Scenario | The file holds `lapse_s = 90`. Process A unsets `lapse_s`. Its check passes, because the default 60 is at least 3 × the effective heartbeat of 10. Before A takes the lock, process B writes `heartbeat_s = 30`. That write is valid against the stored lapse of 90, and it commits. A then removes `lapse_s` under the lock without checking again. The file now holds `heartbeat_s = 30` with the default lapse of 60, which breaks the rule. At the next load `heartbeat_s` is ignored with `CFG_KEY_IGNORED`. B was told its write was applied, but it has no effect. A `write` is safe in the same race because it is validated again under the lock and by `_check_result`. |
| Evidence | Probe `test_probe_unset_race_leaves_pair_broken` runs B's write between A's check and A's lock. A's unset is accepted. The file reads `[data.worker] heartbeat_s = 30`. A fresh snapshot gives `(10, 60)` and lists `heartbeat_s` as ignored (`invalid_value`). |
| Suggested fix | Check the rules again for an unset inside `_apply_locked`, on `ConfigSnapshot(self._registry, layer)` with the key removed. Alternatively, in `_check_result`, refuse an unset whose result file has a rule key that the current file applies and that the result ignores. |

## S2-F3 A write that would repair a stored broken pair is refused

| Field | Content |
|---|---|
| ID | S2-F3 |
| Severity | minor |
| Status | confirmed |
| Requirement | CFG-103 ("evaluated on the effective values the write would produce") |
| Where | `src/retrellysrag/config/service.py:239` and the under-lock `validate` at `service.py:291-293`. Both read a view in which the stored broken pair is already ignored. |
| Scenario | The file holds `heartbeat_s = 30` and `lapse_s = 80`, which breaks the rule, so both are ignored and the effective values are 10 and 60. Writing `heartbeat_s = 25` would produce a file holding 25 and 80. That pair holds (80 ≥ 75) and both values would apply. The write is refused with `CFG_VALUE_INVALID`, because it is checked against the effective lapse of 60 rather than the 80 the write would leave in effect. The implementer's report lists this as deviation 5. The workaround is to write `lapse_s` first. |
| Evidence | Probe `test_probe_write_that_repairs_stored_pair_refused`: `CFG_VALUE_INVALID`. |
| Suggested fix | Under the lock, check the rules on the file the write would produce (`parse_user_bytes(out)` already runs in `_check_result`). Refuse only when the written key is then ignored for a rule (the current `_check_result` branch), and drop the pre-lock rule check, or keep it only as an early hint. Alternatively, record the stricter reading in spec 12 as a decision. |

## What I checked and found sound

| Area | Result |
|---|---|
| R1-F2, real kill | Probe: a child process copying with `backup(pages=1)` is killed with SIGKILL mid-copy. It leaves `corpus.db.v1.bak.tmp` and `corpus.db.v1.bak.tmp-journal`. The next write-open removes both, migrates to version 3, and leaves only `corpus.db.v1.bak`. A kill after the rename or between scripts is safe: each script commits with its bookkeeping, and the next open copies again from the version it finds. |
| Kill inside a `-- foreign_keys: off` script | Probe: the child is killed after the script body and before `foreign_key_check`/`COMMIT`. The database stays at version 1 with its child rows. The next write-open migrates to 2, with `foreign_keys = 1`, `schema_migrations` holding 2 rows and `schema_version = '2'`. `migrate.lock` is released when the process dies. |
| Atomicity | `BEGIN IMMEDIATE`, the body, the `schema_migrations` row, `<kind>_meta` and `PRAGMA user_version` run in one transaction. `user_version` rolls back with it (the dangling test asserts version 1). Committing with a separate `COMMIT` is needed: in Python's legacy transaction mode, `executescript` commits any pending transaction first. |
| Foreign keys after a script | They are turned back on in `finally`, on success (the returned connection reads 1) and on failure (the `_close_after_failure` seam reads 1). The check rolls back on the first violation, and the violation is named in the message and in `detail.violation`. |
| Backup error mapping | Disk full gives `STO_MIGRATION_NO_SPACE`. A corrupt source gives `STO_DB_CORRUPT`. Anything else gives `STO_MIGRATION_FAILED` naming the backup file name only, with no directory (STO-289). The partial temporary file is removed. A leftover that cannot be removed is retried 5 times with 50 to 200 ms delays, logged at warning without a path, and raised naming the file. |
| STO-002, STO-253 space and log (R3-F2, R3-F8) | Probe of FTS5 and `RETURNING`; the factor is pinned at ceil(1.19×) and ceil(1.2×). There is exactly one info record, and it holds no path. |
| STO-287 | The hint matches the spec 02 table. The message no longer claims "newer", which is correct now that STO-056 also covers an older database. |
| STO-199 at write | Either key alone is refused (`CFG_VALUE_INVALID`, `detail.expected` names STO-199). The boundary of exactly 3× is accepted. Concurrent writes are validated again under the lock, and `_check_result` catches a result file whose pair is ignored. |
| STO-199 at unset | Refused when the default would break the pair (the coordinator's addition), apart from the race in S2-F2. |
| STO-199 at load | Both keys set by the user layer are ignored with `CFG_KEY_IGNORED`, reason `invalid_value`, when the pair breaks; only the one set is ignored when the layer sets one; an unrelated key still applies. M0 has only the default and user layers, so "the highest layer that sets either" is the user layer. |
| Existing test configs vs STO-199 | `test_lease`, `test_worker`, `test_multiprocess` and `test_slots` write `heartbeat_s = 1` before `lapse_s = 3`, and `make_registry` writes in keyword order, so each write is valid. `test_takes_effect` (180) and `test_userfile` (c) were adjusted. No other test or fixture sets either key. |
| New tests fail on the previous code | The committed tests were run against `git show 6bfa07a^` sources: 21 fail, covering all R1-F2, R1-F9, STO-199 and STO-287 tests. The R3-F2 and R3-F8 tests pin behaviour that was already correct. |
| In-scope suite | `tests/storage/test_migrate.py tests/storage/test_sqlite.py tests/config tests/model`: 251 passed. |

Probes were run under `tests/_review_s2/` and deleted afterwards.

Not a finding, noted for the coordinator: `maintenance.collect_tmp` still does not look in
`migrations-backup/` or `backups/`. STO-279 does not list those folders, and the next migration
now removes a leftover, so this is not a breach of the spec.
