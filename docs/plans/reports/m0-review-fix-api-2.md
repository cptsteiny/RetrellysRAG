# M0 review fixes, round 2: API, CLI and configuration

Fixes for FIXAPI-F1 to FIXAPI-F3 of `docs/plans/reviews/m0-fix-api-review.md`. FIXAPI-F4 and
FIXAPI-F5 are spec gaps for the owner and are untouched. Each test was written first and run
against the code before the fix. Nothing is committed.

## Per finding

| Finding | Reproduced | Test (new or changed) | Fix | Files |
|---|---|---|---|---|
| FIXAPI-F1 | yes. Table: `{'a': 5}` instead of `{'a': 5, 'b': 0}`. Derived: `False` instead of `True`, after a broken file and after an invalid value in a file that parses | `tests/config/test_resolver.py::test_held_table_key_keeps_its_effective_leaves__CFG_118__D_070`, `::test_held_derived_key_keeps_its_effective_value__CFG_118__CFG_112__D_070`, `::test_held_derived_key_invalid_in_parsed_file_keeps_last_value__CFG_118__D_070` | `KeptValues` is removed. `ConfigService` keeps the last `ConfigSnapshot` whose user layer parsed, and passes it as `kept` to the next snapshot. A held key resolves through that kept snapshot, so it takes the snapshot's effective value: the table merge, the default, or the derived default computed from the kept snapshot. With no kept snapshot it takes its held value (D-062). In a snapshot that parses, only the invalid restrictive keys are held. Their kept values are resolved once, at construction, and the snapshot drops its reference to the older one, so the chain is never more than two snapshots long | `src/retrellysrag/config/resolver.py`, `src/retrellysrag/config/service.py` |
| FIXAPI-F2 | n/a (test gap; the code was correct) | `tests/config/test_resolver.py::test_value_removed_from_valid_file_is_not_kept__CFG_118__D_070`. It uses `test.restrictive` and the new `test.caps`, whose default `{a: 0, b: 0}` is the strict value | Test only. Checked against the old code with the reviewer's mutant `values = {**self.values, **layer.values}`: the test fails. Checked against the new design with the mutant "update the kept snapshot only on the first valid load": this test and two older ones fail | `tests/config/test_resolver.py` |
| FIXAPI-F3 | yes: `available()` was true, and `confirm` wrote the screen to a stderr that was not a terminal and approved on `y` | `tests/cli/test_approval.py::test_no_device_and_screen_not_on_answer_terminal_does_not_ask__SEC_194__PLG_313`, `::test_no_device_and_screen_not_on_answer_terminal_records_pending__SEC_194__PLG_313` (end to end: exit 3, `OPS_APPROVAL_NEEDS_TERMINAL`, one pending row, no action, no screen), `::test_no_device_and_screen_on_another_terminal_does_not_ask__SEC_194__PLG_313` (POSIX: two real pseudo-terminals), `::test_device_shows_screen_whatever_standard_error_is__SEC_194__PLG_313` (guards the device path; passes before and after) | `available()` now also requires that the screen can be shown where the answer comes from: either a terminal device opens (it is opened, then closed again), or standard error is a terminal and the same terminal as standard input. On POSIX, "the same terminal" means `os.path.samestat` on the two descriptors. On Windows a process has one console, so the check always passes there. A stream with no descriptor is trusted, as `_is_tty` already does. `confirm` has the same guard: with no device and no usable stderr, it writes nothing, reads nothing and returns `False` | `src/retrellysrag/cli/terminal.py` |

## Test-only keys added

`tests/support/config_fixtures.py`, `EXTRA_SPECS`. They are used only by the configuration
tests, not by `registry_with_test_keys()`:

| Key | Type | Default | Restrictive | Held value |
|---|---|---|---|---|
| `test.caps` | table of int | `{a: 0, b: 0}` | yes (class S) | `{a: 0, b: 0}` |
| `test.base` | bool | `false` | no | n/a |
| `test.strict` | bool | derived: equal to `test.base` | yes (class S) | `true` |

## Deviations and assumptions

- **Invalid value in a file that parses (F1).** When a restrictive key is invalid in a file
  that parses, its value is now the effective value from the last snapshot that parsed. That
  includes a derived default computed from the kept snapshot. It is no longer a default
  recomputed from the current file. I read CFG-118 ("applies that key's value from the kept
  layer") and D-070 (1) as requiring this. The derived-key test pins the case. A reviewer
  might instead hold that a non-restrictive input that changes validly should move the
  derived default. That reading can loosen a held key, which the brief rules out.
- **Two existing tests changed (F3).** `test_available_needs_both_streams_to_be_terminals__PLG_313`
  and `test_windows_needs_a_console_handle__PLG_313__SEC_197` called `available()` with no
  stderr and no fake device. Under the new rule, their result would depend on whether the
  machine running pytest has a controlling terminal. Each test now patches `_open_device`
  with a fake device, so it still tests only the stdin and stdout condition it was written
  for. Their assertions are unchanged.
- **`confirm` with no usable screen returns `False`.** The engine calls `available()` first,
  so this path is reached only if the device vanishes between the two calls. In that case the
  engine records a decline (`OPS_CONSENT_DECLINED`), not a pending approval. It never
  approves.
- **`available()` opens the terminal device** to see whether it opens, then closes it.
  `confirm` opens it again.
- **Windows.** `_same_terminal` returns true on Windows, because a process has one console.
  The other new tests are not platform-specific. The test with two pseudo-terminals is
  skipped on Windows. Nothing was run on Windows.

## Commands and results

| Command | Result |
|---|---|
| `uv run pytest -q tests/api tests/cli tests/config` | 346 passed, 2 failed. The two failures, `tests/config/test_registry.py::test_spec_02_keys_present_in_spec_12__CFG_060` and `::test_owner_table_decides__CFG_061` (`IndexError` while parsing spec 02 section 20), fail the same way on the clean tree (checked with `git stash`). They come from the spec 02 edit in review, not from this unit. |
| `uv run ruff check` | exit 0 |
| `uv run ruff format --check` | exit 0 (189 files already formatted) |
| `uv run pytest -q` (whole suite) | see the summary returned with this report |

## Not done

- FIXAPI-F4 and FIXAPI-F5: spec gaps for the owner, out of scope.
- The two `test_registry.py` failures and `tests/model/test_errors.py::test_storage_codes_match_spec_table__STO_287`
  belong to the spec 02 revision and the storage fix unit. They are left as found.
