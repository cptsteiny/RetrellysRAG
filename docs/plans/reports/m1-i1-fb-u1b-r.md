# M1 I1 fix batch FB-U1b-R (deferred findings FB-U1b-R1 to R4)

Task identifier: the four deferred findings of the re-review of FB-U1b in
`docs/plans/reviews/m1-i1-u1-publication-readiness.md` (section "Re-review of FB-U1b"),
requirement RDM-226 (kickoff deferral row: "a planted file of each form is reported by
`tests/docs/test_publishable.py`"). Only `tests/docs/test_publishable.py` changed in the tree;
this report is the other file. No CH row is proposed: no plan, spec or kickoff text changed.

This is the third round on the scanner, so the work follows the written invariant (cases a to g
of `docs/plans/reports/m1-i1-fb-u1b.md`) and each rule change is listed against the cases an
earlier round broke.

## The invariant, and the cases earlier rounds broke

| Case | Statement | Plant or allowed-text line (all in `tests/docs/test_publishable.py`) | Broken before |
|---|---|---|---|
| a | `/Users/<n>`, `/home/<n>` after any segment, any case | `posix_users`, `posix_home`, `wsl`, `gitbash`, `firmlink`, `silverblue`, `file_url`, `https_url`, `posix_lower`, `posix_upper_home` | U1-F1 |
| b | `<drive>:\Users\<n>`, drive-less, 1 to 4 backslashes, `C:/Users/<n>` | `windows*`, `windows_no_drive*`, `windows_three`, `windows_json4`, `windows_forward` | FB-U1-R3 |
| c | `-Users-<n>`, `--Users-<n>`, `-home-<n>`, ending at any non-name character, any case | `dashed_*` | U1-F3, FB-U1-R3 |
| c, ordinary words stay unreported | `bar-Users-guide`, `my-home-page`, `--home-dir`, `--Home-dir`, `power-users-group`, `Bar-USERS-guide`, `set-home-dir` | `test_publishable_scan_allows_placeholders_and_safe_addresses__RDM_226` | FB-U1 (first rule reported `bar-Users-guide`); `--home-dir` is the lookbehind this round must keep |
| d | session folders `/tmp/claude-<uid>`, `Temp/claude/<hex>`, escaped, any case | `harness_*` | U1-N2, FB-U1-R3 |
| e | placeholders are whole names; an allow entry hides only its exact text | `prefix_*`, `dashed_prefix_x`, `test_an_allow_entry_*`, `test_placeholder_names_*` | FB-U1-R2 |
| f | every earlier plant and test stays | unchanged; all 129 earlier tests pass | all |
| g | the real tree passes | `test_tracked_files_are_publishable__RDM_226` | FB-U1-R1 |

## Red run (step 1)

New plants and tests were added first, with the scanner as committed (`timeout 600 uv run pytest
tests/docs/test_publishable.py -q -p no:randomly -n 0`): exit 1, 25 failed, 142 passed. Each
planted-kind failure is `assert [] == [('<plant>', '<kind>')]` ("Right contains one more item").

| Failing test | Finding |
|---|---|
| `planted_kind[dashed_wsl_mnt, dashed_wsl_mnt_end, dashed_gitbash, dashed_firmlink, dashed_volumes, dashed_silverblue, dashed_silverblue_end, dashed_wsl_dollar, dashed_wsl_localhost, dashed_wsl_end, dashed_prefix_upper, dashed_prefix_name_prefix_x]` | R1 |
| `planted_kind[harness_end, harness_space, harness_backtick]`; `hides_only_its_exact_text[... claude-0 at a space]`, `[... claude-0]` | R2 |
| `planted_kind[pct_users, pct_home_lower, pct_windows, pct_file_url, pct_harness, pct_email, pct_email_github]` | R3 |
| `test_the_known_limits_are_named_in_the_module_docstring__RDM_226`: `the module docstring does not name the limit: tilde-user form` | R3 |

Plants that passed at the red run and why they are kept: `wsl_unc` (the slash form of the UNC
path; a case-a plant), `harness_one_digit` and the exact-text case `claude-1/ is not` (they
fail only on the mutant `\d{2,}`, below), `dashed_home_upper` (R4: fails only without `re.I`),
and the new allowed-text lines (they fail only on the mutants below). Each is shown red on its
mutant.

## Findings

### R1: dashed folder behind another prefix

The folder name is the working directory with each non-alphanumeric character written as a dash,
so each slash prefix `_HOME_PATH` reports has a dashed twin. New pattern `_DASHED_PREFIXED`
(case-blind), three alternatives:

1. `-<mnt->?<drive>-Users-<n>` (WSL `/mnt/c/Users`, Git Bash `/c/Users`) and `-var-home-<n>`
   (Silverblue). Lookbehind: not a letter, digit or dash before the first `-`.
2. `-<System->?Volumes-<volume>-Users-<n>`: the firmlink `/System/Volumes/Data/Users` and an
   external volume (`/Volumes/<volume>/Users`, which the slash rule already reports and Claude
   Code names the same way). The volume part is 1 to 64 name characters. Lookbehind: not a
   letter or digit.
3. `--wsl--<distro>-home-<n>` (from `\\wsl$\<distro>\home\`) and
   `--wsl-localhost-<distro>-home-<n>` (from `\\wsl.localhost\<distro>\home\`; a distro with a
   dot or dash, such as Ubuntu 22.04, keeps its characters as dashes, planted). Distro 1 to 64
   name characters. Lookbehind: not a letter or digit.

Prefixes are listed on purpose; the module docstring says why "any prefix" is not a rule
(`--set-home-dir` and other flags would be reported). The bounded parts keep the scan linear.

| Invariant case kept | Line that shows it |
|---|---|
| `bar-Users-guide`, `--home-dir`, `my-home-page` (unchanged rules) | the allowed-text test, unchanged |
| the new prefixes with ordinary words | `my-var-home-page`, `--var-home-dir`, `a-mnt-c-Users-guide`, `x-c-Users-guide`, `--wsl-home-page`, `my--wsl--Ubuntu-home-page`, `the-Volumes-Data-Users-guide` |
| placeholders behind the prefixes | `-mnt-c-Users-someone-x`, `-c-Users-<name>-x`, `-System-Volumes-Data-Users-someone`, `-var-home-runner-x`, `-Volumes-Data-Users-x-y`, `--wsl--Ubuntu-home-someone-x`, `--wsl-localhost-Ubuntu-22-04-home-<name>-x` |
| whole-name placeholders | plant `dashed_prefix_name_prefix_x` (`-var-home-` then a name that only begins with `x`) |

The scan's name is read from whichever group matched (`next(g for g in m.groups() if g is not
None)`), since the new pattern has three alternatives.

### R2: session folder at the end of a line

`_HARNESS_PATH` no longer requires a separator after the uid: `/tmp/claude-\d+`. A match now ends
at the last digit, so a test entry for the session folder of uid 0, written with its closing
slash, still covers that folder (the match lies inside it) and does not cover uid 01, uid 0
followed by a space, or uid 0 at the end of the text (the entry needs its slash). New exact-text
cases: uid 1 with a slash, uid 0 plus space, uid 0 at the end. Plants: `harness_end`, `harness_space`, `harness_backtick`,
`harness_one_digit`. Templates `/tmp/claude-<n>`, `/tmp/claude-$UID/` stay allowed (allowed-text
line).

### R3: forms outside the scanner: covered or named

| Form | Decision | Why |
|---|---|---|
| percent-encoded separators `%2FUsers%2F<n>`, `%5C` | covered: `%2F` and `%5C` join `_SEP`; `_PATH_NAME` stops at them; plants `pct_users`, `pct_home_lower`, `pct_windows`, `pct_file_url`, `pct_harness` | one alternative in an existing rule; a `file://` URL in a log is plausible |
| address with `%40` | covered: `_EMAIL` takes `@` or `%40`; `_email_allowed` reads `%40` as `@`; plants `pct_email`, `pct_email_github`, allowed `me%40example.com` | same |
| eight (any five or more) backslashes per separator | known limit, in the docstring | nesting depth is unbounded, so any cap is arbitrary; four covers JSON in JSON; raising the cap multiplies the backtracking on a backslash run |
| `~<n>/` | known limit | only a shell reads it; no document writes it; a rule trips prose such as `~5/10` |
| an "@" in another encoding | known limit | same reason, no evidence of use |
| a dashed folder behind an unlisted prefix | known limit | see R1 |

`test_the_known_limits_are_named_in_the_module_docstring__RDM_226` checks the docstring names
three of these (tilde-user form, five or more backslashes, another prefix), so the limits cannot
be dropped without a failing test.

### R4: surviving mutants

- Plant `dashed_home_upper` (`-HOME-<n>`): kills dropping `re.I` from `_DASHED_HOME`.
- Placeholder-name case: kept case-blind. The names are stand-ins, not accounts (`Someone`,
  `X`, `RUNNER` read as the same stand-ins; macOS and Windows paths are case-blind), and
  Claude Code keeps the path's case so a real name is never upper-cased into one. The allowed-text
  line `/Users/Someone/x C:\Users\X\y /home/RUNNER/z` pins the decision and kills the mutant
  `name in PLACEHOLDER_NAMES`.

## Mutants

Each ran on a copy of the module (`tests/docs/test_zz_mut_tmp.py`, deleted afterwards) with the
real-tree, RDM-227 and listed-text tests deselected, `-x`, 150 s limit. 25 of 25 killed, after
two surviving mutants were fixed by changing the module or a line.

| Rule change | Mutant | First failing test |
|---|---|---|
| R1 alt 1, drive form | alternative dropped | `planted_kind[dashed_gitbash]` |
| R1 alt 1, Silverblue | `var-home` dropped | `planted_kind[dashed_prefix_name_prefix_x]` |
| R1 alt 1 lookbehind (dash) | `\|-` dropped | allowed-text test (`--var-home-dir`) |
| R1 alt 1 lookbehind (letter) | removed | allowed-text test |
| R1 alt 2 | alternative dropped | `planted_kind[dashed_firmlink]` |
| R1 alt 2, firmlink | `System-` made required-absent | `planted_kind[dashed_firmlink]` |
| R1 alt 2 lookbehind | removed | allowed-text test (`the-Volumes-Data-Users-guide`) |
| R1 alt 2 bound | `{1,64}?` to `+?` | `adversarial[volumes repeats]` |
| R1 alt 3 | alternative dropped | `planted_kind[dashed_wsl_dollar]` |
| R1 alt 3, `wsl$` form | `--` dropped | `planted_kind[dashed_wsl_dollar]` |
| R1 alt 3, `wsl.localhost` form | `-localhost-` dropped | `planted_kind[dashed_wsl_localhost]` |
| R1 alt 3 lookbehind | removed (first run survived: the line used the placeholder `x` as the name; the name is now `page`) | allowed-text test |
| R1 alt 3 bound | `{1,64}?` to `+?` | `adversarial[wsl repeats]` |
| R1 case | pattern without `re.I` | `planted_kind[dashed_prefix_upper]` |
| R1 wiring | pattern not in the loop | `planted_kind[dashed_firmlink]` |
| R2 | trailing `{_SEP}` restored | `planted_kind[harness_backtick]` |
| R2 | uid `\d{2,}` | `planted_kind[harness_one_digit]` |
| R3 | `%2F` removed from `_SEP` | `planted_kind[pct_file_url]` |
| R3 | `%5C` removed from `_SEP` | `planted_kind[pct_windows]` |
| R3 | name lookahead removed | allowed-text test (`%2Fhome%2Fsomeone%2Fx`) |
| R3 | `%40` removed from `_EMAIL` | `planted_kind[pct_email]` |
| R3 | `%40` normalisation removed | `planted_kind[pct_email]` (IndexError path) |
| R3 | docstring limit text removed | `test_the_known_limits_are_named_in_the_module_docstring` |
| R4 | `re.I` dropped from `_DASHED_HOME` | `planted_kind[dashed_home_upper]` |
| R4 | case-sensitive placeholder names | allowed-text test |

One mutant of the first draft was equivalent and was removed from the module instead: the
explicit `System-Volumes-Data-Users` alternative duplicated alternative 2.

The 19 mutants of FB-U1b were not re-run; the rules they cover are unchanged except `_SEP`,
`_PATH_NAME`, `_HARNESS_PATH` and `_EMAIL`, whose earlier tests (the planted JSON, escaped-slash
and lower-case forms) all pass.

## Other callers and paths

The scan has one entry, `scan_blob`, called by `scan_tracked_files` and (Task 4) a history scan.
`_path_found` is the only caller of the patterns. The real tree (`test_tracked_files_are_publishable`)
passes with the new rules, and no allow entry was added. Does the change move a failure? It
reports more (percent forms, three dashed prefixes, a bare session uid); the new adversarial
inputs (`wsl repeats`, `wsl long distro`, `volumes repeats`, `volumes long name`, `mnt repeats`,
`percent repeats`, `percent users repeats`, `encoded at signs`, `uid then text`) each scan in
under 0.2 s.

## Commands and results

- Red run: exit 1, 25 failed, 142 passed (above).
- `uv run pytest tests/docs/test_publishable.py`: exit 0, 167 passed.
- `uv run ruff check`: exit 0. `uv run ruff format --check`: exit 0 (276 files).
- `timeout 900 uv run pytest` (Python 3.13.18, xdist): exit 0, 2136 passed in 71 s.
- `timeout 900 uv run pytest --serial`: exit 0, 7 passed.
- `timeout 600 uv run --isolated --python 3.12 pytest tests/docs`: exit 0, 190 passed.
- Privacy: the owner's name parts and login, read at run time through `git config --global`
  and not printed: 0 hits in the changed test file.

## Deviations and assumptions

1. **Percent-encoded forms and `%40` are covered, not named as limits.** The dispatch allows
   either; they cost one alternative each and the plants are cheap.
2. **`-<drive>-Users-` and `-Volumes-<volume>-Users-` were added beyond the four prefixes the
   finding names.** Both have slash twins already reported and plants (`gitbash`, the
   `_HOME_PATH` rule's `/Volumes/<volume>/Users/`); invariant case a says "any preceding
   segment".
3. **The WSL `wsl.localhost` form is derived, not observed:** Claude Code's rule (each
   non-alphanumeric character becomes a dash) gives `--wsl-localhost-<distro>-home-<n>`. I
   assumed that rule; the `--wsl--<distro>` form is the reviewer's.
4. **The scan is a heuristic** and the docstring says so (known limits above).
5. Run on macOS only (Python 3.13 and 3.12 for `tests/docs`); nothing was run on Windows or
   Linux. The coordinator runs 3.12 for the full suite.
6. A session folder with a uid now matches wherever the digits end, so a uid followed by letters
   is reported too (stricter, no tracked file holds it).

## Not done

Nothing the dispatch asks is open. The CI run that would show these tests on Windows and Linux
has not run (CI is paused).
