# M1 P2 FB-U3b: second fix round for review unit U3 (matcher and git lookup)

| | |
|---|---|
| Batch | FB-U3b, fixes U3-F9 and U3-F10 of `docs/plans/reviews/m1-p2-u3-hardening-matcher.md` ("Re-review FB-U3" and its audit) |
| Requirements | ING-018 (CH-069, CH-076), ING-015, SEC-093 (CH-069, CH-076), D-112 |
| Python | 3.13.18 on macOS, git 2.54.0; the two changed suites also on 3.12 (below). Other agents worked in the tree (Task 9, FB-U2, a reviewer), so only my suites ran |
| Commit | none, as instructed |

## Files changed

| File | Change |
|---|---|
| `src/retrellysrag/ingest/ignore.py` | A segment of only stars, two or more, is `**` (`_is_dstar`, used in the collapse and before a quoted `/`); `_split_segments` keeps empty segments, `_compile_rule` strips one leading and one trailing empty segment and drops the rule when any other is empty; module docstring says both and the known limit stays |
| `src/retrellysrag/security/gitcmd.py` | `find_git` reads `os.getcwd()` under `try/except OSError` (a gone directory matches no entry); `git_available` returns False for `OSError` and `ValueError` from the search |
| `tests/ingest/test_ignore.py` | 172 items (was 147): a 22-row git-agreement table, the empty-segment test, the known-limit pin, and a slow test that checks the table against the installed git |
| `tests/security/test_gitcmd.py` | 78 items (was 73): three new test functions (5 items) |

No spec text changed: SEC-093 and ING-018 already say nothing that these two fixes contradict (CH-076 aligned them), so there is no CH row to propose.

## Invariants, written before the fix and held after it

I wrote this list from the re-review and the code, then fixed against it. Each line names the test that holds it.

**Matcher (`IgnoreRules`, `IgnoreStack`)**

| # | Invariant | Held by |
|---|---|---|
| M-1 | Cost of one rule is at most its items times the path's segments regex calls, however many `**` it holds; the stack repeats it per ancestor (U3-F1). My change adds no loop: `_is_dstar` is one `fullmatch` per segment at parse | `test_matching_is_linear_on_hostile_patterns__ING_018`, `test_matching_cost_grows_with_the_product_of_segments__ING_018` (both pass, serial pass) |
| M-2 | The answers of the table of examples in the gitignore documentation stand (`DOC_ROWS`, `STACK_ROWS`, 147 items) | unchanged tests, all pass |
| M-3 | Git agreement: for the supported forms the matcher answers as `git check-ignore` does on one tree. Runs of three or more stars filling a segment are `**` (`***/b`, `****/b`, `/***/b`, `a/***/b`, `**/***/b`, `***/`, `a/***`), including before a quoted `/` (`***\/b` needs a directory); a run of stars inside a longer segment (`a/***b`, `***b`) is one `*`; a pattern with an empty segment other than one leading or one trailing `/` matches nothing (`x//`, `**//`, `a//b`, `//x`, `x///`, `*//`, `/x//`) and a `!` rule of that form re-includes nothing | `test_runs_of_stars_and_empty_segments_answer_as_git_does__ING_018` (22 rows, no git needed); `test_the_git_agreement_table_holds_for_the_installed_git__ING_018` (the same rows against real git) |
| M-4 | A rule with an empty segment is valid, not an `invalid` line, and does not stop later lines | `test_a_rule_with_an_empty_segment_is_valid_and_matches_nothing__ING_018` |
| M-5 | The leading `/` anchors, the trailing `/` makes a directory-only rule; both still work after empty segments are kept | `DOC_ROWS` ("separator at the beginning anchors", "...at the end: directories only"), and the table rows `/***/b`, `***/` |
| M-6 | Fold equivalence (U3-F7): a rule file's folder and its patterns fold alike under `fold` | `test_rule_folder_and_patterns_fold_alike__ING_018__ING_019` (9 items), `test_rule_folder_folds_like_the_review_cases__ING_018__ING_019`; unchanged, pass |
| M-7 | An unclosed `[` matches nothing; a trailing backslash is `invalid` and listed; escaped `/` forms (`\/` inner, leading, trailing, `**\/`) as in git | `DOC_ROWS` escaped-slash and unclosed rows, `test_invalid_lines_are_dropped_and_listed__ING_018`; unchanged, pass |
| M-8 | Known limit: a class holding `/` (`a[x/]b`) is cut at the `/` before its class is read, so the matcher ignores nothing where git ignores `axb`. Stated in the module docstring | `test_a_class_holding_a_slash_is_a_known_limit__ING_018` pins the matcher's answer; the git test pins git's answer (`["axb"]`), so the limit is a recorded difference, not a silent one |
| M-9 | Parent rule and stack order (a file under an ignored directory is never re-included; deeper file overrides shallower) | the `STACK_ROWS` and the four stack tests, unchanged, pass |

**`find_git` and `git_available`**

| # | Invariant | Held by |
|---|---|---|
| G-1 | `git` is named by an absolute path found in the absolute `PATH` entries; empty, `.` and relative entries and an entry equal to the working directory are never searched (U3-F8) | `test_git_is_resolved_from_absolute_path_entries_only__SEC_093`, `test_git_in_the_working_directory_is_not_run__SEC_093` (unchanged, pass) |
| G-2 | `argv[0]` is never the bare word `git` (U3-F8) | `test_each_fixed_argument_is_required__SEC_093` (`argv[0] == str(fake_git)`), unchanged, passes |
| G-3 | An entry whose `git` cannot run is skipped for a later one that can: a directory of that name (every system), a file without the execute bit (POSIX; Windows has no such bit and takes `git.exe` only) | `test_a_git_that_cannot_run_is_skipped__SEC_093` |
| G-4 | A working directory that is gone does not stop the search: `git_available()` is `True` with `git` on `PATH`, `build_git_call` works, relative entries are still skipped, and with only relative entries the answer is `False` | `test_git_is_found_when_the_working_directory_is_gone__SEC_093[removed]` (POSIX: the directory is really removed; Windows: `getcwd` patched), `[patched]` (every system) |
| G-5 | `git_available` is a boolean: `OSError` (and so `PermissionError`) and `ValueError` from the search give `False`; an error of any other class is a defect and propagates | `test_git_available_is_false_when_the_search_cannot_run__SEC_093[error0, error1]` (the `RuntimeError` branch in the same items) |
| G-6 | `build_git_call` still raises `ValueError` for a refused command before it looks for git, and `FileNotFoundError` when git is missing | `test_git_is_resolved_from_absolute_path_entries_only__SEC_093` (unchanged) |
| G-7 | Git itself is not run by `git_available` (it only searches) | by construction; no test needed |

## Boundary: which error means what

`git_available` is the boundary the callers use to choose between git and the in-house matcher (ING-015).

| Error from the search | Class | Result |
|---|---|---|
| `OSError`, `PermissionError` (cannot read the environment's directories, cannot get the working directory) | git cannot be used | `False` (the caller falls back with `ING_GIT_UNAVAILABLE`) |
| `ValueError` (for example an embedded NUL in a path entry) | git cannot be used | `False` |
| Anything else (`RuntimeError`, `TypeError`, ...) | a defect | propagates |
| `getcwd` failing inside `find_git` | not an error at all: no entry can equal a directory that does not exist | skip only the cwd comparison |

`build_git_call` and `run_git` are unchanged in what they raise: `FileNotFoundError` when `find_git` finds nothing, `ValueError` for a refused command. Callers of `find_git`: `build_git_call`, `git_available` (only). Callers of `git_available`: the tests above and, later, Task 14.

## Red run (step 1)

Tests first, run against the code before the change (a scratch worktree at HEAD with the new test files copied in):

```
FAILED test_runs_of_stars_and_empty_segments_answer_as_git_does__ING_018[***/b is **/b]
        assert ['a/b', 'x/b'] == ['a/b', 'a/x/...', 'b', 'x/b']
FAILED ...[****/b is **/b]  [/***/b is /**/b]  [a/***/b is a/**/b]  [**/***/b]
FAILED ...[a rule ***/b re-includes]  assert ['a/x/b', 'a/x/y/b', 'b'] == []
FAILED ...[***\\/b needs a directory]
FAILED ...[x// matches nothing]  assert ['a/x', 'a/x/...', 'x/b', ...] == []
FAILED ...[**// matches nothing]  [a//b matches nothing]  [//x matches nothing]
FAILED ...[x/// matches nothing]  [*// matches nothing]  [/x// matches nothing]
FAILED ...[!x// re-includes nothing]
FAILED test_a_rule_with_an_empty_segment_is_valid_and_matches_nothing__ING_018
        assert rules.match("x", is_dir=True) is None -> True
FAILED test_git_is_found_when_the_working_directory_is_gone__SEC_093[removed]  FileNotFoundError: [Errno 2]
FAILED test_git_is_found_when_the_working_directory_is_gone__SEC_093[patched]  FileNotFoundError
FAILED test_git_available_is_false_when_the_search_cannot_run__SEC_093[error0]  OSError: [Errno 5]
FAILED test_git_available_is_false_when_the_search_cannot_run__SEC_093[error1]  PermissionError: [Errno 13]
20 failed, 228 passed, 2 deselected
```

These are behaviour failures (assertions on answers), not `TypeError` or `AttributeError`. Passing on the old code, by design: `***\/b`'s sibling rows (`**\/b`, `***b`, `a/***b`, `***`, `a/***`, `***/`), the known-limit pin, the git-agreement test (it checks the table against real git, so it stays green on any matcher), and `test_a_git_that_cannot_run_is_skipped__SEC_093`, which fails only without the execute-bit check (U3-F10 part b; it was already present, the review's gap was the missing test, see the mutants below).

The table's expected answers were recorded from git 2.54.0, not guessed: the first pass was a probe script of 17 patterns, then each row was fixed by `git check-ignore --stdin` on one tree.

## Planted faults (scratch worktree `fbu3b-wt-a` at HEAD, current `src/` and tests copied in, `pwd` checked in the script before each mutation, removed afterwards)

Command for each: `python -m pytest -n 0 -p no:cacheprovider tests/ingest/test_ignore.py tests/security/test_gitcmd.py -q`, with the worktree's `src` on `PYTHONPATH`, 60 s to 600 s limit. The unmutated tree: 248 passed, 2 deselected (the two `serial` tests).

| Guard or branch | Planted fault (one change to `src/`) | Result |
|---|---|---|
| `_is_dstar`: a run of stars is `**` | `return seg == "**"` | **7 failed** |
| `_is_dstar` before a quoted `/` | `if segs[-1] == "**":` in `_split_segments` | **1 failed** (`***\/b needs a directory`) |
| `_is_dstar` in the collapse | the collapse tests `seg == "**"` only | **6 failed** |
| empty segment matches nothing | empty segments dropped again | **9 failed** |
| `find_git` survives a gone cwd | the `except OSError` replaced by `except ZeroDivisionError` | **2 failed** (`removed`, `patched`) |
| execute-bit check (U3-F10 b) | `(windows or os.access(candidate, os.X_OK))` replaced by `True` | **1 failed** (`test_a_git_that_cannot_run_is_skipped__SEC_093`) |
| `isfile` (a directory named `git`) | `os.path.isfile` replaced by `os.path.exists` | **1 failed** (the same test, `directory` case) |
| `git_available` returns False on an OS error | `except (OSError, ValueError)` replaced by `except ZeroDivisionError` | **2 failed** |
| `git_available` does not swallow a defect | `except Exception` | **2 failed** (the `RuntimeError` branch of both items) |
| git-agreement table is real git's | the `x//` row's expected answer changed to `["x"]` | the git test fails (`AssertionError: x// matches nothing`), and the matcher row fails too |

The leading/trailing `/` strip and the Windows branch of the new G-3 test (the `git.exe` directory case runs on every system; only the file-mode case is POSIX) were not given a separate mutant: the strip is exercised by 20 existing rows that fail with the `M2` mutant, and the Windows part is read, not run, like the earlier Windows tests (still owed by CI).

Without git on `PATH` (checked by running with `PATH` emptied): the 22-row table and the empty-segment test run and pass; the git comparison skips with reason "git is not on PATH". So the table runs on every machine and is checked against git where git exists.

## Differential run against real git

Probe scripts in the session scratch directory (not committed): 8,500 random patterns over the atoms `a b x y * ** *** ? / // \/ [ab] [!a] ! a* *b` (one to six atoms), on a tree of 10 files and 4 directories, `git check-ignore --stdin` against `IgnoreStack.ignored`: **0 disagreements** in 3 seeds (2,500, 3,000, 3,000). Before the fix the same form of probe disagreed on `***/b`, `x//`, `**//` and every variation. Limits of this probe: patterns holding `[` without `]` were skipped, no case folding, ASCII only.

## Commands run and results

| Command | Result |
|---|---|
| `uv run pytest -n 0 tests/ingest/test_ignore.py tests/security/test_gitcmd.py -q` | 248 passed, 2 deselected |
| `uv run pytest --suite pipeline` | 472 passed |
| `uv run pytest --suite config --suite interfaces` | 433 passed (the `config` suite holds the CFG-050 environment-read scan; my change reads no environment variable) |
| `uv run pytest --serial` | 8 passed (this includes the two serial matcher timing tests) |
| `uv run pytest tests/security tests/ingest/test_ignore.py` (3.13) | 342 passed |
| `uv run --isolated --python 3.12 pytest tests/security tests/ingest/test_ignore.py` | 342 passed |
| `uv run pytest tests/docs/test_publishable.py -n 0` | 167 passed |
| `uv run ruff check` and `uv run ruff format --check` on the four files | all checks passed, 4 files already formatted |

Not run: the full parallel `uv run pytest` over the whole tree (other agents have uncommitted work in `config/`, `model/` and supply-chain files, so a whole-tree failure would not be mine to read; the coordinator runs it once per wave). The slowest new test took 0.19 s (`test_the_git_agreement_table_holds_for_the_installed_git__ING_018`, marked `slow` because it starts git); the others are below the five slowest listed by `--durations=5` (the next is 0.14 s) and unmarked. Windows, and the file-mode part of G-3, are CI evidence still to come.

## Other callers and paths

- `_split_segments` is called only by `_compile_rule`. `_compile_rule` is called only by `IgnoreRules.parse`. Anything that parses a `.gitignore`, `.retrellysignore` or the default excludes goes through it; `DEFAULT_EXCLUDES` has no empty segment or star run, and `test_default_excludes_are_ing_017s_list__ING_017` passes.
- Does the fix move the failure? Two behaviour changes are visible to users: a `.gitignore` line with `//` inside no longer ignores the text before it (it matched, wrongly, before), and `***/x` now ignores at every depth (it was anchored one level deep). Both agree with git. A line git would reject (a trailing backslash) still goes to `invalid`; an empty-segment line does not (git accepts it), as M-4 states.
- A `**` run inside the repository's own `.gitignore` is still read by git itself when git is present; the matcher only stands in when git is absent or for `.retrellysignore`, so the difference was one of an indexed or skipped file, not a security matter.

## Deviations and assumptions

1. **Invariants written in this report after the code was drafted.** The session was cut off after I had written the tests and the first draft of the `ignore.py` change; the list above was written from the re-review and the code, then each line was checked against a test and a planted fault. The tests were red before the code in the worktree run quoted above.
2. **U3-F10's `X_OK` guard was already in the tree** and has now its test (`test_a_git_that_cannot_run_is_skipped__SEC_093`); the code change of U3-F10 is only the cwd guard and `git_available`.
3. **`git_available` catches `OSError` and `ValueError`, not `Exception`.** The review asked for "returns False (never raises) when the working directory is gone or `find_git` cannot run". Read with `.claude/rules/python.md` ("an unknown error is not swallowed"), I take "cannot run" as an operating-system error from the lookup. A coordinator who wants every exception turned into `False` changes one clause, and the `RuntimeError` assertion in `test_git_available_is_false_when_the_search_cannot_run__SEC_093` fails on purpose to say so.
4. **`a[x/]b` stays a known limit**, with the matcher's answer and git's answer each pinned by a test.
5. **A segment of two or more stars is `**`, also before a quoted `/`** (`***\/b`). Verified with git (the row `***\/b needs a directory`). A segment `***` with a trailing slash (`***/`) was already right.
6. **The new test of the working directory uses `monkeypatch.chdir`** (allowed by CH-076); in the `removed` case it removes the directory under the process on POSIX, and `monkeypatch` restores the directory at teardown because the old one is `tmp_path`'s parent, which exists. On Windows the `removed` case patches `os.getcwd` instead, since Windows cannot remove a directory in use.
7. **The git-agreement test sets `GIT_CONFIG_GLOBAL` to the null device and `GIT_CONFIG_NOSYSTEM=1`** in its own environment so a user's excludes file cannot change the answers; it uses `subprocess.run` of `git` directly, as `_setup_git` does in `tests/security/test_gitcmd.py` (a test's own set-up, not a plugin call; the MST-020 scan passes, in the `config` suite).

## CH rows proposed

None: no plan, spec or kickoff text changed.

## Not completed

Nothing from the brief. Open for CI: the Windows branches of the new tests (the `git.exe` directory case and the patched `getcwd` case) were read, not run.
