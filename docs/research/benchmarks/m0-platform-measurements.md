# M0 platform measurements

Measurements taken during milestone M0 (2026-11-20 and 2026-11-21). Spec 02 cites
this file for its `[LIT]` figures from M0. CI runners are GitHub-hosted standard
runners (Linux and Windows 2 CPUs, 8 GB; macOS 5 CPUs, 15 GB), which test function,
not baseline speed (D-049). "The Mac" is the Apple Silicon development machine
(D-048 `apple` profile), never used to calibrate the CPU-only baseline.

## Counter write seen by a memory-mapped reader (spec 02 STO-111, open point 6)

Probe: `tests/platform/test_counter_probe.py::test_counter_write_visible_atomically_probe__STO_111`.
A writer process rewrites a 32-byte block of four equal 64-bit counters 100,000
times with ordinary file I/O; a reader process maps the file read-only and checks
the four are equal. "Torn" counts reads that saw a mix of old and new counters;
"word regressions" and "out of range" count a single 8-byte counter read torn or
backwards.

| System | Python | Reads | Torn | Word regressions | Out of range |
|---|---|---|---|---|---|
| Linux (CI) | 3.13 | 71,733 | 1,013 | 0 | 0 |
| Linux (CI) | 3.12 | 83,924 | 1,750 | 0 | 0 |
| Linux (CI) | 3.13 | 54,926 | 1,294 | 0 | 0 |
| Linux (CI) | 3.12 | 62,918 | 936 | 0 | 0 |
| Windows (CI) | 3.12 | 102,561 | 800 | 0 | 0 |
| Windows (CI) | 3.13 | 122,170 | 453 | 0 | 0 |
| Windows (CI) | 3.12 | 94,334 | 970 | 0 | 0 |
| Windows (CI) | 3.13 | 120,213 | 1,281 | 0 | 0 |
| macOS (CI) | 3.13 | 165,688 | 1,153 | 0 | 0 |
| macOS (CI) | 3.12 | 132,763 | 820 | 0 | 0 |
| macOS (CI) | 3.12 | 131,583 | 788 | 0 | 0 |
| macOS (CI) | 3.13 | 165,388 | 913 | 0 | 0 |
| The Mac | 3.13 | 244,253 | 997 | 0 | 0 |

Result: on all three systems about 0.4 to 2.4 % of reads see a mix of old and new
counters; no single 8-byte counter is ever read torn.

## `checkpoint_fullfsync` on APFS (spec 02 section 4; macOS audit T2)

The Mac, Python 3.13, SQLite 3.53.1, a scratch database on the internal APFS volume:
3,000 write transactions of one 1 KiB row each, WAL mode, `wal_autocheckpoint`
1000, an explicit `wal_checkpoint(TRUNCATE)` every 250 transactions, `fullfsync`
off.

| `synchronous` | `checkpoint_fullfsync` | Total | Commit p50 | Commit p99 | Checkpoint p50 | Checkpoint max |
|---|---|---|---|---|---|---|
| NORMAL | off | 0.04 s | 0.008 ms | 0.024 ms | 0.63 ms | 0.69 ms |
| NORMAL | on | 0.19 s | 0.010 ms | 0.039 ms | 8.72 ms | 8.95 ms |
| FULL | off | 0.21 s | 0.044 ms | 0.117 ms | 0.95 ms | 1.15 ms |
| FULL | on | 0.31 s | 0.042 ms | 0.108 ms | 8.44 ms | 9.74 ms |

Result: with `checkpoint_fullfsync` on, a checkpoint costs about 8.5 ms instead of
about 0.7 ms; commit times are unchanged.

## Concurrent writers and readers (spec 02 STO-233)

The Mac, Python 3.13: the STO-233 test
(`tests/storage/test_multiprocess.py::test_concurrent_registry_and_job_writers__STO_233`)
run once with 10,000 rows of each of its three kinds per writer: 3 writer
processes × 30,000 rows (90,000 rows) and 3 reader processes, in 77.6 s, with every
row present and zero errors. The default test (300 rows per writer) runs on every CI
system.

## File-system names (spec 02 STO-012, open point 10 (a))

`psutil` type of each system's temporary directory: `apfs` (macOS, CI and the Mac),
`ntfs` (Windows CI), `ext4` (Linux CI). On the Mac every folder under
`~/Library/Mobile Documents/` reports `apfs` and is refused by the path rule
(106 folders; `~/Library/CloudStorage/` was empty).

## First open after a killed process on Windows (spec 02 open point 10 (c), STO-341)

Seen once, in CI on Windows with Python 3.12 (2026-11-21): the first
`sqlite3.connect` and read of a database right after the test killed the process
migrating it failed with `sqlite3.OperationalError: disk I/O error`. The same test
passed on Windows with Python 3.13 and on Linux and macOS. The length of the failure
was not measured: the test now retries that open every 0.1 s for up to 5 s and has
passed on every run since, so the failure lasts under 5 s on the CI runners. At the
time the helper killed only the venv launcher's process, whose child (the real
interpreter) Windows ends a moment later; the helper now kills the whole process
tree. STO-341's budget is a `[CAL]` value to confirm in M1.
