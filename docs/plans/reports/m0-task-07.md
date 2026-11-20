# M0 Task 7 report: OS lock, durable writes and platform probes

Status: tests pass on macOS (arm64, Python 3.13 and 3.12). Windows and Linux are untested here.
Nothing committed.

## Files

| File | Purpose |
|---|---|
| `src/retrellysrag/storage/oslock.py` | `OsLock`, `lock_for`, `long_path`, `extended_windows_path` |
| `src/retrellysrag/storage/durable.py` | `fsync_file`, `fsync_dir`, `replace_with_retry` |
| `tests/platform/test_locks.py`, `test_durable.py`, `test_counter_probe.py` | the tests |
| `tests/support/procs.py` | `run_py` plus `read_line`, `send_line`, `close_stdin`, `finish`, `stop` |
| `tests/support/lock_proc.py`, `counter_proc.py`, `replace_holder.py` | child processes (extra to the plan's file list) |
| `tests/__init__.py`, `tests/support/__init__.py` | make `tests.support.*` importable in pytest and by `python -m` |

## Requirements covered (all passing on macOS)

| ID | Tests |
|---|---|
| STO-193 | three-process race (600 acquisitions, a start barrier and a 0.2 ms stay inside the lock; a mutation that skips the lock makes it fail); closing another handle keeps the lock; file left and lock shared between threads; failed removal ignored; OS lock never soft (`fallback_to_soft` False); one object per path; timeout and idempotent try; lock freed within 1 s of `kill()` |
| STO-014 | formatting of `\\?\` and `\\?\UNC\` forms (runs everywhere, uses `ntpath`); on Windows a path over 300 characters with SQLite and `OsLock`; elsewhere `long_path(p) == str(p)` |
| STO-140 | F_FULLFSYNC spy on macOS, `os.fsync` elsewhere; fallback on EINVAL and ENOTSUP; other errors propagate; `fsync_dir`; retry of `PermissionError` (2 failures then success; gives up after 5 retries, 6 attempts; random 50 to 200 ms delays; other errors not retried); Windows branch with a holder process |
| STO-111 | counter probe (see below) |

## Probe result (macOS arm64, APFS, Python 3.13)

Writer: 100,000 rewrites of a 32-byte block of four equal 64-bit counters at offset 128 with
ordinary file I/O. Reader: another process, read-only `mmap`. Three runs:

| Run | Reads | Torn reads (counters differ) | 8-byte word regressions | Garbled words |
|---|---|---|---|---|
| 1 | 244,881 | 1,187 | 0 | 0 |
| 2 | 246,766 | 1,242 | 0 | 0 |
| 3 | 253,559 | 1,150 | 0 | 0 |

**Finding: the 32-byte counter write is not atomic to a mapped reader (about 0.5% of reads saw
a mix of old and new counters, spread up to 9 steps).** Each 8-byte counter was always whole.
This answers spec 02 open point 6 for macOS. It does not contradict STO-111 or STO-117 as
written (STO-117 makes a wrong read harmless), but M1's reader must not assume the four counters
are from one write (for example `live_count` and `row_count` from different appends). Options for
M1: read each counter on its own and tolerate the mix, or add a sequence number read before and
after (a seqlock), or put the counters in SQLite.

Runtime of the probe: 0.2 s. It runs by default.

## Deviation

The plan says the probe "fails on a torn read". It would fail on every run, so I made it fail
only on what is guaranteed: the reader sees the final value, no counter regresses and no counter
is out of range. The torn count is recorded (`record_property`, and printed with `-s`). If the
owner wants the test red until the design changes, flip one assertion in
`tests/platform/test_counter_probe.py`. The coordinator should decide whether spec 02 open point 6
and STO-111 need a note.

## Commands and results

- `uv run pytest -q`: 183 passed in about 1.1 s.
- `uv run ruff check`: all checks passed. `uv run ruff format --check`: 69 files already formatted.
- `uv run pytest tests/platform -q`: 22 passed in 0.7 s (3 runs). `uv run --python 3.12 pytest tests/platform -q`: 22 passed.
- Trace check (`--report-only`) no longer lists STO-014, STO-111, STO-140 or STO-193.

## Platform branches not run locally

- Windows: `test_extended_length_path__STO_014` (SQLite and `OsLock` on a `\\?\` path over 260
  characters); the holder-process branch of `test_replace_retries_sharing_errors__STO_140`
  (`open()` shares read and write but not delete, so `os.replace` should fail until the holder
  closes); the `LockFileEx` behaviour of the STO-193 tests; mmap of a file being written. Process
  tests that kill with `kill()` rely on `TerminateProcess` releasing the lock at once.
- Linux: the `os.fsync` branch of `test_full_fsync_on_macos__STO_140`; the other STO-193 tests are
  the same code path as macOS (`flock`).
- macOS-only tests that cannot run elsewhere: the `fcntl.F_FULLFSYNC` spy.

## Notes and open issues

- `filelock` call details: `fallback_to_soft=False`, `preserve_lock_file=True` (the file is
  never unlinked), `mode=0o600`, `thread_local=False`, poll interval 10 ms. `pyproject.toml`
  says `filelock>=4,<5`; the lock holds 4.2.10. I did not check whether `preserve_lock_file`
  exists in 4.0.x, so a lower bound of 4.2 may be safer (not changed; out of my task).
- `OsLock` is not reentrant: a second acquire while held keeps the single hold, and `release`
  frees it fully. Task 17 (lease) can rely on `held`.
- Lock files are not created through `private_file` (SEC-220 seam, a later task); the mode is
  set to 0o600 on creation by filelock.
- `replace_with_retry` retries `PermissionError` on POSIX too, as the plan says; a real EACCES
  costs at most about 1 s before it is raised.
- `tests/__init__.py` makes the tests a package. Existing tests still collect (161 earlier
  tests plus 22 new). Task 8's planned `tests/support/test_keys.py` now lives in a package
  (`tests.support`), so its basename no longer clashes with `tests/config/test_keys.py`;
  pytest will collect that file though (it holds key specs, not tests, so it collects empty).
- Running `uv run --python 3.12` swapped the `.venv` interpreter and back; no files outside
  the project were touched, nothing was downloaded.
