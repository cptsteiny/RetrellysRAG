# M1 I1 Task 2: publishable-tree guard, community files and README (RDM-226, RDM-227)

Plan: `docs/plans/2026-12-06-m1-i1-test-ci-foundation.md`, Task 2. Decision: D-111.

## Hand-overs from earlier reviews

None were handed over. Task 1 (commit adf1416) had already landed when this task finished, so
`test_tracked_files_are_publishable__RDM_226` is shown green on the tree after Task 1.

## Files

| File | Change |
|---|---|
| `tests/docs/test_publishable.py` | new: scanner, allow-lists, 38 test cases (4 test functions named in the plan, plus parametrised plants and guard tests) |
| `SECURITY.md`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md` | new |
| `README.md` | work-in-progress notice, `## Roadmap` table, `## Install`; the old "Status" paragraph is replaced by the roadmap; the documentation table keeps its rows and gains two |
| `docs/plans/reports/m1-i1-task-02.md` | this report |

`docs/changes.md` and `docs/research/` were not touched.

## Requirement IDs now covered by passing tests

RDM-226 and RDM-227 (the trace check picks the IDs up from the `__RDM_226` / `__RDM_227` name suffixes).

## Red run (step 1)

Tests and scanner were written first, with no community files and the old README. First run, on
the tree after Task 1 (before I tuned the scanner's placeholder list; findings by path and kind):

    not publishable (path, kind): docs/plans/reports/m1-i1-task-01.md [email]; ... [user-path];
      docs/plans/reports/public-readiness-audit.md [email]; ... [user-path];
      tests/tools/test_trace_check.py [email]
    19 failed, 19 passed

The scan of the tree before Task 1 (a scratch worktree of the commit before Task 1, removed
afterwards) finds the D-111 files, as the plan expects:

    4 findings: removed-file x3 (docs/research/benchmarks/{fed.txt,docdoc.py,b_base.py}),
    email x1 (docs/research/benchmarks/fed.txt)

RDM-227 red (no `SECURITY.md`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, old README):

    FAILED test_community_files_and_readme__RDM_227
    E  assert ['SECURITY.md is missing', ...'README.md has no '## Roadmap' section'] == []
    FAILED test_notice_check_sits_behind_the_named_constant__RDM_227
    FAILED test_a_roadmap_status_change_is_caught__RDM_227
    FAILED test_readme_and_community_checks_find_planted_faults__RDM_227[...]  (16 cases)

The 16 planted-fault cases fail in this state at their own first assertion ("the unplanted
copy has no problem"), which proves the checker sees the old tree as faulty; the real proof
that each planted fault is caught is the mutant table below and the green run.

The scanner's planted-file tests (`..._reports_each_planted_kind`, `..._2_mb_file`, ...) test
code that lives in the same file, so they have no red run on the old tree. Their proof is the
mutants below (each removal of a branch of the scanner fails the named test).

## Planted faults and results

All run in a temporary git repository over `git ls-files`.

| Plant | Result |
|---|---|
| `/Users/<name>/` with a real-looking name | reported `user-path` |
| `/home/<name>/` | reported `user-path` |
| `C:\Users\<name>\` and its JSON-escaped form `C:\\Users\\<name>\\` | reported `user-path` |
| `-Users-<name>-` and `c--Users-<name>-` | reported `user-path` |
| personal address at an invented domain | reported `email` |
| 2 MB file | reported `oversize`; a file of exactly 1,000,000 bytes is not, one byte more is |
| each of the three D-111 paths | reported `removed-file` |
| placeholders (`<name>`, `someone`, `x`, `%USERNAME%`, `$USER`, `runner`, `user` in a dashed path, `/Users/...`), `.../home/<dir>/` inside a URL, noreply, `example.com/.org/.net`, `\n@pytest.mark.skip` | not reported |
| a binary file holding an address | not scanned, size still checked |
| a third-party address | allowed only in its listed file; reported in another |
| README/community plants (15): each of the three files missing; `SECURITY.md` without the link, or with another path; notice words missing; "no release yet" missing; notice moved below the roadmap; a missing, an extra, a reordered and a renamed milestone row; a wrong status; an empty summary; no Roadmap heading | each fails with the expected problem |
| `README_NOTICE_REQUIRED = False` | skips the notice checks only |
| spec status line changed ("Complete" to "Open") | the README rows no longer match and the check fails |

## Guard, test and mutant

Mutants were applied one at a time to a copy of the test module in a scratch directory (not the
tree); each was run until its first failure, shown here.

| Guard or branch | Test | Mutant that fails it |
|---|---|---|
| POSIX path pattern | `..._reports_each_planted_kind[posix_home.txt]` | pattern left out of the scan |
| Windows path pattern | `[windows.txt]` | pattern left out |
| dashed path pattern | `[dashed_double.txt]` | pattern left out |
| email scan | `[email.txt]` | scan off |
| 1 MB limit | `..._2_mb_file`, `..._size_limit_is_one_megabyte` | limit 3 MB; `>=` instead of `>` |
| large-file list | `..._allows_a_listed_large_file` | list ignored |
| removed paths | `..._reports_each_removed_path` | check off |
| placeholder rule | `..._allows_placeholders_and_safe_addresses`, planted kinds | nothing is a placeholder (tree test fails); everything is |
| email domain allow-list | same | `example.com` dropped; noreply domain dropped |
| third-party address tied to its file | `test_third_party_address_is_tied_to_its_file` | allowed in any file |
| binary skip | `..._ignores_binary_content_but_not_its_size` | binary scanned as text |
| findings carry no matched text | `test_a_finding_does_not_carry_the_matched_text` | text appended to the kind |
| `SECURITY.md` link | planted `security without the link`, `security link to another path` | check off; any path accepted |
| notice check and its constant | `notice moved below the roadmap`, `test_notice_check_sits_behind_the_named_constant` | check off; constant ignored |
| "no release yet" | `notice without 'no release yet'` | check off |
| first paragraph only | `notice moved below the roadmap` | whole file read as the paragraph |
| row comparison | `extra milestone row` | comparison off |
| status compared with spec | `extra milestone row` (first failure under `-x`), `test_a_roadmap_status_change_is_caught` | status taken from the expected list; status derived without reading the status line |
| summary not empty | `empty summary` | check off |
| missing files reported | `missing CODE_OF_CONDUCT.md` | check off |

27 mutants, 27 killed.

## Commands and results

    uv run pytest -q -p no:cacheprovider tests/docs                       -> 66 passed, exit 0
    uv run pytest -q -p no:cacheprovider tests/docs tests/tools tests/test_project.py tests/test_milestone_scope.py
                                                                           -> 375 passed, exit 0
    uv run --isolated --python 3.12 pytest -q -p no:cacheprovider tests/docs/test_publishable.py
                                                                           -> 38 passed, exit 0
    uv run ruff check                                                      -> All checks passed, exit 0
    uv run ruff format --check                                             -> 260 files formatted, exit 0
    uv run python tools/doc_check.py decisions                             -> exit 0

I ran my own test directories, not the whole suite (another agent's run was in progress).
`test_tracked_files_are_publishable__RDM_226` is green on the tree after Task 1.

## Deviations and assumptions

1. **Account name in `SECURITY.md`.** The link must work, so it holds the GitHub account name
   in the URL `https://github.com/<account>/RetrellysRAG/security/advisories/new`. D-111 and the
   owner points allow the account name on repository names; the account already appears in the
   committed audit report. The test accepts any account (it matches `github.com/<x>/RetrellysRAG/...`)
   and does not hard-code it. If the public repository's account differs, change the link.
2. **Size limit** is 1,000,000 bytes (the strict reading of "1 MB"); the large-file list is empty.
3. **Placeholder names** (RDM-226 says "the placeholder names the test lists"): `someone`, `user`,
   `username`, `name`, `you`, `me`, `example`, `x`, `runner`, `runneradmin`, plus any name
   starting with `<`, `{`, `$`, `%`, `*`, `[`, `~` or `.`. Each has a comment. `x` and the
   leading `.` were added because Task 1's report and the audit report write `/Users/x/` and
   `/Users/...`.
4. **A decorator is not an address.** `n@pytest.mark.skip` (in Task 1's report, an escaped newline
   with its backslash dropped) and `\n@pytest.mark.skip` (in `tests/tools/test_trace_check.py`)
   read as addresses; domains starting `pytest.mark.` are exempt (`NOT_ADDRESS_DOMAIN_PREFIXES`).
5. **Third-party address.** One entry: the cited paper author's address quoted in
   `docs/plans/reports/public-readiness-audit.md` (the file Task 1's report names). The copy in
   `fed.txt` is gone with the file.
6. **Dashed forms** are checked for `Users` only, as the plan lists them; `-home-<name>-` is not
   scanned (a pattern for it would match `--home-dir-` style flags).
7. **POSIX paths** are matched only when `/Users/` or `/home/` is not preceded by a word
   character, `.` or `-`, so `https://host/home/<dir>/` and `docs/home/x` are not reported.
8. **Email regex** has a lookbehind so a long run of name characters costs linear time; a first
   version without it hung on the 2 MB planted file (quadratic backtracking).
9. The README's "What a user can do" cells are shortened by hand from spec 16. The test checks
   they are non-empty and one line, not their wording. The paragraph on M1's phases is not
   tested (it names the current phase, which changes).
10. `CODE_OF_CONDUCT.md` is Contributor Covenant 2.1 as I recalled its text, with the CC BY 4.0
    attribution; the enforcement section is replaced as the plan says (GitHub "Report content"
    and "Report abuse"). I could not diff it against the upstream file (no network use here), so
    the owner may want to compare it once.
11. The test module is itself a tracked file the scan reads, so its planted names are joined at
    run time and the one third-party address is written as a join; the first green run came
    while the file was still untracked, and the staged run after `git add` is the one reported.

## CH rows proposed

| Files | Change | Why |
|---|---|---|
| `README.md`, `SECURITY.md`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md` | README gains the work-in-progress notice, a roadmap table and an install section; the three community files are added | RDM-226, RDM-227; D-111 |

## Not done

Nothing in the task is open. The history rewrite and commit-author checks belong to Task 4.
