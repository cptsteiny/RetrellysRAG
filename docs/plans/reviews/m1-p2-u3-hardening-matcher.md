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
