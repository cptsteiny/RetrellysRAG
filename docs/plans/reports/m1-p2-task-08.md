# M1 P2 Task 8: process, git and archive hardening

| | |
|---|---|
| Task | Task 8 of `docs/plans/2026-12-10-m1-p2-ingestion.md` (SEC-090, SEC-092, SEC-093; ING-015's environment clause) |
| Suites | `pipeline`, `storage-process` |
| Status | Done; all tests below pass on Python 3.13. Nothing committed |

## 1. Handed-over items

The dispatch handed over no review findings. Its own instructions, and how each was met:

| Item | How it was met | Test |
|---|---|---|
| Each hostile-configuration script: can an M1 command trigger it; red with its fixed argument alone removed | Section 5 | `test_hostile_configuration_runs_no_script__SEC_093`, `test_hostile_repository_is_hostile__SEC_093` |
| Each fixed argument's red case | Section 6, faults G1 to G9 | `test_each_fixed_argument_is_required__SEC_093` |
| `ALLOWED_LAUNCHES` gains `parse_pool.py` and `gitcmd.py`; the scan still flags a planted launch elsewhere | Section 6, faults W1, W2 | `test_no_daemon_or_detached_process__MST_020` |
| Tests that start a child or `git` marked `slow`; children stopped tree and all in a `finally` | Every such test is `slow` and stops through `tests/support/procs.stop` (and kills the captured tree) | — |
| Platform differences as branches inside one test | Windows rules are checked on every system through `scrub(..., windows=True)` and `git_env(..., windows=True)`; the kill test covers the Windows launcher tree by collecting the whole tree | — |

## 2. Files

Created: `src/retrellysrag/security/subproc.py`, `src/retrellysrag/security/gitcmd.py`,
`src/retrellysrag/security/zipcheck.py`, `tests/security/test_subproc.py`,
`tests/security/test_gitcmd.py`, `tests/security/test_zipcheck.py`.
Changed: `tests/storage/test_worker.py` (the `ALLOWED_LAUNCHES` lines only).
`src/retrellysrag/security/__init__.py` already existed and was left alone.

## 3. Requirements now covered by passing tests

| Requirement | Tests |
|---|---|
| SEC-090 | `tests/security/test_subproc.py`: `test_scrubbed_env_keeps_only_allowed_names__SEC_090`, `test_scrub_rules_per_platform__SEC_090[posix, windows]`, `test_kill_tree_ends_child_and_grandchild__SEC_090`, `test_kill_tree_of_a_missing_process_returns__SEC_090`, `test_kill_tree_stops_a_parent_before_reading_its_children__SEC_090`, `test_kill_tree_does_not_swallow_an_unknown_error__SEC_090` |
| SEC-092 | `tests/security/test_zipcheck.py`: `test_archive_limits_and_member_names__SEC_092`, `test_ratio_limit_is_per_member_and_inclusive__SEC_092`, `test_member_name_never_in_the_message__SEC_092`, `test_not_a_zip_is_not_an_archive_refusal__SEC_092`, `test_member_declaring_no_compressed_bytes_is_refused__SEC_092` |
| SEC-093 | `tests/security/test_gitcmd.py`: `test_hostile_configuration_runs_no_script__SEC_093[repository, global]`, `test_hostile_repository_is_hostile__SEC_093[repository, global]`, `test_each_fixed_argument_is_required__SEC_093` (16 cases), `test_only_m1_subcommands_run__SEC_093` (23 cases), `test_m1_subcommands_allowed__SEC_093`, `test_hooks_dir_is_kept_empty__SEC_093`, `test_home_variables_passed_only_when_set__SEC_093[posix, windows]`, `test_timeout_kills_the_tree__SEC_093` |
| SEC-093, ING-015 | `test_git_reads_global_excludes_only_through_home__SEC_093__ING_015` |

61 tests in the three files: 7 in `test_subproc.py`, 49 in `test_gitcmd.py`, 5 in
`test_zipcheck.py`. SEC-121's clause "the child process of SEC-090 receives them" is checked
by the first SEC-090 test (both flags always `1`, a server value of `0` overridden).

## 4. Red runs

**Import red.** With the tests written and no module:
`uv run pytest -n 0 tests/security/test_subproc.py tests/security/test_gitcmd.py tests/security/test_zipcheck.py -q`
gave `3 errors during collection`, `ModuleNotFoundError: No module named
'retrellysrag.security.zipcheck'` (and the same for the other two).

**Behaviour red.** Because an import error proves only that the API is new, I then wrote stubs
with the planned signatures and no behaviour (`scrubbed_env` returning the whole environment,
`kill_tree` killing only the pid, `build_git_call` returning `["git", *args]` and the whole
environment, `GIT_READ_COMMANDS` holding `status` and `log`, `check_zip` opening anything) and
ran the same command: **54 failed, 4 passed in 32.64 s** (58 tests at that point). Quoted
failures (paths shortened):

- `test_scrubbed_env_keeps_only_allowed_names__SEC_090`: `AssertionError: assert not ({'ANTHROPIC_API_KEY', 'AWS_SECRET_ACCESS_KEY', 'DB_PASSWORD', 'GH_TOKEN', ...} & {...})`
- `test_scrub_rules_per_platform__SEC_090[posix]`: `assert {'ComSpec', '...ASE_URL', ...} == {'HF_HUB_OFFL...MERS_OFFLINE'}`
- `test_kill_tree_ends_child_and_grandchild__SEC_090`: `AssertionError: timed out after 30 s waiting for the tree ending`
- `test_kill_tree_stops_a_parent_before_reading_its_children__SEC_090`: `assert [2] == []`
- `test_kill_tree_does_not_swallow_an_unknown_error__SEC_090`: `Failed: DID NOT RAISE AccessDenied`
- `test_hostile_configuration_runs_no_script__SEC_093[repository]` and `[global]`: `assert {'fsmonitor':.../repo.git'\n"} == {}` (the `fsmonitor` and `ssh` scripts ran)
- `test_each_fixed_argument_is_required__SEC_093[*]` (all 16): `AssertionError: ['git', 'ls-files', '--cached', '--others', '--exclude-standard', '-z']`
- `test_only_m1_subcommands_run__SEC_093[*]` (all 21 then present): `Failed: DID NOT RAISE ValueError`
- `test_git_reads_global_excludes_only_through_home__SEC_093__ING_015`, `test_hooks_dir_is_kept_empty__SEC_093`, `test_home_variables_passed_only_when_set__SEC_093[*]`, `test_timeout_kills_the_tree__SEC_093`: failed
- `test_archive_limits_and_member_names__SEC_092`, `test_ratio_limit_is_per_member_and_inclusive__SEC_092`, `test_member_name_never_in_the_message__SEC_092`: `DID NOT RAISE ArchiveRefused`

The 4 that passed on the stubs are not guards: the two fixture controls
(`test_hostile_repository_is_hostile__SEC_093`, which run plain `git` and must see scripts
run), `test_kill_tree_of_a_missing_process_returns__SEC_090` and
`test_not_a_zip_is_not_an_archive_refusal__SEC_092`.

Added after the stub run, each shown red on its own planted fault (section 6): the refusal
cases `["config", "core.bare"]` and `["config", "--null", "core.bare"]` (fault G16, which
survived the first mutant pass), the assertion that a refused call creates no hooks
directory (fault G22, likewise), and
`test_member_declaring_no_compressed_bytes_is_refused__SEC_092` (fault Z4).

## 5. The hostile configuration, script by script

Fixture: a repository with a skip-worktree `.gitignore` whose blob is missing, set up as a
partial clone (`extensions.partialClone = origin`, `remote.origin.promisor = true`, an `ssh`
URL) with `protocol.ssh.allow = always` in its configuration, and `.gitattributes` naming a
`diff=evil` driver. Under scope `repository` the repository configuration, and under scope
`global` a `.gitconfig` in a temporary home, names a script for `core.fsmonitor`,
`core.hooksPath` (plus scripts in `.git/hooks` for ten hook names), `gpg.program` with
`log.showSignature = true`, `diff.evil.textconv` and `core.sshCommand`. Each script appends to
its own marker file. The skip-worktree `.gitignore` is what makes the promisor transport
reachable from an M1 command: `ls-files --exclude-standard` reads that `.gitignore` from the
index, finds the blob missing and, unless stopped, fetches it lazily.

What plain `git` (no fixed argument, the test's environment) runs, from the control test and a
one-off script with the same fixture, on git 2.54.0 (macOS):

| Scope | `ls-files` (discovery's arguments) | `config --get core.bare` |
|---|---|---|
| repository | `fsmonitor`, `ssh` | none |
| global | `fsmonitor`, `ssh` | none |

| Script | Can an M1 command trigger it | Red with its fixed argument removed |
|---|---|---|
| `core.fsmonitor` | Yes: `ls-files` runs the hook when it reads the index | Fault G3 (`-c core.fsmonitor=false` alone removed): both scopes fail with `assert {'fsmonitor': ...} == {}` |
| hook (`core.hooksPath`, `.git/hooks`) | No: neither command runs a hook (no index write under `--no-optional-locks`) | Fault G4: no marker; the hostile test fails only on its argument-list check. The guard is `test_each_fixed_argument_is_required__SEC_093[hooksPath]` |
| `gpg.program` with `log.showSignature` | No: only `log` and `show` verify signatures, and `log` is refused | Fault G5: no marker, argument-list check only. Guard: `[showSignature]` |
| `textconv` driver | No: neither command diffs. SEC-093 has no fixed argument for it outside `log` (`--no-textconv`, M7) | No argument to remove. The control and the hostile test show no `textconv` marker |
| `core.sshCommand` of a promisor remote | Yes: `ls-files` lazily fetches the missing `.gitignore` blob | Two independent guards. Fault G8 (`GIT_NO_LAZY_FETCH=1` alone removed): no marker, because `protocol.ssh.allow=never` refuses the transport. Fault G7-ssh (`-c protocol.ssh.allow=never` alone removed): no marker, because the lazy fetch is off. Fault G6 (`-c protocol.allow=never` alone removed): no marker, because ssh has its own policy. Fault G10 (both of the first two removed): both scopes fail with `assert {'ssh': "...repo.git'\n"} == {}`. Each argument alone is guarded by `test_each_fixed_argument_is_required__SEC_093` |

Each fault was planted in a scratch worktree, so the "no marker" results above come from the
same run as the section 6 rows: the hostile test's marker assertion comes before its
argument-list assertion, so a run that fails on the argument list had an empty marker set.

## 6. Guards, tests and planted faults

All faults were planted one at a time in a detached scratch worktree at `HEAD` (`a7c697d`),
with this task's seven files copied in, `__pycache__` removed and `PYTHONDONTWRITEBYTECODE=1`
set before each run. Command: `uv run --frozen pytest -n 0 -q --tb=line <tests>` in the
worktree. Baseline with no fault: **62 passed** (the three files plus the MST-020 scan test).
The worktree was removed afterwards (`git worktree remove --force`).

A first pass, run without clearing `__pycache__`, gave wrong rows for two faults: Z5 and Z4,
and G7-ssh and G7-git, differ from the original by the same number of characters, so a fault
written in the same second as the previous one reused its stale `.pyc`. The table below is
the second pass, with the cache cleared before every run.

| Id | Guard (planted fault) | Test that fails | Result |
|---|---|---|---|
| S1 | secret-word rule (`continue` → `pass`) | `test_scrubbed_env_keeps_only_allowed_names__SEC_090`, `test_scrub_rules_per_platform__SEC_090[posix, windows]` | 3 failed |
| S2 | Windows case-blind names (`key = name`) | `test_scrub_rules_per_platform__SEC_090[posix, windows]` | 2 failed |
| S3 | offline flags set (`env.update(OFFLINE_FLAGS)` removed) | the first SEC-090 test (`KeyError: 'HF_HUB_OFFLINE'`) and both platform cases | 3 failed |
| S4 | Windows names only on Windows | `test_scrub_rules_per_platform__SEC_090[posix]` | 1 failed |
| S5 | whole tree killed (`frontier.extend(children)` removed) | `test_kill_tree_ends_child_and_grandchild__SEC_090` (timed out after 30 s waiting for the tree ending), `test_kill_tree_stops_a_parent_before_reading_its_children__SEC_090` | 2 failed |
| S6 | suspend before reading children (`process.suspend()` removed) | `test_kill_tree_stops_a_parent_before_reading_its_children__SEC_090` (`assert [1002, 1003] == []`); also the unknown-error test | 2 failed |
| S7 | only `NoSuchProcess` ignored (`except psutil.Error`) | `test_kill_tree_does_not_swallow_an_unknown_error__SEC_090` | 1 failed |
| G1 | `--no-pager` | `test_each_fixed_argument_is_required__SEC_093[no-pager]` | 1 failed |
| G2 | `--no-optional-locks` (ING-081) | `[no-optional-locks]` | 1 failed |
| G3 | `-c core.fsmonitor=false` | `[fsmonitor]`; hostile test, both scopes (marker `fsmonitor`) | 3 failed |
| G4 | `-c core.hooksPath=<dir>` | `[hooksPath]`; hostile test, both scopes (argument list only) | 3 failed |
| G5 | `-c log.showSignature=false` | `[showSignature]`; hostile test (argument list only) | 3 failed |
| G6 | `-c protocol.allow=never` | `[protocol.allow]`; hostile test (argument list only) | 3 failed |
| G7-file | `-c protocol.file.allow=never` | `[protocol.file.allow]` | 1 failed |
| G7-git | `-c protocol.git.allow=never` | `[protocol.git.allow]` | 1 failed |
| G7-ssh | `-c protocol.ssh.allow=never` | `[protocol.ssh.allow]`; hostile test (argument list only) | 3 failed |
| G7-http | `-c protocol.http.allow=never` | `[protocol.http.allow]` | 1 failed |
| G7-https | `-c protocol.https.allow=never` | `[protocol.https.allow]` | 1 failed |
| G7-ftp | `-c protocol.ftp.allow=never` | `[protocol.ftp.allow]` | 1 failed |
| G7-ftps | `-c protocol.ftps.allow=never` | `[protocol.ftps.allow]` | 1 failed |
| G7-ext | `-c protocol.ext.allow=never` | `[protocol.ext.allow]` | 1 failed |
| G8 | `GIT_NO_LAZY_FETCH=1` | `[GIT_NO_LAZY_FETCH]`; hostile test (`KeyError`, after an empty marker set) | 3 failed |
| G9 | `GIT_TERMINAL_PROMPT=0` | `[GIT_TERMINAL_PROMPT]` | 1 failed |
| G10 | G8 and G7-ssh together (two edits) | hostile test, both scopes (marker `ssh`) | 2 failed |
| G11 | M1 command list (`status`, `log` added) | `test_only_m1_subcommands_run__SEC_093[status]`, `[log]` | 2 failed |
| G12 | `config` arguments checked | 15 `config` cases of `test_only_m1_subcommands_run__SEC_093` | 15 failed |
| G13 | a flag given twice refused | `[config --get --get a.b]`, `[config --get --null --null a.b]` | 2 failed |
| G14 | exactly one name | `[config --get a.b c.d]` | 1 failed |
| G15 | `--type=<t>` limited to git's types | `[config --get --type=evil a.b]` | 1 failed |
| G16 | `--get` required | `[config core.bare]`, `[config --null core.bare]` | 2 failed |
| G17 | home variables passed | `test_git_reads_global_excludes_only_through_home__SEC_093__ING_015` (`secret-notes.txt` listed), `test_home_variables_passed_only_when_set__SEC_093[posix, windows]` | 3 failed |
| G18 | Windows home names only on Windows | `test_home_variables_passed_only_when_set__SEC_093[posix]` | 1 failed |
| G19 | no other variable passed (whole environment merged in) | `test_git_reads_global_excludes_only_through_home__SEC_093__ING_015` (`fatal: not a git repository`: the test's `GIT_DIR` reached git) | 1 failed |
| G20 | hooks directory must be empty | `test_hooks_dir_is_kept_empty__SEC_093` | 1 failed |
| G21 | tree kill on timeout (`kill_tree` removed) | `test_timeout_kills_the_tree__SEC_093` (`assert None is not None`) | 1 failed |
| G22 | refusal before anything happens (hooks directory made first) | all 23 cases of `test_only_m1_subcommands_run__SEC_093` | 23 failed |
| Z1 | total size limit | `test_archive_limits_and_member_names__SEC_092` | 1 failed |
| Z2 | ratio limit | `test_archive_limits_and_member_names__SEC_092`, `test_ratio_limit_is_per_member_and_inclusive__SEC_092` | 2 failed |
| Z3 | ratio equal to the limit allowed (`>=`) | `test_ratio_limit_is_per_member_and_inclusive__SEC_092` | 1 failed |
| Z4 | zero compressed size refused | `test_member_declaring_no_compressed_bytes_is_refused__SEC_092` (`ZeroDivisionError`) | 1 failed |
| Z5 | `..` part refused | `test_archive_limits_and_member_names__SEC_092`, `test_member_name_never_in_the_message__SEC_092` | 2 failed |
| Z6 | absolute name refused | `test_archive_limits_and_member_names__SEC_092` | 1 failed |
| Z7 | drive letter refused | `test_archive_limits_and_member_names__SEC_092` | 1 failed |
| Z8 | backslash as separator | `test_archive_limits_and_member_names__SEC_092` | 1 failed |
| Z9 | member name kept out of the message (two edits) | `test_member_name_never_in_the_message__SEC_092` | 1 failed |
| W1 | MST-020 scan: a launch planted in `security/zipcheck.py` | `test_no_daemon_or_detached_process__MST_020` | 1 failed |
| W2 | MST-020 scan: `gitcmd.py` taken off `ALLOWED_LAUNCHES` | `test_no_daemon_or_detached_process__MST_020` (flags `subprocess.Popen`) | 1 failed |

## 7. Error boundaries

| Boundary | Error | Class |
|---|---|---|
| `run_git` | a command M1 does not run, or a non-empty hooks directory | `ValueError` before any process or directory change (G22); a caller bug, not retried |
| `run_git` | `git` not on `PATH` | `FileNotFoundError` propagates; Task 14 checks `git_available()` first and falls back to the in-house matcher |
| `run_git` | timeout | the process tree is killed, its pipes drained for up to 10 s `[CAL]`, then `subprocess.TimeoutExpired` propagates; Task 14 falls back |
| `run_git` | non-zero exit | returned in `GitResult.returncode`; Task 14 falls back |
| `kill_tree` | `psutil.NoSuchProcess` (process already gone) | ignored |
| `kill_tree` | any other `psutil` error, for example `AccessDenied` | propagates (S7) |
| `check_zip` | a limit or name SEC-092 refuses | `ArchiveRefused(reason)`; the parser maps it to `ING_PARSE_FAILED` (Tasks 16 to 19) |
| `check_zip` | not a zip archive | `zipfile.BadZipFile` propagates (a parse failure) |

## 8. Commands run

| Command | Result |
|---|---|
| `uv run ruff format` and `uv run ruff check` on the seven files | exit 0; all checks passed |
| `uv run pytest -n 0 tests/security/test_subproc.py tests/security/test_gitcmd.py tests/security/test_zipcheck.py -q --durations=6` | exit 0, 61 passed in 2.04 s; slowest call 1.02 s (`test_timeout_kills_the_tree__SEC_093`, marked `slow`) |
| `uv run pytest --suite pipeline -q` | exit 0, 344 passed |
| `uv run pytest --suite storage-process -q` | exit 0, 184 passed |
| `uv run pytest -n 0 tests/config/test_process.py -k CFG_050 -q` (the environment-read scan over `src`) | exit 0, 3 passed |
| `uv run pytest -n 0 tests/tools/test_timing_scan.py -q` | exit 0, 5 passed |
| `uv run pytest tests/docs/test_publishable.py -n 0` (after this report was written) | exit 0, 167 passed |

All on Python 3.13.18. Tasks 4, 5 and 11 were working in the same tree, so I ran my own suites
only; the full parallel run, `--serial` and Python 3.12 are left to the coordinator. An earlier
`pipeline`-wide run, while Task 4 was mid-way, failed in `tests/security/test_secrets.py`
(Task 4's file); the later run above passed.

## 9. Deviations and assumptions

1. **Public helpers beyond the plan's interface.** `subproc.scrub(source, *, windows)`,
   `subproc.has_secret_word`, `subproc.OFFLINE_FLAGS`, `subproc.SECRET_WORDS`,
   `gitcmd.git_env(source, *, windows)`, `gitcmd.PROTOCOLS`, `gitcmd.CONFIG_TYPES`. The rule
   functions take the platform as an argument so the Windows rules are tested on every system
   (the plan: "platform differences are branches inside one test").
2. **Temporary directory and locale names.** SEC-090: "the temporary directory (`TMPDIR`;
   `TEMP` and `TMP` on Windows), locale variables". I pass `TMPDIR` on every system and `TEMP`
   and `TMP` on Windows only; locale variables are `LANG`, `LANGUAGE` and every `LC_*` name.
3. **Secret words compare without regard to case on every system.** SEC-090: "No variable
   whose name contains `KEY`, ..." The upper-cased name is checked, so `lc_api_key` is dropped
   on POSIX too. This only removes more.
4. **`build_git_call` reads `os.environ`** for the scrubbed and home variables, so it is pure in
   its arguments but not in the process environment. Refusals raise `ValueError` (the
   interface names no exception type).
5. **`config` argument rule.** SEC-093: "`--get` plus at most `--null`, `--type=<t>` or
   `--path`, and one name". Read as: `--get` once; each of the three optional flags at most
   once and in any combination (the plan's allowed case combines `--null` and `--type=bool`);
   exactly one name; any order. `--type` must be one of git's types (`bool`, `int`,
   `bool-or-int`, `path`, `expiry-date`, `color`); the split form `--type bool` and `-z` are
   refused.
6. **The hooks directory.** SEC-093: "`-c core.hooksPath` set to an empty directory the plugin
   owns". `run_git` creates it with `private_dir` when absent and refuses a directory that holds
   anything; the value passed is the absolute path in forward-slash form.
7. **`--no-optional-locks`** is placed with SEC-093's fixed arguments (ING-081, choice 10) and
   has its own case in the fixed-argument test.
8. **Windows `CREATE_NO_WINDOW`** is set on the `git` child (as choice 4 does for parsers).
9. **`kill_tree`** suspends each process before reading its children, then kills all and waits
   up to `timeout_s`; it does not raise if a process outlives the wait.
10. **`check_zip` reads declared sizes.** Member names are checked first, then the total, then
    each member's ratio; a ratio equal to the limit is allowed (SEC-092: "exceeds"); a
    non-empty member that declares zero compressed bytes is refused as `ratio`. The refusal's
    message names the reason only, never the member name.
11. **`ALLOWED_LAUNCHES` lists `ingest/parse_pool.py`** before the module exists (Task 16), as
    the plan says.
12. **The promisor fixture** uses a skip-worktree `.gitignore` with a missing blob so that an M1
    command actually reaches the lazy fetch (the plan names the promisor remote but not how an
    M1 command reaches it). With the fetch stopped, git cannot read that `.gitignore`, so the
    hostile test expects `ignored.txt` in the listing.

## 10. Open items for the coordinator

1. **`ls-files --modified` (and `--deleted`) runs a clean filter.** Checked locally on git
   2.54.0: in a repository whose configuration names `filter.evil.clean` for `*.txt`,
   `git -c core.fsmonitor=false ls-files -m` ran the filter program (`error: external filter
   '<dir>/hit.sh' failed`). SEC-093 lets `ls-files` run with any arguments, and open point 16
   names the clean-filter gap only for `status`. Discovery (`--cached --others
   --exclude-standard -z`) does not compare contents and ran no filter in the hostile test.
   Options: restrict `ls-files` to discovery's options in `gitcmd.py`, or name `ls-files -m`
   and `-d` under open point 16. This is a spec point, so I changed nothing; the module
   docstring states the limit.
2. **Windows behaviour of the hostile fixture is not checked locally.** The control test
   (`test_hostile_repository_is_hostile__SEC_093`) expects plain `git` to run the `fsmonitor`
   and `ssh` scripts on every system. Git for Windows runs `#!/bin/sh` scripts for hooks and
   shell commands, so this should hold, but the first Windows CI run is the evidence. If the
   control fails there, the fixture, not the module, needs adjusting.
3. **`GIT_NO_LAZY_FETCH` on older git.** Git versions before 2.44 ignore it. The hostile test
   then still passes, because `protocol.ssh.allow=never` stops the transport (fault G8).

## 11. Proposed CH rows

None: no plan, spec or kickoff text was changed.

## 12. Publishable check

`uv run pytest tests/docs/test_publishable.py -n 0`, run after this file was written: exit 0,
167 passed.
