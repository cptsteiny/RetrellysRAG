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
