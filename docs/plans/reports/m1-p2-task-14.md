# M1 P2 Task 14: Discovery (report)

Task: Task 14 of `docs/plans/2026-12-10-m1-p2-ingestion.md` (review unit U11). Requirements:
ING-010, ING-013, ING-015, ING-016, ING-017, ING-020, ING-021, ING-022, ING-023, ING-116,
ING-117 (and ING-012's overlap through `roots.claim`). Not committed; nothing pushed.

## Files

| File | State | What it holds |
|---|---|---|
| `src/retrellysrag/ingest/discover.py` | new | `discover`, `FoundFile`, `Skipped`, `Unreadable`, `Discovery`, `plain_path`, `GIT_FALLBACK_CODE`, `GIT_TIMEOUT_S`, `SKIP_LIST_MAX` |
| `src/retrellysrag/ingest/sniff.py` | new | `detect_format`, `SkipReason`, `is_text`, `format_by_extension`, `extension_of`, `TEXT_SNIFF_BYTES`, `LEGACY_OFFICE_EXTENSIONS`; the one wrapper of `puremagic` |
| `tests/ingest/test_discover.py` | new | 21 tests |
| `tests/ingest/test_formats.py` | new | 6 tests (8 items with the parametrized one) |
| `tests/support/discover_fixtures.py` | new | Byte builders (PDF, Office and EPUB zips, compound files, signatures), link and junction makers, `FakeEntry` and `add_entries` |

No file outside these was edited. `puremagic` was already in `pyproject.toml` (`>=2.3,<3`, MIT, Task 5).

## Items handed over

| Item from the dispatch | How it was met | Test |
|---|---|---|
| A link loop must never raise `RuntimeError` on 3.12 | Roots are resolved with `os.path.realpath(strict=True)`; links are never resolved with `Path.resolve`; a followed link whose `stat` fails (ELOOP) is counted in `links_skipped` | `test_link_loop_cut_and_counted__ING_013` (self-link and self-link root); fault F9 run on 3.12 |
| Use `roots.claim`, `assign_uris`, `Root`, `CaseRule` (Task 12) | Each root's walk goes through `assign_uris` (collisions and undecodable names) and all walks through `claim` (owner, merged tags, unreadable) | `test_overlapping_roots_give_one_file_owned_by_first__ING_012`, `test_case_collision_keeps_first_and_warns__ING_013` |
| `run_git` (SEC-093) | `git ls-files` runs only through `security.gitcmd.run_git` | `test_folder_in_work_tree_honours_gitignore__ING_015` (argument spy) |
| `puremagic` named by the plan | In `pyproject.toml`; wrapped only in `sniff.py` | `test_encrypted_and_archive_detected_by_content__ING_022` |
| Tests that start `git` marked `slow` | The three git tests are `slow` | (markers) |
| Junctions on Windows, long paths, no skip outside `tests/ingest` | Junction branch made with `_winapi.CreateJunction`; long-path test builds a path over 260 characters on every system | `test_links_and_junctions_not_followed_unless_asked__ING_013`, `test_long_paths_on_windows__ING_010` |

## Requirements now covered by passing tests

| ID | Test(s) |
|---|---|
| ING-010 | `test_include_exclude_and_excluded_dirs_not_descended__ING_010`, `test_found_file_fields__ING_010`, `test_long_paths_on_windows__ING_010` |
| ING-012 (through `claim`) | `test_overlapping_roots_give_one_file_owned_by_first__ING_012` |
| ING-013 | `test_unavailable_root_and_missing_file_root_change_nothing__ING_013`, `test_links_and_junctions_not_followed_unless_asked__ING_013`, `test_link_loop_cut_and_counted__ING_013`, `test_unreadable_subfolder_and_file_keep_their_sources__ING_013`, `test_undecodable_names_skipped_and_counted__ING_013`, `test_case_collision_keeps_first_and_warns__ING_013`, `test_vanished_root_between_resolve_and_walk_is_unavailable__ING_013` |
| ING-015 | `test_folder_in_work_tree_honours_gitignore__ING_015`, `test_git_failure_falls_back_with_a_notice__ING_015` |
| ING-016 | `test_retrellysignore_applies_below_its_folder__ING_016`, `test_ignore_rule_file_that_cannot_be_read_closes_its_folder__ING_016`; in a work tree inside the ING-015 test |
| ING-017 | `test_default_excludes_and_explicit_file_override__ING_017`, `test_data_home_and_corpus_dirs_never_walked__ING_017`, `test_data_home_in_work_tree_not_listed__ING_017` |
| ING-020 | `test_oversize_file_skipped_too_large__ING_020` |
| ING-021 | `test_content_wins_over_extension__ING_021`, `test_legacy_extension_with_text_content_is_text__ING_021` |
| ING-022 | `test_skip_reasons_and_list_cap__ING_022`, `test_encrypted_and_archive_detected_by_content__ING_022`, `test_parsers_available_from_registry_and_extras__ING_022` |
| ING-023 | `test_unknown_text_ingested_as_plain_text__ING_023` |
| ING-116 | `test_legacy_office_never_parsed__ING_116` |
| ING-117 | `test_extension_table_matches_spec__ING_117` |

The plan's requirement map names one test per ID; every named test exists with the map's name and
file.

## Red runs

1. **Collection (API only).** Tests written before `discover.py` existed; run with
   `uv run pytest tests/ingest/test_discover.py tests/ingest/test_formats.py -n 0 -p no:randomly -q`:
   `ModuleNotFoundError: No module named 'retrellysrag.ingest.discover'`, 2 errors during
   collection, exit 2. This shows only that the API is new.
2. **Behaviour (sniff).** In this session `sniff.py` was drafted before its tests. It was then moved
   out of the tree, the tests were written, and they were run against a stub `sniff.py` with the
   same API whose `detect_format` decides by extension alone (and `discover.py` real). Command as
   above with `-m "not slow"`. Result, exit 1, `10 failed, 15 passed, 1 skipped`:
   - `test_content_wins_over_extension__ING_021`: `assert 'text' == 'pdf'` (a PDF named `.txt`)
   - `test_encrypted_and_archive_detected_by_content__ING_022`: `assert 'pdf' == 'encrypted'`
   - `test_unknown_text_ingested_as_plain_text__ING_023`: `assert 'text' == 'binary'` (a NUL in the head)
   - `test_legacy_office_never_parsed__ING_116`: `assert 'text' == 'legacy_office'`
   - `test_legacy_extension_with_text_content_is_text__ING_021[.doc|.xls|.ppt]`: `assert 'text' == 'rtf'`
   - `test_skip_reasons_and_list_cap__ING_022`: `blob.dat`, `bundle.zip`, `song.mp3`, `old.doc` found instead of skipped
   - `test_include_exclude_and_excluded_dirs_not_descended__ING_010` and
     `test_vanished_root_between_resolve_and_walk_is_unavailable__ING_013` failed on test bugs (an
     expectation that left out `c.tmp` in the flat walk; a spy that broke on `shutil.rmtree`'s
     `scandir(fd)`), both fixed in the tests.
3. **Behaviour (discover).** `discover.py` came after its tests (red 1). Its behaviour reds are the
   planted faults below, each a one-line change that a named test fails on.

## Planted faults

Each fault was run in a scratch worktree at `HEAD` (`git worktree add --detach <dir> HEAD`) with
the five files of this task copied in, one fault at a time, the file restored after each:
`PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<dir>/src:<dir> .venv/bin/python -m pytest -p no:randomly -p no:cacheprovider -n 0 -q -x <tests>`.
The unmodified copy passed there (29 passed) before the worktree was removed. Every result below is
"the named test fails" (pytest exit 1, `1 failed`).

| ID | Fault (one line in `src/`) | Test that fails |
|---|---|---|
| F1 | an excluded directory is descended (`excluded` checked for files only) | `test_include_exclude_and_excluded_dirs_not_descended__ING_010` |
| F2 | the `never_walk` identity check on entering a folder removed | `test_data_home_and_corpus_dirs_never_walked__ING_017` |
| F3 | `inside_never` for a followed link removed | `test_data_home_and_corpus_dirs_never_walked__ING_017` |
| F4 | a root inside the data home walked | `test_data_home_and_corpus_dirs_never_walked__ING_017` |
| F4b | a file root inside the data home found | `test_data_home_and_corpus_dirs_never_walked__ING_017` |
| F5 | the git listing ignores `never_walk` | `test_data_home_in_work_tree_not_listed__ING_017` |
| F6 | links always followed | `test_links_and_junctions_not_followed_unless_asked__ING_013` |
| F7 | no visited-folder cut | `test_link_loop_cut_and_counted__ING_013` |
| F8 | a followed link whose `stat` fails recorded unreadable, not counted | `test_link_loop_cut_and_counted__ING_013` |
| F9 | root resolved by `Path(...).resolve(strict=True)`; run with `uv run --isolated --python 3.12` | `test_link_loop_cut_and_counted__ING_013` fails on 3.12 with `RuntimeError: Symlink loop from ...`; passes on 3.13 (OSError there); restored code passes on 3.12 |
| F10 | a folder root with no case rule walked | `test_unavailable_root_and_missing_file_root_change_nothing__ING_013` |
| F11 | a file root that names a folder accepted | `test_unavailable_root_and_missing_file_root_change_nothing__ING_013` |
| F12a | git never used | `test_folder_in_work_tree_honours_gitignore__ING_015` |
| F12b | the fallback notice dropped | `test_folder_in_work_tree_honours_gitignore__ING_015` |
| F13 | `.gitignore` files above the root not read in the fallback | `test_folder_in_work_tree_honours_gitignore__ING_015` |
| F14 | `.git/info/exclude` not read | `test_folder_in_work_tree_honours_gitignore__ING_015` |
| F15 | `.gitignore` read outside a work tree | `test_folder_in_work_tree_honours_gitignore__ING_015` |
| F16 | `ls-files` without `-- .` | `test_folder_in_work_tree_honours_gitignore__ING_015` |
| F17a | `.retrellysignore` not read in the walk | `test_retrellysignore_applies_below_its_folder__ING_016` |
| F17b | `.retrellysignore` not read under the git listing | `test_folder_in_work_tree_honours_gitignore__ING_015` |
| F18 | default excludes off | `test_default_excludes_and_explicit_file_override__ING_017` |
| F19b | a file root filtered by the default excludes | `test_default_excludes_and_explicit_file_override__ING_017` |
| F20 | size limit off | `test_oversize_file_skipped_too_large__ING_020` |
| F20b | size limit off by one | `test_oversize_file_skipped_too_large__ING_020` |
| F21 | skip list capped at 1,001 | `test_skip_reasons_and_list_cap__ING_022` |
| F21b | `skipped_total` counts only the listed | `test_skip_reasons_and_list_cap__ING_022` |
| F22 | an image without the OCR extra `unsupported_format` | `test_skip_reasons_and_list_cap__ING_022` |
| F22b | a format with no parser treated as found | `test_skip_reasons_and_list_cap__ING_022` |
| F22c | `unsupported_format` without its extension | `test_skip_reasons_and_list_cap__ING_022` |
| F23 | an unreadable folder dropped silently | `test_unreadable_subfolder_and_file_keep_their_sources__ING_013` |
| F24 | an unreadable rule file read as no rules | `test_ignore_rule_file_that_cannot_be_read_closes_its_folder__ING_016` |
| F25 | the undecodable-name check removed | `test_undecodable_names_skipped_and_counted__ING_013` |
| F26 | the collision warning dropped | `test_case_collision_keeps_first_and_warns__ING_013` |
| F28 | a root gone between resolve and listing is empty, not unavailable | `test_vanished_root_between_resolve_and_walk_is_unavailable__ING_013` |
| F29a | `TimeoutExpired` from git not caught | `test_git_failure_falls_back_with_a_notice__ING_015` |
| F29b | git's exit status ignored | `test_git_failure_falls_back_with_a_notice__ING_015` |
| F30 | the hooks directory's `ValueError` swallowed | `test_git_failure_falls_back_with_a_notice__ING_015` |
| F31 | a file whose head cannot be read dropped | `test_unreadable_subfolder_and_file_keep_their_sources__ING_013` |
| F33 | `FoundFile.tags` from the owner only | `test_overlapping_roots_give_one_file_owned_by_first__ING_012` |
| F34 | `include` ignored | `test_include_exclude_and_excluded_dirs_not_descended__ING_010` |
| F35 | `recursive = false` ignored | `test_include_exclude_and_excluded_dirs_not_descended__ING_010` |
| F36 | a nested work tree keeps the outer rules | `test_folder_in_work_tree_honours_gitignore__ING_015` |
| S1 | extension wins over content | `test_content_wins_over_extension__ING_021` |
| S2 | any Office-typed zip is `docx` | `test_content_wins_over_extension__ING_021` |
| S2b | a plain zip under `.docx` is `docx` | `test_content_wins_over_extension__ING_021` |
| S3 | the PDF tail not read (seek to 0) | `test_encrypted_and_archive_detected_by_content__ING_022` |
| S4 | `EncryptedPackage` not seen | `test_encrypted_and_archive_detected_by_content__ING_022` |
| S4b | an encrypted zip member not seen | `test_encrypted_and_archive_detected_by_content__ING_022` |
| S5 | a legacy extension not decisive for a compound file | `test_legacy_office_never_parsed__ING_116` |
| S5b | legacy streams not `legacy_office` | `test_legacy_office_never_parsed__ING_116` |
| S6 | NUL rule off | `test_unknown_text_ingested_as_plain_text__ING_023` |
| S8 | `unknown_text_as_plaintext` ignored | `test_unknown_text_ingested_as_plain_text__ING_023` |
| S9 | a UTF-16 BOM refused under a text extension | `test_unknown_text_ingested_as_plain_text__ING_023` |
| S9b | a UTF-16 BOM accepted under an unknown extension | `test_unknown_text_ingested_as_plain_text__ING_023` |
| S10 | extension matched with case | `test_extension_table_matches_spec__ING_117` |
| S10b | a dot-file's name read as an extension | `test_extension_table_matches_spec__ING_117` |
| S11 | an archive signature `unsupported_format` | `test_encrypted_and_archive_detected_by_content__ING_022` |
| S12 | an image signature `unsupported_format` | `test_content_wins_over_extension__ING_021` |
| S13 | a legacy extension with text content `legacy_office` | `test_legacy_extension_with_text_content_is_text__ING_021` |
| S14 | `msg` not recognised | `test_content_wins_over_extension__ING_021` |
| S15 | `epub` not recognised | `test_content_wins_over_extension__ING_021` |
| S16 | ING-104's stray-byte rule off | `test_unknown_text_ingested_as_plain_text__ING_023` |

The first fault pass found five survivors, now closed:
- F3: the link pointed at the data home itself, which the identity check on entry already catches. The test now also links into a folder inside it, and links a file there.
- S3: the padded PDF was shorter than the 64 KiB tail. It is now padded with 100 KiB.
- S10b: there was no dot-file assertion. `format_by_extension(".py") is None` is now asserted.
- S16: not planted, because the source held a literal U+FFFD. It is now the escape, and a stray-byte assertion was added.
- F19: the file root's `defaults` stack was dead code; it was removed, and F19b is the guard.

A defensive strip of a UTF-8 sequence cut at the end of the head changed no outcome, since ING-104's decoder keeps such a head as text, so it was removed rather than kept untested.

**Not run locally:** the Windows-only branches. These are the extended-length path form (`_fs` does nothing on POSIX), the junction branches, and the `msvcrt` lock and the `scandir` and `open` refusals used in place of permission bits. They run only on the Windows CI legs. The Linux branches of the undecodable-name and collision tests create real names, which macOS refuses. On macOS those two tests run through `add_entries` (fake directory entries), so F25 and F26 were run here against that path.

## Guards and branches for named failures

| Guard or branch | Failure it handles | Test | Fault |
|---|---|---|---|
| `never_walk` identity on folder entry; resolved ancestors for links, the root and file roots; per-directory check over the git listing | Stored originals ingested (ING-017) | ING-017 tests | F2, F3, F4, F4b, F5 |
| Visited-folder set | Link loop, second link into one folder | `test_link_loop_cut_and_counted__ING_013` | F7 |
| Link `stat` error counted | Self-loop ELOOP; RuntimeError on 3.12 | same | F8, F9 |
| Root `OSError` gives unavailable | Missing or unreadable root changes nothing | ING-013 unavailable tests | F10, F11, F28 |
| Unreadable subfolder, rule file or file in `unreadable` | Sources under them would otherwise be removed by sync | `test_unreadable_subfolder_and_file_keep_their_sources__ING_013`, `test_ignore_rule_file_that_cannot_be_read_closes_its_folder__ING_016` | F23, F24, F31 |
| git: absent, `OSError`, non-zero exit, timeout fall back with a notice; `ValueError` propagates | ING-015's fallback; SEC-093's hooks invariant | ING-015 tests | F12a, F12b, F29a, F29b, F30 |
| Independent exclusion stacks | A `!` rule in a `.gitignore` re-including `.env` | `test_default_excludes_and_explicit_file_override__ING_017` | F18 |

Error classes at the discovery boundary (also in the module docstring):

- **Unavailable:** any `OSError` on the root.
- **Recorded unreadable, sources kept:** an `OSError` other than "gone" on a subfolder, a rule file or a file's `stat` or head.
- **Not found:** `FileNotFoundError` or `NotADirectoryError` after listing.
- **Fallback with a notice:** git `FileNotFoundError` or other `OSError` at start, a non-zero exit, or `TimeoutExpired`.
- **Propagates:** git's `ValueError` (a hooks directory that holds anything), and anything else.

## Commands run and results

| Command | Result |
|---|---|
| `uv run ruff check` on the five files | All checks passed |
| `uv run ruff format --check` on the five files | 5 files already formatted |
| `uv run pytest --suite pipeline -q` (3.13) | 890 passed, exit 0 |
| `uv run --isolated --python 3.12 pytest tests/ingest/test_discover.py tests/ingest/test_formats.py -q` | 29 passed, exit 0 |
| `uv run pytest --serial tests/ingest/test_discover.py tests/ingest/test_formats.py` | 29 deselected, exit 5 (none of these tests is `serial`) |
| `uv run pytest tests/tools tests/config/test_process.py tests/api/test_engine.py tests/support/test_repo_parse.py tests/storage/test_protocols.py tests/docs/test_publishable.py -q` (guard scans, trace check, budget, publishable tree, after `git add -N` of the new files) | 956 passed, exit 0 |
| Durations (`-n 0 --durations=5`) | Longest call 0.07 s; the three git tests are 0.04 to 0.05 s locally and marked `slow` because they start `git` |

Other agents were working in the same tree, so the full `uv run pytest` and the whole-tree
`--serial` run were not made; the coordinator runs them once per wave.

## Deviations and assumptions

1. **Interface additions** (plan, "Interfaces", the block for `ingest/discover.py`):
   - `FoundFile.tags` (default `()`) carries the tags `claim` merges (ING-012). The plan's `FoundFile` has no place for them, and Task 27 needs them.
   - `Discovery.unreadable: tuple[Unreadable, ...]` (default `()`): files and folders that exist but cannot be read now, each with its `canonical_uri` (for a folder, the prefix of its sources).
     - Why: ING-013 ("Its sources are neither changed nor removed") and ING-292, and `claim`'s own `unreadable` class (U8-R3).
     - Why a separate field: the skipped list is capped at 1,000, so an unreadable file past the cap would otherwise look removed.
   - `detect_format` takes a keyword `unknown_text_as_plaintext` (ING-023's key). Its return is a `str` that is a `SkipReason` (a `StrEnum`) for a skip.
2. **Notice code for ING-015's fallback.** ING-352 names no notice for "git could not be used, the folder was read without the global excludes". The fallback emits `Notice("ING_GIT_UNAVAILABLE", ...)` directly, with a message that names the root and the cause. The catalog declares `ING_GIT_UNAVAILABLE` an error, so `make_notice` would refuse it. **Needs a decision by the owner of `ingest/codes.py` (Task 9):** either mark `ING_GIT_UNAVAILABLE` `also_notice=True` or add a notice code; `GIT_FALLBACK_CODE` is the one place to change.
3. **`git ls-files` pathspec.** The plan writes `-- <root>`. The call runs in the resolved root with `-- .`, which limits the listing to the root as well. An absolute pathspec fails as "outside repository" when the root's path holds a link (`/var` and `/private/var` on macOS).
4. **Zip member names are read with `zipfile`, not `security.zipcheck`.** The plan says "through `security.zipcheck`", but `check_zip` takes the whole file's bytes and applies the archive limits. Those limits belong to the parse (ING-103 refuses zip-based files under SEC-092 when a parser opens them). Detection reads only the central directory's names and flags, decompresses nothing and never uses a name as a path. A zip `zipfile` cannot read is `archive`. If the reviewer wants detection itself to apply SEC-092's limits, that is a call to `check_zip` with the whole file in memory.
5. **Skip-reason semantics the spec leaves open:**
   - `unsupported_format` covers a known signature with no parser (`.mp3`, `.exe` by `puremagic`), a compound file with no Office or Outlook stream, and a format whose parser module is not installed (plan choice 7). Its `detail` is the file's extension.
   - `binary` covers content with no known signature that is not text.
   - An encrypted Office zip, an encrypted PDF (`/Encrypt` in a trailer) and a compound file holding `EncryptedPackage` are `encrypted`. A password-protected plain zip is `archive`.
   - `needs_ocr_extra` is an image (ING-117's list) when neither the registry nor an extra's entry point serves `image`.
6. **"Decode as text" (ING-023).** The head is text when it holds no NUL and ING-104's decoder keeps it: no replacement, or UTF-8 with stray bytes whose other non-ASCII characters outnumber the replacements. Under a known text extension, a head that opens with a UTF-16 or UTF-32 byte-order mark may hold NUL bytes, since ING-104 decodes it. Under an unknown extension the NUL rule holds as ING-023 writes it.
7. **Collisions** of ING-019 are warnings (`ING_CASE_COLLISION`, both names in the message), not entries in `skipped`. ING-294's skip reasons do not list them.
8. **Undecodable names.** Each is a `Skipped` entry, reason `undecodable_name`, counted in `skipped_total`, with one `ING_NAME_UNDECODABLE` warning. `Skipped.path` is `folder:<root>:<escaped path>`; for every other skip it is the canonical URI.
9. **Links.** With `follow_symlinks`, a folder already walked is not walked again. That covers a loop and also a second link to one folder; each cut adds 1 to `links_skipped`. A followed link that leads nowhere also adds 1. ING-013 says only "skipped links are counted", and the plan says "the loop is cut at a directory already visited".
   - Ownership effect: the first path walked, in sorted order of names segment by segment, is the one `claim` sees. Where `/` sorts after a character in a sibling's name, that can differ from ING-012's "first in sorted order of the raw relative paths" for a file one root reaches through two links.
10. **Rule layers are independent.** A path is excluded when any of these excludes it: the default excludes, the root's `exclude`, the git rules, the `.retrellysignore` stack. A `!` rule re-includes only within its own source, so a `.gitignore` cannot bring back `.env`.
11. **Known differences of the in-house fallback** (in the docstring):
   - A tracked file named by a `.gitignore` is not listed (git lists it).
   - git's `safe.directory` and file-system-boundary rules are not applied.
   - A link to a folder that git lists is walked by the in-house walker with no `.gitignore`, unless the target holds `.git`.
12. **A file root inside the data home** finds nothing and is not unavailable. Its refusal with `ING_SOURCE_INVALID` is Task 31's, as the dispatch says.

## For Tasks 26, 28 and 32

- **Task 26 (acquisition).** `FoundFile.abs_path` opens as it is. On Windows it keeps the extended-length prefix only when the plain path is over 247 characters; `plain_path(p)` gives the form for the origin record (ING-061). `size` and `mtime_ns` come from discovery's `stat`, and ING-063's change check compares against them.
- **Task 28 (sync).**
  - Sources of `unavailable_roots` stay unchanged.
  - A source whose URI is in `Discovery.unreadable`, or under a folder entry's prefix (`<uri>/`), is kept and reported `ING_FILE_UNREADABLE`, never removed.
  - Undecodable entries and collisions are in `skipped` and `warnings`.
  - A file that is skipped now (for example `too_large`) is not in `files`. What happens to its existing source is Task 28's call; the spec does not say.
  - `FoundFile.tags` holds the merged tags.
- **Task 31 (start estimate, choice 18)** needs a stat-only walk with a 2 s budget checked between directories. `discover` always reads each file's head; a stat-only mode or a budget hook has to be added there (in `_RootWalk.walk` between folders and in the classify loop).
- **Task 32** reads `unavailable_roots`. Discovery opens no transaction and never hashes.

## Proposed rows for `docs/changes.md`

None: no plan, spec or kickoff text was changed. Deviations 1 and 2 may need a plan or catalog edit if the coordinator accepts them.

## Not completed

- The Windows-only branches were not run locally (above). CI's Windows legs are their first run.
- The notice-code question of deviation 2 is open for the coordinator.

## FB-U11

Fix round for review unit U11 (`docs/plans/reviews/m1-p2-u11-discovery.md`, findings U11-F1 to
U11-F14 as its Audit decides; U11-F15 in part). Not committed; nothing pushed. Python 3.13 on
macOS unless stated.

### Corrections to the sections above

- Line 5 and "Not completed": Task 14 is committed (`c0c9755`).
- Deviation 2 and "Not completed": the notice is `ING_GIT_FALLBACK` (`GIT_FALLBACK_CODE`),
  a catalog entry named by ING-015 and ING-352 (CH-103), not `ING_GIT_UNAVAILABLE`. The
  question of deviation 2 is settled.
- Deviation 9 no longer holds: a second path into one folder is walked, not cut (U11-F12).
- "For Tasks 26, 28 and 32", Task 31: the stat-only walk is `discover(..., known=...)`
  (CH-104), below.

### Files

| File | Change |
|---|---|
| `src/retrellysrag/ingest/discover.py` | `KnownFile`, `known=`, `MAX_PATHS_PER_FOLDER`; the git listing checks each folder before reading in it, lists nested repositories by their own call, checks folders when git warns; loop and second-path rules; `.git` files and `commondir` read only when regular; docstring |
| `src/retrellysrag/ingest/sniff.py` | PDF header at offset 0 (or under `.pdf`); the standard security handler's empty-password check (R2 to R5); compound-file directory reader; zip central directory read as bytes with a bound; `zipfile` no longer imported; docstring |
| `tests/ingest/test_discover.py` | 11 new tests; 4 changed (below). 32 functions, 33 items |
| `tests/ingest/test_formats.py` | 6 new tests; 1 line changed (`late.bin` to `late.pdf`). 12 functions, 17 items |
| `tests/support/discover_fixtures.py` | `cfb_bytes` builds a real compound file (root storage, sub-storages, trailing bytes); `raw_zip`; `add_entries` compares `normcase(plain_path(realpath))` |

### Findings

| Finding | Fix | Test | Red run or planted fault |
|---|---|---|---|
| U11-F1 | The spy fires once (`fired` list), so `rmtree`'s own `os.walk` listing passes through. The test is parametrized `walk-rmtree`, which sets `shutil._use_fd_functions = False` (read at call time on 3.12 and 3.13) and runs the walk-based `rmtree` Windows has, on every system | `test_vanished_root_between_resolve_and_walk_is_unavailable__ING_013[platform-rmtree, walk-rmtree]` | Old spy condition (`root.exists()`): `[walk-rmtree]` fails (RecursionError path). Fault F28 (root gone read as empty): both items fail |
| U11-F2 | `add_entries` compares `os.path.normcase(plain_path(os.path.realpath(p)))` on both sides | `test_case_collision_keeps_first_and_warns__ING_013` (unchanged) | Windows only; see "Windows" below |
| U11-F3 | `_git_listing` returns whether git wrote to stderr. If it did, `check_folders` walks the listed tree's folders with the in-house rules (`dirs_only`: rule files only, no other file). Each folder it cannot list, or whose rules it cannot read, goes to `unreadable` and to `blocked`; `listed` takes nothing under a blocked folder. Done for the root and for each nested repository's own call. Language-independent: it reads no message text | `test_unreadable_untracked_folder_in_work_tree_kept__ING_013` (`slow`) | Red on old code: `assert [] == [('sub', 'folder:top:sub', True)]`. Faults F3 (`if warned` off), F3b (nested check off), F3c (no de-duplication) each fail it |
| U11-F4 | `%PDF-` at offset 0 is a PDF; later within 1 KiB only under `.pdf` | `test_pdf_mark_inside_text_is_not_a_pdf__ING_021` | Red: `assert 'pdf' == 'markdown'`. Fault F4 (`mark >= 0`) fails it |
| U11-F5 (in part) | `_pdf_encrypted` reads the encryption dictionary (head, tail, then a chunked scan of the file; or inline in the trailer) with a small PDF lexer. It also reads the trailer's first `/ID`. It applies ISO 32000's user-password check for the empty password: revisions 2 to 4 with MD5 and RC4 (in Python), revision 5 with SHA-256. An empty password that opens the file gives `pdf`. Revision 6, other handlers and an unreadable dictionary stay `encrypted` | `test_pdf_with_owner_password_only_is_a_pdf__ING_022[RC4-40, RC4-128, AES-128, AES-256-R5]`, `test_pdf_encryption_the_check_cannot_read_is_encrypted__ING_022`, `test_pdf_encryption_dictionary_found_anywhere__ING_022` | Red: 4 items, `assert 'encrypted' == 'pdf'`. Faults F5a to F5g each fail (table below) |
| U11-F6 | `is_dir` from the `lstat` already made (`S_ISDIR`), not from git's trailing `/` | `test_gitlink_folder_listed_with_and_without_git__ING_015` (`slow`) | Red: `assert {'a.md'} == {'a.md', 'nested/n.md'}`. Fault F6 fails it |
| U11-F7 | A listed folder holding `.git` (an untracked nested repository or a gitlink) is listed by its own `git ls-files` in that folder (`folder_in_listing` then `git_tree`). If that call fails, only that folder falls back, with its own `ING_GIT_FALLBACK` notice (key `<root>:<folder>`) | `test_folder_in_work_tree_honours_gitignore__ING_015` (`nested/n.glob` added; asserts the second call's `cwd`); `test_git_failure_falls_back_with_a_notice__ING_015` (nested call fails) | Red: extra `'nested/n.glob'`; `ValueError: not enough values to unpack` (no nested notice). Faults F7, F7b fail them |
| U11-F8 | 12 guards, each with a test (table below); P10 and P15 added to the ING-015 tests | see table | each planted, each fails |
| U11-F9 | `KnownFile(size, mtime_ns, format_id)`; `discover(..., known: Mapping[str, KnownFile] = <empty>)`. An unchanged file (same size and `mtime_ns`) is not opened and keeps its stored format. That format still goes through the size limit (checked first), the installed parsers, and `unknown_text_as_plaintext` (a stored `text` whose extension is not a `text` extension is `binary` when the key is false) | `test_known_unchanged_files_not_opened__ING_031` (spies on `builtins.open`, `io.open` and `discover.detect_format`) | Red on old code: `AttributeError: ... no attribute 'KnownFile'` (API only). Behaviour faults F9a (`known` ignored), F9b (size not compared), F9c (text rule), F9d (size limit skipped for a known file) each fail it |
| U11-F10 | `_cfb_root_names` reads the header, the FAT (through the DIFAT) and the directory chain. It returns the names of the root storage's own children (the sibling tree from the root's child), case-folded. It is bounded by `_CFB_MAX_DIR_SECTORS` and the file's sector count, and cuts sibling cycles. Stream content and sub-storages decide nothing | `test_compound_file_streams_read_from_its_directory__ING_021` | Red: `assert 'encrypted' == 'msg'`. Faults F10 (descend into storages), F10b (chain unbounded: hangs, pytest-timeout), F10c (cycle not cut: hangs) fail it |
| U11-F11 | Each folder of a listed path is checked from the base down before anything in it is read (`listed.state`, `enter`): the default excludes, the root's `exclude`, the parent's `.retrellysignore`, `blocked`, a link or junction, `never_walk`. Only then is its own `.retrellysignore` read. git's own enumeration cost is in the docstring | `test_excluded_folder_in_work_tree_not_read__ING_010` (`slow`; `skip/` by `exclude`, `node_modules/`, a data home in the tree; an `open` spy refuses and records any open under them) | Red: `Unreadable(... rel_path='node_modules' ...)` found. Fault F11 fails it |
| U11-F12 | `walk` keeps the chain of folders on the current path. A link back into the chain is a loop: cut and counted. A second path into a folder already walked is walked again and not counted, at most `MAX_PATHS_PER_FOLDER` (8 `[CAL]`) times; paths beyond that are cut and counted. `claim` then names each file at its first path in ING-012's order. Under git's listing, a followed link's walk starts with the chain of its folders (root included) | `test_two_paths_into_one_folder_first_in_sorted_order__ING_012`; `test_links_and_junctions_not_followed_unless_asked__ING_013` (Windows count now 0) | Red: `assert {'a/f.txt'} == {'a-b/f.txt'}`. Faults F12a (second path cut), F12b (cap check off) fail it |
| U11-F13 | `_read_pointer` reads a `.git` file or `commondir` only when it is a regular file, at most 4 KiB | `test_named_pipes_neither_found_nor_blocking__ING_013` (POSIX; FIFOs as a file, `.retrellysignore`, `.git` and `commondir`; discovery runs in a thread, and the test opens each FIFO for writing to release it if it blocks) | Red: `AssertionError: discovery blocked on a named pipe`. Faults F13, P17, P23 fail it |
| U11-F14 | `_zip_directory` finds the end record (then one with a comment, then the ZIP64 record) and refuses a central directory over `_ZIP_DIR_MAX_BYTES` (4 MiB `[CAL]`) as `archive`. It reads the directory as bytes and walks its records for names and flags, building no per-member object | `test_zip_member_names_read_with_bounded_memory__ING_021` (`tracemalloc` peak) | Red: `assert 4081595 < (128 * 1024)` (zipfile's peak for an 8,002-member directory of about 400 KB). Fault F14 (bound off) fails it |
| U11-F15 (in part) | Each folder of a listed path is checked for a link or junction (`enter`): not followed, it is counted once and closes its paths; followed, it is taken unless it leads into `never_walk`, and a link back above it is a loop. So the result does not depend on what Git for Windows lists under a junction | `test_paths_git_lists_under_a_link_follow_the_link_rules__ING_013` (`slow`; on POSIX, git's real listing with paths under links added); `test_links_in_work_tree_not_followed_and_data_home_cut__ING_013` makes a real junction on Windows | Faults G2, G3 fail it. Whether Git for Windows lists files under a junction is still for CI to show |

New behaviour found by the new tests: the in-house walk listed a linked work tree's `.git` file,
which git never lists. In a work tree the walk now skips every `.git` entry (`visit`), as git
does; `test_linked_work_tree_reads_common_info_exclude__ING_015` fails without it (fault G1,
red on old code: `assert {'.git', 'a.md'} == {'a.md'}` in the fallback).

### U11-F8: the twelve guards

| Guard (review ID) | Test | Fault planted | Result |
|---|---|---|---|
| P1 link not followed under git's listing | `test_links_in_work_tree_not_followed_and_data_home_cut__ING_013` | link branch in `listed` off | 1 failed |
| P3 followed link into the data home cut | same (links to a folder and to a file inside the data home) | `inside_never` in `listed` off | 1 failed |
| P9 unreadable `.retrellysignore` under git | `test_unreadable_rule_files_under_git_listing__ING_016` | `_RulesUnreadable` in `enter` read as no rules | 1 failed |
| P14 `claim`'s unreadable kept | `test_claim_time_read_error_kept_as_unreadable__ING_013` (patches `roots._file_key`) | `for gone in ()` | 1 failed |
| P17 a file that is not regular | `test_named_pipes_neither_found_nor_blocking__ING_013` | `S_ISREG` in `file()` off | 1 failed (blocked, 10 s) |
| P10 git start-up `OSError` | `test_git_failure_falls_back_with_a_notice__ING_015` (spy raises `PermissionError`) | `except FileNotFoundError` only | 1 failed |
| P15 `recursive = false` under git | `test_folder_in_work_tree_honours_gitignore__ING_015` | recursion filter in `listed` off | 1 failed |
| P22 the root's unreadable rule file | `test_unreadable_rule_files_under_git_listing__ING_016` (a work-tree root, and a root outside one) | walk: `if top: raise` off; git: root rules not read | 1 failed each |
| P23 a rule file that is not regular | `test_named_pipes_neither_found_nor_blocking__ING_013` | `S_ISREG` in `_read_rules` off | 1 failed (blocked) |
| P4 `commondir`'s `info/exclude` | `test_linked_work_tree_reads_common_info_exclude__ING_015` (`git worktree add`) | `if common` off | 1 failed |
| P5 a `.git` file's `gitdir:` | same | `.git` file never read | 1 failed |
| P21 the root on the git listing's chain | `test_links_in_work_tree_not_followed_and_data_home_cut__ING_013` (`x.md`, whose path through the loop `sub/up` would sort first) | `ancestors` without the root | 1 failed |

### Guards and branches added, with their tests

| Guard or branch | Named failure | Test | Fault |
|---|---|---|---|
| stderr starts the folder check (root, nested) | U11-F3 data loss | F3 test | F3, F3b |
| `blocked` folders closed to `listed`; de-duplicated `unreadable` | a folder met by the check and the listing | F3 test (followed `alias`) | F3c |
| folder checks before reading (`enter`) | U11-F11 | excluded-folder test | F11 |
| link or junction folder in git's listing; loop above it | U11-F15 | paths-under-a-link test | G2, G3 |
| nested repository's own call; its fallback notice | U11-F7 | ING-015 tests | F7, F7b |
| `is_dir` from `lstat` | U11-F6 | gitlink test | F6 |
| loop chain vs second path; path cap | U11-F12, link farms | two-paths test | F12a, F12b |
| `.git` entry skipped in a work tree | `.git` file listed by the fallback | linked work tree test | G1 |
| `_read_pointer` regular-file check | U11-F13 | named-pipes test | F13 |
| `known` reuse; size first; `text` rule | U11-F9, ING-031 | known test | F9a to F9d |
| PDF offset rule | U11-F4 | PDF-mark test | F4 |
| empty-password check R2, R3/R4, R5; unreadable is encrypted; scan; inline | U11-F5 | the three PDF tests | F5a to F5g |
| compound root-only names; chain bound; cycle cut | U11-F10 | compound test | F10, F10b, F10c |
| zip directory bound | U11-F14 | zip test | F14 |

Error classes at the boundary (docstrings updated): git's stderr output is not an error. It
starts the folder check, and a folder the check cannot list is `unreadable` (sources kept). A
compound file or PDF dictionary that cannot be parsed takes the cautious outcome
(`unsupported_format`, `encrypted`) and raises nothing. A sniffing `OSError` still goes to
`unreadable`. The rest is unchanged.

### Planted faults: command and results

Scratch worktree at `HEAD` under the session scratchpad (`git worktree add --detach <dir> HEAD`),
the five files copied in, `<dir>/.git` and the edited file's path checked before every edit, one
fault at a time with the file restored after each; worktree removed afterwards. Command:
`PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<dir>/src:<dir> .venv/bin/python -m pytest -p no:randomly -p no:cacheprovider -n 0 -q --timeout=60 <test>`.
Baseline in the worktree: 50 passed. The first pass had six survivors: F3b, F5f, F12b, P3,
P21 and P22. Each test was then made stronger:
- F3b: a run where only the nested repository's folder is shut.
- F5f: the dictionary placed beyond both the head and the tail.
- F12b: the cap set by the test, and the cap's check planted, not its value.
- P3: links into a folder and to a file inside the data home.
- P21: `x.md`.
- P22: a root outside a work tree.

Second pass: all 44 faults fail their tests (exit 1).

| ID | Fault | Result |
|---|---|---|
| F1-red | test spy fires while the root exists | `[walk-rmtree]` 1 failed |
| F28 | root gone read as empty | 2 failed |
| F3, F3b, F3c | above | 1 failed each |
| F4 | `%PDF-` anywhere in 1 KiB | 1 failed |
| F5a | any `/Encrypt` is encrypted | 4 failed |
| F5b | R3/R4 check always true | 2 failed (RC4-128, AES-128) |
| F5c | R2 check always true | 1 failed (RC4-40) |
| F5d | R5 check always true | 1 failed (AES-256-R5) |
| F5e | unreadable dictionary taken as open | 1 failed |
| F5f | no file scan | 1 failed |
| F5g | inline dictionary not read | 1 failed |
| F6, F7, F7b | above | 1 failed each |
| F9a to F9d | above | 1 failed each |
| F10 | names below the root storage | 1 failed |
| F10b, F10c | chain unbounded; cycle not cut | 1 failed each (pytest-timeout at 60 s: hung) |
| F11, F12a, F12b, F14 | above | 1 failed each |
| F13, P17, P23 | above | 1 failed each (blocked, released after 10 s) |
| P1, P3, P4, P5, P9, P10, P14, P15, P21, P22, P22b | U11-F8 table | 1 failed each |
| G1, G2, G3 | above | 1 failed each |

### Windows (U11-F1, U11-F2): what was reasoned and what only CI shows

- **U11-F1.** The parametrized `walk-rmtree` item runs, on macOS, the `_rmtree_unsafe`
  (`os.walk`) path that Windows always takes. With the old spy it fails; with the fix it passes
  on 3.12 and 3.13. On Windows the spy fires on the walk's `scandir` of `\\?\<path>\root`, whose
  base name is `root`. `rmtree` then lists the plain path through the spy, which passes it on.
  The walk's real `scandir` raises `FileNotFoundError`, so the root is `unavailable`.
- **U11-F2.** `ntpath.realpath` (3.12, 3.13): `had_prefix = path.startswith('\\\\?\\')`; the
  final path from `_getfinalpathname` keeps the prefix only when `had_prefix`. So the listed
  `\\?\C:\...\root` and the test's `C:\...\root` resolve to forms that differ only by the
  prefix; both resolve short (8.3) names the same way. `plain_path` removes the prefix;
  `normcase` lowercases and turns `/` into `\`. A scratch check on macOS with `ntpath` (whose
  `realpath` falls back to `abspath`, which also keeps a given prefix) gave: old comparison
  equal `False`, new comparison equal `True`. On NTFS `open(root / "note.txt", "x")` raises
  `FileExistsError`, so the Windows leg takes the `add_entries` branch; the fake entry's
  `os.stat` finds `Note.txt`, and `assign_uris` reports the collision.
- **Only CI shows:** both Windows legs of these two tests, and of the tests below that branch on
  Windows:
  - The U11-F3 test emulates an ACL-denied folder: git's listing is filtered and a warning
    added, and `os.scandir` is refused by folder name.
  - The rule-file tests refuse `open` by path.
  - The real junction in the links test (U11-F15): whether Git for Windows lists files under a
    junction. Either answer now gives the same result, but only CI runs it.
  - The named-pipes test is POSIX-only (`skipif`; it is under `tests/ingest`).

### Deviations and assumptions

1. **U11-F4 reading.** The audit: "a PDF is told by `%PDF-` at the start of the file (the
   specification allows a short offset; the reading is recorded)". ISO 32000 lets a reader find
   the header within the first 1,024 bytes. I keep that tolerance only under `.pdf`, where
   ING-021's "chosen by extension, then confirmed by content" makes the content a confirmation.
   Under any other extension the header must be at offset 0. A clause "or a head that is not
   text" was tried and dropped: ING-104's decoder reads a text-like preamble followed by a PDF's
   binary comment as text, so it decided nothing. `late.bin` (junk then a PDF) in
   `test_content_wins_over_extension__ING_021` became `late.pdf`. That is the one assertion of an
   existing test changed for this fix.
2. **U11-F5 is fixed in part.** Owner-password-only PDFs of revisions 2 to 5 are `pdf`.
   Revision 6 (AES-256, Acrobat X and later) cannot be checked with the standard library: its
   hash (algorithm 2.B) needs AES. Such files stay `encrypted` even with an empty user password,
   and a test pins this. The choices:
   - add `cryptography` as a declared dependency (it is in the environment only through
     another package, so this needs the owner and a register entry);
   - let Task 17's parser, in the parse child, open with an empty password and report
     `encrypted` as a skip;
   - leave it.
   This needs the coordinator's decision. The AES fixtures come from pypdf, which needs its
   optional crypto provider; the AES items `importorskip("cryptography")`. The RC4 items need
   nothing.
3. **U11-F3 trigger.** The folder check runs only when git writes to stderr. git warns for a
   folder it cannot open and still exits 0 (`dir.c`, `could not open directory`; checked with
   git 2.54; a run with a German locale printed the English text, as no translation is installed
   here). This assumes every supported git version warns there. A git that
   skipped a folder silently would bring the loss back; the check does not depend on the message
   language. A benign warning (an unreadable global excludes file) runs the check every sync, at
   one `scandir` per folder.
4. **U11-F12 cap.** `MAX_PATHS_PER_FOLDER = 8` `[CAL]` bounds a link farm (2^n paths). Past it,
   ING-012's "first path" may not be reached and the extra paths are counted. A second path
   repeats that path's undecodable-name and collision warnings, and its unreadable entries
   under its own prefix. The latter keeps that path's sources, which is the safe side.
5. **U11-F9 `text` rule.** A stored `text` format is mapped to `binary` when
   `unknown_text_as_plaintext` is false and the extension's format is not `text`. This matches
   what sniffing would decide for a head that is still text. A file whose content changed shows
   a new `mtime_ns`, so it is sniffed again.
6. **`.git` entries.** In a work tree the in-house walk skips each `.git` entry of any type, as
   git does. Outside a work tree no `.git` entry exists by definition (`_work_tree_top` treats
   any `.git` as one). With `default_excludes` emptied, a `.git` folder inside a work tree is
   still not walked by the fallback. git does not list it either.
7. **Plan interface.** `known` defaults to an empty `MappingProxyType`, not the plan's `{}`
   (ruff B006); the behaviour is the same. `Unreadable.error` is still missing from the plan's
   block (review deviation 1); that is the coordinator's edit.
8. **Scope.** No file outside the five was changed. `roots.py`, `ignore.py`, `security/` and
   `config/` were only read.

### Commands and results

| Command | Result |
|---|---|
| `uv run ruff check` on the five files | All checks passed |
| `uv run ruff format --check` on the five files | 5 files already formatted |
| `uv run pytest --suite pipeline -q` (3.13) | 918 passed, exit 0 |
| `uv run --isolated --python 3.12 pytest tests/ingest/test_discover.py tests/ingest/test_formats.py -q` | 50 passed, exit 0 |
| `uv run pytest tests/tools tests/docs/test_publishable.py -q` | 670 passed, exit 0 (rerun after this section: below) |
| `--durations` (`-n 0`) | longest call 0.09 s; the git tests are `slow` (they start `git`) |

Other agents were working in the tree, so the full `uv run pytest` and `--serial` runs were not
made.

### Proposed `docs/changes.md` row

None: no plan, spec or kickoff text was changed. Deviation 2 may lead to a decision on a
dependency. Deviation 7 needs a plan edit by the coordinator.

### Not completed

- U11-F5 for revision 6 PDFs (deviation 2).
- The Windows legs (above) run first in CI; U11-F15 stays open until CI answers.

## FB-U11b

Second fix round for review unit U11 (`docs/plans/reviews/m1-p2-u11-discovery.md`, "Re-review of
FB-U11" and "Audit of the FB-U11 re-review": U11-R1 to U11-R7). Not committed; nothing pushed.
Python 3.13 on macOS (APFS, case-insensitive) unless stated.

### The invariant and its cases

**Under git or the fallback, every regular file under a root that the rules do not exclude ends a
`discover` call in `files`, in `skipped`, or under an entry of `unreadable`. One set of filters
decides what is excluded, whichever way the tree was listed.**

How it now holds: git's listing is used only when it agrees with the in-house walk on everything
but the global excludes. When git warns (writes anything to its standard error), or when its
`core.ignorecase` differs from the root's case rule, the repository (the root's, or a nested
one) is walked in-house with the `ING_GIT_FALLBACK` notice, which gives the reason. The in-house
walk lists the tree as it is when it looks: a folder it cannot list, or whose rule file it
cannot read, is `unreadable` and nothing under it is taken. The folder check of FB-U11
(`check_folders`, `blocked`, `dirs_only`) is gone, so no comparison between git's paths and the
walk's remains.

| Case | What holds | Test | Fault it fails on |
|---|---|---|---|
| (a) a folder git could not open, readable when discovery looks | git warned, so the tree is walked in-house: `sub/x.md` is found, with the notice | `test_folder_git_could_not_open_is_read_in_house__ING_013` (`slow`; a spy shuts `sub/` for git's `ls-files` call only) | W1 |
| (b) `core.ignorecase` against the root's case rule, both ways, and unset | equal results with git and without; a notice naming the setting when they differ | `test_git_case_setting_against_the_root_case_rule__ING_015[fold-false, exact-true, fold-true, exact-false, fold-None, exact-None]` (`slow`) | W2, W3, W4 |
| (c) an unreadable `.gitignore` in an untracked folder, root and nested repository (the old `blocked` guard) | the folder is unreadable, nothing under it found (not `k.secret`), with git and without | `test_unreadable_gitignore_in_untracked_folder_closes_it__ING_015[plain]` (`slow`) | W1, C1 |
| (d) the same with a decomposed (NFD) folder name | as (c); the identifier is NFC | `...closes_it__ING_015[decomposed]` | W1, C1; red on the code before the fix on macOS |
| (e) a nested repository and a submodule with a shut folder | each nested call's warning walks that repository in-house; its folder is unreadable | `test_folder_denied_to_git_is_unreadable__ING_013` (committed gitlink); `test_unreadable_untracked_folder_in_work_tree_kept__ING_013` (untracked nested repository) | W1 |
| (f) a folder shut after git's listing | POSIX: `enter` cannot read its `.retrellysignore`, so the folder is unreadable. Windows: a folder whose listing is denied still opens its files by name, so they are found | `test_folder_shut_after_git_listing_keeps_its_files__ING_013` (`slow`) | E1 |
| (g) an unreadable `.retrellysignore` | the folder is unreadable (under git, in the walk); at the root, the root is unavailable | `test_unreadable_rule_files_under_git_listing__ING_016`, `test_ignore_rule_file_that_cannot_be_read_closes_its_folder__ING_016` (unchanged) | E1 (P9) |
| (h) U11-F3's earlier tests | still pass; the notice is now expected | `test_unreadable_untracked_folder_in_work_tree_kept__ING_013` (changed: below) | W1 |

### Findings

| Finding | Fix | Test |
|---|---|---|
| U11-R1 | `_git_listing` reads `core.ignorecase` (`git config --get --type=bool core.ignorecase`, exit 1 read as unset, which is false) before each `ls-files`. It returns a reason, and the caller walks in-house with the notice, when the setting differs from the root's case rule, and when `ls-files` writes to its standard error. `check_folders`, `blocked` and `dirs_only` are removed | cases (a), (b), (e), (h) |
| U11-R2 | The guard is now the in-house walk's own rule read (`folder_rules` raises `_RulesUnreadable` for `.gitignore`, `walk_listing` records the folder), reached because git's warning triggers the fallback | case (c), both repositories, with git and without |
| U11-R3 | No path comparison between git and the walk remains. The walk's `unreadable` carries the raw (NFD) `rel_path` and the NFC identifier | case (d) |
| U11-R4 | `sniff.SNIFF_VERSION = 1` (raise with each rule change). `KnownFile` gains `sniff_version: int` (required). `_classify` reuses a stored format only when its version equals `SNIFF_VERSION`; otherwise the file is read and sniffed | `test_known_file_of_another_detection_version_sniffed_again__ING_031` (versions one below and one above) |
| U11-R5 | Test only | `test_git_pointer_files_read_at_most_4_kib__ING_015`: a `.git` file and a `commondir` of 4 × `_POINTER_BYTES` with no newline; a spy on `open` counts the bytes read |
| U11-R6 | Links counted, and names that are not valid Unicode, are kept by entry (the identity of the folder that holds it and its raw name). Each entry is counted once and warned once, at the first of its paths in sorted order (the smallest relative path, as ING-012 orders them). Candidates carry their entry, and `discover` gives one `ING_CASE_COLLISION` per skipped entry: collisions come sorted, so the first met is the first path | `test_second_path_into_a_folder_gives_no_warning_or_count__ING_012` (with `add_entries`, on every system); `test_two_paths_into_one_folder_first_in_sorted_order__ING_012` (changed: the loop `up` reached by two paths is now counted once) |
| U11-R7 | A real denial with the real `git` | `test_folder_denied_to_git_is_unreadable__ING_013` (`slow`): `fx.shut` denies with `icacls <dir> /deny *S-1-1-0:(RD)` on Windows (removed with `/remove:d` in `finally`) and mode 0 on POSIX. A spy records which `ls-files` calls wrote to stderr; the test asserts git warned (`["top"]`, then `["nested"]`), then that the folder is in `unreadable`, then the notice. A failure says which half failed. Runs on every system; only CI shows Windows |

### The case question (U11-R1)

git matches `.gitignore` patterns by its `core.ignorecase`; the in-house matcher by the root's
case rule (ING-018). **The root's rule governs.** Reasons:

- ING-018 states the root's rule as the rule of pattern matching, and ING-019 makes it the rule
  of identity. One root has one rule.
- Without git, `core.ignorecase` cannot be read reliably (include files, conditional includes,
  the global and system files). So only the root's rule can decide the same way with and
  without git.
- SEC-093's argument list is fixed in `security/gitcmd.py`, so `-c core.ignorecase=<rule>` cannot
  be passed (and forcing it would also change how git compares untracked names with the index).

So where the two differ, discovery does not use git's listing. In the usual case they agree:
`git init` sets `core.ignorecase` from the file system, and ING-019 probes the same file system.
They differ for a repository whose setting was changed by hand, one made by a tool that does
not set it, or one copied between file systems. Each such sync falls back with a notice that
names the setting, so the user can fix it.

### Error classes at the boundary

| Outcome | Class |
|---|---|
| `git config --get` exits 0 (`true`/`false`) or 1 (unset, read as false) | Normal |
| `git config --get` exits with another status | Fallback with a notice (`git exited with status <n>`) |
| `core.ignorecase` differs from the root's case rule | Fallback with a notice naming both |
| `ls-files` exits 0 with output on stderr | Fallback with a notice (`git wrote a warning while listing it`) |
| `TimeoutExpired`, `OSError` at start, non-zero exit (either call) | Fallback, as before |
| The hooks directory's `ValueError` | Propagates, as before (`test_git_failure_falls_back_with_a_notice__ING_015`) |

### Files

| File | Change |
|---|---|
| `src/retrellysrag/ingest/discover.py` | `_git_listing` (config read, fallback on stderr and on a case mismatch); `git_tree` simplified; `check_folders`, `blocked` and `dirs_only` removed; links and undecodable names kept by entry (`note_link`, `note_undecodable`, `undecodable_records`); `_Candidate.entry`; one collision warning per entry; `KnownFile.sniff_version` and its check; module docstring |
| `src/retrellysrag/ingest/sniff.py` | `SNIFF_VERSION` |
| `tests/ingest/test_discover.py` | 8 new test functions (14 items); 6 changed (below); `_agree_on_case`. 40 functions, 47 items |
| `tests/support/discover_fixtures.py` | `can_shut`, `shut` (mode on POSIX, `icacls` deny entry on Windows) |
| `tests/ingest/test_formats.py` | unchanged |

Changed tests, and the clause each change touches:

- `_git_repo` and `_work_tree` call `_agree_on_case` (`core.ignorecase false`, the rule `run`
  passes). This affects every test that starts git. On macOS and Windows `git init` sets it to
  true, and those repositories would now fall back.
- `test_folder_in_work_tree_honours_gitignore__ING_015`: counts `ls-files` calls only, and
  asserts that one `config` read precedes each listing.
- `test_unreadable_untracked_folder_in_work_tree_kept__ING_013`: expects the fallback notice
  (`Root top ...`, then `Folder nested of root top ...`). Its Windows spy now passes the config
  read through.
- `test_paths_git_lists_under_a_link_follow_the_link_rules__ING_013`: its spy passes the config
  read through. It worked before only because the config output `false` with git's listing
  added is not `true`.
- `test_two_paths_into_one_folder_first_in_sorted_order__ING_012`: `links_skipped == 1` (was 2).
- `test_known_unchanged_files_not_opened__ING_031`: builds `KnownFile` with `SNIFF_VERSION`.

### Red run (before the fix)

The new and changed tests were copied into the tree with `sniff.py` holding only the new
constant; `discover.py` as at HEAD. In a scratch worktree at HEAD
(`... -m pytest -p no:randomly -p no:cacheprovider -n 0 -q --timeout=60 tests/ingest/test_discover.py`):
13 failed, 34 passed. The failures:

| Test | Assertion |
|---|---|
| `test_folder_git_could_not_open_is_read_in_house__ING_013` | `assert {'a.md'} == {'a.md', 'sub/x.md'}` |
| `test_git_case_setting...[fold-false]`, `[fold-None]` | extra `'Build/b.md'` with git |
| `test_git_case_setting...[exact-true]` | missing `'Build/b.md'` with git |
| `test_unreadable_gitignore...[decomposed]` | extra `'café/k.secret'`, `'café/x.md'`, `'nested/café/k.secret'`, `'nested/café/x.md'` (U11-R3 on macOS) |
| `test_unreadable_gitignore...[plain]` | `assert 0 == 1` (no fallback notice); its `unreadable` assertion passed, as the re-review found, so its guard is shown by faults W1 and C1 |
| `test_folder_denied_to_git_is_unreadable__ING_013` | `assert [] == ['Root top']` (no notice) |
| `test_unreadable_untracked_folder_in_work_tree_kept__ING_013` | `assert [] == ['ING_GIT_FALLBACK']` |
| `test_folder_in_work_tree_honours_gitignore__ING_015` | `assert [] == [(['config', ...` (no config read) |
| `test_second_path_into_a_folder_gives_no_warning_or_count__ING_012` | `assert (2 == 1)`: warnings for `a/bad\udce9.txt` and `a-b/bad\udce9.txt` |
| `test_two_paths_into_one_folder_first_in_sorted_order__ING_012` | `assert 2 == 1` (`links_skipped`) |
| `test_known_file_of_another_detection_version_sniffed_again__ING_031`, `test_known_unchanged_files_not_opened__ING_031` | `TypeError: KnownFile.__init__() takes 4 positional arguments but 5 were given` (API only; the behaviour is shown by fault R4) |

Two new tests passed on the code before the fix: `test_git_pointer_files_read_at_most_4_kib__ING_015`
and `test_folder_shut_after_git_listing_keeps_its_files__ING_013`. Each is proved below by a
planted fault (R5, E1).

### Planted faults

Scratch worktree at HEAD under the session scratchpad (`git worktree add --detach <dir> HEAD`),
with the four changed files copied in. `<dir>/.git` and the edited file's path under `<dir>` were
checked before every edit. One fault at a time, the file restored after each; the worktree was
removed afterwards. Command:
`PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<dir>/src:<dir> .venv/bin/python -m pytest -p no:randomly -p no:cacheprovider -n 0 -q --timeout=60 <tests>`.
Baseline there: 64 passed. All 33 faults fail (exit 1); the final pass used the final test file.

| ID | Fault (one line, or one block's condition) | Tests run | Result |
|---|---|---|---|
| W1 | `if result.stderr.strip():` → `if False:` | (a), (c) both, R7 test, F3 test | 5 failed |
| W2 | case-mismatch check → `if False:` | (b) | 3 failed (fold-false, exact-true, fold-None) |
| W3 | config exit 1 (unset) taken as an error | (b) | 2 failed (fold-None, exact-None) |
| W4 | any set `core.ignorecase` read as true | (b) | 2 failed (fold-false, exact-false) |
| C1 | an unreadable `.gitignore` read as none in the walk | (c) | 2 failed |
| E1 | `enter` does not read `.retrellysignore` (P9) | (f), unreadable-rule-files test | 2 failed |
| R6a | an undecodable entry warned at its first walked path, not the first in sorted order | R6 test | 1 failed |
| R6b | undecodable names kept per path | R6 test | 1 failed |
| R6c | links counted per path | R6 test, two-paths test | 2 failed |
| R6d | collisions warned per path | R6 test | 1 failed |
| R6e | candidates carry no entry | R6 test | 1 failed |
| R4 | detection version not compared | R4 test | 1 failed |
| R5 | `stream.read(_POINTER_BYTES)` → `stream.read()` | R5 test | 1 failed |
| F9a, F9b, F9c, F9d | `known` ignored; size not compared; `text` rule off; size limit skipped for a known file | known test (changed) | 1 failed each |
| F12a, F12b, L1 | second path cut; path cap off; loop check off | two-paths test (changed) | 1 failed each |
| F7, P15 | nested repository not listed by its own call; recursion filter in `listed` off | gitignore test (changed) | 1 failed each |
| F6 | `is_dir` from git's trailing `/` | gitlink test | 1 failed |
| F11 | listed folders not checked before reading | excluded-folder test | 1 failed |
| G1, P4 | `.git` entry not skipped in a work tree; `commondir`'s `info/exclude` not read | linked work tree test | 1 failed each |
| P1, P3, P21 | link taken under git's listing; followed link into the data home not cut; root missing from the chain | links-in-work-tree test | 1 failed each |
| G2, G3 | link folder in git's listing not checked; loop above it not cut | paths-under-a-link test (changed spy) | 1 failed each |
| P10 | only `FileNotFoundError` falls back at start | git-failure test | 1 failed |
| N1 | a `never_walk` folder entered under git | data-home test, excluded-folder test | 2 failed |

The faults for the old guards were run again because `_agree_on_case` changes the repository
of every git test. The Windows-only branch of the F3 test (the `hiding` spy) cannot be run here.

### Guards and branches added, with their tests

| Guard or branch | Named failure | Test | Fault |
|---|---|---|---|
| fallback when `ls-files` writes to stderr (root and nested) | U11-R1 (a), U11-R2, U11-R3, U11-F3 | (a), (c), (d), R7 test, F3 test | W1 |
| fallback when `core.ignorecase` differs from the root's rule | U11-R1 (b) | (b) | W2, W4 |
| config exit 1 read as unset (false), other non-zero falls back | `git config` semantics | (b) `None` items; git-failure test (`nested_fails` gives 128) | W3 |
| links and undecodable names by entry; first path in sorted order | U11-R6 | R6 test, two-paths test | R6a, R6b, R6c |
| one collision warning per skipped entry | U11-R6 | R6 test | R6d, R6e |
| stored format reused only at `SNIFF_VERSION` | U11-R4 | R4 test | R4 |

### Commands and results

| Command | Result |
|---|---|
| `uv run ruff check` on the five files | All checks passed |
| `uv run ruff format --check` on the five files | 5 files already formatted |
| `uv run pytest --suite pipeline -q` (3.13) | 944 passed, exit 0 |
| `uv run --isolated --python 3.12 pytest tests/ingest/test_discover.py tests/ingest/test_formats.py -q` | 64 passed, exit 0 |
| `uv run pytest tests/tools tests/docs/test_publishable.py -q` | 670 passed, exit 0, also after this section was written |
| `--durations` (`-n 0`) | longest call 0.14 s; every test that starts git is `slow`; the three new tests without git take under 0.01 s |

Other agents were working in the tree, so the full `uv run pytest` and `--serial` runs were not
made.

### Deviations and assumptions

1. **The fallback is the whole repository.** The dispatch reads "A folder git warns about is
   walked in-house, with the fallback notice." git's warning does not say which folder in a
   language-independent way, so the repository whose call warned (the root's, or a nested
   one's) is walked in-house. Cost: a folder that stays unreadable, or a warning git gives at
   every call, means every sync of that repository runs without the global excludes. Each such
   sync gives a notice with the reason (ING-015, CH-103: "`git` could not list a folder in a work
   tree").
2. **One more `git` process per repository per sync**, the `core.ignorecase` read, which SEC-093
   already allows (`config --get`): about 8 ms per call on this machine (20 calls timed).
3. **Unreadable entries under a second path** are still reported at each path (deviation 4 of
   FB-U11). U11-R6 asks for no warnings or counts. `unreadable` is neither: it keeps the sources
   under each prefix, which is the safe side, since a source may sit under either path. If the
   coordinator reads ING-012's "not counted" as covering `unreadable` too, this needs a
   decision.
4. **Hard links.** U11-R6 is fixed for a second path into a folder. A file entry reached through
   two different folder entries (hard links in two folders) whose name collides, or is not valid
   Unicode, still warns at each. ING-012 names hard links too. This was not asked, and it is not
   changed here.
5. **`KnownFile.sniff_version` is required**, with no default, so a caller cannot reuse formats
   of an unknown version by mistake. `FoundFile` does not carry the version: every format it
   holds was detected at `SNIFF_VERSION`, so Task 28 stores `sniff.SNIFF_VERSION` with it.
6. **Windows** (only CI shows): the R7 test, (a), (c), (d) and (f) deny with `icacls`. If Git for
   Windows reports an ACL-denied folder as missing and does not warn (`core.fscache`), the R7 test
   fails at `assert warned == ["top"]`, and (a) fails too. The re-review's remedy is then
   `core.fscache=false` in SEC-093's overrides, a spec change. On Windows, (f) expects the files
   found: a folder whose listing is denied still opens its files by name. This is reasoning, not a
   run.
7. **An observation, not fixed:** a `.git` file or `commondir` that names a path too long for the
   system (`ENAMETOOLONG`) makes `_read_rules` raise `_RulesUnreadable` for `info/exclude`, so the
   root is `unavailable` at every sync while the git directory is broken. Its sources are kept.
   The R5 test pads with spaces to avoid this.

### Plan edit for the coordinator (`docs/plans/2026-12-10-m1-p2-ingestion.md`, discovery interface)

- `class KnownFile: size: int; mtime_ns: int; format_id: str; sniff_version: int   # CH-104, U11-R4`
- The `known` comment:
  `# KnownFile(size, mtime_ns, format_id, sniff_version) by canonical URI: an unchanged file whose format was detected at sniff.SNIFF_VERSION is not opened; another version is sniffed again (ING-031; CH-104; U11-R4)`
- Task 28: store `sniff.SNIFF_VERSION` with each source's format and pass it back in `KnownFile`.

Proposed `docs/changes.md` row (for that edit):
`| CH-NNN | <date> | docs/plans/2026-12-10-m1-p2-ingestion.md | KnownFile carries the detection version (sniff.SNIFF_VERSION); Task 28 stores it with the format | U11-R4, docs/plans/reviews/m1-p2-u11-discovery.md |`

### Not completed

- The Windows legs of the tests that deny with `icacls` run first in CI (deviation 6).
- Deviations 3 and 4 need the coordinator's reading.

## FB-U11c

Last fix round for review unit U11 (`docs/plans/reviews/m1-p2-u11-discovery.md`, "Re-review of
FB-U11b" and its audit: U11-S1, U11-S2). Not committed; nothing pushed. Python 3.13 on macOS
(APFS, case-insensitive), git 2.54, unless stated. Only `src/retrellysrag/ingest/discover.py`,
`tests/ingest/test_discover.py` and this report changed.

### What changed

| Finding | Fix |
|---|---|
| U11-S1 | When git runs for a repository but its listing is not used (`ls-files` exited 0 but wrote to its standard error, or `core.ignorecase` differs from the root's case rule), the in-house walk is followed by `git ls-files --cached -z -- .` (the index only; SEC-093 already allows it) in that folder and in each nested work tree the walk entered. Each tracked path goes through `listed` with `tracked=True`: every filter of git's listing except the ignore rules (default excludes, the root's `exclude` and `include`, `.retrellysignore`, `never_walk`, links), then format and size in `_classify` as for every file. In that mode a folder entry (a gitlink, a link to a folder) adds nothing, and `enter` takes nothing under a folder the walk recorded unreadable (`_RootWalk.shut`, by folder identity). A new candidate is dropped only when the walk already gave one with the same identifier and the same file (`same`: canonical URI and `_key`); nothing the walk found is removed, and no folder is compared by path. When the call fails, times out, cannot start or writes to its standard error, nothing of it is used and the notice gives the reason |
| U11-S2 | `_git_listing` runs `ls-files` first and reads `core.ignorecase` only after `ls-files` exited 0 with an empty standard error. A refused repository (`safe.directory`, exit 128) now gets `git exited with status 128`, and no further call is made for it |

Structure: `_git_listing` returns the listing or a `_Fallback(reason, tracks)`; `tracks` is true for the two triggers where git ran. `_git_tracked` makes the tracked call. `_RootWalk` gains `shut` (folder identities from `walk_listing`'s two failure branches) and `work_trees` (`_Tree`s recorded by `folder_rules` for each nested work tree the in-house walk enters). `merge_tracked` merges; `note_fallback` takes the merge's outcome. `_walk_folder` and `folder_in_listing` walk, merge, then write the notice. The module docstring states all of this.

### What the code does on each fallback trigger (for the ING-015 clarification, U11-S3)

| Trigger | Calls made | Tracked files | Notice reason |
|---|---|---|---|
| `git` not found on `PATH` | none | not asked for | `git is not on PATH` |
| `ls-files` cannot start (`OSError`) or times out | `ls-files` | not asked for | `git could not start (<class>)`, `git timed out` |
| `ls-files` exits non-zero (a repository git refuses: 128) | `ls-files` | not asked for | `git exited with status <n>` |
| `ls-files` exits 0 with output on its standard error | `ls-files`, then `ls-files --cached -z` | merged | `git wrote a warning while listing it` |
| `config --get` exits other than 0 or 1, times out or cannot start | `ls-files`, `config` | not asked for | as for `ls-files` above |
| `core.ignorecase` (unset is false) differs from the root's case rule | `ls-files`, `config`, then `ls-files --cached -z` | merged | `git's core.ignorecase (<v>) differs from the root's case rule (<rule>)` |
| none of these | `ls-files`, `config` | (git's listing is used) | no notice |

The tracked call runs in the folder read in-house and in each nested work tree the walk entered in it. The notice ends `... it was read with its .gitignore files, .git/info/exclude and the files git tracks, without the global excludes.` when every tracked call worked, and `... without the global excludes or the tracked files those rules name (<reason>[; in <folder>: <reason>]).` when one failed. Messages are cut at `MAX_MESSAGE_CHARS` (300) as before.

Proposed ING-015 text (the coordinator writes it):

> A folder inside a git working tree honors `.gitignore` files and `.git/info/exclude`. With `git` on `PATH`, enumeration uses `git ls-files --cached --others --exclude-standard -z` limited to the root, which applies the `.gitignore` files, `.git/info/exclude` and the user's global excludes (`core.excludesFile`): git reads its global configuration, and SEC-093 states which environment variables it gets. A nested repository is listed by its own call. git's listing of a repository is not used, and the in-house matcher reads that repository instead (the `.gitignore` files from the work-tree top down and `.git/info/exclude`, not the global excludes), with the notice `ING_GIT_FALLBACK` naming the reason, when: `git` is not on `PATH`, cannot start, times out or exits non-zero (a repository git refuses for its owner exits 128); git writes to its standard error while listing (it does for a folder or a rule file it cannot read); or the repository's `core.ignorecase`, read after the listing succeeds (unset is false), differs from the root's case rule, which governs (ING-018, ING-019). In the last two cases git runs, so the files git tracks (`git ls-files --cached -z`) are added to the in-house result, through every filter but the ignore rules; when that call fails, the in-house result stands and the notice says so. A folder outside a work tree does not read `.gitignore`. (CH-NNN)

And ING-352's `ING_GIT_FALLBACK`: "a notice: git's listing of a work-tree folder could not be used (git unusable, a warning, or a `core.ignorecase` other than the root's case rule), so the in-house matcher read it without the global excludes, ING-015".

### Red run (before the fix)

The new tests were added to `tests/ingest/test_discover.py` with `discover.py` as at HEAD (bfb7693; unchanged in the tree at that point). HEAD moved to 4ba776b during the work; discovery's three files are the same in both. Command:
`uv run pytest -n 0 -p no:randomly -q --timeout=120 tests/ingest/test_discover.py -k "tracked or refused"`: 12 failed, 3 passed (the 3 are earlier tests whose names hold `untracked`).

| Test | Assertion on HEAD |
|---|---|
| `test_tracked_ignored_files_kept_when_git_warns__ING_015` (probe 1) | `rels(outer) == rels(clean) - {"other/o.md"}`: missing `build/keep.md`, `nested/gen/keep.md` |
| `test_tracked_ignored_files_kept_when_case_rules_differ__ING_015[exact-true]`, `[fold-false]` (probe 2) | `{'.gitignore', 'a.md'} == {..., 'build/keep.md'}`: missing `build/keep.md` |
| `test_tracked_merge_applies_every_filter_but_the_ignore_rules__ING_015` | `{'a.md'} == {'a.md', 'build/keep.md'}` (fallback against git's listing) |
| `test_tracked_merge_adds_no_second_path_to_one_identifier__ING_012` | `_uris(fallback) == _uris(listing)`: missing `folder:top:strasse/x.md` (and, with the hard-link case added later, `0gen/z.md`) |
| `test_tracked_files_not_added_under_a_folder_the_walk_found_unreadable__ING_013` | no tracked call in the call list (its guard is shown by faults T2 to T4, below) |
| `test_tracked_listing_that_fails_keeps_the_walk__ING_015[None]` | `{'.gitignore', 'a.md'} == {..., 'build/keep.md'}` |
| `...[exit]`, `[stderr]`, `[timeout]`, `[oserror]` | the call list starts with `config`, not `ls-files` (HEAD keeps the walk trivially; their guards are shown by faults F1 to F4) |
| `test_refused_repository_notice_names_the_refusal__ING_015` (U11-S2) | `'git exited with status 128' in "Root top lies in a git working tree and git's core.ignorecase (false) differs from the root's case rule (fold): ..."` |

### Planted faults

Scratch worktree at HEAD under the session scratchpad (`git worktree add --detach <dir> HEAD`), the two changed files copied in; `<dir>/.git` and that the edited file lay under `<dir>` were checked before each edit; one fault at a time, the file restored after each; the worktree was removed afterwards (`git worktree remove --force`). Command, from the main repository root:
`PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<dir>/src:<dir> .venv/bin/python -m pytest -p no:randomly -p no:cacheprovider -n 0 -q --timeout=120 <dir>/tests/ingest/test_discover.py[::<test>...]`.
Baseline there: 59 passed. "New" means the 7 new test functions (12 items).

| ID | Fault (in `discover.py`) | Tests run | Result |
|---|---|---|---|
| S1a | stderr fallback: `tracks=True` → `False` | new | 7 failed (warns test, unreadable-folder test, the 5 failing-call items) |
| S1b | case-mismatch fallback: `tracks=True` → `False` | new | 4 failed (case test ×2, every-filter test, identifier test) |
| M1 | root merge without the nested work trees | new | 1 failed (warns test) |
| M2 | nested fallback merges nothing (`None`) | new | 1 failed (warns test) |
| M3 | `folder_rules` records no work tree (`if False`) | new | 1 failed (warns test) |
| T1 | `listed(tracked=True)` lists folder entries (`if tracked: continue` → `if False`) | new | 1 failed (warns test: the gitlink starts a nested listing) |
| T2 | `enter`'s shut guard off | new | 1 failed (unreadable-folder test) |
| T3 | a folder the walk cannot list not added to `shut` | new | 1 failed (unreadable-folder test) |
| T4 | a folder whose rule file cannot be read not added to `shut` | new | 1 failed (unreadable-folder test) |
| D1 | no dedupe (`if True`) | new | 1 failed (identifier test) |
| D2 | dedupe key: identifier only | new | **passed (12)**: APFS folds `ß` into `ss`, so `straße/` and `strasse/` are one folder here; the test's branch that fails on it runs only where the volume keeps both (Linux, Windows; CI) |
| D3 | dedupe key: file identity only | new | 1 failed (identifier test: the hard link `0gen/z.md`) |
| D4 | dedupe key: raw relative path | new | 1 failed (identifier test: NFD name printed NFC by git, and the case-renamed file) |
| F1 | tracked call's stderr ignored | new | 1 failed (`[stderr]`) |
| F2 | tracked call's exit status ignored | new | 1 failed (`[exit]`) |
| F3 | tracked call's `TimeoutExpired` not caught | new | 1 failed (`[timeout]`) |
| F4 | tracked call's `OSError` not caught | new | 1 failed (`[oserror]`) |
| N1 | root notice without the merge outcome | new | 8 failed |
| N2 | failed merge reported as success (`elif not tracked` → `elif True`) | new | 4 failed (the failing-call items) |
| R1 | a refused repository (`ls-files` non-zero) asks for tracked files | new | 1 failed (S2 test: two calls) |
| R2 | HEAD's order: `core.ignorecase` read and checked before `ls-files` (a block) | S2 test | 1 failed |
| W1 | listing's stderr check `if False` | whole file | 12 failed |
| W2 | case-mismatch check `if False` | whole file | 7 failed |
| W3 | `config` exit 1 taken as an error | whole file | 2 failed |
| W4 | any set `core.ignorecase` read as true | whole file | 13 failed |
| NF | nested fallback not walked in-house | whole file | 4 failed |
| RG | root fallback without `_fallback_git_rules` | whole file | 18 failed |

W1 to W4, NF and RG are the earlier faults, re-run because `_git_listing` was reordered and the fallback paths restructured.

### Guards and branches added, with their tests

| Guard or branch | Named failure | Test | Fault |
|---|---|---|---|
| tracked merge after a stderr fallback (root and nested) | U11-S1 (probe 1) | `test_tracked_ignored_files_kept_when_git_warns__ING_015` | S1a, M2 |
| tracked merge after a case-mismatch fallback | U11-S1 (probe 2) | `test_tracked_ignored_files_kept_when_case_rules_differ__ING_015` | S1b |
| nested work trees met by a fallback walk merged too | U11-S1 (a nested repository's force-added file under a root that falls back) | warns test | M1, M3 |
| tracked folder entries add nothing | a gitlink would start a second listing of a repository the walk handled | warns test (call list) | T1 |
| nothing taken under a folder the walk found unreadable | "adds nothing new: the folder entry keeps its sources" | `test_tracked_files_not_added_under_a_folder_the_walk_found_unreadable__ING_013` | T2, T3, T4 |
| dedupe by identifier and file identity | a decomposed name git prints composed, another letter case (no double source); a hard link or an `ß`/`ss` pair (the outcome git's listing gives) | `test_tracked_merge_adds_no_second_path_to_one_identifier__ING_012` | D1, D3, D4; D2 on Linux and Windows only |
| a failing tracked call keeps the walk and is named | U11-S1 ("keep the walk's result as it is and add that to the notice") | `test_tracked_listing_that_fails_keeps_the_walk__ING_015[exit, stderr, timeout, oserror, None]` | F1 to F4, N1, N2 |
| `ls-files` before `core.ignorecase`; no tracked call for a refused repository | U11-S2 | `test_refused_repository_notice_names_the_refusal__ING_015` | R1, R2 |

The every-filter test (`test_tracked_merge_applies_every_filter_but_the_ignore_rules__ING_015`) compares a fallback with git's own listing on one tree (default excludes for a file and a folder, `exclude`, `include`, `.retrellysignore`, `never_walk`, a tracked link, the size limit, a tracked file deleted from disk); it fails on S1b.

Error classes of the new call: `TimeoutExpired`, `OSError`, a non-zero exit and any standard-error output make it a failure named in the notice (the walk's result stands); the hooks directory's `ValueError` propagates, as from every call.

### Commands and results

| Command | Result |
|---|---|
| `uv run ruff check` on the two files | All checks passed |
| `uv run ruff format --check` on the two files | 2 files already formatted |
| `uv run pytest --suite pipeline -q` (3.13) | 960 passed, exit 0 |
| `uv run --isolated --python 3.12 pytest tests/ingest/test_discover.py tests/ingest/test_formats.py -q` | 76 passed, exit 0 |
| `uv run pytest tests/docs/test_publishable.py -q` | 167 passed, exit 0 (run again after this section: below) |
| `--durations` (`-n 0`) of the new tests | longest call 0.17 s; the five real-git tests are `slow`; the two without a git process (`_fake_repository`) take under 0.01 s each |

Another agent was working in the tree, so the full `uv run pytest` and `--serial` runs were not made. The coordinator's note that a fixture folder named `home` matched the publishable scan was met: the never-walk folder is `build/kept`.

### Deviations and assumptions

1. **Nested work trees under a fallback are merged too.** The dispatch names the repository whose listing is not used. When the root falls back, the in-house walk also reads every nested repository in it, which would lose their force-added files the same way, so each nested work tree the walk enters gets its own tracked call. Cost: one more `git` process per nested repository in such a sync.
2. **The tracked merge runs only after `ls-files` exited 0** (the two triggers the dispatch names). A `config --get` that fails after a good listing is treated as git being unusable, with no tracked call: that only happens with a broken git or configuration, and a call that timed out would likely time out again.
3. **The dedupe key is the identifier and the file identity together, not the file identity alone.** File identity alone drops a hard link's tracked path, so the source would sit at the walk's path, not the first path in sorted order (ING-012) that git's listing gives (fault D3). The identifier alone drops a different file of one identifier (`strasse/` against `straße/` under `fold`), giving no collision warning where git's listing gives one (fault D2, observable only where the volume keeps both names).
4. **A link counted under a decomposed name may be counted twice in a fallback** (the walk keeps the raw NFD name and git prints it NFC on macOS, so `note_link`'s entry key differs). A count, not a file; not changed.
5. **The `shut` guard is by folder identity, so a tracked path reaching that folder through a path the walk did not take** (a hard-linked folder or a bind mount under an ignored folder; git tracks nothing beyond a symbolic link) also adds nothing and gets no `unreadable` entry of its own. Not testable on the supported file systems; noted.
6. **Windows** (only CI shows): the warns test and the unreadable-folder test shut with `icacls`, as the U11-R7 test does, and assert git's warning first, so a Git for Windows that stays silent fails them with that cause (the open item with U11-R7 and U11-F15).

### Proposed `docs/changes.md` row

For the ING-015 and ING-352 edit the coordinator writes: `| CH-NNN | <date> | docs/specs/03-ingestion.md | ING-015 lists the fallback triggers (git unusable, a warning on its standard error, a core.ignorecase other than the root's case rule, read after the listing), that the root's case rule governs, and that tracked files are merged in the last two; ING-352's ING_GIT_FALLBACK widened to match | U11-S1, U11-S2, U11-S3, docs/plans/reviews/m1-p2-u11-discovery.md |`

### Not completed

- Fault D2 is shown only on a volume that keeps `straße` and `strasse` apart (Linux and Windows CI).
- The Windows legs of the two new `icacls` tests run first in CI (deviation 6).
