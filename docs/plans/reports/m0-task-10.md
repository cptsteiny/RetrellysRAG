# M0 Task 10: Process settings and the data home

## Files

- Created `src/retrellysrag/config/process.py`
- Created `tests/config/test_process.py`

No other file changed. Nothing committed; the kickoff prompt is untouched.

## Tests and requirement IDs

27 tests in `tests/config/test_process.py`. IDs verified: STO-010, STO-011, STO-019,
CFG-050, CFG-051, CFG-052, CFG-053, CFG-055, CFG-057, CFG-113, CFG-903, API-111.

- `test_default_data_home_per_platform__STO_010` (plus an unset/relative-variable case)
- `test_data_home_resolution_order__STO_011` (plus: default file not read when overridden; empty or missing redirect is the default)
- `test_redirect_read_only_at_default_location__CFG_053` (end to end through `ConfigService` with `wrong_layer_keys`; redirects do not chain)
- `test_variable_set_is_closed__CFG_050` (ast scan of all `src/`), `test_closed_set_scan_catches_violations__CFG_050` (the scan itself is tested on bad and good samples)
- `test_precedence_and_empty_variables__CFG_051`
- `test_offline_any_source_never_loosened__CFG_052`
- `test_cli_settings__CFG_055`, `test_server_ignores_cli_only_settings__CFG_055`
- `test_invalid_process_settings__CFG_057`
- `test_arguments_and_variables__CFG_903`, `test_spec_table_matches_allowed_variables__CFG_903__CFG_050` (parses spec 12 section 4)
- `test_toolsets_from_argument_variable_default__API_111`
- `test_unparseable_default_config_without_override__CFG_113`
- `test_process_settings_satisfy_cache_settings__STO_019`

## Commands and results

- `uv run --frozen pytest -q`: 376 passed, 1 deselected, 2 xfailed (the two xfails are Task 9's strict ones awaiting Tasks 12 and 19)
- `uv run --frozen ruff check`: All checks passed
- `uv run --frozen ruff format --check`: 90 files already formatted

(`--frozen` used so uv does not touch the lock.)

## Existing `src/` against CFG-050

No violation: `src/` has no `os.environ` or `os.getenv` read at all, and no string literal that
looks like a `RETRELLYSRAG_*` or `CLAUDE_PLUGIN_OPTION_*` name outside `process.py`.

## Deviations and additions (none contradicts a spec or decision)

1. `ProcessSettings` has an extra field `default_provider: str | None` (from
   `RETRELLYSRAG_DEFAULT_PROVIDER`). The variable is in the plan's `ALLOWED_VARIABLES` but no
   field carried it. CFG-057 validates it against `models.default_provider`, which is not in the
   M0 registry, so it is passed through unvalidated until M1.
2. Two read-only properties on `ProcessSettings`: `config_path` (`<data home>/config.toml` or
   `None`) and `wrong_layer_keys` (`{"data.home"}` unless the data home source is `default`).
   The caller passes the latter to `ConfigService(..., wrong_layer_keys=...)`. It covers an
   argument- or variable-supplied home too, since CFG-053 reads `data.home` only at the default
   location; the task text mentioned only the redirect case.
3. The CFG-050 scan allows a bare `os.environ` only as an argument of `resolve_process_settings`
   or `dict(...)`. Later tasks that pass the whole environment elsewhere (for example a
   subprocess `env=`) will fail that test and must extend `_WHOLE_ENV_CALLS` on purpose.
4. `LOCALAPPDATA` and `XDG_DATA_HOME` are read from `env` for STO-010. They are not in the
   closed set (not configuration); a relative `XDG_DATA_HOME` is ignored per the XDG rule, and a
   missing `LOCALAPPDATA` falls back to `<home>/AppData/Local`.
5. `CLAUDE_PROJECT_DIR` (the host's, in the CFG-051 project-directory chain) is not read here;
   that chain belongs to spec 07 section 7 (M1). `project_dir` takes the argument, then
   `RETRELLYSRAG_PROJECT_DIR`.
6. `--output` is exact-case (`human`, `json`); an invalid argument raises `UsageError`, an
   invalid variable is ignored with `CFG_ENV_INVALID`. A server never reads either.

## Open issues

- No notice is attached to `ProcessSettings` for CFG-113; the error comes from
  `ConfigService(None, ..., data_home_known=False)`, as Task 9 specifies.
- A relative path in a `data.home` redirect or in `--data-home` is taken as is; no spec says
  how it resolves.
