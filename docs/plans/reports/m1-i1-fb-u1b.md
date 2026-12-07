# M1 I1 fix batch FB-U1b (review unit U1, second round)

Task identifier: fix batch FB-U1b for the re-review of FB-U1 in
`docs/plans/reviews/m1-i1-u1-publication-readiness.md` (findings FB-U1-R1 to FB-U1-R6), plan
`docs/plans/2026-12-06-m1-i1-test-ci-foundation.md`, Tasks 1 and 2. Requirements: RDM-226,
RDM-227. Row added: CH-020 in `docs/changes.md`.

This is the second fix round on the scanner, so the work was done against the invariant and
case list the coordinator gave; the case table below lists each case with its test.

## Files changed

- `tests/docs/test_publishable.py`: scanner (`scan_blob`, span-based allow entries, new
  patterns) and tests.
- `CODE_OF_CONDUCT.md`: attribution.
- Records, each corrected as an error (quotes of path forms reworded to placeholders):
  `docs/plans/reports/m1-i1-fb-u1.md`, `docs/plans/reports/m1-i1-task-01.md`,
  `docs/plans/reports/m1-i1-task-02.md`, `docs/plans/reviews/m1-i1-u1-publication-readiness.md`,
  `docs/plans/reviews/m1-i1-plan-review.md`.
- `docs/changes.md` (CH-020). This report.

## The red run (step 1)

The new plants and tests were added first, with the scanner as committed at 1e7785a
(`timeout 600 uv run pytest tests/docs/test_publishable.py -q -p no:randomly`): exit 1,
50 failed, 75 passed.

| Tests | Assertion or error |
|---|---|
| `test_tracked_files_are_publishable__RDM_226` | `Left contains one more item: ('docs/plans/reports/m1-i1-fb-u1.md', 'user-path')` (FB-U1-R1 as found) |
| `planted_kind[posix_lower, posix_upper_home, windows_no_drive, windows_no_drive_lower, windows_three, windows_json4]` | `Right contains one more item: ('<plant>', 'user-path')`, the scan returned `[]` |
| `planted_kind[dashed_eq, dashed_hash, dashed_pipe, dashed_bang, dashed_star, dashed_nonascii_dash, dashed_nonascii_name, dashed_home_eq, dashed_lower]` | same |
| `planted_kind[harness_json2, harness_json4, harness_json_slash, harness_lower]` | same |
| `test_an_allow_entry_does_not_hide_a_longer_name__RDM_226` (6 cases x 2 files) | `Right contains one more item: ('<file>', 'user-path')`, the scan returned `[]` (FB-U1-R2's probe, reproduced) |
| `test_every_allow_entry_ends_with_its_closing_character__RDM_226` | `an entry for docs/plans/reports/m1-i1-task-01.md ends in a name` |
| `test_records_quote_path_forms_as_placeholders__RDM_226` | `Extra items in the left set`: the four record files |
| `test_scan_blob_*` (3 tests) and `test_scan_blob_is_fast_on_adversarial_input__RDM_226` (13 cases) | `NameError: name 'scan_blob' is not defined` (new API) |

The `scan_blob` red is a signature red. Its behaviour red is the second half of
`test_scan_blob_hashes_a_history_blob_not_the_working_tree__RDM_226`: the committed blob holds a
removed file's bytes and the working tree has moved on, and `scan_tracked_files` (the only API
at 1e7785a) returns `[]` for it, which the test asserts; only a scan of the blob's own bytes
finds it. `planted_kind[windows_forward]` passed at 1e7785a (the POSIX rule already saw
`C:/Users/<name>`); it is kept as a case of the invariant.

Tests added after the scanner change, each shown to kill a mutant below:
`test_scan_reports_a_removed_path_missing_from_disk__RDM_226` (pins behaviour that 1e7785a had),
the "each occurrence" and session-folder cases of `test_an_allow_entry_hides_only_its_exact_text`,
and four lines of placeholders and ordinary words in
`test_publishable_scan_allows_placeholders_and_safe_addresses__RDM_226`.

## Invariant cases and their tests

| Case | Test (plants are `test_publishable_scan_reports_each_planted_kind__RDM_226[...]`) |
|---|---|
| a. `/Users/<n>`, `/home/<n>` | `posix_users`, `posix_home` |
| a. any preceding segment | `wsl` (`/mnt/c/Users/`), `gitbash`, `firmlink` (`/System/Volumes/Data/Users/`), `silverblue` (`/var/home/`), `file_url` (`file://localhost/Users/`), `https_url` |
| a. any case | `posix_lower` (`/users/<n>`), `posix_upper_home` (`/HOME/<n>`) |
| b. `<drive>:\Users\<n>`, any case | `windows`, `windows_lower` |
| b. drive-less `\Users\<n>`, any case | `windows_no_drive` (`\\host\c$\Users\<n>`), `windows_no_drive_lower` |
| b. 2, 3 and 4 backslashes per separator | `windows_escaped` (2), `windows_three` (3), `windows_json4` (4) |
| b. `C:/Users/<n>` | `windows_forward` |
| c. `-Users-<n>`, `--Users-<n>`, `-home-<n>` ending at `-`, `/`, end | `dashed_single`, `dashed_double`, `dashed_slash`, `dashed_end`, `dashed_home`, `dashed_home_end` |
| c. ending at `=`, `#`, `\|`, `!`, `*`, a non-ASCII dash | `dashed_eq`, `dashed_hash`, `dashed_pipe`, `dashed_bang`, `dashed_star` (`--Users-`), `dashed_nonascii_dash` (U+2011), `dashed_home_eq` |
| c. a name with a non-ASCII letter; lower case | `dashed_nonascii_name`, `dashed_lower` (`c--users-<n>`) |
| c. ordinary words pass | `test_publishable_scan_allows_placeholders_and_safe_addresses__RDM_226`: `--home-dir`, `my-home-page`, `bar-Users-guide`, `--Home-dir`, `power-users-group`, `Bar-USERS-guide`, `set-home-dir` |
| d. `/tmp/claude-<digits>/`, `Temp/claude/<hex>` | `harness_posix`, `harness_windows` |
| d. escaped once, twice, escaped slash, lower case | `harness_json2`, `harness_json4`, `harness_json_slash` (`\/tmp\/claude-<digits>\/`), `harness_lower` |
| e. placeholders are whole names | `prefix_x` (`xavier`), `prefix_someone`, `prefix_runner`, `prefix_char_inside`, `dashed_prefix_x`; `test_placeholder_names_are_a_small_documented_set__RDM_226`; placeholders in every form pass in the allowed-text test |
| e. an allow entry hides only its exact text | `test_an_allow_entry_hides_only_its_exact_text__RDM_226` (exact entry with its closing slash passes; `<user>name`, a missing closing slash, another path in the file, a second session folder are reported; each occurrence is allowed); `test_every_allow_entry_ends_with_its_closing_character__RDM_226` |
| f. U1-F1 to F7, FB-U1 plants | all earlier plants and tests are kept unchanged |
| f. FB-U1-R2's six probe cases | `test_an_allow_entry_does_not_hide_a_longer_name__RDM_226`: `/Users/`, `C:\Users\`, `c--Users-`, `-Users-` each followed by `user` plus the invented name, and `/Users/` and `C:\Users\` followed by `username`, each in `m1-i1-task-01.md` and in the review file, with FB-U1's three entries (no closing character) put back by monkeypatch |
| g. the real tree passes | `test_tracked_files_are_publishable__RDM_226` |
| speed | `test_scan_blob_is_fast_on_adversarial_input__RDM_226`, 13 inputs of about 1 MB, each under 5 s [CAL] (the whole module runs in about 5 s) |

## Per finding

| ID | Fix | Test |
|---|---|---|
| FB-U1-R1 | The quotes in `m1-i1-fb-u1.md` (lines 47, 80, 82) now read `/home/<dir>/` and `C:\Users\<user>\`, with "`<user>` is the literal account name `user`" where the name matters. The same rewording in `m1-i1-task-01.md` (lines 50, 51), `m1-i1-task-02.md` (lines 70, 143), the U1 review (lines 23, 100, 101, 197 to 199) and the plan review (line 23, `/private/tmp/claude-<uid>/`). Every record entry and the `_VIP` and `_HARNESS_*` constants are deleted; only the research note's survey address keeps an entry. No meaning is lost: each reworded quote either says the name is `user` in prose or describes a URL path whose directory name does not matter. | `test_tracked_files_are_publishable__RDM_226`; `test_records_quote_path_forms_as_placeholders__RDM_226` |
| FB-U1-R2 | Allow entries are no longer cut out of the text. A match is allowed only when its span lies inside one occurrence of an entry, so `/Users/<user>/` cannot hide `/Users/<user>name`, and an entry missing its closing character still hides nothing longer. Each entry also ends with its closing character (a test checks it). | the R2 test (12 cases), the exact-text test (7 cases), the closing-character test |
| FB-U1-R3 | One home-path rule `{sep}(Users\|home){sep}(name)` with `re.I`, where `sep` is one to four backslashes or a slash after up to three backslashes; so the drive letter is not needed and `C:/Users/` is covered. The dashed rules use `re.I`, a Unicode name class `[\w.<>$%]+` and no lookahead; the lookbehinds now use "not a letter or digit" (Unicode). The session-folder rule uses the same `sep` and `re.I`. | the plants in the case table |
| FB-U1-R4 | Out of scope, as the dispatch says: a file with a NUL in its first 8 KB and no BOM (BOM-less UTF-16 included) is checked for size and hash only. Stated in the module docstring and `_decode`'s docstring. | none (no change) |
| FB-U1-R5 | `scan_blob(rel, data)` scans one path and its own bytes (removed path, hash of `data`, size, user path, email) and applies the allow entries of `rel`. `scan_tracked_files` reads each tracked file (or symlink text) and calls it. | `test_scan_blob_reports_each_kind_from_the_given_bytes__RDM_226`, `test_scan_blob_applies_the_allow_entries_of_its_path__RDM_226`, `test_scan_blob_hashes_a_history_blob_not_the_working_tree__RDM_226` (blob read with `git cat-file`) |
| FB-U1-R6 | The attribution names both changes: the added paragraph on GitHub's "Report content" and "Report abuse" tools, and the issue route in place of the contact address. | `test_community_files_and_readme__RDM_227` (still passes; text only) |

## Guards and branches added, with the mutant each test kills

Each mutant was applied to a copy of the module (`tests/docs/test_zz_mut_tmp.py`, deleted
afterwards) and run with `pytest -x -k "not test_tracked_files_are_publishable"`, so no mutant is
counted as killed by the real-tree test alone. 19 of 19 killed.

| Guard | Mutant | First test that fails |
|---|---|---|
| `sep` allows up to four backslashes | 1 to 2 | `planted_kind[harness_json4.json]` (and `windows_json4`) |
| `sep` allows an escaped slash | plain `/` only | `planted_kind[harness_json_slash.json]` |
| home rule is case-blind | `re.I` dropped | `planted_kind[posix_lower.txt]` |
| dashed name has no lookahead | FB-U1's lookahead restored | `planted_kind[dashed_bang.txt]` |
| dashed name is Unicode | ASCII class | `planted_kind[dashed_nonascii_name.txt]` |
| dashed `-Users-` is case-blind | `re.I` dropped | `planted_kind[dashed_lower.txt]` |
| `-Users-` lookbehind | dropped | `..._allows_placeholders_and_safe_addresses` (`bar-Users-guide`) |
| `-home-` lookbehind includes `-` | `-` removed | `..._allows_placeholders_and_safe_addresses` (`--home-dir`) |
| session rule is case-blind | `re.I` dropped | `planted_kind[harness_lower.txt]` |
| session rule uses `sep` | one `/` or `\` | `planted_kind[harness_json2.json]` |
| span containment | entries cut out with `str.replace` (FB-U1's form) | `test_an_allow_entry_does_not_hide_a_longer_name[dashed_double-...task-01.md]` |
| containment checks both ends | start only | same test |
| every occurrence of an entry counts | first occurrence only | `..._hides_only_its_exact_text[... again ...]` |
| session matches honour entries | ignore entries | `..._hides_only_its_exact_text[the folder ... is quoted]` |
| `scan_blob` hashes its bytes | hash check dropped | `test_scan_blob_reports_each_kind_from_the_given_bytes` |
| `scan_blob` decodes its bytes | decodes empty bytes | `planted_kind[dashed_bang.txt]` |
| removed path missing from disk | branch dropped | `test_scan_reports_a_removed_path_missing_from_disk` |
| whole-name placeholders | `startswith` | `planted_kind[dashed_prefix_x.txt]` |
| entry ends with its closing character | the survey entry without its last `/` | `test_every_allow_entry_ends_with_its_closing_character` |

The drive-less Windows form has no separate mutant: the rule simply has no drive part; its
evidence is the red run (`windows_no_drive`, `windows_no_drive_lower`).

## Other callers and paths of the changed code

| Caller or path | Test |
|---|---|
| `test_tracked_files_are_publishable__RDM_226` (the real tree through `scan_tracked_files`) | itself; green |
| symlink branch (link text passed to `scan_blob`) | `test_a_tracked_symlink_is_scanned_by_its_target_text__RDM_226` |
| missing tracked file (skipped) and missing removed path (reported) | `test_scan_skips_a_tracked_file_missing_from_disk__RDM_226`, `test_scan_reports_a_removed_path_missing_from_disk__RDM_226` |
| UTF-16 with a BOM, binaries, size, large-file list, third-party address list | the existing UTF-16, binary, size and list tests, unchanged and green |
| I1 Task 4's history scan (future caller) | `scan_blob` tests above |

Does the fix move the failure elsewhere? Two behaviour changes beyond the findings: (1) a
symlink's text is now also hashed against `REMOVED_HASHES` (git stores that text as the blob, so
this matches what a history scan sees; it cannot hide anything); (2) the case-blind and
drive-less rules report more forms, and the real tree passes with only the one research-note
entry, so no new allow entry was needed.

## Commands and results

- Red run: `timeout 600 uv run pytest tests/docs/test_publishable.py -q -p no:randomly`: exit 1,
  50 failed, 75 passed (table above).
- `timeout 600 uv run pytest tests/docs/test_publishable.py -q`: exit 0, 129 passed.
- Mutants: 19 of 19 killed (script kept in the session scratchpad, outside the repository).

Final runs, after this report and the CH row were written and staged (so the real-tree test
scans them); `tests/docs` and `tests/tools` only, as the dispatch asks:

- `timeout 900 uv run pytest tests/docs tests/tools -q`: exit 0, 463 passed.
- `timeout 900 uv run --isolated --python 3.12 pytest tests/docs/test_publishable.py -q`: exit 0,
  129 passed.
- `uv run ruff check`: exit 0. `uv run ruff format --check`: exit 0 (260 files).
- Privacy: the staged files hold none of the owner's login or name parts (checked at run time,
  not printed).

## Deviations and assumptions

1. **One home-path rule instead of separate POSIX and Windows rules.** With the drive letter
   optional and backslash separators allowed, the two rules overlap; one rule covers mixed forms
   (`C:\Users/<n>`) too. It also reports `\home\<n>`, which no Windows system uses; that is a
   conservative extra and no tracked file has it.
2. **The placeholder prefixes stay `<`, `$`, `%`, `.`** (a template, a variable, an ellipsis).
   The invariant's "no prefix matching" reads on names (`x` never hides `xavier`), which holds;
   these prefixes mark a non-name and were not in the finding.
3. **Record rewording.** The dispatch allows correcting these records. Where a record quoted
   the literal account `user`, the quote now reads `<user>` and the prose says the name is
   `user`; where a record quoted the survey URL or a quoted pattern, the directory reads
   `<dir>`; the plan review's uid reads `<uid>`. Line numbers cited in the review files are
   unchanged (no line was added or removed).
4. **The adversarial timing test** asserts 5 s per 1 MB input, as the dispatch states; each runs
   in well under 1 s here, so the bound has a wide margin on slow runners.
5. Run on macOS only (Python 3.13 and 3.12); nothing was run on Windows or Linux.

## Not done

- FB-U1-R4 (binaries, BOM-less UTF-16): out of scope by the dispatch; noted in the module.
- Nothing was run on Windows or Linux.
