# M0 re-review 2 of the fix unit "API, CLI and configuration"

Unit: commit 2326663 ("M0 API re-review fixes (FIXAPI-F1 to F3)"), fixing F1 to F3 of
`m0-fix-api-review.md`. Implementer's report: `docs/plans/reports/m0-review-fix-api-2.md`.
Standard: D-062, D-070, spec 12 CFG-112 to CFG-119, spec 15 SEC-194.

Result: **no findings.** 0 blocker, 0 major, 0 minor.

## 1. Is each of F1 to F3 fixed, and does its new test fail on the previous code

The previous `src/` (`git archive 2326663~1 src`, outside the repo) was run with the new tests.

| Finding | Fixed | New test on previous code |
|---|---|---|
| F1 (table leaves, derived default) | yes | the three new resolver tests fail |
| F2 (removal from a valid file not kept) | yes (test only; the code was already right) | passes on the old code, as it should. A mutant of the new code (`self._kept` updated only on the first valid load) fails it and two older tests |
| F3 (screen unseen where the answer is typed) | yes | the three new approval tests fail (`..._does_not_ask`, `..._records_pending`, `..._on_another_terminal_...`). The fourth, the device-path guard, passes before and after by design |

## 2. Approval (F3): cannot approve without a person seeing the screen

Reasoning and a real-terminal probe. The probe ran a child process under real pseudo-terminals on
macOS, with `TerminalConfirmer(sys.stdin, sys.stdout, sys.stderr)` and the real `_open_device`:

| stdin and stdout | stderr | controlling terminal | `available()` | `confirm` with "y" |
|---|---|---|---|---|
| pty A | pty A | yes | true (device) | true; screen on A |
| pty A | pty A | no | true (stderr fallback) | true; screen on A |
| pty A | pty B | yes | true (device is the controlling terminal; screen and answer share it) | true |
| pty A | pty B | no | false | not asked, nothing written |
| pty A | a file | yes | true (device) | true |
| pty A | a file | no | false | not asked, nothing written |

- An approval requires the screen and the answer on one terminal. With a device, both use it.
  Without one, the screen goes to stderr only if stderr is the same terminal as stdin
  (`os.path.samestat`). Otherwise `available()` is false, the engine records a pending approval
  and the CLI exits 3 with `OPS_APPROVAL_NEEDS_TERMINAL` (the new end-to-end test).
- `confirm` repeats the guard. If the device disappears between `available()` and `confirm`, it
  returns False and writes and reads nothing. The engine records a decline, never an approval.
- Real terminals on POSIX still approve (rows 1 to 3 and 5). Failures of `samestat` or `fstat`
  give "not the same", so errors lean toward a pending approval. A false negative is possible only
  for one terminal reached through two different device nodes with no controlling terminal; it
  leaves a pending approval and is safe.
- Windows: `_same_terminal` returns true because a process has one console. `available()` still
  requires `GetConsoleMode` success on stdin and stdout (`_is_tty`) and, without `CONIN$` and
  `CONOUT$`, on stderr. A real console passes. A process whose stderr is redirected still approves
  through the device, which opens whenever a console exists. **Not run on Windows.** The Windows
  CI run of PLG-905 (a real ConPTY answering `y`) is still owed before M0 closes (carried over
  from the first re-review).

## 3. Kept snapshot (F1): no looser value, memory bounded

Probe over sequences with the test-only restrictive keys `test.restrictive`, `test.caps` (table,
strict default) and `test.strict` (derived from the non-restrictive `test.base`):

- Start with a broken file: the held values (`True`, `{a:0,b:0}`, `True`) (D-062).
- Valid file, then invalid values in a parsed file, then a second invalid file, then a broken file:
  `test.caps` stays `{a:9,b:0}` (leaves merged, none lost) and `test.restrictive` stays `True`
  throughout (D-070 (1)).
- A valid empty file, then a broken one: the defaults, never the earlier loose values (F2).
- Every restrictive key resolves from the kept snapshot or its held value, never from the broken
  file. `test.strict` followed the last valid file: after a valid file that drops `test.base`, its
  derived default is false. That is the last valid value, not a loosening of a held key.
- Memory: a parsed snapshot keeps only the resolved values of its invalid restrictive keys
  (`_kept_values`) and no reference to an older snapshot. A broken snapshot references the one kept
  parsed snapshot. After 50 broken and 50 invalid-but-parsed reloads, the first snapshots were
  collected (weakref dead) and the chain was one deep. The service keeps one kept snapshot and one
  current snapshot.
- Thread-safety is unchanged. `snapshot()` and `_reload` still run under the mutex, and snapshots
  are never mutated after construction.
- The one other `ConfigSnapshot(...)` call, in `_apply_locked` (service.py:286), builds a view of a
  file that already parsed, for write validation only. It passes no kept snapshot and affects no
  read.

## Observations, not findings

- A restrictive key with a derived default is not "held" when it has no stated value. If a person
  removes a non-restrictive input in a valid file, the derived default can move in either
  direction. This follows CFG-014 and CFG-116 (a key is held only when its own value is unreadable).
  No spec text says otherwise.
- The working tree holds uncommitted changes from other units (`config/service.py`,
  `userfile.py`, `registry.py`, `keys_m0.py`, `storage/codes.py` and new tests). `uv run pytest -q
  tests/config tests/cli tests/api` gave 353 passed and 3 failed
  (`test_lapse_rule.py::..._STO_199`, `test_takes_effect.py::..._CFG_919`,
  `test_userfile.py::..._CFG_911`). These touch the other units' files, not the F1 to F3 lines (the
  working-tree diff of `service.py` does not touch the kept snapshot). I did not investigate them.

## Checked and found sound

- F1 resolver logic read in full: `_is_held`, `_resolve`, `_held`, the constructor's kept
  normalisation (`kept` is always a parsed snapshot as the service passes it).
- F1 tests assert the effective table leaves, the derived value and its `source`.
- F2 test pins the removal case and fails under the mutant.
- F3 tests cover the three failure shapes and the device path. The pty test uses real descriptors.
- The two existing tests changed for F3 keep their assertions and only patch `_open_device`.
- Probe tests were under `tests/_review_fix_api2/`, now deleted, along with the scratch copies.
  No project file changed.
