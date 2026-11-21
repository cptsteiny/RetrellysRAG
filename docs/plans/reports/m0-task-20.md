# M0 Task 20: Maintenance, copy, protocols and the open-file limit

Status: tests pass on macOS (arm64, uv-managed Python 3.13). Not committed. Windows, Linux and
Python 3.12 were not run here.

## Files

Created: `src/retrellysrag/storage/maintenance.py`, `copy.py`, `limits.py`, `protocols.py`;
`tests/storage/test_maintenance.py`, `test_copy.py`, `test_protocols.py`;
`tests/storage/contracts/` (`__init__.py` and seven suites: `registry_contract.py`,
`corpus_store_contract.py`, `originals_store_contract.py`, `job_queue_contract.py`,
`worker_lease_contract.py`, `maintenance_contract.py`, `migrator_contract.py`);
`tests/support/maint_fixtures.py`, `maint_writer.py` (child), `maint_limit_proc.py` (child); this report.
Changed: `src/retrellysrag/storage/__init__.py` (was empty). No existing class was changed.

## Requirement IDs covered by passing tests

STO-001, STO-004, STO-235, STO-279, STO-280, STO-281 (items 1, 4, 6, 9, `quick_check`,
`integrity_check`, `application_id`, schema version, `foreign_key_check`), STO-286, STO-300,
STO-320 (first part), MST-040, MST-041, MST-123 (as a contract test of `CorpusStore`). The
contract suites also exercise STO-015 to STO-017, STO-050 to STO-053, STO-140 to STO-143,
STO-150 to STO-152, STO-160 to STO-168, STO-190 to STO-196 through the protocols.

## What Tasks 19, 23 and 24 must do

* `raise_open_file_limit()` is in `storage/limits.py` (also `from retrellysrag.storage import
  raise_open_file_limit`). **Task 19 (worker entry), Task 23 (server) and Task 24 (CLI entry)
  must call it once at start** (STO-235). It returns `(old, new)`; `(0, 0)` on Windows.
* Task 19 wires `lease.on_acquire.append(maintenance.collect_tmp_hook)`. `collect_tmp(apply=...)`
  takes no token, so I added `Maintenance.collect_tmp_hook(token)` (= `collect_tmp(apply=True)`)
  and put it in the `Maintenance` protocol.
* `storage/__init__.py` loads names on first use (PEP 562 `__getattr__`, static import
  statements, no `importlib`, SEC-305), so importing the package opens nothing and cannot cycle
  with `config` or `model.errors.catalog()`. The default classes whose names equal a protocol
  are exported as `DefaultWorkerLease`, `DefaultMaintenance`, `DefaultMigrator`. Other defaults
  keep their names (`SqliteRegistry`, `SqliteCorpusStore`, `DirOriginalsStore`, `SqliteJobQueue`).
  `CpuHeavySlots` (Task 18) is re-exported; it is not a protocol.

## Deviations and open points

1. `Finding` has a fourth field `hint: str = ""` (the plan lists `name`, `count`, `examples`).
   STO-286 needs the "restore a snapshot" hint somewhere; the field defaults to empty.
2. `CorpusStore.read` and `write` return `ReadTxn` and `WriteTxn`, storage classes that run
   statements and return tuples. They are named exceptions in the MST-041 test.
3. MST-041/STO-320 say returns are `retrellysrag.model` dataclasses. The existing default classes
   return dataclasses defined in the storage modules (`JobRecord`, `PutResult`, `OriginalRecord`,
   `PurgeReport`, `AcquireResult`, `LeaseStatus`, `Migration`) and I may not change them. The test
   allows exactly those names plus `CheckReport` and `CollectReport`; moving them to `model` is a
   later move (open point for the owner).
4. The `Migrator` protocol holds `known`, `current_version`, `applied`, `pending_rebuilds` only.
   `open_for_read` and `open_for_write` return a `sqlite3.Connection`, which MST-041 forbids as a
   protocol return, so they stay outside it (spec 02 section 18 lists `pending`, `migrate`,
   `backup`, which the default does not have under those names).
5. STO-281 item 1 says "sampled at `data.check.sample_pct` ... unless `full`". I run it at level
   `full` only and over every placement (no sampling); `quick` does not run it. The key
   `data.check.sample_pct` is unused until a lighter level needs it.
6. STO-281 item 9: a `running` job has a live lease when the registry row names its holder and
   generation and the heartbeat is no older than `data.worker.lapse_s`. Otherwise it is reported.
7. `check_data_home` makes a leftover `*.tmp` a finding that sets `ok` false (they are looked for in
   the data home, `backups/`, `logs/`, `tmp/`, and each corpus directory, `migrations-backup/`,
   `vectors/`, `vectors/ann/`, `tmp/`). `databases` (application id and version of each file) is a
   fact: it does not set `ok` false.
8. `collect_tmp` follows no symbolic link, reports only files it removed, keeps a file it cannot
   delete (logged, no path) and names paths relative to the data home (`external/<id>/...` for a
   corpus outside it).
9. `copy_consistent`: `VACUUM INTO` through the store's own connection; `dest` must not exist
   (`FileExistsError`); an unknown `empty_tables` name raises `ValueError` before anything is
   written; any failure removes the partial copy. `reset_runtime_state` also clears `control` of
   the reset jobs. `result_cache` and `llm_cache` are emptied when the tables exist (M1).
10. Open-file limit on macOS is capped by `kern.maxfilesperproc` read with `ctypes` (`sysctlbyname`),
    falling back to 10240. The limit is never lowered; the hard limit is never changed.
11. The `STO-004` scan covers imports of `sqlite3`/`mmap`/`numpy.memmap` and any path built or
    opened with `corpora`, `originals` or `corpus.db` outside `storage/`. It passed on the files of
    `mcp/`, `engine/` and `cli/` present when I ran it. A test of the scanner itself is included.

## Commands run (macOS, Python 3.13)

* `uv run pytest -q tests/storage`: 276 passed, 1 deselected, 1 xfailed, exit 0.
* `uv run pytest -q` (whole suite): 716 passed, 2 deselected, 2 xfailed, exit 0.
* `uv run ruff check`: All checks passed (exit 0). `uv run ruff format --check`: 159 files
  already formatted (exit 0).
* Mutations checked: ignoring the age cutoff, leaving the cache tables unemptied, and dropping the
  `expired` rule of item 4 each failed a test (the last after adding
  `test_chunk_in_a_retained_version_is_not_an_orphan__STO_281`).
