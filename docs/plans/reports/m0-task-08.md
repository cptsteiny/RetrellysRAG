# M0 Task 8 report: key syntax and key registry

## Files
Created: `src/retrellysrag/config/keys.py`, `config/registry.py`, `config/keys_m0.py`;
`tests/config/__init__.py`, `tests/config/test_keys.py`, `tests/config/test_registry.py`;
`tests/support/test_keys.py` (test-only key specs), `tests/support/spec_tables.py` (helper that
parses spec tables, so tests compare code with the spec files).

## Requirement IDs covered by passing tests
CFG-002, 007, 014, 040, 041, 042, 043, 060, 061, 100, 101, 102, 103, 104, 121, 904, 905, 906;
MST-026. The CFG-061 and CFG-905 tests parse spec 12 section 5.1 and spec 02 section 20.

## Commands and results
`uv run pytest -q`: 319 passed, 1 deselected. `uv run ruff check`: all checks passed.
`uv run ruff format --check`: 80 files already formatted.

## Deviations and decisions
- `tests/support/test_keys.py` keeps the plan's name. Pytest imports it but collects nothing
  (it defines no `test_*` callables), so no rename was needed.
- `KeyType` is defined in `keys.py` (to avoid an import cycle) and re-exported by `registry.py`.
- `registry.validate` takes an optional fourth argument `view` (an `EffectiveView`) so CFG-103
  can see the effective values of other keys; the registry's defaults stand in when it is None.
  `EffectiveView` is a one-method Protocol (`get(key)`); `ResolveContext` is an alias of it.
- `KeyRegistry.default_for(key, ctx) -> (value, "default" | "derived")` added for CFG-014 (Task 9
  builds `ConfigSnapshot` on it).
- The cross-key test key is `test.table.limits` (a table of int holding `max`) with the rule
  `test.scalar <= limits["max"]`, because `test.table.<name>` is a table-typed key. The rule is
  attached to both `test.scalar` and `test.table.<name>`.
- Added test-only keys `test.date` and `test.narrow` (layer_values narrowing, CFG-039/CFG-002).
- `data.home` default is `Derived("platform default (STO-010)", lambda ctx: None)`: config does
  not import storage, so the data-home resolver supplies the path. Its layers are `default` and
  `user`; "default-location file only" (CFG-053) is Task 9's load rule.
- Every numeric M0 key has an explicit minimum 0 (CFG-102); `compression_level` 0 to 9;
  `sample_pct` 0 to 100. Non-finite numbers are always refused.
- `<switch>` does not match `conflicts.detection` (CFG-041). `<corpus_id>` and `<format_id>`
  placeholders make `KeySpec` raise `ValueError` until M1.
- Master vocabularies (roles, switches, conflict types) are constants in `registry.py`; a test
  checks them against the master spec.
- Spec 12 section 5.1 and the plan's M0 list agree on type, default, layers, class and
  `[LIT]`/`[CAL]`; no contradiction found.

## Open issues
None. Task 9 owns `ConfigSnapshot`, writes and `tomlkit`.
