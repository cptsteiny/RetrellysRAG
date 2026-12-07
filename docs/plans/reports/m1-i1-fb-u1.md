# M1 I1 fix batch FB-U1 (review unit U1)

Task identifier: fix batch FB-U1 for review U1 (`docs/plans/reviews/m1-i1-u1-publication-readiness.md`,
findings U1-F1 to U1-F9, U1-N1, U1-N2), plan `docs/plans/2026-12-06-m1-i1-test-ci-foundation.md`,
Tasks 1 and 2. Requirements: RDM-226, RDM-227. Row proposed and added: CH-019 in `docs/changes.md`.

## Files changed

- `tests/docs/test_publishable.py`: scanner and tests.
- `CODE_OF_CONDUCT.md`, `README.md`.
- `docs/plans/reports/public-readiness-audit.md` (a record, corrected as an error under rule 10).
- `docs/research/benchmarks/run_all.sh`, `docs/research/benchmarks/llama_*.json` (three files).
- `docs/changes.md` (CH-019).
- This report.

## The red run (step 1)

The new tests were added first, with the new constants defined but the scanner unchanged
(`timeout 600 uv run pytest tests/docs/test_publishable.py -q`): 19 failed, 49 passed. The
failures, with the assertion in each case:

| Tests | Assertion |
|---|---|
| `test_publishable_scan_reports_each_planted_kind[wsl, gitbash, firmlink, silverblue, file_url, https_url]` | `assert [] == [('<name>.txt', 'user-path')]` |
| same test `[dashed_end, dashed_slash, dashed_home, dashed_home_end]` | `assert [] == [(..., 'user-path')]` |
| `test_a_listed_url_text_is_allowed_only_in_its_own_file` | the URL text was not tied to its file |
| `test_a_tracked_symlink_is_scanned_by_its_target_text` | `assert [] == [('data', 'user-path')]` |
| `test_a_utf16_file_is_decoded_and_scanned[3 forms]` | `assert [] == [('log.txt', 'email'), ('log.txt', 'user-path')]` |
| `test_a_removed_file_is_found_under_another_name` | `assert [] == [('docs/elsewhere/renamed.txt', 'removed-file')]` |
| `test_placeholder_names_are_a_small_documented_set` | `user` and the unused names still listed |
| `test_no_third_party_address_is_listed` | the list held one entry |
| `test_tracked_files_are_publishable` | the module held the strings that its own new rules find |

After the scanner change: 68 passed. The U1-N2 plants (`harness_posix`, `harness_windows`) were
then added and failed (`assert [] == [('harness_posix.txt', 'user-path')]`, same for windows);
with the rule added, the real-tree test failed on the three `llama_*.json` files and `run_all.sh`
until the paths were replaced, then passed.

The U1-F6 tests test code that already exists and pass on it, as the finding says (the scanner
was exact). Their evidence is the mutants below. Each mutant was applied to a copy of the module
(`tests/docs/test_mut_tmp.py`, deleted afterwards) and run with `pytest -x`.

## Per finding

| ID | Fix | Test | Mutant killed (test that fails) |
|---|---|---|---|
| U1-F1 | The lookbehind is gone; `/Users/<name>` and `/home/<name>` match after any text. The research-note URL is handled by `ALLOWED_PATH_TEXT`: one string (the survey's host and its `/home/<dir>/` path) tied to `docs/research/02-conflict-resolution-and-attribution.md`; only that string is cut out of the text before the scan. A `file://` URL and an `https://` URL are reported. | planted `wsl`, `gitbash`, `firmlink`, `silverblue`, `file_url`, `https_url`; `test_a_listed_url_text_is_allowed_only_in_its_own_file`; `test_a_listed_url_text_hides_nothing_else_in_its_file`; `test_listed_url_texts_are_in_their_files` (a stale entry fails) | lookbehind restored: `planted_kind[file_url.txt]`; allow text applied to every file: `..._allowed_only_in_its_own_file`; whole file skipped when listed: `..._hides_nothing_else_in_its_file` |
| U1-F2 | The audit record says "the author's address (removed)" (written with a pattern replace; the address is not in this report or any tracked file; `git grep -i` for its local part and domain finds nothing). `THIRD_PARTY_EMAILS` is empty. The mechanism stays: RDM-226 (2) names it and `test_third_party_address_is_tied_to_its_file` uses it. | `test_no_third_party_address_is_listed`; `test_tracked_files_are_publishable` | an entry added to the list: `test_no_third_party_address_is_listed` |
| U1-F3 | `-Users-<name>` ends at `-`, `/`, `\`, white space, a quote, a bracket, a separator or the end; `-home-<name>` is new, not preceded by a letter, digit or dash. The dead `--` alternative is dropped (`c--Users-` is matched by the single-dash form). | planted `dashed_end`, `dashed_slash`, `dashed_home`, `dashed_home_end`; the allowed-text test holds `--home-dir`, `my-home-page`, `bar-Users-guide` | trailing dash required again: `planted_kind[dashed_end.txt]`; no `-home-` rule: `planted_kind[dashed_home.txt]`; `-home-` unanchored and `-Users-` unanchored: `test_publishable_scan_allows_placeholders_and_safe_addresses` (also the real-tree test) |
| U1-F4 | A tracked symlink is scanned by its `os.readlink` text and not followed. A file that starts with a UTF-16 BOM (either order) is decoded as UTF-16 before the NUL test. | `test_a_tracked_symlink_is_scanned_by_its_target_text` (a dangling link); `test_a_utf16_file_is_decoded_and_scanned` (BOM written by Python, LE with BOM, BE with BOM); `test_a_utf16_file_with_nothing_private_passes` | link followed: the symlink test; UTF-16 branch removed: the `utf-16` cases |
| U1-F5 | `REMOVED_HASHES` holds the three SHA-256 values; a tracked regular file with one of them is reported as `removed-file` wherever it lives. | `test_a_removed_file_is_found_under_another_name` (the list is monkeypatched to the hash of a planted file); `test_removed_hashes_are_the_ones_the_task_1_report_records` (the constants equal the report's table) | hash check removed: `test_a_removed_file_is_found_under_another_name` |
| U1-F6 | Tests only (the code was exact). | planted `prefix_x` (`xavier`), `prefix_someone` (`someone2`), `prefix_runner` (`runner1`), `prefix_char_inside`, `windows_lower`, `email_suffix` (`evilexample.com`), `email_noreply_suffix` (`users.noreply.github.com.<other>`), `email_github` | startswith on names: `prefix_runner`; a placeholder prefix character anywhere in the name: `prefix_char_inside`; endswith on domains: `email_suffix`; startswith on domains: `email_noreply_suffix`; any `@github.com`: `email_github`; `re.I` dropped: `windows_lower` |
| U1-F7 | `PLACEHOLDER_NAMES` is `someone`, `x`, `runner`, `runneradmin`; prefixes are `<`, `$`, `%`, `.`. Each entry has a comment saying where it is used. `user`, `username`, `name`, `you`, `me`, `example` and the prefixes `{`, `*`, `[`, `~` are gone; no tracked file needed them. | `test_placeholder_names_are_a_small_documented_set` | `user` added: the same test |
| U1-F8 | `CODE_OF_CONDUCT.md` Enforcement says plainly that "Report content" and "Report abuse" reach GitHub Support, not the maintainers, because the repository is a personal account's; it gives a route: open an issue that only asks for a private channel, with no details. The attribution sentence says the same. No address. | `test_community_files_and_readme__RDM_227` (still passes) | not a code change |
| U1-F9 | README section is "What it is designed to do", opens with "These are the planned capabilities. The roadmap below shows which are built.", and uses "will" for each capability; the intro paragraph says "is designed to". | `test_community_files_and_readme__RDM_227` (the notice and table are unchanged) | not a code change |
| U1-N1 | "official e-mail address" restored; line 34's "email address" is upstream's wording too. | none | none |
| U1-N2 | `<scratchpad>` replaces the session path in `run_all.sh` and the three `llama_*.json` files (6 JSON lines, 1 shell line; the JSON still parses). New scanner rule `_HARNESS_PATH`: `/tmp/claude-<digits>/` and `Temp/claude/<8 or more hex digits>`. It gave no false positive on the tree after the fix, except one record that quotes the macOS form (`docs/plans/reviews/m1-i1-plan-review.md`), which has a file-tied allow entry. | planted `harness_posix`, `harness_windows`; the allowed-text test holds the template forms `/tmp/claude-<n>/` and `Temp/claude/<id>/<session>` | rule removed: `planted_kind[harness_posix.txt]` |

## Guards and branches added

| Guard | Test | Mutant |
|---|---|---|
| file-tied URL text | `..._allowed_only_in_its_own_file`, `..._hides_nothing_else_in_its_file` | listed above (F1) |
| symlink branch | the symlink test | link followed |
| UTF-16 branch | the UTF-16 tests | branch removed |
| hash check | the hash test | check removed |
| `-home-` rule and its anchor | `dashed_home*`, the allowed-text test | rule removed, anchor removed |
| harness-path rule | `harness_*` | rule removed |

## Commands and results

- `timeout 900 uv run pytest tests/docs tests/tools -q`: exit 0, 404 passed.
- `timeout 900 uv run --isolated --python 3.12 pytest tests/docs/test_publishable.py -q`: exit 0, 70 passed.
- `uv run ruff check`: exit 0. `uv run ruff format --check`: exit 0 (260 files).
- Mutants: 19 of 19 killed (script kept outside the repository).

## Deviations and assumptions

1. **`user` dropped, but three records still quote it.** The coordinator's text says Task 1 replaced
   every tracked `C:\Users\<user>\` form (`<user>` is the literal account name `user`). The tree still holds the form as quoted text in
   `docs/plans/reports/m1-i1-task-01.md`, `docs/plans/reviews/m1-i1-u1-publication-readiness.md`
   and, for the survey URL's `/home/<dir>/` only, `m1-i1-task-02.md`. These are records and not mine to edit,
   so `ALLOWED_PATH_TEXT` lists the exact quoted strings for each, tied to that file (reading: RDM-226
   (1), "other than the placeholder names the test lists", and the instruction "a narrow,
   commented, file-tied allow-list entry"). `test_listed_url_texts_are_in_their_files` fails when
   a listed string leaves its file, so the entries do not outlive the text. The coordinator may
   instead reword those records and then delete the entries.
2. The URL rule is a file-tied text list, not a URL-host rule, so `file://` and any other `/home/`
   or `/Users/` in a URL are reported.
3. U1-F8: the finding offered a project address or an organisation as options and the instruction
   forbids an address, so the route is an issue asking for a private channel. That is weaker than
   a private channel: it needs the owner's choice (an address made for the project, or moving the
   repository under an organisation and enabling reported content). Left for the owner.
4. The symlink test skips when the platform refuses to create a symlink (Windows without the
   privilege). Runners of GitHub's hosted Windows images allow it; not run here on Windows.
5. UTF-16 without a BOM is not decoded (it still reads as binary).
6. The symlink and UTF-16 plants and the dashed rules were run on macOS only, on Python 3.13 and
   3.12 (`test_publishable.py` only for 3.12).
7. Historical commits that hold the removed address and the session paths are for Task 4's
   replace-text file, as the coordinator said; this batch changes only the current tree.
8. Mutation script and the red output lived in the session scratchpad and are not kept.

## Not done

- U1-N3, U1-N4: no action asked.
- Nothing was run on Windows or Linux.
