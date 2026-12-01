# M1 P1 Task 9: a relative data-home path (STO-344, CFG-053 relative clause)

## Files

| File | Change |
|---|---|
| `src/retrellysrag/config/process.py` | `expand_home`, `_absolute_or_none`, `cwd` parameter; the three sources of STO-011 apply the rules |
| `plugin/bin/_data_home.py` | same two rules, `--hook` flag, notice lines on standard error |
| `tests/config/test_relative_data_home.py` | new: 7 test functions, 16 cases with the parametrised agreement test |

## Requirements now covered by passing tests

STO-344 (all clauses of its Test sentence for the argument, the variable, the hook's option, the redirect and `~`), CFG-053 (relative redirect ignored with `CFG_KEY_IGNORED`, reason `invalid_value`), CFG-056 order for the hook (helper in `--hook` mode).

## Red run (step 1)

The tests were first run on `HEAD` in a scratch worktree (removed afterwards). Result: `7 failed, 10 passed`. The ten passes were the ten parametrised agreement cases, before I added `expected.data_home.is_absolute()` to that test (an agreement test passes when both sides are wrong in the same way). After adding it, all ten failed too on the old code, except `absolute_variable`, which is correct on both. Failing names and assertions on old code:

- `test_relative_argument_resolved_once_at_start__STO_344`: `assert PosixPath('rel/home') == <first>/rel/home`
- `test_tilde_expanded_in_every_source__STO_344`: `assert PosixPath('~/dh') == <home>/dh`
- `test_relative_variable_ignored_with_notice__STO_344`: `PosixPath('relative-home-value-x') != <redirect target>` (the relative variable was used)
- `test_relative_redirect_ignored_with_notice__STO_344__CFG_053`: `PosixPath('rel/dir') != <default dir>`
- `test_rooted_windows_path_without_drive_is_relative__STO_344`: `assert [] == ['CFG_ENV_INVALID']`
- `test_launcher_helper_applies_the_relative_rules__STO_344`: helper printed `relative-home-value-x`
- `test_hook_reads_the_plugin_option_and_ignores_a_relative_one__STO_344`: helper in hook mode printed the wrong path (no `--hook`)
- `test_helper_and_process_settings_agree__STO_344[...]`: `assert (PosixPath('~/dh') is not None and False)` (`is_absolute()` false) for 9 cases

## What was built

- `expand_home(value, home)`: `~` alone, or `~` plus a separator of the running system (`os.sep`, `os.altsep`), becomes `home` plus the rest (extra leading separators are dropped so `~//x` stays inside home). `~user/x` and, on POSIX, `~\x` are not expanded.
- `resolve_process_settings(..., cwd=None)`: a relative argument (after `~` expansion) is joined to `cwd` or `Path.cwd()` and normalised with `os.path.normpath`, once. A relative variable adds `CFG_ENV_INVALID` (variable name only) and falls to the redirect. A relative redirect adds `CFG_KEY_IGNORED` (`key=data.home`, `layer=user`, `reason=invalid_value`, `key_extra="data.home|user"`, the same key `ConfigService` uses, so `NoticeLog` admits it once) and the default applies with `data_home_source = "default"`. An unparseable redirect file still gives `data_home = None` (CFG-113).
- `_data_home.py`: `data_home(hook=False, notices=None)`; `--hook` reads `CLAUDE_PLUGIN_OPTION_DATA_HOME` and never `RETRELLYSRAG_HOME`; ignored sources write `CFG_ENV_INVALID <variable>` or `CFG_KEY_IGNORED data.home invalid_value` to standard error, stdout still carries only the path; an unknown argument exits 2 (my addition, to avoid silently ignoring a typo).

## Commands and results

| Command | Result |
|---|---|
| `uv run pytest tests/config tests/plugin tests/cli -q` (3.13) | 300 passed, 1 deselected, exit 0 |
| `uv run --isolated --python 3.12 pytest tests/config tests/plugin tests/cli -q` | 300 passed, 1 deselected, exit 0 |
| `uv run ruff format` and `uv run ruff check` on the three files | clean, exit 0 |
| `uv run pytest tests/docs tests/tools tests/api tests/model tests/platform tests/test_harness_platforms.py tests/test_project.py` | 491 passed, 1 failed: `tests/model/test_errors.py::test_storage_codes_match_spec_table__STO_287` (`23 == 22`). Not mine: the storage error-code table is being changed by another wave-1 task (Task 4 or 7); I did not touch it |

I did not run `tests/storage` (other agents' files) or the whole suite. `mypy` is not installed in the project environment, so no type check beyond ruff.

## Error classes at this boundary

No retry, pause or halt exists here: a relative or `~other` source is ignored with a notice and the next source applies (tested for the variable, the hook option and the redirect); an invalid argument type is the existing `UsageError`; an unparseable redirect file is CFG-113 (unchanged).

## Deviations and assumptions

1. **A relative `--data-home` is joined to the working directory without a notice and its `~user` form is also joined.** Spec text (STO-344): "A relative `--data-home` argument is resolved against the working directory ... once, at start". `~other/dh` as an argument is a relative path, so it becomes `<cwd>/~other/dh`. The plan says the same ("`~user/...` is not expanded and is then a relative path").
2. **An absolute argument is passed through untouched (no `normpath`)**, so M0 behaviour for absolute arguments is unchanged. Only a relative one is normalised (plan: "A relative `--data-home` is joined to `cwd` and normalised lexically").
3. **Hook-mode notice text.** The plan gives `CFG_ENV_INVALID <variable>` and `CFG_KEY_IGNORED data.home invalid_value`; I wrote exactly those. The usage exit 2 for an unknown flag is not in the plan.
4. **`ProcessSettings.notices` now can hold the two data-home notices.** Nothing consumes `settings.notices` yet beyond M0's existing path; I did not change any consumer.

## Needs attention (outside Task 9's file ownership)

`tests/config/test_process.py` lines about 503 to 506 (`test_..._argument_variable_file_default` area) assert `_resolve({"data_home": "/a"}, {"RETRELLYSRAG_HOME": "/e"}, ...).data_home == Path("/a")` and `== Path("/e")`. On Windows `/a` and `/e` are rooted without a drive, so they are relative there: `/a` would resolve against the working directory and `/e` would be ignored, and that test would fail on the Windows CI leg. It passes on macOS. It needs `tmp_path`-based absolute paths. I did not edit it (not owned by Task 9); the coordinator should add it to a task or fix it before CI. The same file also uses `/proj`, `/plugin/data` for `project_dir` and `plugin_data`, which this task does not touch.

## What only CI can confirm

Windows: the `~\dh` branch (backslash expansion), `\rooted\dir` being relative, drive-letter absolute paths in the helper, and the `test_process.py` point above. Linux: nothing platform-specific beyond what ran on macOS, but the XDG path is unchanged. I ran only macOS locally (Python 3.12 and 3.13).

## Not completed

Nothing in Task 9's scope is missing. `retrellys setup --data-home` is P6 and was not built; it can reuse `expand_home` and the same join.
