# M1 P2 fix batch FB-U4b

Source: `docs/plans/reviews/m1-p2-u4-injection-keys.md`, findings U4-F2 and the docstring part of U4-F1 (and its Audit section). Not committed.

## Items

| Item | How met | Test |
|---|---|---|
| U4-F2 | `test_security_keys_are_restrictive_with_held_values__CFG_116` asserts every class S ingest key's held value against `EXPECTED_HELD_VALUES`, a table written out from spec 12 sections 6.1 and 5.3 (`skip`, `flag`, `allow_private` false, every list `[]`, numbers at their defaults). It asserts the table's key set equals the registry's class S set, checks type as well as value, and checks each held value still validates. It no longer reads `spec.held_value`. | same test |
| U4-F1 docstrings | `keys_ingest.py` module docstring now says the held values are the strict direction where one exists and the default for a number, that a held value is not the strictest of every key, and that the refusal while held (CFG-117) and the per-key order arrive in P3 (CH-084). `resolver.py`: the `_resolve` comment and `_stricter`'s docstring no longer claim held values are strictest; behaviour unchanged. | no behaviour change; `--suite config` |

## Files changed

`tests/config/test_keys_ingest.py`, `src/retrellysrag/config/keys_ingest.py` (docstring only), `src/retrellysrag/config/resolver.py` (comment and docstring only).

## Requirements covered

CFG-116 (held values of all 13 class S ingest keys).

## Planted faults (scratch worktree from HEAD, new test copied in, `PYTHONPATH` set to the worktree's `src`, `python -m pytest -n 0 -p no:randomly tests/config/test_keys_ingest.py -k CFG_116`; worktree removed after)

| Fault in `keys_ingest.py` | Result with the new test |
|---|---|
| `ingest.injection.allow_paths` held `["**"]` | FAILED: `AssertionError: ('ingest.injection.allow_paths', ['**'])`, `['**'] == []` |
| `ingest.secrets.rules.disabled` held `["secret.entropy"]` | FAILED: `('ingest.secrets.rules.disabled', ['secret.entropy'])`, `['secret.entropy'] == []` |
| `ingest.limits.max_archive_ratio` held `10**9` | FAILED: `('ingest.limits.max_archive_ratio', 1000000000)`, `1000000000 == 100` |
| Control: the old test (from git) against the `allow_paths` fault | 1 passed (this is the gap U4-F2 reports) |
| Control: the new test with no fault | 1 passed |

Red run: the new test is a test of existing code, so its power is shown by the faults above, not by a failing run on unchanged code.

## Commands

- `uv run ruff check`: All checks passed (exit 0). `uv run ruff format` on `src/retrellysrag/config` and the test file: 13 files left unchanged.
- `uv run pytest --suite config`: 227 passed (exit 0).
- `uv run pytest tests/docs/test_publishable.py -n 0`: 167 passed (exit 0).
- Not run: the full parallel run, `--serial` and Python 3.12/3.13 passes (only the config suite was asked for; other agents work in the tree).

## Deviations and assumptions

- None in behaviour. The expected table's numbers (20, 4.0, 3.0, 100000, 1024**3, 100) are the section 5.3 defaults, per the dispatch ("each number its current default"); spec 12 states no stricter value.
- The test no longer asserts the removed standalone lines (`allow_private`, modes, allowlist); the table covers them.

## CH rows proposed

None: no plan, spec or kickoff text changed.

## Not completed

Nothing in scope. The refusal while held and the per-key order remain P3 work (CH-084).
