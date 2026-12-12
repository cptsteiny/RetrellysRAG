# M1 P2 Task 11: gitignore-style matcher

Plan: `docs/plans/2026-12-10-m1-p2-ingestion.md`, Task 11. Requirements: ING-018 (with
ING-017's default list and ING-019's NFC and case rule). Suite: `pipeline`.

## Handed-over items

None from earlier reviews.

## Files

| File | Change |
|---|---|
| `src/retrellysrag/ingest/ignore.py` | new: `IgnoreRules`, `IgnoreStack`, `DEFAULT_EXCLUDES`, `CaseRule` |
| `tests/ingest/test_ignore.py` | new: 122 collected tests (94 table rows and 17 stack rows as parametrized cases, 11 other tests) |

No other file touched (`src/retrellysrag/ingest/__init__.py` does not export the module; Task 14 imports it by path).

## Interface (and additions to the plan's)

```
IgnoreRules.parse(text, *, base="", case_rule="exact") -> IgnoreRules
IgnoreRules.match(rel_path, *, is_dir) -> bool | None      # one path, no parent check
IgnoreRules.invalid: tuple[str, ...]                        # addition
IgnoreStack().push(rules) -> IgnoreStack
IgnoreStack.ignored(rel_path, *, is_dir) -> bool            # parents walked
DEFAULT_EXCLUDES: tuple[str, ...]                           # ING-017, same order
CaseRule = Literal["fold", "exact"]
```

Interface additions, both keyword arguments or attributes with defaults:

1. `case_rule: CaseRule = "exact"` on `parse` is how the root's case rule (ING-019) reaches the
   matcher. Task 12's `CaseRule` is the same literal type; `ignore.py` defines its own so it
   imports nothing from `roots.py` (Task 12 runs beside it). Any other value raises `ValueError`.
2. `IgnoreRules.invalid`: the lines git rejects (a trailing backslash), dropped from the rules.
   Task 12 can use it for `ING_SOURCE_INVALID` ("bad pattern", spec 03 section on `ingest`); this
   task does not decide that.
3. `IgnoreStack()` is built empty and grown with `push` (a frozen dataclass; `push` returns a new stack).

`match` answers for exactly one path (the last matching rule: `True`, `False` for a `!` rule,
`None` for none or a path not below the file's `base`). Parents are consulted only by
`IgnoreStack.ignored`, which is what discovery uses: a path is ignored when any parent
directory is ignored by the stack, so `build/` then `!build/keep.txt` keeps `build/keep.txt`
ignored (ING-018). A rule file does not govern its own folder's name (`base` itself gives
`None`), only what is below it.

## Design notes

- Stdlib `re` only; each rule compiled once at `parse`. No nested quantifiers: a run of `*`
  is one `[^/]*`; each `*` followed by a fixed piece is an atomic group `(?>[^/]*?piece)`
  (the construction of `fnmatch.translate`; atomic groups need Python 3.11, the project
  floor is 3.12); `**/` is `(?:[^/]+/)*` (items separated by a literal slash); a run of `**`
  segments collapses to one. A match is O(path length x pieces).
- Segments are split at unescaped `/`; `\` quotes any character; classes support ranges, `!`
  and `^` negation, a leading literal `]`, backslash escapes and POSIX `[:alpha:]` forms;
  an unterminated `[` is literal; a backwards range matches nothing; a class never matches `/`.
- Anchoring: a `/` at the beginning or middle anchors (trailing one only means directories).
- Lines: BOM at the start and a trailing `\r` are tolerated; trailing spaces are stripped
  unless quoted by an odd number of backslashes.
- NFC: patterns, paths and `base` are normalized to NFC before matching.

## Deviations and assumptions

| # | Point | Reading |
|---|---|---|
| 1 | `fold` uses `re.IGNORECASE` (Unicode simple case folding), not `str.casefold` | ING-019 and D-077 use `casefold` for identity (ING-011). For matching, full folding would turn `?` and ranges against `ß`/`ss` into a length mismatch; simple folding keeps one character per character, the way a case-insensitive file system treats names (`ß` and `ss` are different names on NTFS and APFS). The plan's test requirement (`*.MD` matches `readme.md` under `fold`, not under `exact`) holds. Assumption; state it to the reviewer. |
| 2 | `case_rule` default `"exact"` | The plan leaves the default to me; `exact` is the more conservative (never ignores a file the user did not name). Task 14 passes the root's rule explicitly. |
| 3 | `base` is compared with `lower()` under `fold`, exact otherwise | Same reason as 1. |
| 4 | `DEFAULT_EXCLUDES` is the list as pattern text (with the trailing `/`) | Interface section: `tuple[str, ...]`; discovery parses it with `IgnoreRules.parse("\n".join(...))`. "An explicit `file` root overrides them" is discovery's, not this task's. |
| 5 | Task 11 cites ING-018 only; the default-list test names ING-017 | The test checks ING-017's list and that each default matches what it should (including that `.git/` does not match a file named `.git`). |
| 6 | Invalid lines never raise | git ignores them; the caller reads `invalid`. |

Known limits are in the module docstring (a class containing `/`, the backwards range, lines
`!` and `/` alone).

## Gitignore documentation table

`test_gitignore_documentation_examples__ING_018` has 94 rows, each named by the sentence of
git-scm.com/docs/gitignore it comes from (fetched in this session), checking `IgnoreRules.match`
(`True`, `False` or `None`); `test_gitignore_documentation_examples_through_the_stack__ING_018`
has 17 rows for the EXAMPLES that need several files or the parent rule.

| Documentation source | Patterns | Rows |
|---|---|---|
| Blank line, comment, `\#` | `\n`, `# a comment`, `\#hash` | 5 |
| Trailing spaces, `\ ` | `foo  `, `foo\ `, `a b` | 5 |
| `!` and `\!` | `*.html` / `!foo.html`, `\!important!.txt` | 4 |
| Leading and middle `/`, no `/` | `/hello.*`, `hello.*`, `doc/frotz` | 8 |
| Trailing `/` | `doc/frotz/` ("not a/doc/frotz"), `frotz/` | 5 |
| `*`, `?`, `[a-zA-Z]`, `[!..]`, `\*`, trailing `\` | `a*c`, `?.txt`, `a?b`, `[a-zA-Z]1`, `[!a-c]x`, `[]]x`, `f[[:digit:]]`, `a[b`, `\*x`, `foo\` | 21 |
| `**/foo`, `**/foo/bar`, `abc/**`, `a/**/b`, other `**` | as named | 24 |
| EXAMPLES: `hello.*`, `/hello.*`, `foo/`, `doc/frotz` vs `/doc/frotz`, `foo/*`, `*.[oa]`, `*.html`/`!foo.html`, `/*` | as named | 22 |
| EXAMPLES through the stack: `*.[oa]` + `Documentation/.gitignore`, `vmlinux*` + `!/vmlinux*`, `/*` `!/foo` `/foo/*` `!/foo/bar`, `foo/*`'s subdirectory, `foo/` | as named | 17 |

## Red run (before any code)

`tests/ingest/test_ignore.py` written first; the module did not exist:

```
ERROR tests/ingest/test_ignore.py
E   ModuleNotFoundError: No module named 'retrellysrag.ingest.ignore'
!!!!!!!!!!!!!!!!!!!! Interrupted: 1 error during collection !!!!!!!!!!!!!!!!!!!!
```

This is a new-module red (an import error), so by `.claude/rules/testing.md` it shows the API
is new, not that the behaviour was missing. The behaviour red is the mutant table below: every
guard's removal fails a named test.

## Guards, tests and mutants

Run in a scratch worktree at the commit of the time, with the new `ignore.py` and
`test_ignore.py` copied in; each mutant is one replacement in `ignore.py`, run by a script
(in the session scratch directory, not committed) with `uv run pytest tests/ingest/test_ignore.py
-n 0 -q -x`, once with `--serial` (for the one `serial` test) and once without. A control
run (no change) passed both. Then `git worktree remove --force`.

| Guard or branch | Test that fails without it | Mutant | Result |
|---|---|---|---|
| Parent exclusion: a file under an excluded directory is never re-included | `test_parent_excluded_file_never_reincluded__ING_018` and 5 more | the ancestor loop in `IgnoreStack.ignored` removed | killed, 6 failed |
| Atomic star groups (linear) | `test_matching_is_linear_on_hostile_patterns__ING_018` | `(?>` replaced by `(?:` | killed by the 0.5 s bound, the mutant took 4.5 s |
| Collapse of `**` runs (linear) | same test | the collapse condition replaced by `False` | killed, mutant took 2.7 s |
| NFC of patterns and paths | `test_patterns_match_after_nfc_and_case_rule__ING_018__ING_019` | `_nfc` returns its input | killed |
| `fold` ignores case | same | `flags = 0` | killed |
| `exact` keeps case | same | `flags = re.IGNORECASE` always | killed |
| Deeper file overrides shallower | `test_stack_applies_last_match_from_root_down__ING_018` and one stack row | layers iterated root first | killed, 2 failed |
| Last rule of a file wins | doc rows `*.html`/`!foo.html` and one more | rules iterated first first | killed, 2 failed |
| Trailing `/` matches directories only | doc rows (`foo/`, `doc/frotz/`) and two more | `dir_only` check removed | killed, 4 failed |
| `base` limits a rule file to its folder | `test_a_rule_file_does_not_govern_its_own_folder_name__ING_018` and 4 more | `_relative` returns the path whole | killed, 5 failed |
| `/` in the pattern anchors | 11 doc rows | `anchored = False` | killed |
| No `/`: any depth | 12 doc rows | `anchored = True` | killed |
| Trailing spaces stripped, `\ ` kept | doc rows | strip removed | killed, 2 failed |
| `*` does not cross `/` | doc rows | last group uses `.*` | killed, 8 failed |
| `?` does not cross `/` | doc rows | `?` is `.` | killed, 8 failed |
| `/**/` matches zero directories | `a/**/b` rows | `(?:[^/]+/)+` | killed, 3 failed |
| Trailing `/**` crosses slashes | `abc/**` rows | `[^/]+` for the last `**` | killed |
| `!` negation | doc rows | `negated` never set | killed, 11 failed |
| A class never matches `/` | doc rows | lookahead removed (positive) / `/` removed (negated) | killed, 1 failed each |
| A trailing backslash never matches | doc rows and `test_invalid_lines_are_dropped_and_listed__ING_018` | accepted as `x` | killed |
| Comment lines | `test_crlf_bom_and_unreadable_lines__ING_018` | `#` check removed | killed |
| BOM stripped | same test (first line `﻿*.tmp`) | `removeprefix` replaced by identity | killed (first attempt with `﻿# c` survived; the test now starts with the pattern) |
| `\r` stripped | same test | `removesuffix("\r")` removed | killed |
| `.env.*` in the default list | `test_default_excludes_are_ing_017s_list__ING_017` | entry removed | killed |

One mutant survived and is equivalent: `.+` to `.*` for a trailing `/**`, which only
changes the answer for a path that ends in `/`, a form no caller produces.

## Test and lint commands

| Command | Result |
|---|---|
| `uv run pytest tests/ingest/test_ignore.py -n 0 -q` | 121 passed, 1 deselected (the `serial` test) |
| `uv run pytest tests/ingest/test_ignore.py -n 0 --serial -q` | 1 passed |
| `uv run pytest tests/ingest -n 0 -q` | 167 passed, 1 deselected |
| `uv run pytest --suite pipeline -q` | 244 passed, 1 error: `tests/security/test_subproc.py` imports `retrellysrag.security.subproc`, which Task 4 (running beside me) had not finished; not my file, not touched. Run before Task 4 ended |
| `uv run pytest tests/docs/test_publishable.py -n 0 -q` | 167 passed |
| `uv run ruff check` and `uv run ruff format` on my two files | passed, formatted |

Python 3.13 throughout. The full parallel run, `--serial` on the whole tree and the 3.12 run
are left to the coordinator (other agents work in the tree). No test of this file starts a
process; the hostile-pattern test is `serial` (a 0.5 s wall-clock bound) and runs in about
0.03 s; every other test takes under 5 ms.

## CH rows

None: no plan, spec or kickoff text changed.

## Not completed

Nothing in the task. Left for later tasks by design: discovery's use of the matcher
(Task 14), the root's case rule and `include`/`exclude` validation (Task 12), and an export
of `ignore` from `ingest/__init__.py` (not asked).
