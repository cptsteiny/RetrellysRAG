# M1 I1 review U1: Publication readiness (Tasks 1 and 2)

Plan: `docs/plans/2026-12-06-m1-i1-test-ci-foundation.md`, Tasks 1 and 2. Commits 8f4d02a
(Task 1's removals only), adf1416, 56fd8fd, 0acd91c. Requirements: RDM-226, RDM-227
(`docs/specs/16-roadmap.md`); decision D-111. Reports: `docs/plans/reports/m1-i1-task-01.md`,
`m1-i1-task-02.md`.

Counts: 0 blocker, 2 major, 7 minor, plus 4 nits at the end.

Probe tests ran under `tests/_review_u1/` (deleted before this file was committed). Each probe
uses the invented name the module already uses (`pat` + `ricia`), never a real one.

## U1-F1: user paths after another path segment are not reported

| Field | Content |
|---|---|
| ID | U1-F1 |
| Severity | major |
| Status | confirmed |
| Requirement | RDM-226 (1); CLAUDE.md rule 10 |
| Where | `tests/docs/test_publishable.py:95` |
| Scenario | A tracked file holds `/mnt/c/Users/<name>/proj` (WSL), `/c/Users/<name>/proj` (Git Bash and MSYS, the shell Claude Code uses on Windows), `/System/Volumes/Data/Users/<name>/proj` (macOS firmlink form), `/var/home/<name>/proj` (Fedora Silverblue) or `file://localhost/Users/<name>/x`. Each holds `/Users/<name>/` or `/home/<name>/`, so RDM-226 says the test fails; the scan reports nothing. |
| Evidence | Probe `test_probe_prefixed_posix_paths`, 5 cases: each `assert [] == [('a.txt', 'user-path')]` failed. Cause: the lookbehind `(?<![\w.\-])` rejects a match whose `/` follows a word character, so any path segment before `/Users` or `/home` hides it. The lookbehind exists to skip one URL (`khoury.northeastern.edu/home/<dir>/...` in `docs/research/02-conflict-resolution-and-attribution.md`) and the planted `docs/home/x`. |
| Suggested fix | Match `/Users/` and `/home/` after any character, and skip a match only when it sits inside a URL (a `scheme://host` run with no whitespace before it), or list that one URL host. Add the five forms above to the planted cases. |

## U1-F2: a third party's email address is kept in a project record and allow-listed

| Field | Content |
|---|---|
| ID | U1-F2 |
| Severity | major |
| Status | confirmed |
| Requirement | RDM-226 (2); CLAUDE.md rule 10; Task 1 step 4 ("records are corrected as errors") |
| Where | `docs/plans/reports/public-readiness-audit.md:22`; `tests/docs/test_publishable.py:83` |
| Scenario | The public repository will publish the personal work address of the cited paper's author, in our own audit report, and the test module rebuilds the same address by string joining. |
| Evidence | RDM-226 (2) allows "an address on the test's list, where each entry names the third-party file that holds it". The audit report is not a third-party file; it is the project's own record quoting an address found in `fed.txt`, which D-111 removes precisely because it is third-party content. CLAUDE.md rule 10 says no email addresses in committed files. The address serves no purpose now that `fed.txt` is gone: the finding it supported is settled. The test module rebuilds the address from string pieces, which evades the scanner but still publishes it. |
| Suggested fix | Correct the audit record to "an author's address from the copied paper" (an error correction of a record, as Task 1 step 4 allows), and empty `THIRD_PARTY_EMAILS`, keeping the mechanism and its test. Older commits keep the address unless Task 4's replace-text file lists it too; add it there (read from the record, not written into the plan). |

## U1-F3: dashed path forms beyond `-Users-<name>-` are not scanned

| Field | Content |
|---|---|
| ID | U1-F3 |
| Severity | minor |
| Status | confirmed |
| Requirement | Task 2 step 1 (dashed forms); RDM-226 (1) |
| Where | `tests/docs/test_publishable.py:97` |
| Scenario | (a) A Claude Code project folder for a home directory itself, `~/.claude/projects/-Users-<name>/memory`, has no dash after the name; the pattern requires one. (b) On Linux the same folder is `-home-<name>-proj`; no pattern covers it. |
| Evidence | Probe `test_probe_other_forms`: both cases returned `[]`. On the question asked: RDM-226's text lists only the three slash forms, and the plan adds the two `-Users-` dashed forms, so (b) is beyond the spec. The owner works on macOS and Windows harnesses have written the `c--Users-` form; a Linux agent or CI step writing a memory or tool-result path into a report would leak the `-home-` form. Task 4's replace-text covers the owner's username in any form for the history, so the gap is only for future commits. The implementer's reason for leaving `-home-` out (`--home-dir-` flags) is met by anchoring. |
| Suggested fix | Make the trailing dash optional when the name is followed by `/` or the end of a token, and add `-home-<name>` anchored after `/`, whitespace, a quote or the start of a line (not after `-`, so `--home-dir` is not matched). Add RDM-226 wording for the dashed forms only if the owner wants them in the spec; the plan already asks for them. |

## U1-F4: symlinks and UTF-16 text files escape the content scan

| Field | Content |
|---|---|
| ID | U1-F4 |
| Severity | minor |
| Status | confirmed |
| Requirement | RDM-226 (1), (2) |
| Where | `tests/docs/test_publishable.py:137`, `:142` |
| Scenario | (a) A tracked symlink `data -> /Users/<name>/datasets`: git publishes the link text (the path) as the blob, but the scan follows the link; with the target missing, `is_file()` is false and the entry is skipped, and with it present the target's content is scanned instead. (b) A log written by Windows PowerShell 5 redirection is UTF-16LE; it has NUL bytes, so it is treated as binary and its `C:\Users\<name>\` is never scanned. |
| Evidence | Probes `test_probe_symlink_to_private_path` and `test_probe_utf16_file` returned `[]`. No tracked file is a symlink or holds a NUL today (checked with `git ls-files -s` and a NUL scan of all 540 tracked files), so this is a future gap only. |
| Suggested fix | Read the blob git would publish (`git cat-file --batch` over `git ls-files -s`, or `os.readlink` for mode 120000), and decode a file that starts with a UTF-16 BOM before calling it binary. |

## U1-F5: a removed file comes back unnoticed under another path

| Field | Content |
|---|---|
| ID | U1-F5 |
| Severity | minor |
| Status | confirmed |
| Requirement | RDM-226 (4); D-111 |
| Where | `tests/docs/test_publishable.py:134` |
| Scenario | Someone restores the monograph from the archive to `docs/research/fed.txt` or `docs/research/benchmarks/samples/fed.txt` to re-run a benchmark (the benchmarks README tells the reader where the archive is). The copyrighted text is published again. |
| Evidence | Probe `test_probe_removed_file_moved` returned `[]`. The check compares exact paths only. D-111 removes the files for their content (copyright, third-party code), not their location. |
| Suggested fix | Also report a tracked file whose SHA-256 equals one of the three archived copies' hashes (recorded in `docs/plans/reports/m1-i1-task-01.md`; they hold nothing private), and optionally any tracked file with one of the three basenames. |

## U1-F6: surviving scanner mutants: the allow rules' exactness is untested

| Field | Content |
|---|---|
| ID | U1-F6 |
| Severity | minor |
| Status | confirmed |
| Requirement | RDM-226; `.claude/rules/testing.md` ("every guard or branch ... has a test that fails when that guard alone is removed") |
| Where | `tests/docs/test_publishable.py:104` to `:123`, `:96` |
| Scenario | Each mutant below weakens the guard in a way that hides real data, and the whole module (38 tests) still passes. |
| Evidence | Mutants run one at a time on a copy of the module (full module, exit 0 each): A, `_is_placeholder` by `startswith(tuple(PLACEHOLDER_NAMES))`, which would hide a real account whose name merely starts with a placeholder (`xavier`, `mel`, `username2` under `/Users/`); B, allowed domains by `endswith`, which would allow any address at `notexample.com`; K, every `@github.com` address allowed instead of the one sender; D, `re.I` dropped from the Windows pattern, which misses `c:\users\<name>\`. The implementation itself is exact (a probe confirmed that `/Users/` followed by `xavier`, `mel`, `username2`, `runner1` or `users` is reported), so the focus question "is `x` broad enough to hide `xavier`" is answered no; but nothing pins it. One more mutant, dropping the `--` alternative of the dashed pattern, also survives; it is equivalent (the single-dash alternative already matches `c--Users-`), so the alternative is dead code rather than a test gap. |
| Suggested fix | Add planted cases that must be reported: `/Users/` followed by `xavier` and by `username2`, an address at `notexample.com`, a personal address at `github.com`, and `c:\users\<name>\`, each joined at run time like the module's other plants. |

## U1-F7: the placeholder allow-list is wider than the tree needs, and re-admits the cleaned harness path

| Field | Content |
|---|---|
| ID | U1-F7 |
| Severity | minor |
| Status | confirmed |
| Requirement | RDM-226 (1) ("the placeholder names the test lists"); Task 2 step 1 (each entry with a comment saying why) |
| Where | `tests/docs/test_publishable.py:44` to `:63` |
| Scenario | A research agent on the Windows harness pastes `C:\Users\<user>\AppData\Local\Temp\claude\<id>\<session>\scratchpad\...` or `c--Users-<user>-AIAgents-RetrellysRAG` (`<user>` is the literal account name `user`) into a report again. Task 1 removed exactly these strings from six files; the scan now passes them, because `user` is a placeholder (the module's own `test_publishable_scan_allows_placeholders_and_safe_addresses` plants that dashed form with the name `user` and requires it to pass). |
| Evidence | The comment for `user` says "the redacted form used in the research notes"; after Task 1 no tracked file uses it (`git grep` for the `/Users/`, `\Users\` and `-Users-` forms of the name `user` finds nothing). `me`, `you`, `name`, `username`, `example` and `runneradmin`, and the prefixes `{`, `$`, `*`, `[`, `~`, match no tracked file other than this module's planted text. Only `someone` (tests/api fixtures), `x` and the leading `.` (Task 1's report and the audit) are used. The harness account `user` is generic, so this is not a privacy breach, but it lets back the session-path class Task 1 treated as a finding. |
| Suggested fix | Keep only entries a tracked file needs (`someone`, `x`, `runner`, and the template prefixes `<` and `.`, plus `%` and `$` if kept for the planted test), fix the stale comment, and drop `user`. |

## U1-F8: the Code of Conduct's reporting route does not reach the maintainer

| Field | Content |
|---|---|
| ID | U1-F8 |
| Severity | minor |
| Status | confirmed (GitHub's documentation); the repository being account-owned is inferred from the `SECURITY.md` link and the noreply form in the audit |
| Requirement | RDM-227; Task 2 step 3 ("reports through GitHub's reporting tools"); U1 focus "community text accurate" |
| Where | `CODE_OF_CONDUCT.md:61` to `:66` |
| Scenario | A participant reports harassment in an issue with "Report content" or "Report abuse", as the file says, expecting the community leaders to act. The report goes to GitHub's staff, who enforce GitHub's terms, not this code; the owner never sees it. |
| Evidence | The file says reports go "to the community leaders responsible for enforcement through GitHub's reporting tools". GitHub's page on reported content says: "You can enable or disable reported content for public repositories owned by an organization." The public repository is created under a personal account (Task 4 step 9; the advisory link in `SECURITY.md`), so reports to maintainers cannot be turned on, and "Report abuse" always goes to GitHub. |
| Suggested fix | Owner choice: say plainly that GitHub's tools reach GitHub's staff and give a route to the maintainer (a project-only address that is not personal, or a pinned discussion that asks to be contacted for a private channel); or move the repository under an organisation and enable reported content. The plan's "not a personal address" constraint is kept either way. |

## U1-F9: the README describes unbuilt features in the present tense

| Field | Content |
|---|---|
| ID | U1-F9 |
| Severity | minor |
| Status | confirmed |
| Requirement | D-111 (a README that opens with a work-in-progress notice); Task 2 step 4; U1 focus "accurate about the project's state" |
| Where | `README.md:16` to `:37` |
| Scenario | A reader arriving from a search result or a link to the "What it does" anchor reads "Six retrieval tiers", "Built-in ingestion for common document formats", "Model evaluation ... adopt new ones without waiting for a release" and "It runs locally as a Python MCP server" as present capabilities. The roadmap table, two screens later, says nothing searches yet and M1 to M7 are not done. |
| Evidence | Spec 16 section 3: M0 is complete and "Nothing searches yet"; no tier, ingestion or evaluation requirement beyond M0 has a passing test. The notice is accurate; the section under it contradicts it. |
| Suggested fix | Head the section "What it is designed to do" or open it with one sentence saying these are the planned capabilities and the roadmap shows which exist. |

## Nits

| ID | Where | Point |
|---|---|---|
| U1-N1 | `CODE_OF_CONDUCT.md:55` | A word diff against upstream Contributor Covenant 2.1 (`EthicalSource/contributor_covenant`, `content/version/2/1/code_of_conduct.md`, release branch) shows one change besides the planned enforcement contact and the attribution: "official e-mail address" became "official email address". Restore the upstream spelling, or name the change in the attribution with the other one. |
| U1-N2 | `docs/research/benchmarks/run_all.sh:2`, `llama_*.json` (6 lines) | Harness session paths (`~/AppData/Local/Temp/claude/<id>/<session>/scratchpad`) remain; Task 1 replaced the same path with `<scratchpad>` in five other files. No user name, so not RDM-226; inconsistent with Task 1's own treatment. |
| U1-N3 | Commit 8f4d02a | Task 1's `git rm` of four files is in the commit titled Task 3. The history rewrite drops three of the files from every commit, so after Task 4 only `bench_us1m.log`'s removal remains there; CH-017 names it. No action beyond knowing it. |
| U1-N4 | `tests/docs/test_publishable.py:245` | The `SECURITY.md` check accepts any account in `github.com/<account>/RetrellysRAG/security/advisories/new`, so a mistyped account passes. Comparing with the `public` remote's owner after Task 4 would pin it; the current link is correct for the account named in the owner points. |

## Checked and found sound

- Privacy scan of all 540 tracked files (text and binary, case-insensitive) for the owner's
  full name, each name part as a word, the email address and its local part, and the login
  name, each read at run time from `git config` and `id -un` and never printed: 0 hits in
  every check. Global and repository git identity agree. No tracked secrets, `.env` or
  `settings.local.json`; ignored files are caches and the venv only, and are not published.
- No tracked file over 1 MB (largest 393 KB); no tracked binaries or symlinks.
- The three D-111 files and `bench_us1m.log` are gone from the tree; the benchmarks README
  gives each source correctly and says the copies are kept outside; no script or log in the
  directory reads them. Task 1's path replacements in `03-models.md` and five logs remove
  the harness account path and keep the measurements.
- The four tests named in the plan exist; 38 pass on Python 3.13 and 3.12 (exit 0 each).
  Planted kinds: each path form in the plan, the 2 MB file, the 1,000,000-byte boundary,
  each removed path, the listed large file, the third-party address tied to its file, and
  findings that carry no matched text.
- Regexes are linear: nine adversarial 1 MB inputs (name runs with no `@`, `a@` repeated,
  long dotted and dashed domains, long runs of `-Users-`, `/Users/` and `C:\Users\`) each
  scan in well under 5 s; the email lookbehind does its job.
- RDM-227: `_expected_milestones` reads spec 16 sections 3 to 10, the status rule matches
  the spec's three-way rule, and the 15 planted README and community faults each fail with
  the expected problem; the notice check sits behind `README_NOTICE_REQUIRED`. Line endings
  are safe on Windows (`splitlines`, `\s*$` before `\r`; `.gitattributes` forces LF).
- README roadmap: IDs, names and order match spec 16's headings; statuses (M0 complete, M1
  in progress, the rest planned) match the status lines; each summary is a fair shortening
  of the "A user can" sentence; the M1 phase sentence matches the kickoff. The install
  section matches D-047.
- `SECURITY.md`: the advisory link has the form GitHub uses
  (`/<owner>/<repo>/security/advisories/new`); Task 5 turns on private vulnerability
  reporting, which personal-account public repositories support. `CONTRIBUTING.md` covers
  every point of Task 2 step 3, and Apache-2.0 section 5 is the inbound-equals-outbound
  clause it cites.
- `CODE_OF_CONDUCT.md` is otherwise word for word Contributor Covenant 2.1, with its
  attribution and the CC BY 4.0 licence named.
- CH-017 and CH-018 rows and the kickoff edit are in place, not appended history.

## Re-review of FB-U1

Commit bdf3357 (CH-019), report `docs/plans/reports/m1-i1-fb-u1.md`. Counts: 1 must-fix,
2 should-fix, 3 nits. Probes ran under `tests/_review_u1b/` (deleted before this section was
committed) and use only the module's invented name.

### FB-U1-R1 (must-fix): the committed tree fails its own RDM-226 test

| Field | Content |
|---|---|
| Requirement | RDM-226 (1); CLAUDE.md rule 3 |
| Where | `docs/plans/reports/m1-i1-fb-u1.md:47`, `:80`, `:82` |
| Scenario | At bdf3357, `timeout 600 uv run pytest tests/docs/test_publishable.py -q` exits 1: 1 failed, 69 passed. `test_tracked_files_are_publishable__RDM_226` reports `docs/plans/reports/m1-i1-fb-u1.md [user-path]`. The fix report quotes the harness Windows form (line 80) and the research-note URL (lines 47 and 82); `user` is no longer a placeholder and `ALLOWED_PATH_TEXT` has no entry for this file. The report's "404 passed" was run before the report was added. |
| Evidence | Run above, on a clean tree at bdf3357. Because of it, every mutant of the module is "killed" by the real-tree test; the mutant results below were taken with that test deselected. |
| Suggested fix | Reword the three quotes in the report to describe the forms without spelling them (an error correction of a record), rather than adding a fourth file-tied entry; run the whole module after the last file is written. |

### FB-U1-R2 (should-fix): the file-tied harness entries hide any name that begins with `user`

| Field | Content |
|---|---|
| Requirement | RDM-226 (1); U1-F7 |
| Where | `tests/docs/test_publishable.py:55` to `:77` (`_HARNESS_WIN`, `_HARNESS_POSIX`, `_HARNESS_DASH`), `:181` |
| Scenario | The entries are removed from the text by plain `str.replace` and end at the name with no separator. In `m1-i1-task-01.md` or this review file, a later edit (or, when the scanner is reused on history, an older version of the same path) that holds a real account whose name starts with `user`, in any of the three forms, is not reported: removing the entry (`/Users/` and the name `user`) leaves only the rest of the name, which no pattern sees. |
| Evidence | Probe `test_allow_text_prefix_hides_real_name`, 6 cases (`/Users/`, `C:\Users\`, `c--Users-` and `-Users-` each followed by `user` plus the invented name, and `/Users/` plus `username`, in the two listed files): each returned `[]` where `[(rel, 'user-path')]` was expected. Today no tracked file is affected (the owner's login does not start with `user`; checked at run time, not printed). What follows the entries in those files today is only a separator or a backtick (`\Users\<user>\`, `-Users-<user>-`, and one each of `/Users/<user>` and `\Users\<user>` before a backtick, where `<user>` is the name `user`), so each entry can carry its terminator. |
| Suggested fix | Give each entry its closing character (`\Users\<user>\`, `-Users-<user>-`, and the backtick-ended quotes), or match entries as a pattern that requires a separator after the name; add a planted case of `user` plus a name in a listed file that must be reported. |

### FB-U1-R3 (should-fix): forms the scanner still misses, which matter for the history scan

| Field | Content |
|---|---|
| Requirement | RDM-226 (1); Task 4 reuses the scanner on every blob |
| Where | `tests/docs/test_publishable.py:120` to `:132` |
| Scenario and evidence | Probe `test_other_forms`, each `[]` where a `user-path` was expected: (a) lower-case `/users/<name>/` (macOS is case-insensitive, so typed paths take this form; the POSIX pattern has no `re.I`, the Windows one has); (b) a Windows path with no drive letter, `\Users\<name>\` (as after `\\host\c$`); (c) a Windows path escaped twice, four backslashes per separator (JSON inside a JSON string, as in pasted tool logs; the pattern allows one or two); (d) the harness form escaped once, `Temp\\claude\\<hex>`; (e) a dashed name followed by a character outside the lookahead set, such as `=`, `#`, `|`, `!`, `*` or a non-ASCII dash. For (e) the lookahead adds nothing: the name class is greedy and the lookbehind already rules out `bar-Users-guide`, so dropping the lookahead or ending the name at any non-name character reports these. |
| Suggested fix | Add `re.I` to the POSIX and dashed patterns (with a check that the tree still passes), make the drive letter optional and allow `\{1,4}` separators in the Windows and harness patterns, and drop the dashed lookahead; plant each form. |

### Nits

| ID | Where | Point |
|---|---|---|
| FB-U1-R4 | `tests/docs/test_publishable.py:150` | A file with a NUL in its first 8 KB, or UTF-16 without a BOM, is never text-scanned. History today has no such blob (0 of 1,633 blobs have a NUL; none has a BOM), so this matters only if the history scan meets one; scanning binaries as Latin-1 text would close it. |
| FB-U1-R5 | `tests/docs/test_publishable.py:172` | The removed-file hash is taken from working-tree bytes. With `* text=auto eol=lf` the bytes equal the blob on every platform today; the history scan should hash the blob itself. |
| FB-U1-R6 | `CODE_OF_CONDUCT.md`, attribution | It names one change to the template (the contact address); the Enforcement section also adds the paragraph on GitHub's tools. Name both, as U1-N1 asked for any change. |

### Re-review: checked and found sound

- Each finding's fix holds. 16 mutants, each run on a copy of the module with the real-tree
  test deselected, all killed by a unit test: symlink followed; UTF-16 branch removed; LE BOM
  only; hash check removed; harness rule removed; harness rule POSIX only; harness id length
  raised; `-home-` rule removed; allow text applied to every file; whole file skipped when an
  entry is present; the old POSIX lookbehind restored; the dashed end-of-text case dropped;
  the `-home-` and `-Users-` lookbehinds loosened; `user` restored as a placeholder; `~` and
  `{` restored as prefixes.
- `REMOVED_HASHES`: each equals the SHA-256 of the file's last committed blob before 8f4d02a
  and the table in the Task 1 report; each path has one blob version in all history.
- Privacy: the owner's full name, each name part as a word, email, its local part and login,
  read at run time and never printed: 0 tracked files in each check (text), 0 in a
  byte-level check. `THIRD_PARTY_EMAILS` is empty and the audit record no longer holds the
  address; older commits still do, for Task 4's replace-text file as the report says.
- Speed: seven 1 MB adversarial inputs (a long dashed name with a bad end, many such runs,
  repeated `/Users/`, `-Users--Users-`, `Temp/claude/` with a long tail or repeated, repeated
  `-home-`) each scan in well under 5 s.
- The harness rule finds the macOS and Linux session folder and the Windows hex id; the one
  allow entry for it is the exact uid form in the plan review.
- `CODE_OF_CONDUCT.md`: the Enforcement text is accurate for a personal-account repository
  and gives no address; "official e-mail address" is restored. README: "What it is designed
  to do" opens with the planned-capabilities sentence and uses "will"; the notice and table
  are unchanged.

## Re-review of FB-U1b

Commit 7b95a1d (CH-020), report `docs/plans/reports/m1-i1-fb-u1b.md`. Counts: 0 must-fix,
1 should-fix, 3 nits. Probes ran under `tests/_review_u1c/` (deleted before this section was
committed) and use only the module's invented name; nothing found was printed.

### FB-U1b-R1 (should-fix): a dashed folder name after another segment is not reported

| Field | Content |
|---|---|
| Requirement | RDM-226 (1); invariant cases a and c of the FB-U1b dispatch |
| Where | `tests/docs/test_publishable.py:129`, `:130` (`_DASHED_USERS`, `_DASHED_HOME` lookbehinds) |
| Scenario | Claude Code names a project folder after the full working directory, so case a's "any preceding segment" also appears in dashed form. `scan_blob` returns `[]` for: `-mnt-c-Users-<n>-proj` (a project under WSL's `/mnt/c/Users/<n>`), `-System-Volumes-Data-Users-<n>-proj` (the firmlink path), `-var-home-<n>-proj` (Silverblue), `--wsl--Ubuntu-home-<n>-proj` (a WSL distro opened from Windows). The lookbehinds reject a letter before `-Users-` and a letter or `-` before `-home-`, which is what keeps `bar-Users-guide` and `--home-dir` out, but it drops these too. The slash forms of the same paths are planted and pass (`wsl`, `firmlink`, `silverblue`). |
| Evidence | Probe `test_probe[wsl_dashed, firmlink_dashed, silverblue_dashed, wsl_unc_dashed]`: each `assert []` failed. Not must-fix: the owner works on macOS, so the tree and its history hold the plain `-Users-<n>` form, which is covered; the miss matters for a contributor on WSL or Silverblue and for the scanner's reuse. |
| Suggested fix | Add the known prefixes as explicit alternatives before the lookbehind check (for example `-mnt-[a-z]-Users-`, `-System-Volumes-Data-Users-`, `-var-home-`, `-Ubuntu[^-]*-home-` or any `--wsl[^-]*--[^-]+-home-`), each with a plant; or state the limit in the module docstring. |

### Nits

| ID | Where | Point |
|---|---|---|
| FB-U1b-R2 | `tests/docs/test_publishable.py:135` | The session rule needs a separator after the uid, so `/private/tmp/claude-<uid>` at the end of a line or before a space or backtick is not reported (probe `harness_no_trailing`, `harness_end`). The uid is low-sensitivity; `{_SEP}` could become `(?![0-9])` after the digits. The exact-text test's `/tmp/claude-<uid>/` entry also lets the mutant `claude-\d{2,}` survive (uid 0 to 9 only, harmless). |
| FB-U1b-R3 | `tests/docs/test_publishable.py:117`, `:138` | Forms still outside the invariant, none plausible in this tree: percent-encoded `%2FUsers%2F<n>`, eight backslashes per separator (JSON escaped three times), `~<n>/`, and an address written `<n>%40<domain>`. Record as known limits in the docstring if Task 4 reuses the scanner unchanged. |
| FB-U1b-R4 | `tests/docs/test_publishable.py:130`, `:144` | Surviving mutants: dropping `re.I` from `_DASHED_HOME` alone (every `-home-` plant is lower case; the upper-case line in the allowed-text test is a placeholder), and making placeholder names case-sensitive (safe direction: stricter). Neither form is real (Claude Code keeps the path's case), so a plant of `-HOME-<n>` is optional. |

### Re-review: checked and found sound

- The module passes on Python 3.13 and 3.12 (129 passed each, about 5 s).
- Invariant cases a to g: each listed plant was confirmed by reading the rule; extra probes
  passed for `/USERS/<n>`, `C:\Users\<n> Smith\`, `_` before `-Users-<n>`.
- Allow entries: containment is exact (a match must lie inside one occurrence); a covered match
  cannot shadow a following path, because `finditer` resumes at the separator after the name;
  placeholder names stop at the next separator, so `%USERNAME%;C:\Users\<n>` and
  `$HOME:/Users/<n>` still report the real path. Entries never apply to emails.
- Mutants (10, each on a copy of the module with the real-tree and listed-text tests
  deselected): killed are escaped slash removed from `_SEP`, `_SEP` limited to three
  backslashes, the email lookbehind removed, the removed-path check dropped, the session rule
  ignoring entries; surviving are the four in R2 and R4 plus a NUL window of 16 bytes
  (FB-U1-R4, out of scope by the dispatch) and `\w` for `[^\W_]` in the `-Users-` lookbehind
  (equivalent in practice).
- `scan_blob` for history: run over every blob reachable from all refs (`git rev-list
  --objects --all` piped through `git cat-file --batch`), 1,644 blobs in about 4 s, with no
  error; it reports the old forms Task 4 is to rewrite (counts only, not printed).
- The five reworded records: each change replaces a quoted name or directory with `<user>`,
  `<dir>` or `<uid>` and keeps the meaning (where the name matters, the prose says it is
  `user`); line counts are unchanged, so cited line numbers still hold. The plan review's
  `<uid>` is the only change there. `CODE_OF_CONDUCT.md` names both changes to the template.
- Privacy: the owner's full name, each name part as a word, email, its local part and login,
  read at run time and never printed: 0 tracked files in each check, and 0 hits in each file
  of 7b95a1d; the login is not a placeholder name or prefix.

## Audit

| Finding | Outcome |
|---|---|
| U1-F1 to U1-F7, U1-F9, U1-N1, U1-N2 | Fixed in FB-U1 (bdf3357, CH-019); re-reviewed |
| U1-F8 | Fixed in FB-U1: the Code of Conduct says GitHub's reporting tools reach GitHub Support on a personal-account repository, and names the issue route to ask for a private channel. Whether to add a project contact address is put to the owner |
| U1-N3 | Noted: Task 1's removals landed in the Task 3 commit (shared index); the coordinator commits by path from here on |
| U1-N4 | Accepted: the link must name an account; its form is checked |
| FB-U1-R1 (must-fix), R2, R3, R5, R6 | Fixed in FB-U1b (7b95a1d, CH-020) against the written invariant (second round); re-reviewed with no must-fix |
| FB-U1-R4 | Accepted out of scope: binary and BOM-less UTF-16 files are not text-scanned (stated in the module docstring); the history holds none |
| FB-U1b-R1 | Deferred to the end of I1, fixed before the completion checks: dashed project-folder forms behind another prefix (`-mnt-c-Users-`, `-System-Volumes-Data-Users-`, `-var-home-`, `--wsl--<distro>-home-`). Not a blocker for Task 4: the development machine produces only the plain `-Users-` form, which is caught, and Task 4's history check also searches for the owner's own strings read at run time |
| FB-U1b-R2 to R4 | Deferred with FB-U1b-R1 to the end of I1 |

## Re-review of FB-U1b-R (third round)

Commit 56b48b2, report `docs/plans/reports/m1-i1-fb-u1b-r.md`. Counts: 0 blocker, 0 major, 2 minor
(both verified). Probes ran as scratch scripts that load `scan_blob` from the module by path (new
rule from the tree, old rule from a scratch worktree at `56b48b2^`, removed afterwards); they use
only the invented name `patricia` and print `<N>` in its place. Nothing was written under `tests/`.

### The four findings

| Finding | Outcome | Evidence |
|---|---|---|
| FB-U1b-R1 (dashed folder behind a prefix) | Fixed | New rule reports the dashed form of each listed prefix followed by a name (the `/mnt/<drive>/Users` and `<drive>:\Users` forms, the firmlink and other-volume forms, Silverblue's `/var/home`, a name in upper case, and both WSL forms including a distro with dashes or a dot in its version); the old rule at `56b48b2^` reports none of them. Each probe used a placeholder or an invented name. |
| FB-U1b-R2 (session folder at line end) | Fixed | New rule reports `/private/tmp/claude-<uid>` at end of text, before a space, inside backticks, and uid `0`; the old rule reports none. `/tmp/claude-<uid>` and `/tmp/claude-$UID/` stay unreported. |
| FB-U1b-R3 (forms outside the scanner) | Fixed for `%2F`, `%5C`, `%40` (new rule reports `file:%2F%2F%2FUsers%2F<N>%2Fx`, `C:%5CUsers%5C<N>`, `<N>%40corp.test`, `%2fUsers%2f<N>` in lower case, `<N>%40CORP.test`; old rule reports none of the first three); the rest named as limits, with two inaccuracies (FB-U1b-R-F2) | Eight and five backslashes, `~<N>/`, `/`, `%252F` and `&#47;` are not reported, as the docstring says for the first three. |
| FB-U1b-R4 (surviving mutants) | Fixed | `-HOME-<N>` is reported and the placeholder-case line is in the allowed-text test; I did not re-run the 25 mutants, the planted-fault table in the report is consistent with the plants I probed (old rule at `56b48b2^` reports every new plant of R1 to R3). |

### Invariant cases still hold

Not reported by the new rule (36 ordinary strings): `bar-Users-guide`, `--home-dir`,
`my-home-page`, `power-users-group`, `set-home-dir`, `--set-home-dir`, `--no-home-dir`, `--home`,
`--var-home-dir`, `my-var-home-page`, `a-mnt-c-Users-guide`, `x-c-Users-guide`, `--wsl-home-page`,
`--wsl-localhost-home-page`, `the-Volumes-Data-Users-guide`, `-Volumes-x`, `tmp-claude-<uid>-x`,
`/tmp/claude-code/x`, `claude-3-5-sonnet-20241022`, `claude-opus-4`, `claude-code-1.2.3`,
`claude-agent-sdk`, `claude-1.5-opus`, `uv pip install claude-3`, `version 1.2.3-home-grown`,
`a%2Fb%2Fc`, `50%5Cx`, `width 100%40 px`, `user@@x`, `see ~5/10`, a bare `-Users-`, `-home-`,
`-var-home-`, `-mnt-c-Users-` (no name), `--wsl--A-home-` (no name) and `Temp/claude/abc`. The
placeholder lines (`/mnt/c/Users/someone/x`, `-mnt-c-Users-someone-x`, `-var-home-runner-x`,
`--wsl--Ubuntu-home-someone-x`, `-Volumes-Data-Users-x-y`, `-System-Volumes-Data-Users-<name>`) are
not reported either.

### New findings

#### FB-U1b-R-F1

| Field | Content |
|---|---|
| ID | FB-U1b-R-F1 |
| Severity | minor |
| Status | confirmed |
| Requirement | RDM-226 (1); invariant case c ("ordinary words stay unreported") |
| Where | `tests/docs/test_publishable.py:150` to `:152` (`_DASHED_PREFIXED` alternatives 1 and 2), `:157` (`_HARNESS_PATH`) |
| Scenario | The scan reports prose that names no path: a one-letter word between dashes followed by `-Users-` and an ordinary word (the lookbehind only rules out a preceding letter or dash), a volume-like word between `-Volumes-` and `-Users-` (alternative 2 accepts any 1 to 64 name characters there), and the session-folder prefix followed by digits and a word, as in a model name (a session uid now matches wherever the digits end; the report names this as its deviation 6). Each is a false positive, so a contributor whose text holds one gets a failing publish check and must reword it or add an allow entry. (The literal probes are not quoted here: the scan reports them.) |
| Evidence | Probe: `scan_blob` returned a finding for each string above; the `56b48b2^` rule returned none for the first five (the last two were also not reported before only because the old rule needed a separator). None occurs in the tree (the whole-tree test passes). The report's allowed-text line proves `x-c-Users-guide` and `a-mnt-c-Users-guide` pass but not the space-preceded forms. |
| Suggested fix | Accept as the cost of the drive form (a real `/c/Users/<n>` folder looks the same) and say so in the docstring, or require a second dash-separated segment for the one-letter drive form; no code change is needed for the tree. |

#### FB-U1b-R-F2

| Field | Content |
|---|---|
| ID | FB-U1b-R-F2 |
| Severity | minor |
| Status | confirmed |
| Requirement | RDM-226; documents rule (docstring says what is true) |
| Where | `tests/docs/test_publishable.py:15` to `:22` (module docstring), `:624` to `:628` (the limits test) |
| Scenario | The docstring states "five or more backslashes per separator (JSON escaped four times; four are covered)". Four backslashes are JSON escaped twice (one, two, four, eight by repeated escaping), so the parenthesis is wrong, and eight backslashes (escaped three times) is the first real form not covered. Forms that are also not reported and not named: `/` for a slash (JSON written by an encoder that escapes non-ASCII or slashes), double percent-encoding `%252F`, an HTML entity `&#47;`, and the dashed form of a session folder (`-private-tmp-claude-<uid>-`, the folder Claude Code names for a working directory under that path; the uid is low-sensitivity). The limits test checks three substrings of the docstring only, so it cannot catch a wrong sentence. |
| Evidence | Probe: `C:` plus 8 backslashes, `Users`, 8 backslashes and the name: no finding; 5 and 4 backslashes: no finding and finding; `/Users/<N>`, `%252FUsers%252F<N>`, `&#47;Users&#47;<N>`, `-private-tmp-claude-<uid>-s-x`: no finding. |
| Suggested fix | Reword to "eight or more backslashes per separator (JSON escaped three times; four are covered)" or keep "five or more" without the parenthesis, and add the three encodings and the dashed session folder to the named limits. |

### Linear time

Timing of `scan_blob` on adversarial inputs of 0.3 to 1.4 million characters: `--wsl--` and
`-Volumes-` followed by long dash runs, dot runs, 60-character repeats (`-Volumes-a` plus 60
dots, 20,000 times), `--wsl--a` and `--wsl--a-home` repeated, `-mnt-` and `-mnt-c-Users`
repeated, `-a` repeated, `/tmp/claude-` plus 300,000 digits, 50,000 repeats of `/tmp/claude-<digit>`,
`%2F`, `%2FUsers` and `%2FUsers%2F` repeats, a 300,000-backslash run, `\Users` and six-backslash
`Users` repeats, `a%40` repeated, `a` x 300,000 then `%40`, and `%40` repeated. Every case ran in
0.00 to 0.13 s. No quadratic behaviour found; the 64-character bounds hold.

### Docstring limits against the code

Matches the code: tilde-user form (`~<N>/x` not reported), another prefix (the listed prefixes
are exactly the alternatives of `_DASHED_PREFIXED`), five or more backslashes (not reported, see
FB-U1b-R-F2 for the wording), an "@" in another encoding than `%40`. Percent forms are covered, as
the report says, and not listed as limits.

### Checked and sound

- `uv run pytest tests/docs/test_publishable.py -n 0 -p no:randomly`: exit 0, 167 passed (7 s),
  including the whole-tree test `test_tracked_files_are_publishable__RDM_226`; the tree passes
  with no allow entry added.
- Privacy: the owner's name, email, local part and login, read at run time through
  `git config --global` and `whoami` and never printed: 0 hits in the test file and the report.
- Scratch worktree removed; working tree otherwise unchanged; no files under `tests/` created.

### Audit

| Finding | Outcome |
|---|---|
| FB-U1b-R1 to R4 | Fixed in 56b48b2; re-reviewed with no blocker or major finding |
| FB-U1b-R-F1, FB-U1b-R-F2 | Open, minor; the coordinator decides fix now (docstring wording) or accept |

## Audit (third round)

| Finding | Outcome | Reason |
|---|---|---|
| FB-U1b-R1 to R4 | Fixed (`56b48b2`) | Re-review confirmed each against the rule at `56b48b2^`; the invariant's allowed texts still pass; the scan stays linear |
| FB-U1b-R-F1 | Accepted, no change | False positives in the safe direction: a publish check fails and the text is reworded or allowed; none occurs in the tree. Narrowing the drive or volume forms would reopen the misses R1 closed |
| FB-U1b-R-F2 | Fixed directly | The docstring now says one to four backslashes are covered (plain, escaped once, escaped twice) and names the other separator encodings and the dashed session folder as limits; its test checks each named limit |
| Correction to this file | Done | The re-review's evidence quoted the real session uid and literal probes that the tightened scan reports (the whole-tree test failed); they are now written as placeholders or described in words. The uid is the default first-user uid of a macOS machine, not an identity |

U1 has no open item; the FB-U1b deferral (RDM-226) is closed.
