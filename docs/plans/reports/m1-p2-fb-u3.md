# M1 P2 FB-U3: fixes for review unit U3 (process, git and archive hardening; matcher)

| | |
|---|---|
| Batch | FB-U3, review fixes for U3 (Tasks 8 and 11) of `docs/plans/2026-12-10-m1-p2-ingestion.md` |
| Review | `docs/plans/reviews/m1-p2-u3-hardening-matcher.md` (U3-F1 to U3-F8, the unclosed-`[` note) |
| Requirements | SEC-090, SEC-092, SEC-093 (CH-069 `ls-files` allow-list), ING-018 (CH-069), ING-019 |
| Python | 3.13.18, macOS; other agents worked in the tree, so only my suites ran (below) |

## Files changed

| File | Change |
|---|---|
| `src/retrellysrag/security/gitcmd.py` | `find_git` (absolute `PATH` entries only, not the cwd); `build_git_call` names git by that path; `ls-files` allow-list and `--literal-pathspecs`; `config` needs `--get` first and a dotted name; `git_available` uses `find_git` |
| `src/retrellysrag/security/zipcheck.py` | The open maps `UnicodeDecodeError` to `ArchiveRefused("member_name")` and `NotImplementedError` to `BadZipFile` |
| `src/retrellysrag/ingest/ignore.py` | Rules matched segment by segment with a table of reachable positions (replaces the whole-path regex); the folder is compared with the patterns' folding; an unclosed `[` drops the rule; escaped `/` handled as git does |
| `src/retrellysrag/security/subproc.py` | Unchanged (F3 needed only tests) |
| `tests/security/test_gitcmd.py` | 9 to 14 test functions, 73 items; `fake_git` fixture; F2, F3, F4, F5, F8 tests |
| `tests/security/test_subproc.py` | 6 to 7 functions, 8 items; F3 test |
| `tests/security/test_zipcheck.py` | 5 to 7 functions, 7 items; F6 tests |
| `tests/ingest/test_ignore.py` | 13 to 16 functions, 147 items; F1, F7 and unclosed-`[` tests and rows |

## Per finding

### U3-F1 (major): matching is no longer polynomial in the number of `**` segments

Change: `_compile_rule` turns a pattern into items: one compiled regex per segment, `_ANY` for
a `**` segment (zero or more whole segments) and `_SOME` for a final `**` (one or more).
`_Rule.matches` keeps a list of the path positions the items so far can end at; each item
costs at most one `fullmatch` per path segment, so a rule costs items × segments, whatever
the `**` count. The stack still repeats it per ancestor. Segment regexes keep the atomic-group
construction. The docstring states the cost.

Tests:

- `test_matching_cost_grows_with_the_product_of_segments__ING_018` (new, `serial`): the
  review's pattern `**/a/` × 8 + `**/z` at depth 12 and depth 24, through the stack and through
  `IgnoreRules.match`. The best of 5 × 3 runs at each depth; the ratio must be below 12. Doubling
  the depth is about ×4 for the stack and ×2 for one rule. This is a ratio, not a wall-clock
  bound, so it fails on the old code in under a second.
- `test_matching_is_linear_on_hostile_patterns__ING_018` (extended): adds the review's case
  (8 groups, depth 40, through the stack) under the existing 0.5 s bound.

Red on HEAD code (final test files in a scratch worktree; `--serial` run took 50.8 s):

```
E       assert (228675.060517458 - 228626.442853375) < 0.5
E       assert 707.692510264159 < 12
FAILED tests/ingest/test_ignore.py::test_matching_is_linear_on_hostile_patterns__ING_018
FAILED tests/ingest/test_ignore.py::test_matching_cost_grows_with_the_product_of_segments__ING_018
```

After the fix, depth 400 through the stack takes 0.054 s.

Planted fault: the mutant is HEAD's whole-path regex, since no one-line change brings the
backtracking back. The red run above is that record.

Semantics check: a differential run of 30,000 random patterns × 5 paths compared HEAD's matcher
with the new one (atoms: letters, `*`, `**`, `?`, classes, POSIX class, `\*`, `\/`; `fold` and
`exact`). Before the escaped-slash handling below, 168 results differed. After it, 20 differ,
and every one is a `**` next to an escaped `/`. I checked ten of those cases with
`git check-ignore --no-index` (git 2.54.0). The new matcher agrees with git on all ten. HEAD
disagreed on five (for example `*\/**` against `x/a.b/a.b`: git ignores it, HEAD did not).
Five of the cases are now table rows (see "Escaped slashes" below).

### U3-F2 (major): the timeout test needs a grandchild

Change (test only): `test_timeout_kills_the_tree__SEC_093` stands in for `git` with a Python
child that starts a grandchild, writes the grandchild's pid atomically, and sleeps. The fake
`Popen` waits for the pid file, so the tree exists before `run_git`'s 1 s timeout starts. It
then records the whole tree (on Windows that includes the launchers' real interpreters). After
`TimeoutExpired`, the test asserts that the direct child is reaped and waits up to 10 s for
every member of the tree to be gone. A grandchild left alive sleeps for 120 s.

Planted fault P1, `kill_tree(proc.pid)` changed to `proc.kill()` in `run_git`: **1 failed in
21.17 s**. The run waits 10 s in `communicate` because the grandchild holds the pipe, then
10 s more in `wait_for`.

### U3-F3 (major): the platform wiring of `scrubbed_env` and `build_git_call`

Tests (the branch is chosen inside each test; nothing is skipped):

- `test_scrubbed_env_follows_the_platform__SEC_090`: on Windows, `SYSTEMROOT` equals the
  process value and `TEMP` is kept. On POSIX, `SYSTEMROOT`, `TEMP`, `ComSpec` and `lang` are set
  and none of them is passed.
- `test_scrubbed_git_env_follows_the_platform__SEC_093`: on Windows, `USERPROFILE`,
  `HOMEDRIVE`, `HOMEPATH` and `SYSTEMROOT` are all present, with the values set. On POSIX, none
  of them is passed, even when set.
- `test_git_reads_global_excludes_only_through_home__SEC_093__ING_015`: on Windows it now
  removes `HOME`, so git finds its global configuration through `USERPROFILE` alone, and it
  asserts `USERPROFILE` instead of `HOME`.

Planted faults run on macOS:

- P2: `scrubbed_env` with `windows=True` gives **1 failed**.
- P3: `build_git_call` with `windows=True` gives **1 failed**.

Windows branch, simulated on macOS: a script set `sys.platform = "win32"`, set `SYSTEMROOT`,
and switched each test module's `WINDOWS` flag to true. Both tests **passed** on the final code.
With `windows=False` planted in both `scrubbed_env` and `build_git_call`, both **failed**
(`KeyError('SYSTEMROOT')` and `AssertionError`). This only simulates Windows. Windows CI is the
real evidence, and so is the `HOME`-less global-excludes run, which I could not run here.

### U3-F4: `ls-files` allow-list (CH-069)

Change: `_check_ls_files` takes only `--cached`, `--others`, `--exclude-standard` and `-z`, as
exact strings and each at most once. An optional `--` follows; everything after it is a path.
Anything else is refused with `ValueError` before any process starts. Every `ls-files` call gets
the global `--literal-pathspecs` before the subcommand.

Tests:

- `test_only_m1_subcommands_run__SEC_093` gains 14 `ls-files` cases: `--modified`, `--mod`,
  `-m`, `-cm`, `-d`, `--deleted`, `--with-tree=x`, `--exclude-standard=x`, a duplicate
  `--cached`, a duplicate `-z`, `-m` before `--`, and a path before `--` (three forms).
- `ALLOWED_CALLS` gains `["ls-files"]` and a call with paths after `--` (including `-m` and
  `--` as paths).
- `test_ls_files_runs_with_literal_pathspecs__SEC_093` checks the argument list.
- `test_ls_files_paths_are_literal__SEC_093` (`slow`, real git): `docs[1]/n[1].txt` lists only
  itself, where git's glob also matched `docs1/n1.txt` (red on HEAD:
  `assert {b'docs1/n1.t...[1]/n[1].txt'} == {b'docs[1]/n[1].txt'}`).

Planted faults:

| Fault | Result |
|---|---|
| P4: `_check_ls_files` not called | 14 failed |
| P5: duplicate check off | 2 failed |
| P6: allow-list applied only to `--` options | 7 failed |
| P7: no `--literal-pathspecs` | 2 failed |

### U3-F5: `config` subcommand words

Change: `--get` must be the first argument after `config`, and the one name must contain a
`.`. Git keys always have one, and no `config` subcommand word does.

Tests: `REFUSED` gains `config edit --get`, `config get --get`, `config list --get`,
`config --get edit` and `config --null --get a.b`.

Planted faults:

- P8, the `--get`-first check removed: **1 failed** (`--null --get a.b`).
- P9, the dot check removed: **1 failed** (`--get edit`).

Each guard alone refuses `config edit --get`, so each has its own case.

### U3-F6: `check_zip` error classes

Change: the open maps `UnicodeDecodeError` (a name flagged UTF-8 that does not decode) to
`ArchiveRefused("member_name")`, with the context suppressed so that the name bytes stay out of
the chain. It maps `NotImplementedError` (an entry that needs a later zip version) to
`BadZipFile`. Any other error propagates.

Which classes to map: I ran 200,000 random corruptions of a two-member archive through
`zipfile.ZipFile` and `infolist()` on 3.13. They raised only `BadZipFile`,
`NotImplementedError` and `UnicodeDecodeError`. The review's `ValueError`, `EOFError` and
`struct.error` never appeared, so they are not mapped (the allow-list rule). Tests:

- `test_member_name_that_is_not_utf8_is_refused__SEC_092` and
  `test_archive_zipfile_cannot_read_is_a_bad_zip__SEC_092` use real archives. Each first
  asserts the raw `zipfile` error.

Planted faults:

- P14, the `UnicodeDecodeError` branch removed: **1 failed**.
- P15, the `NotImplementedError` branch removed: **1 failed**.

### U3-F7: under `fold`, the folder is compared like the patterns

Change: `IgnoreRules` keeps each folder segment as `re.compile(re.escape(seg), flags)`, the
same flags as the patterns, and matches it with `fullmatch`. This replaces `str.lower()`.

Tests:

- `test_rule_folder_and_patterns_fold_alike__ING_018__ING_019` (9 pairs: Latin, Greek sigma
  forms, dotted I, sharp s, the `ﬁ` ligature, an accent): a folder must govern exactly the paths
  that a pattern naming that folder matches, through the stack as well.
- `test_rule_folder_folds_like_the_review_cases__ING_018__ING_019` states the review's two cases
  and the `exact` contrast.
- On HEAD code, 4 pairs and the cases test failed.

Planted fault P17, the folder compared without the folding flags: **8 failed**.

### U3-F8: `git` never from the working directory

Change: `find_git` builds `git.exe` on Windows and `git` elsewhere. It searches only the entries
of `PATH` that are absolute and are not the process's working directory, and it needs a file
(executable on POSIX). It returns that absolute path or None.

- `build_git_call` checks the command first, then raises `FileNotFoundError` when no git is
  found, and puts the path in `argv[0]`.
- `git_available` uses `find_git`. `shutil.which` searches the cwd first on Windows even when it
  is given a path.
- `PATH` is read from `scrubbed_env()`, the `PATH` the child receives (see the coordinator's
  item below).

Tests:

- `fake_git` fixture: a stand-in alone on `PATH`, for the spy tests. Their `argv[0]` assertion
  is now `str(fake_git)`, so they no longer depend on a real git.
- `test_git_is_resolved_from_absolute_path_entries_only__SEC_093`: plants git in the cwd and in
  a relative entry `rel-bin`. `PATH` holds `.`, an empty entry, `rel-bin`, the cwd as an absolute
  path, then the fake. The fake wins. When nothing but those entries is left,
  `git_available()` is false and `build_git_call` raises `FileNotFoundError`, and a refused
  command still raises `ValueError` first.
- `test_git_in_the_working_directory_is_not_run__SEC_093` (`slow`, real git): a repository that
  is both the server cwd (`monkeypatch.chdir`) and the call's `cwd` holds a git at its top and
  in `tools/`. `PATH` is `.`, an empty entry, `tools`, then the real git's folder. The real git
  answers `config --get core.bare` with `false`, and no marker appears.
- The planted git is a marker script on POSIX. On Windows it is a `git.exe` that is not a
  program, so running it fails the call.
- Red on HEAD: the planted script ran (marker written; `core.bare` call failed). The resolver
  test failed on `argv[0] == 'git'`.

Planted faults:

| Fault | Result |
|---|---|
| P10: relative entries searched | 2 failed |
| P11: the cwd entry searched | 1 failed |
| P12: bare `"git"` in `argv` | 18 failed |
| P13: `git_available` via `shutil.which` | 1 failed |

P10 first survived, because the cwd guard also catches `.`. The `rel-bin` and `tools` plants
were added so that the relative-entry guard has a test of its own.

### Review note: an unclosed `[` matches nothing (ING-018, CH-069)

Change: `_tokens` raises `_Unclosed`, and `_compile_rule` drops the rule. Rows changed or added
in `DOC_ROWS`:

- the old row "an unterminated [ is literal" now expects `None`;
- `[x`; `[a]x[`; `!a[b.txt` after `*.txt` (it never re-includes);
- an escaped `\[` stays literal.

On HEAD the four new expectations failed. Planted fault P16, an unclosed `[` read as a literal
again: **4 failed**.

### Escaped slashes (kept faithful by the rewrite)

The segment rewrite has to handle `\/`, which the old whole-path regex matched as a literal
slash. Git 2.54.0, probed:

| Pattern | Git |
|---|---|
| `a\/b` | ignores `a/b`, anchored |
| `\/x1` | matches nothing |
| `q\/` | matches nothing |
| `**\/b` | matches `x/b` but not `b` |

So a quoted `/` between two non-empty segments separates them, and after `**` it means one or
more directories (`_DSTAR_QUOTED`). Anywhere else it stays in its segment and matches nothing.
Nine git-verified rows cover this. Planted faults:

- P18, `**\/` read as zero or more: **2 failed**.
- P19, an inner `\/` kept literal: **4 failed**.
- P20, the empty path guard removed (a parity guard: HEAD returned `None` for `""`): **1
  failed** (`test_a_rule_file_does_not_govern_its_own_folder_name__ING_018`).

## Guard table

| Guard | Test | Mutant it fails on |
|---|---|---|
| Segment table in `_Rule.matches` | `test_matching_cost_grows_with_the_product_of_segments__ING_018`, `test_matching_is_linear_on_hostile_patterns__ING_018` | HEAD's whole-path regex (ratio 707.7; 48.6 s) |
| Tree kill on timeout | `test_timeout_kills_the_tree__SEC_093` | P1 |
| Platform choice in `scrubbed_env` | `test_scrubbed_env_follows_the_platform__SEC_090` | P2 (POSIX); `windows=False` (simulated Windows) |
| Platform choice in `build_git_call` | `test_scrubbed_git_env_follows_the_platform__SEC_093` | P3 (POSIX); `windows=False` (simulated Windows) |
| `ls-files` allow-list called | `test_only_m1_subcommands_run__SEC_093[ls-files ...]` | P4 |
| `ls-files` once each | same, duplicate cases | P5 |
| `ls-files` exact strings, paths only after `--` | same | P6 |
| `--literal-pathspecs` | `test_ls_files_runs_with_literal_pathspecs__SEC_093`, `test_ls_files_paths_are_literal__SEC_093` | P7 |
| `config`: `--get` first | `test_only_m1_subcommands_run__SEC_093[config --null --get a.b]` | P8 |
| `config`: dotted name | `test_only_m1_subcommands_run__SEC_093[config --get edit]` | P9 |
| Relative `PATH` entries skipped | `test_git_is_resolved_from_absolute_path_entries_only__SEC_093`, `test_git_in_the_working_directory_is_not_run__SEC_093` | P10 |
| Cwd `PATH` entry skipped | `test_git_is_resolved_from_absolute_path_entries_only__SEC_093` | P11 |
| Absolute `argv[0]` | the two above and `test_each_fixed_argument_is_required__SEC_093` | P12 |
| `git_available` uses the resolver | `test_git_is_resolved_from_absolute_path_entries_only__SEC_093` | P13 |
| Bad UTF-8 name refused | `test_member_name_that_is_not_utf8_is_refused__SEC_092` | P14 |
| Unreadable zip version is `BadZipFile` | `test_archive_zipfile_cannot_read_is_a_bad_zip__SEC_092` | P15 |
| Unclosed `[` matches nothing | `test_gitignore_documentation_examples__ING_018[an unclosed [ ...]` | P16 |
| Folder folds like the patterns | `test_rule_folder_and_patterns_fold_alike__ING_018__ING_019` and the cases test | P17 |
| `**\/` is one or more directories | `DOC_ROWS` "`**\/` needs a directory", "`a/**\/b` needs a directory between" | P18 |
| Inner `\/` separates | `DOC_ROWS` "an inner `\/` ..." rows | P19 |
| Empty path decides nothing | `test_a_rule_file_does_not_govern_its_own_folder_name__ING_018` | P20 |

## Error classes at the boundaries touched

| Boundary | Error | Class |
|---|---|---|
| `build_git_call`/`run_git` | refused command or options | `ValueError`, before git is looked for and before any process |
| `build_git_call`/`run_git` | no git in absolute `PATH` entries | `FileNotFoundError` (was raised by `Popen`; same class) |
| `run_git` | timeout | tree killed, `subprocess.TimeoutExpired` (unchanged) |
| `check_zip` open | bad UTF-8 member name | `ArchiveRefused("member_name")`, maps to `ING_PARSE_FAILED` |
| `check_zip` open | later zip version | `zipfile.BadZipFile`, maps to `ING_PARSE_FAILED` |
| `check_zip` open | anything else | propagates (unknown, not swallowed) |

## Red run (step 1)

1. First run, on HEAD code with the first draft of the tests: 49 failed, 175 passed.
2. Final run: the final test files on HEAD's source in a scratch worktree (`git worktree add
   --detach`, then `git show HEAD:<file>` for the three changed modules):
   `51 failed, 182 passed in 1.50s`, plus the serial pass `2 failed` (quoted under F1).
   The failures are:
   - 19 `test_only_m1_subcommands_run__SEC_093` cases (14 `ls-files`, 5 `config`): the `ls-files` and `config` cases above;
   - all 16 `test_each_fixed_argument_is_required__SEC_093` items (on `argv[0] == str(fake_git)`);
   - the two F8 tests, the two `--literal-pathspecs` tests and the two zip tests;
   - five doc rows (four unclosed `[`, and "`\/**` at the end is a trailing `/**`");
   - four fold pairs and the review-cases test.
3. `test_timeout_kills_the_tree__SEC_093` passes on HEAD, because HEAD kills the tree. Its red
   is P1.
4. The F3 tests pass on HEAD, because the wiring was right. Their red is P2 and P3 on POSIX
   and the simulated `windows=False` run.

Planted faults P1 to P20 were all run in that worktree with the final code, each with
`python -m pytest -n 0` on its tests under a 300 s limit, by a script that applied and reverted
one line at a time. All 20 failed, with the counts given above. The worktree was removed with
`git worktree remove --force`.

## Items handed over

| Item | How it was met | Test |
|---|---|---|
| U3-F1 to U3-F8 | per finding above | as listed |
| Unclosed `[` note | rule dropped | `DOC_ROWS` unclosed rows |
| Coordinator, mid-task: the `PATH` read failed `test_variable_set_is_closed__CFG_050` | `find_git` reads `PATH` from `scrubbed_env()` (built from `dict(os.environ)`, a form the scan already allows); the CFG-050 scan list is not touched | `uv run pytest --suite config`: 208 passed |

## Other callers and paths of the changed code

- `run_git`, `build_git_call`, `git_available`, `check_zip`, `IgnoreRules` and `IgnoreStack`
  have no caller in `src/` yet. Discovery (Task 14) and the parse pool are the coming callers.
  - Task 14 must expect `FileNotFoundError` from `build_git_call` itself.
  - Task 14 may pass paths after `--`.
  - Task 14 must pass raw NFC relative paths to the matcher (CH-069).
- `tests/storage/test_worker.py`'s `ALLOWED_LAUNCHES` reason for `gitcmd.py` still holds: the
  scan passes, 4 passed with `-k "MST_020 or launch"`.
- No other test stands in a process for a tree kill. A search for `kill_tree` and
  `TimeoutExpired` under `tests/` found only these two files and that reason text. No other
  test calls `scrub` or `git_env` with a fixed `windows` flag.
- The fix does not move the failure to another case. A git whose only copy sits in the cwd or
  under a relative `PATH` entry is now reported missing (`ING_GIT_UNAVAILABLE` and the in-house
  matcher), not run.

## Commands and results

| Command | Result |
|---|---|
| `uv run pytest --suite pipeline -q` | 411 passed in 4.90 s |
| `uv run pytest --suite pipeline --serial -q` | 2 passed |
| `uv run pytest --suite config -q` | 208 passed |
| `uv run pytest -n 4 -q tests/security/test_gitcmd.py` | 73 passed |
| `uv run pytest -n 0 -q tests/tools` | 460 passed, 1 deselected |
| `uv run pytest -n 0 -q tests/storage/test_worker.py -k "MST_020 or launch"` | 4 passed |
| `uv run pytest -n 4 -q --durations=8 tests/security tests/ingest/test_ignore.py -m "not slow"` | 277 passed; slowest unmarked call 0.26 s (another file) |
| `uv run ruff check` on my 8 files | All checks passed |
| `uv run ruff format --check` on my 8 files | 8 files already formatted |
| `uv run pytest tests/docs/test_publishable.py -n 0` | result in the summary reply (run after this file) |

I did not run the full `uv run pytest` or the full `--serial` pass, because other agents had
uncommitted work in the tree. Python 3.12 was not run (that is the coordinator's step).

## Deviations and assumptions

1. **`config --get` order.** SEC-093 reads "`--get` plus at most `--null`, `--type=<t>` or
   `--path`, and one name". I also require `--get` first and a `.` in the name. Both are
   stricter readings within its aim. The review's fix asked for both, and the dispatch asked
   that "the name must not look like a subcommand". No M1 call is affected.
2. **`--literal-pathspecs` on every `ls-files` call**, not only on calls with paths. CH-069
   says that paths after `--` run under it. Without paths it changes nothing.
3. **Windows takes only `git.exe`.** It is not `git.cmd` or `git.bat`, which `CreateProcess`
   would run through `cmd.exe`. I assume Git for Windows, scoop and chocolatey all put a
   `git.exe` on `PATH`.
4. **`FileNotFoundError` now comes from `build_git_call`**, not from `Popen`. The docstring of
   `run_git` still says that a missing git raises it.
5. **`check_zip` maps `NotImplementedError`.** The review did not name it; the fuzz run found
   it. It does not map `ValueError`, `EOFError` or `struct.error`, which the review named but
   which no real archive raised here.
6. **Escaped slashes.** The new handling agrees with git where HEAD did not, for `**` next to
   `\/`, all git-verified. No spec text covers this; the docstring's known limits say it.
7. **Working directory.** Two tests use `monkeypatch.chdir`, which `testing.md` ("No
   process-wide state") discourages. The F8 scenario is the server's working directory itself.
   `monkeypatch` restores it, `tests/config/test_relative_data_home.py` does the same, and each
   xdist worker is its own process.
8. **Windows is not run.** The F3 Windows branches and the global-excludes run without `HOME`
   (Git for Windows finding `.gitconfig` through `USERPROFILE` when `HOME`, `HOMEDRIVE` and
   `HOMEPATH` are unset) rest on CI. The Windows branches were checked only by the simulation
   above.

## CH rows proposed

None. No plan, spec or kickoff text changed. CH-069 already states the `ls-files` allow-list,
the NFC raw-path matching, the folding of folders and the unclosed-`[` rule.

## Not completed

Nothing in scope is left open. The Windows runs (deviation 8) are evidence still to come from
CI, not missing work.
