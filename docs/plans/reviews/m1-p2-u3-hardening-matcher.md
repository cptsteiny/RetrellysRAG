# M1 P2 U3 review: process, git and archive hardening; gitignore-style matcher

| | |
|---|---|
| Unit | U3 of `docs/plans/2026-12-10-m1-p2-ingestion.md`: Task 8 (commit a0cf8a1) and Task 11 (commit a7c697d) |
| Reports | `docs/plans/reports/m1-p2-task-08.md`, `docs/plans/reports/m1-p2-task-11.md` |
| Requirements | SEC-090, SEC-092, SEC-093 (open point 16), ING-015, ING-017, ING-018, ING-019, MST-020; plan choices 4 and 10; D-077, D-112 |
| Result | 0 blockers, 3 major, 5 minor (1 of them unverified) |

Probes ran on macOS with git 2.54.0 and Python 3.13, from scripts in the session scratch
directory, one probe test under `tests/_review_u3/` and one scratch worktree. The probe
directory and the worktree were removed afterwards.

## U3-F1: `**` segments that are not adjacent make matching polynomial, not linear

| Field | Content |
|---|---|
| ID | U3-F1 |
| Severity | major |
| Status | confirmed |
| Requirement | ING-018, ING-016; plan Task 11 ("stdlib `re`, patterns compiled once, linear") |
| Where | `src/retrellysrag/ingest/ignore.py:249` (each `**/` becomes a separate `(?:[^/]+/)*`); the claim at `ignore.py:21-26`; `IgnoreStack.ignored` at `ignore.py:342-348` tests every ancestor too |
| Scenario | A cloned repository ships a `.gitignore` (read by the in-house matcher when `git` is absent, ING-015) or a `.retrellysignore` (always read in-house, ING-016) with the line `**/a/**/a/**/a/**/a/**/a/**/a/**/a/**/a/**/z`, and a tree of nested `a` directories. Each `**/` group is a backtracking loop. Only adjacent `**` segments are collapsed, so k separate groups cost O(depth^k) per path, and the stack repeats the work for every ancestor. Discovery stalls for hours on one directory |
| Evidence | Probe test `tests/_review_u3/test_probe_u3.py` timed `IgnoreStack().push(rules).ignored("a/" * 40 + "y", is_dir=False)` with the 8-group pattern: **26.5 s** for one path. The bound was 0.5 s, and the result was correct. In a script, `IgnoreRules.match` on that single path took 0.43 s at depth 30 and 6.2 s at depth 40. With 5 groups: 0.33 s at depth 40 and 4.3 s at depth 80. `test_matching_is_linear_on_hostile_patterns__ING_018` uses only adjacent `**` segments (`a/**/**/**/**/**/z`), which the collapse removes, so it does not see this |
| Suggested fix | Match by segments with a memoised table: segments of the pattern against segments of the path, with `**` as "zero or more segments", O(pattern segments × path segments). Only the segment-level pieces stay as compiled regexes. Add the 8-group, depth-40 case to the hostile-pattern test |

## U3-F2: `test_timeout_kills_the_tree__SEC_093` passes when `run_git` kills only the direct child

| Field | Content |
|---|---|
| ID | U3-F2 |
| Severity | major |
| Status | confirmed |
| Requirement | SEC-093 and plan choice 10 ("a tree kill on its timeout"); MST-020, the `ALLOWED_LAUNCHES` reason for `gitcmd.py` ("kills the call's process tree"); D-112 |
| Where | `tests/security/test_gitcmd.py:408-427`; `src/retrellysrag/security/gitcmd.py:150` |
| Scenario | Planted fault: in `run_git`, `kill_tree(proc.pid)` becomes `proc.kill()`. The stand-in child (`python -c "import time; time.sleep(120)"`) has no child of its own, and the test checks only `started[0].poll()`. On Windows, `git.exe` from `cmd\` is a launcher whose child is the real `git.exe`, and a venv `python.exe` is also a launcher. There, `proc.kill()` ends only the launcher, leaves the real process running, and the test still passes |
| Evidence | In a scratch worktree at HEAD with that one-line fault: `uv run --frozen pytest -n 0 -q tests/security/test_gitcmd.py -k timeout` gave **1 passed**. The report's fault G21 removed `kill_tree` entirely and did not swap it for a single kill |
| Suggested fix | Make the stand-in start a grandchild that prints its pid (as `_CHILD` in `test_subproc.py` does), and assert that the grandchild is gone when `TimeoutExpired` is raised |

## U3-F3: on Windows, no test covers how `scrubbed_env` and `build_git_call` choose the platform

| Field | Content |
|---|---|
| ID | U3-F3 |
| Severity | major |
| Status | confirmed (exact reasoning; Windows not run) |
| Requirement | SEC-090 (on Windows `SYSTEMROOT` and the other interpreter variables, each when set), SEC-093 (on Windows `USERPROFILE`, `HOMEDRIVE`, `HOMEPATH`); plan Task 8's first test; D-112 |
| Where | `src/retrellysrag/security/subproc.py:63`, `src/retrellysrag/security/gitcmd.py:121`; `tests/security/test_subproc.py:49-69`, `tests/security/test_gitcmd.py:354-383` |
| Scenario | Planted fault: `windows=sys.platform == "win32"` becomes `windows=False` in `scrubbed_env` (or in `build_git_call`). The Windows rules are tested only through `scrub(..., windows=True)` and `git_env(..., windows=True)`. On the Windows CI runner, `test_scrubbed_env_keeps_only_allowed_names__SEC_090` checks only the absence of secrets, the presence of `LANG`, `TMPDIR` and `PATH` (`os.environ` keys are upper case on Windows, so `PATH` still passes), the offline flags, and that every name has an allowed shape. Nothing asserts that `SYSTEMROOT` is present. `test_git_reads_global_excludes_only_through_home__SEC_093__ING_015` sets `HOME` as well as `USERPROFILE`, so git still finds its global configuration without the Windows home names. Every test passes, and in production a Python parse child on Windows starts without `SYSTEMROOT`, which breaks sockets and hash randomisation. `git` would also miss the user's global excludes when `HOME` is unset, which is the usual case on Windows |
| Evidence | Read from the assertions listed. The report itself says the Windows rules are "checked on every system through `scrub(..., windows=True)`" and does not test how the function is wired |
| Suggested fix | On Windows, assert `SYSTEMROOT` (always set there) and `TEMP` in `scrubbed_env()`. In the global-excludes test, unset `HOME` on Windows so that git finds the configuration only through `USERPROFILE` |

## U3-F4: `ls-files` takes any option, and `-m` (also spelled `--mod` or `-cm`) runs clean and process filters

| Field | Content |
|---|---|
| ID | U3-F4 |
| Severity | minor (no M1 caller passes these options; SEC-093's aim is broken for any future caller) |
| Status | confirmed |
| Requirement | SEC-093 ("a clean or process filter" among the mechanisms it lists), ING-015, ING-081; spec 15 open point 16 |
| Where | `src/retrellysrag/security/gitcmd.py:84-89` (only `args[0]` is checked for `ls-files`); docstring `gitcmd.py:23-25` |
| Scenario | A repository whose configuration names `filter.evil.clean` and `filter.pevil.process`, with `.gitattributes` mapping files to them, and a tracked file changed on disk. `run_git(["ls-files", "-m"], ...)` passes every check and runs both programs |
| Evidence | Probe (fixed arguments through `run_git`, git 2.54.0): `-m`, `--mod` (parse-options accepts an unambiguous prefix), `-cm` (bundled short flags), `--deduplicate -m`, `-m -- a.txt` and discovery's own options followed by `-m` all ran `clean` and `process`. None of these options ran anything: `-d`, `-s`, `-u`, `-k`, `-t`, `-v`, `-f`, `--eol`, `--with-tree=HEAD`, `--recurse-submodules` (the `-c` overrides reach the submodule's git through `GIT_CONFIG_PARAMETERS`, and its own `core.fsmonitor` did not run), `--sparse`, `--resolve-undo`, `--format=...%(objectsize)`, `--format=%(eolinfo:worktree)`, `-i -o --exclude-standard`, `--debug`, `--error-unmatch` and `-o --directory`. Neither `textconv` nor `fsmonitor` ran under any option. In a partial clone, `--eol` and `--format=%(objectsize)` read blobs and could start a lazy fetch, which `GIT_NO_LAZY_FETCH=1` and the `never` protocol policies stop. Because of prefixes and bundling, a deny list of `-m`/`--modified` is not enough |
| Suggested fix | A spec clarification inside SEC-093's aim, worded like its `config` rule: "an `ls-files` call runs only with `--cached`, `--others`, `--exclude-standard` and `-z`, each at most once, then optionally `--` and literal paths; anything else is refused before a process starts". Match exact strings, with no prefixes and no bundled short flags. Test it with `-m`, `--mod`, `-cm` and `-d` refused. See also the pathspec note in the summary |

## U3-F5: `_check_config` lets the `config <subcommand>` form reach git

| Field | Content |
|---|---|
| ID | U3-F5 |
| Severity | minor (git refuses the call today, only because no subcommand has an option that `--get` abbreviates) |
| Status | confirmed |
| Requirement | SEC-093 ("`--get` plus at most `--null`, `--type=<t>` or `--path`, and one name; anything else is refused before a process starts"), CH-047, CH-051 |
| Where | `src/retrellysrag/security/gitcmd.py:58-81` |
| Scenario | `run_git(["config", "edit", "--get"], ...)` passes the check (`edit` counts as the one name) and starts git. Git 2.46 and later read `edit` as the `config edit` subcommand, which opens `core.editor`, a program a hostile repository can name. It fails now only with `unknown option 'get'`. The same holds for `get`, `list`, `set` and `unset` placed first |
| Evidence | Probe in a repository with `core.editor` set to a marker script: `["config","edit","--get"]` started git, which exited 129 with "unknown option `get'" and a usage line for `git config edit`. No marker was written. `["config","--get","edit"]` is read as a key, as intended |
| Suggested fix | Require the first argument after `config` to be `--get`, and the name to be the last argument and contain a `.`. Add `["config","edit","--get"]` to `REFUSED` |

## U3-F6: `check_zip` raises `UnicodeDecodeError` for an invalid UTF-8 member name

| Field | Content |
|---|---|
| ID | U3-F6 |
| Severity | minor |
| Status | confirmed |
| Requirement | SEC-092 (a hostile archive is refused with `ING_PARSE_FAILED`); the report's error-boundary table ("not a zip archive: `zipfile.BadZipFile`") |
| Where | `src/retrellysrag/security/zipcheck.py:45` and its docstring at `zipcheck.py:39-44` |
| Scenario | A `.docx` whose central-directory entry sets the UTF-8 flag (bit 11) and holds the byte `0xff` in the name. `zipfile.ZipFile` raises `UnicodeDecodeError`, which is neither `ArchiveRefused` nor `BadZipFile`. A caller that maps those two to `ING_PARSE_FAILED` sends this one down the per-document path as `ING_DOCUMENT_FAILED`, the wrong code. Other malformed archives can also raise `ValueError`, `EOFError` or `struct.error` here |
| Evidence | Probe: `check_zip(<that archive>)` raised `UnicodeDecodeError: 'utf-8' codec can't decode byte 0xff in position 0` |
| Suggested fix | Catch the open's `ValueError`, `EOFError` and `struct.error` (and `BadZipFile`), and raise `BadZipFile` from them, or a new `ArchiveRefused` reason. Add a test with that archive |

## U3-F7: under `fold`, the matcher's two case folds disagree with each other and with ING-011's `casefold`

| Field | Content |
|---|---|
| ID | U3-F7 |
| Severity | minor |
| Status | confirmed (probe); impact depends on Task 14 |
| Requirement | ING-018, ING-019, ING-011, D-077 |
| Where | `src/retrellysrag/ingest/ignore.py:278` (`re.IGNORECASE` for patterns), `ignore.py:297` and `ignore.py:326` (`str.lower()` for the rule file's `base`) |
| Scenario | Three equivalences are in use. ING-011's identity uses `str.casefold`, which treats `ß` as `ss` and `ﬁ` as `fi` but keeps `İ` apart from `i`. The pattern regex uses Python `re` simple folding, which keeps `ß` apart from `ss` but treats `İ`, `ı` and `i` as one letter. `_relative` uses `lower()`, which keeps `σ` apart from `ς` and `İ` apart from `i`, both of which the regex joins. So under `fold`: the pattern `izmir/x` matches `İzmir/x`, but a rule file whose `base` is `İzmir` does not govern `izmir/x`; a rule file in `ΣΟΦΟΣ` does not govern `σοφοσ/x`, but the pattern `σοφοσ/x` matches `ΣΟΦΟΣ/x`. If discovery passes the same raw NFC names it took the `base` from, the `lower()` and regex mismatch cannot arise. If it passes canonical (casefolded) paths or a root spelled differently, a deeper rule file silently stops applying |
| Evidence | Probe: `IgnoreRules.parse("x\n", base="ΣΟΦΟΣ", case_rule="fold").match("σοφοσ/x")` returned `None`, while `.match("ΣΟΦΟΣ/x")` returned `True`. `parse("izmir/x\n", case_rule="fold").match("İzmir/x")` returned `True`, and `"İ".casefold() == "i".casefold()` is `False`. `re.fullmatch("ß", "ss", re.I)` returned `None` |
| Suggested fix | Compare `base` with the same equivalence as the patterns: compile the base into the rule's regex, or use `re.fullmatch(re.escape(base_seg), seg, re.I)`. State in ING-018 or ING-019 that matching uses the root's case rule as per-character simple folding on raw NFC names, not the identity key, and that Task 14 passes raw NFC relative paths |

## U3-F8: on Windows, an unqualified `git` may be resolved from the server's working directory

| Field | Content |
|---|---|
| ID | U3-F8 |
| Severity | minor |
| Status | unverified |
| Requirement | SEC-093 (hostile git working tree); choice 10 |
| Where | `src/retrellysrag/security/gitcmd.py:117` (`argv[0] = "git"`), `gitcmd.py:138`, `gitcmd.py:156-158` (`shutil.which("git")`) |
| Scenario | On Windows, `CreateProcess` with an unqualified name searches the parent's current directory before `PATH`, and `shutil.which` adds the current directory unless `NoDefaultCurrentDirectoryInExePath` is set. If the MCP server runs with a cloned repository as its working directory and that repository holds a `git.exe` at its top, `run_git` runs that file. `cwd=` sets only the child's directory, not where the program is searched for |
| Evidence | From the documented Windows search order. Not run: the review machine is macOS |
| Suggested fix | Resolve `git` once to an absolute path through `shutil.which("git", path=<PATH entries that are absolute and are not the current directory>)` and pass that path as `argv[0]`. A Windows CI test with a planted `git.cmd`/`git.exe` in the working directory settles it |

## Checked and found sound

- `scrub`: the secret-word rule wins over every name and ignores case. The offline flags are always `1`, even against a server value of `0`. POSIX compares names exactly, and Windows names are checked on every system through `windows=True`. No `GIT_*` variable comes from the server (`GIT_DIR`, `GIT_CONFIG_GLOBAL` and `GIT_CONFIG_PARAMETERS` are dropped), and the home variables are passed only when set.
- Every fixed argument of SEC-093 sits before the subcommand, and each has a case in `test_each_fixed_argument_is_required__SEC_093`. `run_git` passes exactly what `build_git_call` returns, and a refused call starts no process and creates no hooks directory.
- The hostile fixture shows `fsmonitor` and the promisor `ssh` transport reachable from discovery's `ls-files`, through a skip-worktree `.gitignore` whose blob is missing. The control test proves the fixture is hostile. The two independent guards on the lazy fetch (G8 and G7-ssh) are reasoned correctly. Hooks, `gpg.program` and `textconv` are not reachable from M1's commands (the probe agrees).
- `ls-files --recurse-submodules` carries the `-c` overrides into the submodule's git: a hostile `core.fsmonitor` in the submodule did not run.
- `config --get` checks: an exact-string allow-list, no abbreviations, `--get` required, exactly one name, a known `--type`. An `include.path` is read but runs nothing.
- `kill_tree` suspends each process before reading its children, and only `NoSuchProcess` is ignored. `test_kill_tree_ends_child_and_grandchild__SEC_090` covers a real grandchild on every system.
- `check_zip`: name, total and per-member ratio checks follow SEC-092 ("exceeds", so the limit itself is allowed), with the zero-compressed-size case handled. `zipfile` caps a member's output at its declared size. The message never names a member.
- MST-020: `ALLOWED_LAUNCHES` gains exactly `ingest/parse_pool.py` and `security/gitcmd.py` with reasons, and the scan still flags other files (report W1, W2).
- Matcher against git: a differential probe of 85 pattern sets over 40 paths (git 2.54, `core.ignorecase=false`), comparing `git ls-files --others --exclude-standard` with `IgnoreStack.ignored`, agreed on every set except an unterminated `[`. Git never matches `[x` or `a[b`, while the matcher reads the `[` literally and ignores those files. It ignores more, not less, and is noted here, not raised. The parent-exclusion rule, `!` ordering, anchoring, `**` forms, classes, POSIX classes and escapes all agreed.
- Test cost and markers: tests that start processes are `slow`, the wall-clock test is `serial`, no fixed ports or file names are used, and environment changes go through `monkeypatch`.

## Answers to the coordinator's two items

1. **`ls-files` options.** Confirmed on git 2.54.0: `-m`/`--modified`, including the abbreviation `--mod` and the bundle `-cm`, runs a configured clean filter and process filter under every fixed argument. `-d` alone did not, since it only stats files. No other option tried runs a filter, hook or fetch, apart from the lazy blob fetch of `--eol` and `--format=%(objectsize)` in a partial clone, which the fixed arguments stop. Recommendation: an allow-list, as a clarification of SEC-093 inside its aim (U3-F4). Allowed: `--cached`, `--others`, `--exclude-standard` and `-z`, each at most once, then optionally `--` followed by literal paths. Matching is by exact string. Advice for Task 14: if discovery limits the listing to the root with a pathspec, add `--literal-pathspecs` (or run in the root with no pathspec). Otherwise a root named `docs[1]` also matches `docs1/` as a glob, and a name starting with `:` is read as pathspec magic.
2. **`re.IGNORECASE` against `casefold`.** They disagree both ways. `casefold` joins `ß`/`ss` and `ﬁ`/`fi`, which the matcher keeps apart. The matcher joins `İ`/`i` and `ı`/`i`, which `casefold` keeps apart. Greek sigma forms agree in both. Inside the matcher, the `lower()` used for `base` disagrees with the regex (U3-F7). For ING-018 this does not break the parent rule or the documentation examples, and per-character simple folding is the more defensible matching rule, closer to NTFS and APFS. ING-019's collision rule already handles names that identity joins. The fix is to state the rule in the spec, make `base` use the same equivalence, and have discovery pass raw NFC names.

## Audit

| Finding | Outcome |
|---|---|
| U3-F1 | Confirmed. Fix now, by sub-agent (FB-U3) |
| U3-F2 | Confirmed (planted `proc.kill()` passes). Fix now, FB-U3 |
| U3-F3 | Confirmed. Fix now, FB-U3 (a Windows branch in the test) |
| U3-F4 | Confirmed; SEC-093 clarified with an exact allow-list for `ls-files` (CH-069). Fix now, FB-U3 |
| U3-F5 | Confirmed. Fix now, FB-U3 |
| U3-F6 | Confirmed. Fix now, FB-U3 |
| U3-F7 | Confirmed; ING-018 clarified (CH-069). Fix now, FB-U3 |
| U3-F8 | Not verified here (needs Windows); fixed by resolving `git` from `PATH` only, with a planted-executable test, FB-U3 |
| Item 2 (`re.IGNORECASE` versus `casefold`) | Per-character simple folding kept; ING-018 now says matching uses the NFC raw path, not the ING-019 identifier (CH-069). Task 14 passes raw NFC paths to the matcher |
| Unclosed `[` note | Aligned with git: matches nothing (CH-069), FB-U3 |

## Re-review FB-U3

| | |
|---|---|
| Fix batch | FB-U3, commit 52f7122; report `docs/plans/reports/m1-p2-fb-u3.md` |
| Requirements | SEC-090, SEC-092, SEC-093 (CH-069 `ls-files` allow-list), ING-018 (CH-069), ING-019; D-112 |
| Result | U3-F1 to U3-F8 and the unclosed-`[` note closed; 0 blockers, 0 major, 3 minor new (U3-F9 to U3-F11) |

Probes ran on macOS, git 2.54.0, Python 3.13 (and 3.12 for the suites and the zip fuzz), from
scripts in the session scratch directory and one scratch worktree at HEAD (0257ff0; the files
under review are unchanged since 52f7122). The worktree was removed afterwards. No probe file
was left under `tests/`.

### The findings of the first round

| Finding | Fixed | Test fails when the fix alone is undone (my run, `python -m pytest -n 0` on the named file in the scratch worktree) |
|---|---|---|
| U3-F1 | Yes. The rule is matched by a table of reachable segment positions | HEAD's old `ignore.py` (52f7122^) in the worktree: `test_matching_cost_grows_with_the_product_of_segments__ING_018` **1 failed** (`--serial`); no one-line mutant restores backtracking, as the report says |
| U3-F2 | Yes (test only) | `kill_tree(proc.pid)` changed to `proc.kill()`: **1 failed in 21.4 s** |
| U3-F3 | Yes (tests only) | `scrubbed_env` with `windows=True`: **1 failed**; `build_git_call` with `windows=True`: **1 failed**. The Windows branches rest on CI (see below) |
| U3-F4 | Yes | `_check_ls_files` not called: **14 failed**; duplicate check off: **2 failed**; allow-list only for `--` options: **7 failed**; no `--literal-pathspecs`: **2 failed** |
| U3-F5 | Yes | `--get`-first check removed: **1 failed**; dot check removed: **1 failed** |
| U3-F6 | Yes | `UnicodeDecodeError` branch removed: **1 failed**; `NotImplementedError` branch removed: **1 failed** |
| U3-F7 | Yes | the folder compiled without the folding flags: **9 failed** |
| U3-F8 | Yes | relative entries searched: **2 failed**; the cwd entry searched: **1 failed**; bare `"git"` in `argv`: **18 failed**; `git_available` through `shutil.which`: **1 failed** |
| Unclosed `[` | Yes | an unclosed `[` read as a literal again: **4 failed** |

Further mutants I planted in the matcher, all caught: a trailing `**` read as zero or more
segments (1 failed), the one-or-more offset of `_SOME` dropped (3 failed), anchoring ignored
(12 failed), `**\/` read as zero or more (2 failed), the parent rule off (6 failed), rule files
read shallow-first (2 failed), `dir_only` ignored (4 failed). Two mutants survived and are
equivalent, not gaps: removing the collapse of adjacent `**` segments (the table gives the same
answer) and `len(segs) <= n` changed to `<` in `_relative` (an empty remainder returns `None`
either way). Two guards survived with a real gap: see U3-F10.

### Matcher against git

- **Differential, chosen patterns.** 142 rule sets over 44 paths (root and nested `.gitignore`
  files, `base` handling, `fold` with ASCII names), comparing `git ls-files --others
  --exclude-standard` (`core.excludesFile=/dev/null`, `core.ignorecase` set to the case rule)
  with `IgnoreStack.ignored`. They cover `**` at the start, middle and end, `**/**`, `a/**/`,
  `abc/**/`, escaped `\*`, `\[`, `\!`, `\#`, `\ `, the four escaped-slash forms of the report,
  classes with `]` first, `-` last, escaped `]`, POSIX classes, a backwards range, trailing
  spaces (quoted and not), negation with excluded and re-included parents, a deeper file
  re-including against a shallower one, and a rule file's folder under `fold`. Two disagreed:
  `a[x/]b` (the known limit the docstring states) and `***/b` (U3-F9).
- **Differential, random.** 1,500 random patterns (atoms: letters, `*`, `**`, `?`, ranges,
  `[!a]`, a POSIX class, `\*`, `\/`, `/`, spaces, `\ `), a fifth of them under `fold`: 36
  disagreements, every one a pattern with `//` or a segment of three or more stars. A second
  run of 4,000 patterns without `//`: 15 disagreements, every one a `***` (or longer) segment.
  All three forms disagree in the same way on the code before FB-U3 (52f7122^), so they are
  not regressions.
- **Cost.** Through the stack: 8 spread `**` groups at depth 400, 0.05 s; 100 groups at depth
  200, 0.10 s; 1,000 rules at depth 50, 0.09 s; depth 2,000, 0.29 s (quadratic in depth only
  through the per-ancestor repeat the docstring states). `*a` × 60 + `b`, `*?` × 100 + `b` and
  `*[a-z]` × 60 against a 250-character name: under 1 ms each. The ratio test's bound (12)
  fails on the old matcher and, through the stack, on a per-rule cubic cost (×16); the single
  rule's bound alone would not catch a cubic one (×8), but the stack's does.

### The deviations

1. **`config` needs `--get` first and a dotted name.** Sound as a guard: no `config` subcommand
   holds a `.`, and git itself refuses a name without one. But SEC-093 still says a call "runs"
   with `--get` anywhere and any one name, so the spec no longer describes the code (U3-F11).
2. **`--literal-pathspecs` on every `ls-files` call.** Sound; with no path it changes nothing,
   and the real-git test shows the glob is gone with paths.
3. **Only `git.exe` on Windows.** Sound: Git for Windows (`cmd\`), scoop and chocolatey shims
   are all `git.exe`, and a `git.cmd` or `git.bat` would run through `cmd.exe`.
4. **`FileNotFoundError` from `build_git_call`.** Same class as `Popen` raised before; a refused
   command still raises `ValueError` first (tested). See U3-F10 for the one path where the
   class or the boolean contract breaks.
5. **`find_git` skips empty, `.`, relative and cwd entries on every system.** Right on POSIX as
   well, not only Windows: `subprocess` builds the candidate list in the parent and the child
   runs `execve` after `chdir(cwd)`, so a relative entry is resolved inside the repository the
   call runs in. Skipping an absolute entry equal to the server's own working directory is
   defence in depth; it only costs a git installed in that very directory.
6. **`monkeypatch.chdir` in two tests.** Low risk. Each xdist worker is a process and runs its
   tests one at a time; `monkeypatch` restores the directory at teardown, also on failure; both
   tests use absolute `tmp_path` paths; no thread outlives a test in these suites. The F8
   scenario is the working directory itself (a relative entry is checked with `isfile` in the
   parent's directory), so it cannot be shown with a patched `os.getcwd`. The change does not
   outlive the test, which is what the code-reviewer brief rules out; `testing.md` words it
   more strictly ("no working-directory change"), and `tests/config/test_relative_data_home.py`
   is the precedent. The coordinator may want `testing.md` to name this exception.
7. **`zipcheck` maps `UnicodeDecodeError` and `NotImplementedError` only.** I fuzzed 200,000
   corruptions, biased to the central directory, the end record and zip64 records (a plain and a
   `force_zip64` archive, members read through `infolist()`), on 3.13.18 and 3.12.16: only
   `BadZipFile`, `NotImplementedError` and `UnicodeDecodeError` appeared, the same counts on
   both. In the 3.12 and 3.13 sources, `struct.error` in `_decodeExtra` and a bad Info-ZIP
   Unicode path extra field are already raised as `BadZipFile`, and a negative central
   directory offset is `BadZipFile("Bad offset for central directory")`. The allow-list is
   complete for what the open can raise.

### U3-F9: a segment of three or more stars, and an empty segment, disagree with git

| Field | Content |
|---|---|
| ID | U3-F9 |
| Severity | minor (both forms are rare; neither is new in FB-U3) |
| Status | confirmed |
| Requirement | ING-018 ("never re-includes …", the supported forms; CH-069 "as in git" for `[`), ING-015 (the in-house matcher stands in for git when git is absent) |
| Where | `src/retrellysrag/ingest/ignore.py:286-294` (only a segment equal to `**` is the "any directories" item); `ignore.py:233` (empty segments dropped) |
| Scenario | A `.gitignore` with `***/b`: git (wildmatch collapses any run of stars and gives it the `**` meaning when it fills the segment) ignores `a/x/b`; the matcher reads `***` as one `*`, so `***/b` is `*/b`, anchored, and `a/x/b` is indexed. The other way round, `x//` or `**//`: git matches nothing (no path holds `//`), the matcher drops the empty segment and ignores all of `x/` or everything under a directory. So with git absent (or always, for `.retrellysignore`, ING-016) files are indexed that git would skip, or skipped that git would list. A third form, a class holding `/` (`a[x/]b`), is the docstring's stated limit |
| Evidence | Probe (git 2.54.0, `ls-files --others --exclude-standard` against the stack): `***/b` on `a/x/b`: git ignored, matcher kept; `x//` on `x/y` and `**//` on `x/y`: git kept, matcher ignored; `a[x/]b` on `axb`: git ignored, matcher kept. 52f7122^ gives the same answers. Random differential above: every disagreement is one of these forms |
| Suggested fix | Treat a segment of only stars (three or more) as `**`, and let a rule with an empty segment (an unquoted `//` inside it) match nothing; or list both under the docstring's known limits beside the `[x/]` one, with a row each. The gitignore documentation calls other runs of stars "regular asterisks", so stating the choice is enough if git's behaviour is not wanted |

### U3-F10: `find_git` raises when the server's directory is gone, and its executable check has no test

| Field | Content |
|---|---|
| ID | U3-F10 |
| Severity | minor |
| Status | confirmed (probe for the first part; planted fault for the second) |
| Requirement | SEC-093, ING-015 (`ING_GIT_UNAVAILABLE` and the in-house matcher when git is missing), D-112 (a guard has a test that fails without it) |
| Where | `src/retrellysrag/security/gitcmd.py:130` (`os.getcwd()` unguarded), `gitcmd.py:141` (`os.access(candidate, os.X_OK)`), `gitcmd.py:216-218` (`git_available`) |
| Scenario | (a) The server runs in a directory that is then removed (a deleted worktree or temporary folder, POSIX). `git_available()`, documented as a boolean that callers check first, now raises `FileNotFoundError` from `os.getcwd()`, and so does every `build_git_call`. Before FB-U3 it returned `True` through `shutil.which`. Task 14's discovery then fails the sync on an exception instead of running git, or falling back with `ING_GIT_UNAVAILABLE`. (b) A file named `git` without the execute bit in an earlier absolute `PATH` entry: the `X_OK` check skips it and the real git later on `PATH` runs. Without the check `find_git` returns that file, `git_available()` is true and `Popen` raises `PermissionError`, a class Task 14 is not told to expect. No test fails when the check is removed |
| Evidence | (a) `os.chdir(<temp dir>); os.rmdir(<temp dir>); git_available()` raised `FileNotFoundError: [Errno 2] No such file or directory`, while `shutil.which("git")` returned `/usr/bin/git`. (b) Planted fault ` and (windows or os.access(candidate, os.X_OK))` removed: `tests/security/test_gitcmd.py` **73 passed** |
| Suggested fix | Read the working directory with `try: os.getcwd() except OSError:` and skip only the relative entries when it is gone. Add a test that removes the cwd (POSIX branch) and expects `git_available()` true, and one that puts a non-executable `git` before the fake on `PATH` and expects the fake (on Windows, the branch asserts a directory named `git.exe` is skipped instead). The `from None` on the zip open's `UnicodeDecodeError` is also an untested guard (planted `from exc`: 7 passed), but it only keeps one byte value out of a traceback, so it needs no test of its own |

### U3-F11: SEC-093 and ING-018 no longer state what the code does

| Field | Content |
|---|---|
| ID | U3-F11 |
| Severity | minor |
| Status | confirmed |
| Requirement | SEC-093 (`config` rule), ING-018 (CH-069 "per-character simple case folding"); `docs/README.md` conventions (a living document says what is true now) |
| Where | `docs/specs/15-security-and-privacy.md` SEC-093; `docs/specs/03-ingestion.md` ING-018; against `src/retrellysrag/security/gitcmd.py:67-95` and `src/retrellysrag/ingest/ignore.py:17-21`, `ignore.py:326` |
| Scenario | (a) SEC-093 says a `config` call runs when its arguments are `--get` plus the optional flags and one name, in any order; `config --null --get a.b` is such a call and is refused, as is a name without a dot. A Task 14 or later implementer writing to the spec gets a `ValueError`. (b) ING-018 says `fold` matches "by per-character simple case folding". The code uses `re.IGNORECASE`, which also joins `İ` (U+0130) and `ı` (U+0131) with `i`/`I`; Unicode simple case folding (CaseFolding.txt, status C and S) maps neither, so the two differ. `test_rule_folder_folds_like_the_review_cases__ING_018__ING_019` asserts that a folder `İzmir` governs `izmir/x`, which the spec's literal rule would not |
| Evidence | Code and spec text as cited. `re.fullmatch("İ", "i", re.I)` and `re.fullmatch("ı", "I", re.I)` both match; CaseFolding.txt has only `T` and `F` lines for U+0130 and no line for U+0131 |
| Suggested fix | Edit SEC-093 in place: "`--get` first, then at most …, and one name of the form `section.key`". Edit ING-018 to name the rule the code uses ("Python's case-insensitive character matching, which also joins the dotted and dotless i with i"), each with a CH row |

### Not run here, still owed by CI

The Windows branches of `test_scrubbed_env_follows_the_platform__SEC_090`,
`test_scrubbed_git_env_follows_the_platform__SEC_093`, the `HOME`-less global-excludes run and
the planted `git.exe` tests were read, not run. Reading them: the `home` fixture removes
`HOMEDRIVE` and `HOMEPATH`, so Git for Windows finds `.gitconfig` through `USERPROFILE` only;
with bare `"git"` in `argv`, `CreateProcess` searches the current directory before `PATH` and
would hit the planted non-program, failing the call. They should go red on Windows under the
same mutants; the first Windows CI run after the next push is that evidence.

### Checked and found sound

- Every fix of U3-F1 to U3-F8 and the unclosed-`[` note, each with a test that fails when the
  fix alone is undone (table above), and the report's planted-fault records P1 to P20 match my
  runs where I repeated them.
- The segment table: `_ANY` and `_SOME` from the least reachable position, anchoring by the
  initial row, a trailing `**` needing one segment, `**\/` needing one directory, an inner `\/`
  separating, the parent rule and the stack's deeper-first order; agreement with git on every
  tested form except U3-F9's.
- Atomic segment regexes: earliest-match is optimal for fixed-length pieces, also under
  `re.IGNORECASE`, which folds character by character.
- `_check_ls_files`: exact strings, each once, paths only after `--`, and `-cm`, `--mod`, `-d`
  refused; `--literal-pathspecs` placed before the subcommand; paths after `--` cannot be read
  as options.
- `_check_config`: a duplicated `--get` is refused, a value pattern is refused (one name only),
  `--get --edit` is refused before a process starts.
- The tree-kill test: the stand-in's grandchild is recorded once its pid file exists, before the
  timeout runs; a single kill leaves it alive and the test fails.
- Suites: `tests/security tests/ingest/test_ignore.py tests/config/test_process.py` 337 passed
  in parallel, the serial pass 2 passed; the five reviewed files on Python 3.12: 258 passed. The
  slowest unmarked test of the unit took 0.40 s; the tree-kill test is `slow` and the timing
  tests are `serial`.

## Audit of the re-review

| Finding | Outcome |
|---|---|
| U3-F9 | Confirmed (not new). Fix now, FB-U3b: the three forms answer as git does, or are listed as known limits with tests where git's rule is unclear |
| U3-F10 | Confirmed. Fix now, FB-U3b |
| U3-F11 | Spec texts aligned with the code (SEC-093 `config` form, ING-018 matching; CH-076) |
| `monkeypatch.chdir` | Allowed in `testing.md` when restored at teardown (CH-076) |

## Re-review of FB-U3b

| | |
|---|---|
| Fix batch | FB-U3b, commit 4f31ba5; report `docs/plans/reports/m1-p2-fb-u3b.md` |
| Requirements | ING-018 (CH-069, CH-076), ING-015, SEC-093; D-112 |
| Result | U3-F9 and U3-F10 closed; 0 must-fix, 0 should-fix, 1 minor (U3-F12, untested clause); no new defect |

Run on macOS, git 2.54.0, Python 3.13. `uv run pytest tests/ingest/test_ignore.py tests/security`:
342 passed. Mutants ran in a scratch worktree at HEAD (removed afterwards); no probe file was
left under `tests/`.

### Verdicts

| Finding | Verdict | Evidence |
|---|---|---|
| U3-F9 (`***` segments, empty segments) | Fixed | Differential against real git, my own script: 9,000 random rule sets (one or two lines over 27 atoms: `*`, `**`, `***`, `****`, `?`, `/`, `//`, `\/`, classes, `!`, `/**`, `**/`, escaped stars and spaces; 19 paths, 5 directories; `check-ignore --stdin` against `IgnoreStack.ignored`), 3 seeds: 0 disagreements. Case-variant paths left out because git on macOS folds case by default (core.ignorecase), which this probe does not set |
| U3-F10 (a) cwd gone | Fixed | `os.getcwd()` failure leaves `cwd = None`; relative entries are still skipped before `abspath`. Mutant `except ZeroDivisionError`: 2 failed (`removed`, `patched`) |
| U3-F10 (b) `X_OK` untested | Fixed | Mutant `X_OK` check replaced by `True`: 1 failed; `isfile` replaced by `exists`: 1 failed (the directory case) |

### Mutants run (each a one-line change to `src/`; both files, 248 passed unmutated)

| Guard | Mutant | Result |
|---|---|---|
| star run is `**` | `return seg == "**"` | 7 failed |
| star run before a quoted `/` | `if segs[-1] == "**":` | 1 failed (`***\/b`) |
| star run in the collapse | `if seg == "**":` | 6 failed |
| empty segment matches nothing | empty segments filtered out again | 9 failed |
| leading `/` strip | strip removed | 19 failed |
| trailing `/` strip | strip removed | 10 failed |
| cwd guard | `except ZeroDivisionError` | 2 failed |
| `git_available` catches `OSError` | `except ValueError` only | 2 failed |
| `git_available` does not swallow a defect | `except Exception` | 2 failed (the `RuntimeError` branch) |
| `git_available` catches `ValueError` | `except OSError` only | **248 passed** (see U3-F12) |
| execute bit, `isfile` | as above | 1 failed each |

### Matcher against git on the earlier rounds' cases

The 147 documentation and stack rows, the fold rows, the escaped-slash rows, the unclosed `[` rows
and the linear-cost tests all pass unchanged. The random differential above includes `\/` in
every position, `!` rules, trailing and leading `/`, `/**` and `**/`: 0 disagreements. The known
limit `a[x/]b` is still stated in the module docstring and pinned by a test whose git half is
checked against the installed git. No loop was added (`_is_dstar` is one `fullmatch` per segment at
parse time), so the cost bound of U3-F1 stands.

### `git_available()` catching `OSError` and `ValueError`

Sound. "Never raises" in the finding was a requirement on the call for a missing or unusable git;
`.claude/rules/python.md` says an unknown error is not swallowed, and the fix reads both as: an
operating-system error from the search is "git cannot be used"; a `RuntimeError` or `TypeError`
is a defect and propagates (tested). What can come out of the PATH search in practice:
`os.getcwd()` raises `OSError` (`FileNotFoundError`, `PermissionError` when a parent is not
searchable), now handled inside `find_git`. `os.path.isfile` swallows `OSError` and `ValueError`
itself; `os.access` is reached only after `isfile` is true; `abspath` and `normcase` do not raise on
a string path. `os.environ` cannot hold an embedded NUL, so the `ValueError` the report names
("a NUL in a path entry") is not reachable from the environment on POSIX, and on Windows `ntpath.abspath`
falls back on both classes. No other class (`RuntimeError`, `UnicodeError` outside `ValueError`,
`MemoryError`) can realistically come from the search. The `ValueError` clause is therefore dead
defence, harmless.

### U3-F12: the `ValueError` clause of `git_available` has no test

| Field | Content |
|---|---|
| ID | U3-F12 |
| Severity | minor |
| Status | confirmed (mutant) |
| Requirement | SEC-093, D-112 (every guard has a test that fails without it) |
| Where | `src/retrellysrag/security/gitcmd.py` (`git_available`, `except (OSError, ValueError)`); `tests/security/test_gitcmd.py::test_git_available_is_false_when_the_search_cannot_run__SEC_093` (parametrised with `OSError` and `PermissionError` only) |
| Scenario | The clause is written and documented as part of the boundary ("`ValueError` ... `False`"), and the report's table lists it, but no item raises a `ValueError` |
| Evidence | Mutant `except OSError:` only: 248 passed. Not a must-fix: the clause is unreachable from the real search (above), so it guards nothing today |
| Suggested fix | Add `ValueError("embedded null byte")` to the parametrised errors (one line), or drop `ValueError` from the clause and the report's boundary table |

### Checked and found sound

- `_compile_rule`: one leading and one trailing empty segment stripped, any other empty segment
  drops the rule (not an `invalid` line, later lines still apply); `/`, `//`, `x/` and `/x` still
  right; `anchored` is computed from the line, not the stripped segments, as before.
- `_is_dstar` before a quoted `/` and in the collapse; `***` alone is `**` as a last segment (needs
  one segment or more), as git does.
- The git-agreement test is `slow`, skips without git, isolates the user's config
  (`GIT_CONFIG_GLOBAL`, `GIT_CONFIG_NOSYSTEM`), and its tree uses lower-case names only, so macOS
  and Windows case folding cannot change an answer. The table rows fail on the old matcher
  (report's red run); the matcher rows run without git.
- `test_git_is_found_when_the_working_directory_is_gone`: `monkeypatch.chdir` is restored at
  teardown; the `removed` case asserts the premise (`getcwd` raises) first; the Windows branch
  patches `getcwd`. Windows and the file-mode branch of the executable test are still CI evidence.
- No fixed port, file name outside `tmp_path`, or process-wide state left behind; the slowest new test
  is 0.19 s. Scratch worktree removed; nothing under `tests/` left.

## Audit of the re-review of FB-U3b

U3-F9 and U3-F10 are closed; the unit is closed.

| Finding | Outcome |
|---|---|
| U3-F12 | Fixed directly: the parametrised errors of `test_git_available_is_false_when_the_search_cannot_run__SEC_093` gain `ValueError("embedded null byte")`. Planted fault `except OSError:` alone: 1 failed, 2 passed |
| Windows and POSIX file-mode branches | Read, not run; CI on the C1 push is their evidence |

## CI finding at check-in C1

| Finding | Outcome |
|---|---|
| C1-CI-2: on Windows, git 2.56.1 ignores nothing for `***/b`, where git 2.54 on macOS and Linux reads it as `**/b`, so `test_the_git_agreement_table_holds_for_the_installed_git__ING_018` failed there | The leading-`***/` rows are listed as `GIT_VERSION_DEPENDENT`: the matcher keeps the `**/` reading, which its own test checks without git, and the agreement test no longer holds those rows to the installed git. It now reports every other mismatch at once, with the git version |

Correction to C1-CI-2: the cause was not git's version. On Windows the test's text-mode `subprocess` call wrote the path list with `\r\n`, so git read each path with a trailing `\r` and nothing matched. The `GIT_VERSION_DEPENDENT` exemption is removed; the test sends bytes and writes `.gitignore` as bytes, and every row is again held to the installed git. The same form elsewhere: `tests/support/cli_entry.py` feeds a Python child in text mode, which reads `\r\n` back as `\n`, so it stays.

C1-CI-4: the unmarked whole-tree scan `test_tracked_files_are_publishable__RDM_226` took 2.30 s on a hosted Linux runner (0.63 s locally) as the tree grew, and the STO-112 capacity test took 2.08 s; both are marked `slow` (RDM-224, the testing rules' whole-tree clause).
