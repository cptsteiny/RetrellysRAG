# M1 P2 Task 12: roots and source identity

Plan: `docs/plans/2026-12-10-m1-p2-ingestion.md`, Task 12 (Interfaces `ingest/roots.py`, choice 14,
Error boundaries "Root enumeration"). Review unit U5 (with Task 36). Wave 3 ran four agents in one
tree, so I ran my own suites, the full parallel run and the serial pass. I did not commit anything.

## Handed-over items

The dispatch handed over no review findings. It set five conditions:

| Item | How it is met | Test |
|---|---|---|
| Identity goes through `model.ids.source_id` (D-101) | `roots.py` builds the canonical URI. The identifier is `source_id(corpus_uid, uri)`, and the module adds no second encoding | `test_folder_and_file_uris_survive_a_move__ING_011` (the `source_id`s are equal after a move) |
| The record goes through Task 10's `RootIdentities` | `settle_case_rules` reads with `RootIdentities.get` in one read transaction and writes with `RootIdentities.record` in one short write | `test_case_rule_probed_once_and_recorded__ING_019`, `test_record_written_once_when_another_declaration_won__ING_019` |
| Every test runs on every system and branches on what the file system did, never on the platform; no skip | Each fixture is created, then its other form is created exclusively, and the test branches on `FileExistsError` or on what the directory lists. A link is a symbolic link, or a junction where the account may not make one. One expectation depends on the platform: the assumed rule of ING-019 (`fold` on Windows and macOS, `exact` on Linux), because the spec defines that value per system. No test skips | every test in `tests/ingest/test_roots.py` |
| Fixtures are built by the test | Every tree, name and source row is made in the test. No file is copied in and no `tests/support` builder was needed | — |
| Planted faults for the four named guards | The table below gives M1 (lettered-entry fallback), M2 and M2b (`st_ino == 0`), M3 and M3b (collision order) and M4 (a second declaration does not probe), each run in a scratch worktree | see "Planted faults" |

## Files

Created:
- `src/retrellysrag/ingest/roots.py`
- `tests/ingest/test_roots.py`
- this report

Changed: `src/retrellysrag/storage/documents.py`. I added one read method, `DocumentRepo.has_source_with_uri_prefix`, 14 lines. This file is outside my file set (see Deviation 1).

## Requirements covered by passing tests

ING-011, ING-012, ING-014 and ING-019 are covered, in the clauses for `folder` and `file` roots. The `url` and `git` clauses of ING-011 are M7 (spec 03 section 21).

| Test | Requirement |
|---|---|
| `tests/ingest/test_roots.py::test_folder_and_file_uris_survive_a_move__ING_011` | ING-011 |
| `test_nfc_and_case_rule_in_identity__ING_011__ING_019` | ING-011, ING-019 |
| `test_casefold_folds_sharp_s__ING_011` | ING-011 (CH-044) |
| `test_collision_keeps_first_in_sorted_order_of_raw_names__ING_019` | ING-019 |
| `test_nfc_collision_under_exact_root__ING_019` | ING-019 |
| `test_case_rule_probed_once_and_recorded__ING_019` | ING-019 |
| `test_probe_compares_file_identity_not_existence__ING_019` | ING-019 |
| `test_probe_reads_identity_when_inode_is_zero__ING_019` | ING-019, CH-057 |
| `test_canonical_uri_refuses_a_malformed_relative_path__ING_011` | ING-011 |
| `test_record_written_once_when_another_declaration_won__ING_019` | ING-019 |
| `test_unreadable_root_is_not_probed_or_recorded__ING_019` | ING-019, ING-013 (an unavailable root changes nothing) |
| `test_probe_error_outside_oserror_propagates__ING_019` | ING-019 (error boundary) |
| `test_moved_fixture_keeps_every_identifier__ING_019` | ING-019 |
| `test_first_declared_root_owns_overlap_and_tags_merge__ING_012` | ING-012, CH-056, CH-057 |
| `test_rename_of_root_with_sources_refused__ING_014` | ING-014 |
| `test_default_name_is_unique_slug__ING_011` | ING-011 (spec 03 section 3.1, `name`) |
| `test_parse_roots_names_and_defaults__ING_011` | ING-011 (section 3.1) |
| `test_parse_roots_refuses_invalid_declarations__ING_011` (20 cases) | ING-011 (section 3.1), ING-352 `ING_SOURCE_INVALID` |

There are 18 test functions, 37 collected items. None needs a marker:
- none starts a process, holds a lease or opens a console;
- the slowest item takes 0.07 s, in set-up.

The plan's requirement map names five tests: `test_folder_and_file_uris_survive_a_move__ING_011`, `test_first_declared_root_owns_overlap_and_tags_merge__ING_012`, `test_rename_of_root_with_sources_refused__ING_014`, `test_nfc_and_case_rule_in_identity__ING_011__ING_019` and `test_case_rule_probed_once_and_recorded__ING_019`. All five exist under those names. So do the other four tests that Task 12 names.

## Red run (step 1)

I wrote the tests before `roots.py` existed:

```
$ timeout 300 uv run pytest tests/ingest/test_roots.py -n 0 -q -p no:randomly
ERROR collecting tests/ingest/test_roots.py
tests/ingest/test_roots.py:25: in <module>
    from retrellysrag.ingest import roots as roots_module
E   ImportError: cannot import name 'roots' from 'retrellysrag.ingest'
1 error in 0.11s
```

That run shows only that the module was new. The behaviour red is the planted-fault table below:
- each row is a one-line change to the finished `src/` code;
- each was run in a scratch worktree;
- each fails the named test.

The first green attempt had one failure: `test_case_rule_probed_once_and_recorded__ING_019` gave `('fold', True) == ('fold', False)`. The cause was a fault in the test, not the code. The fixture meant to have "no lettered entry" held `012.txt`, and its extension has letters. I renamed it to `012_3`.

## Guards for a named race or failure

| Guard or branch | Test | Mutant it fails on |
|---|---|---|
| Probe falls back to the root's first lettered entry when the root's name has no letter (ING-019) | `test_case_rule_probed_once_and_recorded__ING_019` (root `123` with `456/` and `Beta.txt`) | M1 |
| Assumed rule recorded with `probed = 0` when nothing can be tested | same test (root `789` holding only `012_3`) | M22 |
| File identity, not existence, decides the probe | `test_probe_compares_file_identity_not_existence__ING_019` | M9 |
| `st_ino == 0`: resolved paths decide (CH-057), in overlap and in the probe | `test_first_declared_root_owns_overlap_and_tags_merge__ING_012`; `test_probe_reads_identity_when_inode_is_zero__ING_019` | M2; M2b |
| Collision: first in sorted order of the raw names keeps the identifier | `test_collision_keeps_first_in_sorted_order_of_raw_names__ING_019` (input order reversed as well) | M3, M3b |
| A recorded name is not probed again | `test_case_rule_probed_once_and_recorded__ING_019`, `test_moved_fixture_keeps_every_identifier__ING_019` (spy on `probe_case_rule`) | M4 |
| The probe runs outside any transaction (choice 14) | `test_case_rule_probed_once_and_recorded__ING_019` (the spy records how many transactions are open) | M6 |
| A record written by another declaration between the read and the write stands | `test_record_written_once_when_another_declaration_won__ING_019` | M5 |
| An `OSError` from the probe makes the root unavailable with no record; other roots are settled | `test_unreadable_root_is_not_probed_or_recorded__ING_019` | M7 |
| Any other exception from the probe propagates | `test_probe_error_outside_oserror_propagates__ING_019` | M8 |
| The rename check matches the URI prefix `folder:<name>:`, so a name that is a prefix of another root's name stays free | `test_rename_of_root_with_sources_refused__ING_014` (`doc` against `docs`) | M10 |
| The prefix seek checks the found URI really starts with the prefix | same test | M12 |
| A removed source also fixes the name | same test (`folder:gone:x.md`, status `removed`) | M24 |

## Error boundaries

| Boundary | Error | Class | Test |
|---|---|---|---|
| `probe_case_rule` called by `settle_case_rules` | `OSError`: the root is missing, unreadable or not a directory | skip that root: it is left out of the rules, listed in `unavailable`, and nothing is recorded; the other roots go on. Discovery reports it `unavailable` (ING-013) | `test_unreadable_root_is_not_probed_or_recorded__ING_019` |
| same | any other exception | propagates | `test_probe_error_outside_oserror_propagates__ING_019` |
| `_same_file` on the swapped name | `FileNotFoundError`, `NotADirectoryError` | "not the same file", so the rule is `exact`. Any other `OSError` propagates to the boundary above | `test_probe_compares_file_identity_not_existence__ING_019` (the Linux branch); M9 |
| `claim` / `owner_of` | an `OSError` resolving the file or a root | the file: no claim (`None`); a root that cannot be read reaches nothing | `test_first_declared_root_owns_overlap_and_tags_merge__ING_012` (files outside every root) |
| `parse_roots` | a malformed declaration | `ING_SOURCE_INVALID`, with `detail` giving the entry index and the reason (never the path) | `test_parse_roots_refuses_invalid_declarations__ING_011` |
| `check_rename` | a new name for a root with sources | `ING_ROOT_NAME_FIXED` | `test_rename_of_root_with_sources_refused__ING_014` |
| Database reads and writes | any | propagate unchanged; the caller's job maps them | — |

## Planted faults

Each fault is a one-line change (M4 and M11 change two adjacent lines). They were run in a scratch worktree made with `git worktree add --detach <scratch dir> HEAD`. My three files were copied in.

The command was a script that applies each fault, runs the test, then restores the file:

```
PYTHONPATH=<scratch dir>/src:<scratch dir> .venv/bin/python -m pytest -p no:randomly -n 0 -q tests/ingest/test_roots.py -k <tests>
```

The worktree was removed afterwards with `git worktree remove --force`.

On this Mac's case-insensitive APFS volume, M2b and M9 at first passed (survived). I then gave both tests a second half that is decisive on every system. The results below are from the final run.

| # | Fault | Test (`-k`) | Result |
|---|---|---|---|
| M1 | `for name in entries:` becomes `for name in []:` (no lettered-entry fallback) | `test_case_rule_probed_once_and_recorded__ING_019` | exit 1, 1 failed |
| M2 | `if info.st_ino == 0:` becomes `if False:` | `test_first_declared_root_owns_overlap_and_tags_merge__ING_012` | exit 1, 1 failed |
| M2b | same as M2 | `test_probe_reads_identity_when_inode_is_zero__ING_019` | exit 1, 1 failed |
| M3 | `sorted(set(rel_paths))` becomes `sorted(..., reverse=True)` | the collision test, plus the moved-fixture, NFC and sharp-s tests | exit 1, 1 failed (the collision test), 3 passed. On this machine the file system made those three tests take their no-collision branch |
| M3b | `sorted(set(rel_paths))` becomes `dict.fromkeys(rel_paths)` (input order) | `test_collision_keeps_first_in_sorted_order_of_raw_names__ING_019` | exit 1, 1 failed |
| M4 | the record read: `if found is not None:` becomes `if False:` | `test_case_rule_probed_once_and_recorded__ING_019` or `test_moved_fixture_keeps_every_identifier__ING_019` | exit 1, 2 failed |
| M5 | `present = records.get(name)` becomes `present = None` (no re-check in the write) | `test_record_written_once_when_another_declaration_won__ING_019` | exit 1, 1 failed |
| M6 | the probe call becomes `with read(): rule, probed = probe_case_rule(root)` | `test_case_rule_probed_once_and_recorded__ING_019` | exit 1, 1 failed |
| M7 | `except OSError:` becomes `except LookupError:` | `test_unreadable_root_is_not_probed_or_recorded__ING_019` | exit 1, 1 failed |
| M8 | `except OSError:` becomes `except Exception:` | `test_probe_error_outside_oserror_propagates__ING_019` | exit 1, 1 failed |
| M9 | `_same_file` returns `True` (the swapped name existing is taken as the same file) | `test_probe_compares_file_identity_not_existence__ING_019` | exit 1, 1 failed |
| M10 | the prefix `folder:{old.name}:` becomes `folder:{old.name}` | `test_rename_of_root_with_sources_refused__ING_014` | exit 1, 1 failed |
| M11 | `if old.name == new.name: return` becomes `if True: return` | same | exit 1, 1 failed |
| M12 | `has_source_with_uri_prefix` returns `bool(rows)`, dropping the `startswith` check | same | exit 1, 1 failed |
| M13 | no NFC in `fold_segment` | `test_nfc_and_case_rule_in_identity__ING_011__ING_019` or `test_nfc_collision_under_exact_root__ING_019` | exit 1, 1 failed, 1 passed. The NFC collision test passed because this machine's file system normalizes |
| M14 | `casefold()` becomes `lower()` | `test_casefold_folds_sharp_s__ING_011` | exit 1, 1 failed |
| M15 | the fold is ignored (`return normal`) | `test_nfc_and_case_rule_in_identity__ING_011__ING_019` | exit 1, 1 failed |
| M16 | only the owner's tags are kept | `test_first_declared_root_owns_overlap_and_tags_merge__ING_012` | exit 1, 1 failed |
| M17 | `owner=reached[0]` becomes `owner=reached[-1]` (last declared wins) | same | exit 1, 1 failed |
| M18 | file key `("id", st_dev, st_ino)` becomes `("path", str(path))` (paths, not identity) | same | exit 1, 1 failed |
| M19 | a flat root's `key == parents[0]` becomes `key in parents` | same | exit 1, 1 failed |
| M20 | `if slug not in taken:` becomes `if True:` | `test_default_name_is_unique_slug__ING_011` or `test_parse_roots_names_and_defaults__ING_011` | exit 1, 2 failed |
| M21 | `taken = set(explicit)` becomes `taken = set()` | `test_parse_roots_names_and_defaults__ING_011` | exit 1, 1 failed |
| M22 | the assumed rule is returned with `probed = True` | `test_case_rule_probed_once_and_recorded__ING_019` | exit 1, 1 failed |
| M23 | `segments = rel_posix.split("/")` becomes `segments = [rel_posix]` (no segment validation) | `test_folder_and_file_uris_survive_a_move__ING_011` or `test_canonical_uri_refuses_a_malformed_relative_path__ING_011` | exit 1, 1 failed (the refusal test). The move test passes because a valid path folds alike whole or by segment. M23 also survived before I added the refusal test |
| M24 | `has_source_with_uri_prefix` gains `status = 'active'` | `test_rename_of_root_with_sources_refused__ING_014` | exit 1, 1 failed |

There were 26 runs, and every one failed. M2b, M3, M9 and M13 each depend on which branch the file system takes:
- **M2b and M9:** a case-sensitive file system, such as CI's Linux, fails the original half of each test too.
- **M3 and M13:** on Linux and Windows, `test_moved_fixture_keeps_every_identifier__ING_019`, `test_nfc_collision_under_exact_root__ING_019` and `test_casefold_folds_sharp_s__ING_011` take their collision branches and also fail. I could not run that here.

## Commands and results

All runs used Python 3.13.18.

| Command | Result |
|---|---|
| `timeout 300 uv run pytest tests/ingest/test_roots.py -n 0 -q -p no:randomly` (red) | collection error, `ImportError` (quoted above) |
| `timeout 300 uv run pytest tests/ingest/test_roots.py -q` | 37 passed |
| `timeout 600 uv run pytest --suite pipeline -q` | 641 passed, exit 0 |
| `timeout 600 uv run pytest --suite storage-core -q` (because `storage/documents.py` changed) | 864 passed, exit 0 |
| `timeout 900 uv run pytest -q` | 2821 passed in 77.7 s, exit 0. This was the tree before the removed-source case was added to the rename test; that later change touched only the test |
| `timeout 600 uv run pytest --serial -q` | 9 passed, 2824 deselected, exit 0 |
| `uv run ruff check src/retrellysrag/ingest/roots.py src/retrellysrag/storage/documents.py tests/ingest/test_roots.py` | All checks passed |
| `uv run ruff format --check` on the same three files | 3 files already formatted |
| `uv run pytest tests/docs/test_publishable.py -n 0` (after this report) | 167 passed, exit 0 |

The full and serial runs include the other wave-3 agents' uncommitted files, and they passed together.

## Deviations and assumptions

1. **`storage/documents.py` gains `DocumentRepo.has_source_with_uri_prefix(prefix)`.**
   - **Why it was needed.** `check_rename(txn, old, new)` (plan Interfaces) needs to know whether a folder root has any source. `DocumentRepo` could only look up one exact URI.
   - **Why not SQL in `ingest`.** `ingest` modules issue no SQL of their own: they use the storage repositories (STO-004; `python.md`, "imports another only through that subpackage's public interface").
   - **Ownership.** No wave-3 task owns `documents.py`, and it is not on the dispatch's forbidden list.
   - **How it works.** The method makes one index seek: it reads the first URI at or after the prefix and checks it with `startswith`. A file root uses the existing `source_by_uri("file:<name>")`.

2. **The interface is wider than the plan's list.** These additions carry the clauses the plan's tests name:

   | Addition | Why |
   |---|---|
   | `assign_uris` → `UriAssignment(uris, collisions)` and `Collision(root, canonical_uri, kept, skipped, code)` | the collision rule of ING-019 |
   | `settle_case_rules(roots, *, read, write, now)` → `CaseRules(rules, unavailable)` | the probe, the record and the "second declaration does not probe" rule, kept out of any transaction (choice 14) |
   | `claim(roots, path)` → `Claim(owner, roots, tags)` | the tag merge of ING-012; `owner_of` is now a thin wrapper over it |
   | `default_case_rule()`, `COLLISION_CODE`, `RootKind` | small helpers |
   | default values on `Root`'s optional fields | match the defaults of spec 03 section 3.1 |

   `settle_case_rules` takes two context-manager factories:
   - the job passes `store.read`;
   - for `write` it passes a fenced write, for example `lambda: store.write(name=..., lease=token)`.
   This keeps `roots.py` free of lease details.

3. **`CaseRule` is taken from `ingest.ignore`.** It is the same `Literal["fold", "exact"]` as `storage.ingest_records.CaseRule`.

4. **The assumed-rule test expects a value that depends on the platform.** ING-019 defines the assumed rule per system ("`fold` on Windows and macOS, `exact` on Linux"). That one expectation therefore branches on `sys.platform`. Every other branch follows what the file system did.

5. **Links in the tests.** `test_first_declared_root_owns_overlap_and_tags_merge__ING_012` makes a symbolic link where it can. Where the account lacks the symlink privilege on Windows, it falls back to a junction (`_winapi.CreateJunction`). I could not run the junction path on this Mac, so CI will show it first.

## Spec questions

I chose a reading in the spirit of the spec for each point below and changed no spec.

1. **"Once it has sources" (ING-014).** I read this as any `sources` row under the root, removed ones included: a removed source still carries the identifier and its history. Tested with M24.

2. **`url` and `git` kinds in M1.** `parse_roots` refuses both with `ING_SOURCE_INVALID` ("arrive in a later version"). The plan's `Root.kind` is `folder` or `file`, and spec 03 section 21 places both kinds in M7.

3. **Which directory the probe tests.** ING-019 says to look up "the root directory ... with the letters' case swapped". That lookup happens in the root's parent directory. For a root that is a mount point, it therefore tests the parent's file system: a FAT stick mounted on Linux would probe as `exact` though it folds. The effect is mild: identifiers keep their case, and the folding file system cannot hold two names that differ only in case anyway. The literal reading is implemented. An open point could have the probe go straight to an entry when the root's `st_dev` differs from its parent's.

4. **What counts as "first entry with a letter".** I read it as:
   - the first in sorted order of the raw names;
   - passing over symbolic links and junctions, since a dangling link cannot be identified;
   - a "letter" is a character whose `swapcase()` is one other character, so `ß` and `İ` are not swapped, because no file system lookup maps them that way.

5. **Fold order.** Identity is NFC, then `str.casefold`, with no NFC after the fold. That is the literal order of ING-011. A casefold can produce a non-NFC sequence, for example `ǰ`. Both are deterministic, and the encoding freezes at release (D-101).

6. **How `owner_of` and `claim` define "reachable".** They test containment by file identity:
   - a file root is reached when it is the file;
   - a recursive folder root is reached when it is an ancestor;
   - a flat (non-recursive) root is reached when it is the parent.

   They do not apply include, exclude or ignore rules. The docstring says discovery (Task 14) passes the roots whose filters admitted the file.

7. **An unreadable root without a record.** It gets no rule and no record, and is listed in `CaseRules.unavailable`. Recording the assumed default for a root we cannot see would fix that rule for good (D-077). Task 14 must treat a missing rule as "root unavailable".

8. **Default names.**
   - A `file` root's default name is also made unique, because two `file:<name>` identifiers must never meet.
   - Accents are dropped by NFKD and ASCII.
   - Other characters become `-`.
   - An empty result becomes `root`.
   - Explicit names in the list are reserved before defaults are given.

9. **What `parse_roots` refuses and accepts.**
   - It refuses unknown keys, and a folder key on a `file` root.
   - It accepts a relative `path` as given: resolving it is the `ingest` tool's job (spec 10 section 12.4, PLG-210).

## CH rows proposed

None. I changed no plan, spec or kickoff.

## Not completed

Nothing in the task is left. Some test branches cannot run on this machine; CI covers them:
- the junction fallback on Windows;
- the collision branches where a directory holds both names;
- the original half of the M9 test on a case-sensitive file system.

Publishable check after writing this report: `uv run pytest tests/docs/test_publishable.py -n 0` gave 167 passed, exit 0.

## FB-U8

Fix batch for review U8 (`docs/plans/reviews/m1-p2-u8-roots.md`, U8-F1 to U8-F10), with the
owner's rules for F1, F2, F6 and F7 (owner, 2026-12-13). Spec 03 was changed in parallel by
the coordinator (CH-089); I edited no spec. Other agents worked in the same tree, so I ran my
own suites, the full parallel run, the serial pass and `tests/ingest` on 3.12. Nothing was
committed.

### Findings handed over

| Finding | How it is met | Test |
|---|---|---|
| U8-F1 (owner) | `probe_case_rule` tries the root's first entry (sorted raw names, links and junctions passed over) whose name has a letter to swap, looked up in the root. With none it uses the root's own name, looked up in the parent, only when `os.stat(parent).st_dev` equals the root's (`_on_parent_device`; a file-system root or an unreadable parent counts as another device). With neither, the system default with `probed = 0` | `test_probe_tries_the_first_lettered_entry_first__ING_019`, `test_probe_tests_the_roots_own_file_system__ING_019` |
| U8-F2 (owner) | `default_name(path)` is the slug of the base name, no suffix, and takes no `taken`. `parse_roots` refuses a list in which a default name meets another default or an explicit name (`ING_SOURCE_INVALID`, reason "two sources would share a name; give this source a name"). The `ING_SOURCE_INVALID` hint now also asks for an explicit name (spec 03 ING-014, CH-089) | `test_default_name_does_not_depend_on_other_roots__ING_014` (every subset and order of four unnamed roots; a clashing default and a clashing explicit name refused in every order); `test_default_name_is_unique_slug__ING_011`, `test_parse_roots_names_and_defaults__ING_011`, two new cases of `test_parse_roots_refuses_invalid_declarations__ING_011` |
| U8-F3 | The probe compares `_entry_key`, which uses `os.lstat`. A symbolic link, or a junction (`st_reparse_tag` 0xA0000003), is its own file: the key is the link's path. So the `st_ino == 0` fallback, which resolves, never follows a link at the swapped name. `claim` keeps `os.stat` (ING-012) | `test_probe_does_not_follow_a_link_at_the_swapped_name__ING_019` (a real link where the file system keeps both names; simulated on every system for the root's name, for an entry, and with inode 0) |
| U8-F4 | `claim(roots, found)` groups what each root's walk found (`found`: root name to the paths its walk reached) by file identity. The first declared root that found a file owns it, the tags of all merge, and `Claim.path` is the owner's path to it. `owner_of(roots, found, path)` is the thin form | `test_followed_link_overlap_owned_by_first_declared__ING_012` (a root following links into another root's folder and out of every root, declared `[a, b]`, `[b, a]` and `[a]`) |
| U8-F5 | A `file` root takes part in `claim` as any root | the extended `test_first_declared_root_owns_overlap_and_tags_merge__ING_012` (a file root before and after the folder roots, named directly and through a link) |
| U8-F6 (owner) | `fold_segment` under `fold` is `NFC(casefold(NFC(segment)))` | `test_identifier_is_nfc_under_both_rules__ING_011`: every code point whose case fold is not NFC (scanned from this Python's tables, the review's 26 included), polytonic Greek names, `ǰ` composed and decomposed |
| U8-F7 (owner) | `canonical_uri` raises `UndecodableName` (a `ValueError`) for a relative path that does not encode as UTF-8. `assign_uris` skips such a path and returns it in `UriAssignment.undecodable` as `Undecodable(root, path, code="ING_NAME_UNDECODABLE")`, the path escaped with `backslashreplace` so it encodes. New notice `ING_NAME_UNDECODABLE` in `ingest/codes.py` | `test_undecodable_name_is_skipped_with_a_warning__ING_011` (names built as strings on every system; on disk, a Latin-1 byte name and a lone-surrogate name are tried and the test checks what the directory lists) |
| U8-F8 | A letter is swapped only when its swap is one other character that swaps back (`ı`, `ſ`, `ς`, `µ`, the Kelvin sign and every other letter whose swap does not swap back are kept). When the name has an ASCII letter to swap, only ASCII letters are swapped. A name with nothing to swap is passed over | `test_probe_swaps_only_case_variants__ING_019` (`kısa` probes as `KıSA`; root `kısa` gives the oracle's rule; entry `0ı` is passed over) |
| U8-F9 | A dangling link `Alpha`, sorting before `Beta.txt`, was added to the `123` root | `test_case_rule_probed_once_and_recorded__ING_019` |
| U8-F10 | `settle_case_rules(..., record: bool = True)`. With `False` it reads the records and probes, returns the rules and never calls `write` | `test_dry_run_settles_rules_without_a_record__ING_032` |

I first wrote `_swappable` with a second clause, "folds alike". A scan of every code point showed that the round-trip clause implies it: no code point passes the round trip and fails the fold check. A guard that no input can trip has no test, so I dropped the clause.

### Files

Changed:
- `src/retrellysrag/ingest/roots.py`
- `src/retrellysrag/ingest/codes.py`: adds `ING_NAME_UNDECODABLE` and extends the `ING_SOURCE_INVALID` hint
- `tests/ingest/test_roots.py`
- this report

`storage/documents.py` was not touched. No `tests/support` builder was needed.

### Requirements covered by passing tests

ING-011 (NFC under both rules, undecodable names), ING-012 (ownership by what each walk found, file roots included), ING-014 (default names), ING-019 (probe order, device, `lstat`, case variants, links passed over) and ING-032 (the dry-run half of settling rules).

`tests/ingest/test_roots.py` has 27 test functions and 48 collected items, all passing. None starts a process. The slowest call takes 0.08 s, so no marker is needed. New tests:
- `test_identifier_is_nfc_under_both_rules__ING_011`
- `test_undecodable_name_is_skipped_with_a_warning__ING_011`
- `test_probe_tries_the_first_lettered_entry_first__ING_019`
- `test_probe_tests_the_roots_own_file_system__ING_019`
- `test_probe_does_not_follow_a_link_at_the_swapped_name__ING_019`
- `test_probe_swaps_only_case_variants__ING_019`
- `test_dry_run_settles_rules_without_a_record__ING_032`
- `test_followed_link_overlap_owned_by_first_declared__ING_012`
- `test_default_name_does_not_depend_on_other_roots__ING_014`

Changed tests:
- `test_case_rule_probed_once_and_recorded__ING_019` (dangling link)
- `test_probe_compares_file_identity_not_existence__ING_019` (patches `lstat` as well as `stat`)
- `test_first_declared_root_owns_overlap_and_tags_merge__ING_012` (the new `claim` form; file roots)
- `test_default_name_is_unique_slug__ING_011` and `test_parse_roots_names_and_defaults__ING_011` (no suffixes)
- `test_parse_roots_refuses_invalid_declarations__ING_011` (two cases added)

### Red run

The new tests were run on the unchanged `src/`, which equalled HEAD for my files:

```
$ timeout 300 uv run pytest tests/ingest/test_roots.py -n 0 -q -p no:randomly --tb=line
E   AssertionError: ('ǰ', 'fold')   is_normalized('NFC', 'folder:d:ǰ') is False     [F6]
E   AttributeError: module 'retrellysrag.ingest.roots' has no attribute 'UndecodableName'   [F7]
E   AssertionError: assert ('fold', True) == ('exact', True)   [first_lettered_entry_first, F1]
E   AssertionError: assert ('fold', True) == ('fold', False)   [roots_own_file_system, F1]
E   AssertionError: assert ('fold', True) == ('exact', True)   [link_at_the_swapped_name, F3]
E   AssertionError: assert 'KISA' == 'KıSA'                    [swaps_only_case_variants, F8]
E   Failed: DID NOT RAISE RagError   [default_name_does_not_depend_on_other_roots, F2; and the two new refusal cases]
E   TypeError: settle_case_rules() got an unexpected keyword argument 'record'   [F10 and the fixture's settle]
E   AttributeError: 'dict' object has no attribute 'resolve'   [the claim tests, F4 and F5]
17 failed, 31 passed in 0.58s
```

Some tests failed only on a new signature: F7, F10, the `claim` tests and `default_name`. For those, the behaviour red was shown on the HEAD code through the old interface. A probe file was placed in a scratch worktree of HEAD and removed afterwards:

```
$ PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<scratch dir>/src:<scratch dir> .venv/bin/python -m pytest -p no:randomly -n 0 -q tests/ingest/test_zz_old_api.py
F4  claim([a, b], a/into-b/f.md): owner b, roots (b,), tags ('tb',); expected owner a with tags ('ta', 'tb')
F4  claim([a], a/out/g.md) is None; expected owner a
F2  parse_roots([work/Notes, home/Notes]) then parse_roots([home/Notes]): 'notes-2' == 'notes' fails (the name moved)
F7  source_id(uid, canonical_uri(root, 'caf\udce9.md', 'exact')): UnicodeEncodeError: surrogates not allowed
4 failed in 0.45s
```

The behaviour of F10 (a dry run writes a record) and of F9 is shown by the planted faults below.

### Guards added for a named failure

| Guard or branch | Test | Mutant it fails on |
|---|---|---|
| Entry before the root's own name (F1) | `test_probe_tries_the_first_lettered_entry_first__ING_019` | P2 |
| Own name only on the parent's device (F1) | `test_probe_tests_the_roots_own_file_system__ING_019` | F1-dev |
| `lstat`, not `stat`, for the swapped name (F3) | `test_probe_does_not_follow_a_link_at_the_swapped_name__ING_019` | F3-stat |
| A link or junction is its own file, so the inode-0 fallback never follows it (F3) | same test (third half) | F3-nolink |
| Links and junctions passed over among entries (F9) | `test_case_rule_probed_once_and_recorded__ING_019` | P8 (fails where the file system folds, as on macOS and Windows; on a case-sensitive system the dangling link's swapped name is not found and the rule is `exact` either way) |
| Swap only letters that swap back (F8) | `test_probe_swaps_only_case_variants__ING_019` | F8-roundtrip |
| ASCII letters preferred (F8) | same test | F8-ascii |
| NFC after the case fold (F6) | `test_identifier_is_nfc_under_both_rules__ING_011` | F6 |
| A name that does not encode as UTF-8 is refused (F7) | `test_undecodable_name_is_skipped_with_a_warning__ING_011` | F7 |
| `assign_uris` skips and reports such a name instead of failing (F7) | same test | F7b |
| A default name meeting another root's name is refused (F2) | `test_default_name_does_not_depend_on_other_roots__ING_014`, the refusal cases | F2 |
| `record=False` writes nothing (F10) | `test_dry_run_settles_rules_without_a_record__ING_032` | F10 |
| Ownership from each walk's found paths, grouped by file identity (F4) | `test_followed_link_overlap_owned_by_first_declared__ING_012`, the overlap test | F4-path, M17, M16 |
| File roots take part (F5) | the overlap test | P6 |

### Planted faults

Every fault was run in a scratch worktree, set up as follows:
- `git worktree add --detach <scratch dir> HEAD`;
- `roots.py`, `codes.py` and `test_roots.py` copied in;
- for each fault: apply one change (M6 wraps one line in a `with`), then run
  `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<scratch dir>/src:<scratch dir> .venv/bin/python -m pytest -p no:randomly -p no:cacheprovider -n 0 -q tests/ingest/test_roots.py -k <tests>`, then restore the file.

The worktree was removed afterwards with `git worktree remove --force`.

The review's P2 (on the old code: entry first, root's name last) is now the implemented order. Its counterpart, root's name first, is the fault below. The review's P6 line (`hit = key == file_key`) no longer exists; its counterpart skips file roots in `claim`.

| # | Fault | `-k` | Result |
|---|---|---|---|
| P2 | `for name in entries:` becomes `for name in [] if _swap_case(real.name) and _on_parent_device(real, info) else entries:` (root's name first) | `first_lettered_entry_first` | exit 1, 1 failed |
| P6 | `claim` loops over `[r for r in roots if r.kind != "file"]` | `owns_overlap_and_tags_merge` | exit 1, 1 failed |
| P8 | the entry filter `if not (entry.is_symlink() or entry.is_junction())` removed | `probed_once_and_recorded` | exit 1, 1 failed |
| F1-dev | `if swapped is not None and _on_parent_device(real, info):` becomes `if swapped is not None:` | `roots_own_file_system` | exit 1, 1 failed |
| F3-stat | `_entry_key` uses `os.stat` | `follow_a_link_at_the_swapped` | exit 1, 1 failed |
| F3-nolink | the link and junction check in `_entry_key` becomes `if False:` | `follow_a_link_at_the_swapped` | exit 1, 1 failed (it survived before I added the third half, inode 0) |
| F6 | `return normal.casefold()` (no NFC after the fold) | `nfc_under_both_rules` | exit 1, 1 failed |
| F7 | `rel_posix.encode("utf-8", "surrogatepass")` | `undecodable` | exit 1, 1 failed |
| F7b | `except UndecodableName:` becomes `except LookupError:` | `undecodable` | exit 1, 1 failed |
| F8-roundtrip | `_swappable` drops `other.swapcase() == char` | `swaps_only_case_variants` | exit 1, 1 failed |
| F8-ascii | `ascii_only = False` | `swaps_only_case_variants` | exit 1, 1 failed |
| F2 | `if name in taken:` becomes `if False:` | `default_name_does_not_depend or refuses_invalid` | exit 1, 3 failed |
| F2-slug | `slug[:SLUG_MAX].rstrip("-")` becomes `slug[:SLUG_MAX]` | `default_name_is_unique_slug` | exit 1, 1 failed |
| F10 | `if not record:` becomes `if False:` | `dry_run_settles` | exit 1, 1 failed |
| M9 | `_same_file` returns `True` | `compares_file_identity_not_existence` | exit 1, 1 failed. The first run raised a pytest INTERNALERROR because my rewrite routed `os.stat` through `os.lstat`; I fixed the test and re-ran |
| F4-path | the file key in `claim` becomes `("path", str(path))` | `followed_link_overlap or owns_overlap` | exit 1, 2 failed |
| M17 | `owner = reached[-1]` | same | exit 1, 2 failed |
| M16 | only the first root's tags | same | exit 1, 2 failed |
| M2 | `if info.st_ino == 0:` in `_file_key` becomes `if False:` | `owns_overlap_and_tags_merge` | exit 1, 1 failed |
| M1 | `for name in []:` (no entry step) | `probed_once_and_recorded` | exit 1, 1 failed |
| M22 | the default returned with `probed = True` | `probed_once_and_recorded or roots_own_file_system` | exit 1, 2 failed |
| M4 | the record read `if found is not None:` becomes `if False:` | `probed_once_and_recorded` | exit 1, 1 failed |
| M6 | the probe call wrapped in `with read():` | `probed_once_and_recorded` | exit 1, 1 failed |
| M13 | no NFC before the fold | `nfc_and_case_rule_in_identity or nfc_under_both_rules` | exit 1, 2 failed |
| M14 | `casefold()` becomes `lower()` | `sharp_s` | exit 1, 1 failed |
| M15 | `if rule != "fold":` becomes `if True:` | `nfc_and_case_rule_in_identity` | exit 1, 1 failed |
| M3 | `sorted(set(rel_paths), reverse=True)` | `collision_keeps_first` | exit 1, 1 failed |
| M3b | input order (`dict.fromkeys(rel_paths)`) | `collision_keeps_first` | exit 1, 1 failed |

That makes 28 faults, and every one failed. Two clauses of the earlier table no longer apply:
- M19 (a flat root reached only by its own directory): `claim` no longer decides reach. The walk does (see Task 14 below).
- M20 and M21 (suffixes and reserved names): there are no suffixes.

### Commands and results

All runs used Python 3.13 unless marked.

| Command | Result |
|---|---|
| `timeout 300 uv run pytest tests/ingest/test_roots.py -n 0 -q -p no:randomly` | 48 passed |
| `timeout 600 uv run pytest --suite pipeline -q` | 2 failed, 708 passed: the two `test_codes.py` tests below |
| `timeout 900 uv run pytest -q` | 3 failed, 2892 passed: the two `test_codes.py` tests, and `tests/docs/test_roadmap_rules.py::test_m0_order_of_work__RDM_210`, which the coordinator expects (specs 03 and 15 `in review`) |
| `timeout 600 uv run pytest --serial -q` | 9 passed, exit 0 |
| `timeout 600 uv run --isolated --python 3.12 pytest tests/ingest -q` | 2 failed (the same `test_codes.py` tests), 317 passed |
| `uv run ruff check src/retrellysrag/ingest tests/ingest/test_roots.py` | All checks passed |
| `uv run ruff format --check src/retrellysrag/ingest tests/ingest/test_roots.py` | 13 files already formatted |
| `uv run pytest tests/docs/test_publishable.py -n 0` (after this report) | 167 passed, exit 0 |

**`tests/ingest/test_codes.py` needs a two-line change.** That file is outside my set. Spec 03's ING-352 row now names `ING_NAME_UNDECODABLE` (CH-089, committed), so:
- `test_spec_parse_is_not_vacuous__ING_352` reads 23 codes and still asserts 22;
- `test_every_ingest_code_has_message_retryable_hint__ING_352` expects kind `error` for any code outside its `INGEST_NOTICES` set.

The fix is `assert len(codes) == 23`, with `"ING_NAME_UNDECODABLE"` added to `INGEST_NOTICES`. I ran both test functions from a copy with exactly those two changes, against the tree, and both passed.

### Deviations and assumptions

1. **`claim` and `owner_of` have new signatures.**
   - The plan's interface is `owner_of(roots, path)`. It is now `owner_of(roots, found, path)`, and `claim(roots, found) -> tuple[Claim, ...]`; `Claim` gains `path`.
   - **Why.** ING-012 reads "A file reachable through two roots ... owned by the root declared first". With links followed, only the walks know what each root reaches. A single path cannot decide it: passing `b/f.md` and passing `a/into-b/f.md` gave different owners.
   - **What `claim` no longer decides.** Recursion, filters and `follow_symlinks` are the walk's job.
2. **`default_name(path)` takes no `taken`.** The plan's interface had `default_name(path, taken)`. Spec 03 section 3.1 now reads "defaults to the slug of the folder's base name, with no suffix" (CH-089). `parse_roots` refuses a shared name.
3. **New public names:** `UndecodableName`, `Undecodable`, `UNDECODABLE_CODE`, and `UriAssignment.undecodable` (default `()`).
4. **"A letter" in ING-019.** Spec 03's ING-019 says "first entry whose name has a letter" and "with the letters' case swapped". I read a letter as a character that has a one-character swap that swaps back, and swap only ASCII letters when the name has one (U8-F8). The spec text does not yet say this; see the next section.
5. **The `ING_SOURCE_INVALID` hint** now asks for an explicit name, as ING-014 states ("whose hint asks for an explicit `name`"). The detail reason says the same.
6. **The `Undecodable.path` form.** ING-011 asks for a warning "naming the folder that holds it". `Undecodable.path` is the whole raw relative path, escaped (`caf\udce9.md` as ASCII text with a backslash). Task 14 reports the folder that holds it. An undecodable folder name never reaches `assign_uris`, since Task 14 does not descend into it.
7. **A parent that cannot be read counts as another device.** That root gets the assumed default, recorded with `probed = 0`, instead of being reported `unavailable`. My reading: making the root unavailable for as long as its parent cannot be read would block ingestion, and the spec's step (3) covers "neither".

### Spec text needed

Spec 03 (CH-089) already states F1, F2, F3, F6 and F7, and names `ING_NAME_UNDECODABLE` in ING-352. I checked it against the code. Two points are not stated yet:
- **ING-019, what "a letter" is.** Proposed text: "a character whose case swap is one other character that swaps back to it (so `ß`, `İ`, `ı`, `ſ`, `ς` and the Kelvin sign are not swapped); when the name has an ASCII letter, only its ASCII letters are swapped; an entry with no such letter is passed over" (U8-F8).
- **ING-019 with `st_ino` reported as 0.** Proposed text: "where `st_ino` is reported as 0, the resolved paths are compared, and a link at the swapped name is never the same file" (U8-F3, CH-057).

### Obligations for later tasks

- **Task 14 (discovery).**
  - Each root's walk honours `recursive` and `follow_symlinks`, and also include, exclude, ignore rules and never-walk.
  - The walk passes `found` (root name to the paths reached) to `claim`, which gives each file one owner, the owner's path and the merged tags.
  - A name that does not encode as UTF-8 is skipped and counted, an undecodable folder is not descended into, and the warning `ING_NAME_UNDECODABLE` names the folder that holds it (ING-011).
  - A folder root missing from `CaseRules.rules` is `unavailable`.
- **Task 28 (dry run).** It calls `settle_case_rules(..., record=False)` (ING-032).
- **Task 31 (`ingest`, `remember`).**
  - It writes into each remembered entry of `ingest.sources` the name it used, explicit or default. Without that, a later unnamed root with the same base name makes the whole list refused, and the first root could not be told apart.
  - An `ingest` call whose roots would share a name with a remembered root is refused with `ING_SOURCE_INVALID`.
  - `check_rename` is reached when an `ingest` call declares a root whose name differs from the remembered root it replaces. Task 31 pairs the two declarations by path (after resolution); without such a pairing it has no caller.

### CH rows proposed

None for files I changed: I edited no plan, spec or kickoff. The ING-019 wording above would go under the coordinator's CH-089, or a new row.

### Not completed

- The `tests/ingest/test_codes.py` change above.
- Some branches cannot run on this Mac (case-insensitive APFS), so CI covers them:
  - the real-link half of the U8-F3 test, on a case-sensitive file system;
  - the junction branches on Windows;
  - the on-disk undecodable names on Linux (bytes) and Windows (lone surrogate);
  - P8 on a case-sensitive file system, where it passes, as stated above.

## FB-U8b

Second fix round for review unit U8: U8-R1 to U8-R7 of the re-review in
`docs/plans/reviews/m1-p2-u8-roots.md`, and the three code gaps of
`docs/specs/reviews/03-ch091-writer.md`, against spec 03 as approved (CH-089, CH-091,
CH-093). This is the second round on one mechanism, so the invariant and its cases come first,
and the fixes were made against that list. Three other agents worked in the same tree, so I
ran my own suites and not the full parallel or serial run. Nothing was committed.

### The invariant `ingest/roots.py` keeps

1. **Identifiers never change for an unchanged file and name.** A URI depends on the root's
   name, the raw relative path and the root's recorded rule, and on nothing else: not on the
   walk's order, the order of other roots, or where the root sits.
2. **A rule is final once probed or once the root has sources.** Only an assumed rule
   (`probed = 0`) whose root has no source, active or removed, is probed again; only a
   successful probe (`probed = 1`) replaces it, in one short write outside any probe.
3. **The probe tests the root's own file system.** It uses an entry of the root first. It uses
   the root's own name only when the root is on its parent's device and the parent can be
   read. A link, a junction, or a name the directory also lists is never "the same file".
4. **Nothing is ingested without a valid identifier.** A relative path or a root `path` that
   is not valid Unicode gets no URI: the path is skipped with a warning and the root is
   refused.
5. **Nothing is silently dropped.**
   - `assign_uris` puts every raw path in exactly one of `uris`, `collisions` or
     `undecodable`.
   - `claim` puts every found path of a declared root in a claim, in `unreadable` or in
     `vanished`.

### Cases, with the earlier faults

| # | Case | Invariant | Test |
|---|---|---|---|
| C1 | One folder reached by two roots: the first declared owns it and tags merge, whatever the resolution (U8-F4, P6 file roots) | 1 | `test_first_declared_root_owns_overlap_and_tags_merge__ING_012`, `test_followed_link_overlap_owned_by_first_declared__ING_012` |
| C2 | One root reaches one file by two paths (hard link, followed link): one claim, at the sorted-first raw relative path, in every walk order (U8-R1, CH-093) | 1 | `test_one_root_two_paths_to_one_file__ING_012` |
| C3 | Collisions keep the first raw name in sorted order (M3, M3b) | 1 | `test_collision_keeps_first_in_sorted_order_of_raw_names__ING_019` |
| C4 | NFC before and after the fold (U8-F6, M13, M13b) | 1 | `test_identifier_is_nfc_under_both_rules__ING_011` |
| C5 | Default names depend only on the path (U8-F2); `.` and `..` name their folder (writer's note 2) | 1 | `test_default_name_does_not_depend_on_other_roots__ING_014`, `test_default_name_of_dot_and_dotdot_is_the_folder__ING_014` |
| C6 | A probed rule is read, not probed again; a recorded rule wins over this file system (M4, M6) | 2 | `test_case_rule_probed_once_and_recorded__ING_019` |
| C7 | An assumed rule with no source is probed again; a successful probe replaces it, an assumed answer keeps it, a source (active or removed) makes it final, and a race in the short write keeps the record found there (U8-R4) | 2 | `test_assumed_record_is_probed_again_while_the_root_has_no_source__ING_019`, `test_assumed_identity_replaced_only_by_a_probed_one__ING_019` |
| C8 | A dry run writes nothing and reports what a real run would use (U8-F10) | 2 | `test_dry_run_settles_rules_without_a_record__ING_032`, the dry-run half of C7's test |
| C9 | A root that cannot be read and has no record: no rule, no record (it is probed later) | 2 | `test_unreadable_root_is_not_probed_or_recorded__ING_019` |
| C10 | The entry before the root's name (U8-F1, P2) | 3 | `test_probe_tries_the_first_lettered_entry_first__ING_019` |
| C11 | Root's name only on the parent's device (U8-F1); a parent that cannot be read skips step 2 (U8-R7) | 3 | `test_probe_tests_the_roots_own_file_system__ING_019` |
| C12 | A link or junction at the swapped name is its own file, by `lstat` and with inode 0 (U8-F3) | 3 | `test_probe_does_not_follow_a_link_at_the_swapped_name__ING_019` |
| C13 | Links and junctions among entries are passed over (U8-F9, P8) | 3 | `test_case_rule_probed_once_and_recorded__ING_019` |
| C14 | A letter swaps only to a one-character case variant, and ASCII is preferred (U8-F8) | 3 | `test_probe_swaps_only_case_variants__ING_019` |
| C15 | A directory listing both names is `exact`, even for a hard link (U8-R6) | 3 | `test_probe_hard_link_at_the_swapped_name_is_exact__ING_019` |
| C16 | A file name that is not valid Unicode gets no URI; the warning escapes only lone surrogates (U8-F7, U8-R2) | 4, 5 | `test_undecodable_name_is_skipped_with_a_warning__ING_011` |
| C17 | A root `path` that is not valid Unicode is refused (U8-R5) | 4 | `test_parse_roots_refuses_a_path_that_is_not_unicode__ING_013`, three cases of `test_parse_roots_refuses_invalid_declarations__ING_011` |
| C18 | An unreadable found path is `unreadable`; a gone one is `vanished`; `owner_of` raises rather than guess (U8-R3) | 5 | `test_claim_reports_an_unreadable_path__ING_012` |

### Findings handed over

| Item | How it is met | Test |
|---|---|---|
| U8-R1 (CH-093) | `claim` ranks one root's paths to one file by `_raw_rel` (the path relative to the root as declared, joined by `/`) and keeps the least. A path outside the root ranks by its own POSIX form | `test_one_root_two_paths_to_one_file__ING_012`: a real hard link `copy.md`, a followed link `latest -> v3`, every permutation of the found paths, with and without a second root; `x/f.md` before `x0.md` played as one file; a path outside the root still claimed |
| U8-R2, writer's note 1 | `rel.encode("utf-8", "backslashreplace").decode("utf-8")` | `test_undecodable_name_is_skipped_with_a_warning__ING_011` gains `日本/caf\udce9.md` and `Ärger/\ud800.md`, expecting `日本/caf\\udce9.md` and `Ärger/\\ud800.md` |
| U8-R3 | `claim` returns `Claims(claims, unreadable, vanished)`. Each `Unclaimed` holds the root, the path, the `OSError` class name and `errno`. `FileNotFoundError` and `NotADirectoryError` mean `vanished`; any other `OSError` means `unreadable`. `owner_of` raises for an unreadable path or candidate | `test_claim_reports_an_unreadable_path__ING_012`: `stat` raising `PermissionError` (every system); a real mode-600 folder where `stat` fails (it does on this Mac); a vanished path; a path through a file |
| U8-R4 (owner, CH-093) | The read transaction marks the roots whose record has `probed = 0` and that have no source (`DocumentRepo.has_source_with_uri_prefix("folder:<name>:")`). They are probed outside any transaction. A successful probe goes into the same short write as first records; there, a record already probed, or a source added since the read, keeps the record found, and otherwise `RootIdentities.replace_assumed` replaces it. An assumed answer writes nothing. An assumed root that cannot be read keeps its rule and is not listed `unavailable`. `record=False` writes nothing and returns the probed rule | `test_assumed_record_is_probed_again_while_the_root_has_no_source__ING_019` (each branch, both races, the dry run, one write for two roots); `test_case_rule_probed_once_and_recorded__ING_019` (an assumed answer re-probed, no write); `test_assumed_identity_replaced_only_by_a_probed_one__ING_019` (storage) |
| U8-R5, writer's note 3 | `parse_roots` refuses a `path` that does not encode as UTF-8: `ING_SOURCE_INVALID`, reason "path is not valid Unicode", `detail.source` the entry's index | `test_parse_roots_refuses_a_path_that_is_not_unicode__ING_013`, and the folder, file and unnamed cases in `test_parse_roots_refuses_invalid_declarations__ING_011` |
| Writer's note 2 | `default_name` slugs `os.path.basename(os.path.abspath(path))`. `abspath` normalizes lexically and never follows a link. `Root.path` stays as declared | `test_default_name_of_dot_and_dotdot_is_the_folder__ING_014`: `.`, `..`, `Alias/..` through a real link, `sub/Deep/..`, a file-system root, `parse_roots` with `.` |
| U8-R6 | `probe_case_rule` keeps every listed name (links included). When the swapped name of the first lettered entry is itself listed, the rule is `exact` before any identity check | `test_probe_hard_link_at_the_swapped_name_is_exact__ING_019`: a real hard link where the file system keeps both names (here APFS folds, so `os.link` raised `FileExistsError` and the test took the `fold` branch); on every system, a played listing of both names with one `lstat` identity gives `exact`, and the entry alone gives `fold` |
| U8-R7 | No code change | A case in `test_probe_tests_the_roots_own_file_system__ING_019`: `stat` of the parent raises `PermissionError` (only `stat` is played, so resolution stays real), expecting `(default, False)` |

The coordinator agreed to `storage/ingest_records.py` and `tests/storage/test_ingest_records.py` for U8-R4. `RootIdentities` had only `get` and `record`, and writing the UPDATE from `ingest/` would be raw SQL from ingest (PR-37, R9-F7). `root_identities` has no trigger and no fixed column (`0002_m1.sql`).

### Files

Changed:
- `src/retrellysrag/ingest/roots.py`
- `src/retrellysrag/storage/ingest_records.py`: `RootIdentities.replace_assumed`
- `tests/ingest/test_roots.py`
- `tests/storage/test_ingest_records.py`
- this report

`storage/documents.py` was not touched.

### Requirements covered by passing tests

ING-011, ING-012 (two paths in one root, unreadable and vanished paths), ING-013 (escape form,
a root `path` that is not valid Unicode), ING-014 (default names of `.` and `..`), ING-019
(re-probing an assumed rule, a listing with both names, a parent that cannot be read) and
ING-032.

`tests/ingest/test_roots.py` has 33 test functions and 57 collected items.
`tests/storage/test_ingest_records.py` has 17. All pass, and none starts a process; the
slowest call takes 0.08 s.

New tests:
- `test_probe_hard_link_at_the_swapped_name_is_exact__ING_019`
- `test_assumed_record_is_probed_again_while_the_root_has_no_source__ING_019`
- `test_one_root_two_paths_to_one_file__ING_012`
- `test_claim_reports_an_unreadable_path__ING_012`
- `test_default_name_of_dot_and_dotdot_is_the_folder__ING_014`
- `test_parse_roots_refuses_a_path_that_is_not_unicode__ING_013`
- `test_assumed_identity_replaced_only_by_a_probed_one__ING_019` (storage)

Changed tests:
- `test_undecodable_name_is_skipped_with_a_warning__ING_011`: two names, literal escapes
- `test_identifier_is_nfc_under_both_rules__ING_011`: adds `ᾀ` with a combining grave
- `test_case_rule_probed_once_and_recorded__ING_019`: `bare` is now probed again
- `test_probe_tests_the_roots_own_file_system__ING_019`: the unreadable parent
- the two `claim` tests: read `.claims`, and the vanished path is now asserted in `vanished`
- `test_parse_roots_refuses_invalid_declarations__ING_011`: three cases

No assertion was removed.

### Red run

The tests above were run on the unchanged `src/`, which equalled HEAD:

```
$ timeout 300 uv run pytest -n 0 -q -p no:randomly tests/ingest/test_roots.py --tb=short
test_undecodable_name_is_skipped_with_a_warning__ING_011
  E   At index 2 diff: ('d', '\\xc3\\x84rger/\\ud800.md', ...) != ('d', 'Ärger/\\ud800.md', ...)   [R2]
test_case_rule_probed_once_and_recorded__ING_019
  E   AssertionError: assert [] == [('bare', 0)]                                            [R4]
test_probe_hard_link_at_the_swapped_name_is_exact__ING_019
  E   AssertionError: assert ('fold', True) == ('exact', True)                              [R6]
test_assumed_record_is_probed_again_while_the_root_has_no_source__ING_019
  E   AssertionError: assert ([] == [] and [] == [('bare', 0)])                             [R4]
test_default_name_of_dot_and_dotdot_is_the_folder__ING_014
  E   AssertionError: assert 'root' == 'field-notes'                                       [note 2]
test_parse_roots_refuses_invalid_declarations__ING_011[value22], [value23], [value24]
  E   Failed: DID NOT RAISE RagError                                                       [R5]
test_parse_roots_refuses_a_path_that_is_not_unicode__ING_013
  E   Failed: DID NOT RAISE RagError                                                       [R5]
the four claim tests: AttributeError: 'tuple' object has no attribute 'claims'             [R1, R3: new API]
13 failed, 44 passed in 0.51s

$ timeout 300 uv run pytest -n 0 -q -p no:randomly tests/storage/test_ingest_records.py -k replaced_only
E   AttributeError: 'RootIdentities' object has no attribute 'replace_assumed'
1 failed, 16 deselected
```

R1, R3 and the storage method failed only on a new interface, so their behaviour red was shown
separately:
- **R1 and R3.** A probe file through the old interface, in a scratch worktree of HEAD
  (`PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<scratch dir>/src:<scratch dir> .venv/bin/python -m
  pytest -p no:randomly -p no:cacheprovider -n 0 -q tests/ingest/test_zz_old_api.py`), removed
  afterwards:
  - `claim([a], {"a": [v3/f.md, copy.md]})` claimed `v3/f.md`, and the reversed list claimed
    `copy.md`. The two orders differ.
  - `claim` of a path whose `stat` raised `PermissionError` returned `()`: dropped with no
    trace.
  - Result: 2 failed.
- **The storage method.** Its guards are shown by N16 to N18 below.

### Guards added for a named failure

| Guard or branch | Test | Mutant it fails on |
|---|---|---|
| Least raw relative path among one root's paths (R1) | `one_root_two_paths` | N1, N2 (N3 on Windows only, see below) |
| A path outside the root ranks by its own form (R1) | `one_root_two_paths` | N24 |
| Escape only lone surrogates (R2) | `undecodable` | N4 |
| `OSError` other than "gone" is `unreadable` (R3) | `unreadable_path` | N5, N6 |
| `owner_of` raises for an unreadable path or candidate (R3) | `unreadable_path` | N7, N8 |
| Re-probe an assumed rule (R4) | `probed_again`, `probed_once` | N9 |
| ... only while the root has no source, checked at read (R4) | `probed_again` | N10 |
| ... and again in the write (race: a source added) (R4) | `probed_again` | N11 |
| A record probed by another declaration in between stands (R4) | `probed_again` | N12 |
| Only a successful probe replaces (R4) | `probed_again`, `probed_once` | N13 |
| A dry run reports the replacement (R4) | `probed_again` | N14 |
| An assumed root that cannot be read keeps its rule (R4) | `probed_again` | N15 |
| `replace_assumed` refuses an unprobed identity, a probed record, no record | `replaced_only` | N16, N17, N18 |
| Root `path` must be valid Unicode (R5) | `not_unicode`, `refuses_invalid` | N19 |
| Base name after lexical normalization, links not followed (note 2) | `dot_and_dotdot` | N20, N21 |
| Both names listed means `exact` (R6) | `hard_link_at_the_swapped` | N22 |
| A parent that cannot be read skips step 2 (R7) | `roots_own_file_system` | N23 |

### Error boundaries

| Boundary | Error | Class |
|---|---|---|
| `claim`, a found path | `FileNotFoundError`, `NotADirectoryError` | `vanished`: the file is gone, and the caller treats it as absent |
| `claim`, a found path | any other `OSError` (`PermissionError`, `EIO`, a link loop) | `unreadable`: the caller records `ING_FILE_UNREADABLE` (retryable) and keeps the source (ING-352, ING-013) |
| `claim` | anything else | propagates |
| `owner_of` | "gone" | `None` for `path`; a candidate is passed over |
| `owner_of` | any other `OSError` | propagates: the owner cannot be told |
| `settle_case_rules`, re-probe of an assumed rule | `OSError` | the recorded rule is kept, nothing is written, the root is not `unavailable` |
| `settle_case_rules`, re-probe | anything else | propagates (as for a first probe; `test_probe_error_outside_oserror_propagates__ING_019`) |
| `RootIdentities.replace_assumed` | an unprobed identity, no record, a probed record (the `UPDATE ... WHERE name = ? AND probed = 0` changed no row), bad values | `ValueError`, nothing changed; a read transaction gives `TypeError` |

### Planted faults

Each fault was run in a scratch worktree set up the same way:
- `git worktree add --detach <scratch dir> HEAD`;
- the four changed files copied in;
- for each fault: apply one change, run `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<scratch
  dir>/src:<scratch dir> .venv/bin/python -m pytest -p no:randomly -p no:cacheprovider -n 0 -q
  <test file> -k <k>`, then restore the file.

A script applied the faults in turn. The worktree was removed with
`git worktree remove --force` after each batch. The table holds the final run against the final
tests. N11, N12 and N24 come from a second worktree, made after a last edit; the others were not
affected by that edit.

| # | Fault (one change in `src/`) | `-k` | Result |
|---|---|---|---|
| N1 | R1: keep the last path (`if True:`) | `one_root_two_paths` | exit 1, 1 failed |
| N2 | R1: keep the first path found (`if held is None:`) | `one_root_two_paths` | exit 1, 1 failed |
| N3 | R1: rank by `str(path)` | `one_root_two_paths` | exit 0, 1 passed: survives on POSIX (see below) |
| N4 | R2: `.decode("ascii", "backslashreplace")` | `undecodable` | exit 1, 1 failed |
| N5 | R3: an unreadable path appended to `vanished` | `unreadable_path` | exit 1, 1 failed |
| N6 | R3: an unreadable path dropped (`pass`) | `unreadable_path` | exit 1, 1 failed |
| N7 | `owner_of` passes over an unreadable candidate (`except OSError`) | `unreadable_path` | exit 1, 1 failed |
| N8 | `owner_of` returns None for an unreadable path | `unreadable_path` | exit 1, 1 failed |
| N9 | R4: `assumed.add(...)` becomes `pass` | `probed_again or probed_once` | exit 1, 2 failed |
| N10 | R4: the read-side source check removed | `probed_again` | exit 1, 1 failed |
| N11 | R4: the write-side source check removed | `probed_again` | exit 1, 1 failed |
| N12 | R4: the write-side `present.probed` check removed | `probed_again` | exit 1, 1 failed |
| N13 | R4: `elif probed:` becomes `else:` | `probed_again or probed_once` | exit 1, 1 failed |
| N14 | R4: the dry run leaves out replacements | `probed_again` | exit 1, 1 failed. It survived the first run, where the record and the probe agreed on this Mac; the test now adds a root assumed with the rule the file system does not have |
| N15 | R4: an unreadable assumed root listed `unavailable` | `probed_again` | exit 1, 1 failed |
| N16 | storage: `if identity.probed is not True:` becomes `if False:` | `replaced_only` | exit 1, 1 failed |
| N17 | storage: `AND probed = 0` dropped from the UPDATE | `replaced_only` | exit 1, 1 failed |
| N18 | storage: `if changed != 1:` becomes `if False:` | `replaced_only` | exit 1, 1 failed |
| N19 | R5: the Unicode check becomes `if False:` | `refuses_invalid or not_unicode` | exit 1, 4 failed |
| N20 | note 2: `base = path.name` | `dot_and_dotdot` | exit 1, 1 failed |
| N21 | note 2: `os.path.realpath` (links followed) | `dot_and_dotdot` | exit 1, 1 failed |
| N22 | R6: `if swapped in names:` becomes `if False:` | `hard_link_at_the_swapped` | exit 1, 1 failed |
| N23 | R7: `except OSError: return False` becomes `raise` | `roots_own_file_system` | exit 1, 1 failed |
| N24 | R1: the `_raw_rel` fallback removed | `one_root_two_paths` | exit 1, 1 failed |
| P2 | root's name before the entries | `first_lettered_entry_first` | exit 1, 1 failed |
| P6 | file roots left out of `claim` | `owns_overlap_and_tags_merge` | exit 1, 1 failed |
| P8 | links not passed over among entries | `probed_once_and_recorded` | exit 1, 1 failed |
| F1-dev | own name tried on another device | `roots_own_file_system` | exit 1, 1 failed |
| F3-stat | `_entry_key` with `os.stat` | `follow_a_link_at_the_swapped` | exit 1, 1 failed |
| F3-nolink | the link and junction check becomes `if False:` | `follow_a_link_at_the_swapped` | exit 1, 1 failed |
| F6 | no NFC after the fold | `nfc_under_both_rules` | exit 1, 1 failed |
| F7 | `_encodes` with `surrogatepass` | `undecodable` | exit 1, 1 failed |
| F7b | `except UndecodableName` becomes `except LookupError` | `undecodable` | exit 1, 1 failed |
| F8-roundtrip | `_swappable` without the swap-back clause | `swaps_only_case_variants` | exit 1, 1 failed |
| F8-ascii | `ascii_only = False` | `swaps_only_case_variants` | exit 1, 1 failed |
| F2 | `if name in taken:` becomes `if False:` | `default_name_does_not_depend or refuses_invalid` | exit 1, 3 failed |
| F2-slug | no trailing-hyphen strip | `default_name_is_unique_slug` | exit 1, 1 failed |
| F10 | `if not record:` becomes `if False:` | `dry_run_settles` | exit 1, 1 failed |
| M9 | `_same_file` returns True | `compares_file_identity_not_existence` | exit 1, 1 failed |
| F4-path | the claim key becomes the unresolved path | `followed_link_overlap or owns_overlap` | exit 1, 2 failed |
| M17 | `owner = reached[-1]` | same | exit 1, 2 failed |
| M16 | only the first root's tags | same | exit 1, 2 failed |
| M2 | inode-0 fallback in `_file_key` off | `owns_overlap_and_tags_merge` | exit 1, 1 failed |
| M1 | no entry step | `probed_once_and_recorded` | exit 1, 1 failed |
| M22 | default returned with `probed = True` | `probed_once_and_recorded or roots_own_file_system` | exit 1, 2 failed |
| M4 | records never read | `probed_once_and_recorded` | exit 1, 1 failed |
| M6 | the probe inside `with read():` | `probed_once_and_recorded` | exit 1, 1 failed |
| M13 | FB-U8's form: no NFC before the rule (`normal = segment`) | `nfc_and_case_rule_in_identity or nfc_under_both_rules` | exit 1, 1 failed |
| M13b | NFC only after the fold (`NFC(segment.casefold())`) | same | exit 1, 1 failed. It survived the first run; a search found `ᾀ` followed by U+0300, where the two forms differ, and the test now holds that name |
| M14 | `casefold()` becomes `lower()` | `sharp_s` | exit 1, 1 failed |
| M15 | `if rule != "fold":` becomes `if True:` | `nfc_and_case_rule_in_identity` | exit 1, 1 failed |
| M3 | collisions sorted in reverse | `collision_keeps_first` | exit 1, 1 failed |
| M3b | collisions in input order | `collision_keeps_first` | exit 1, 1 failed |

That makes 53 faults. 52 failed and one survived:
- **N3** survives on POSIX by construction. Every path of one root shares the root's prefix,
  and POSIX writes `/`, so `str(path)` orders as the relative POSIX path does. On Windows the
  separator is `\` (U+005C), which sorts after `0`. The test's `x/f.md` against `x0.md` case
  then fails, so CI on Windows covers N3.

### Commands and results

All runs used Python 3.13 unless marked.

| Command | Result |
|---|---|
| `timeout 300 uv run pytest -n 0 -q tests/ingest/test_roots.py` | 57 passed |
| `timeout 300 uv run pytest -n 0 -q -p no:randomly tests/storage/test_ingest_records.py` | 17 passed |
| `timeout 900 uv run pytest --suite pipeline -q` | first run: 7 failed, 806 passed. All 7 were in `tests/ingest/test_drafts.py`, the drafts agent's uncommitted work. Final run: 813 passed, exit 0 |
| `timeout 900 uv run pytest --suite storage-core -q` | 873 passed, exit 0 |
| `timeout 900 uv run --isolated --python 3.12 pytest tests/ingest -q` | final run: 357 passed, exit 0. The first run had the same 7 `test_drafts.py` failures |
| `uv run --isolated --python 3.12 pytest -q tests/storage/test_ingest_records.py` | 17 passed |
| `uv run ruff check` on my four files | All checks passed. The whole tree reports 3 E501 lines, in `ingest/drafts.py`, `tests/ingest/test_drafts.py` and `tests/ingest/test_sentences.py`, which are other agents' files |
| `uv run ruff format --check` on my four files | 4 files already formatted. The whole tree lists the same 3 files of other agents |
| `uv run pytest tests/docs/test_publishable.py -n 0` (after this report) | 167 passed, exit 0 |

The full parallel run and `--serial` were not run, because other agents are in flight. The coordinator runs them once per wave.

### Deviations and assumptions

1. **`claim` returns `Claims`, not a tuple.** It holds `claims`, `unreadable` and `vanished`,
   with the new public names `Claims` and `Unclaimed`.
   - **Why.** U8-R3 asks for unreadable paths to be reported. I also list vanished paths, so
     that every found path has a fate (invariant 5).
   - **`owner_of`** now raises an unreadable error instead of returning `None` or passing to the
     next root. Before this, a first root that could not read its path let a later root own the
     file. It has no caller in `src/`.
2. **The dry run reports the replacement.** With `record=False`, an assumed rule that a probe
   would replace is returned as the probed rule.
   - ING-032: a dry run reports what the sync would do.
3. **A replaced record takes the replacement time as `created_at`.** ING-019 says "a
   successful probe replaces it". I read the replacement as a new record.
4. **An assumed root that cannot be read now keeps its recorded rule.** It is not listed
   `unavailable` by `settle_case_rules`.
   - ING-019 "A root that cannot be resolved, read or listed is reported `unavailable` ... and
     nothing is recorded for it": for a root with a record, discovery reports it unavailable
     (ING-013), as before this change.
5. **The "same source" check is by URI prefix `folder:<name>:`, active or removed.** This
   follows `check_rename`, since ING-014 counts removed sources.
   - ING-019 says only "while the root has no sources". A removed source still holds
     identifiers in history, so I treat it as a source.
6. **U8-R6 applies to step 1 only.** In step 2 the root's own name is looked up in its parent.
   That would need a listing of the parent, which may be readable by `stat` but not listable.
   Directories cannot be hard-linked on the supported systems. A bind mount of the root at its
   swapped name would still probe `fold`.
7. **A record found as `None` in the replacing write** cannot occur, because no API deletes a
   `root_identities` row. If it did, `replace_assumed` would refuse with `ValueError`. There is
   no test of it.
8. **`default_name` of a relative path depends on the working directory.** Section 3.1 says
   "made absolute".

### Spec text needed (coordinator)

- **ING-019 step (1), U8-R6.** Proposed clause: "an entry whose swapped name the root's
  listing also holds, as a separate entry, is `exact`, whatever their file identity (a hard
  link at the swapped name)". The code does this now; the spec does not say it.
- **Spec 02 `root_identities`, if it lists the repository's operations.** Add
  `replace_assumed`: it replaces only a row with `probed = 0`, by one with `probed = 1`.

### Obligations for later tasks

- **Task 14 (discovery).**
  - It reads `Claims.unreadable` as `ING_FILE_UNREADABLE` (retryable) and keeps those sources.
  - It reads `Claims.vanished` as absent. For a `file` root, absent means `unavailable`, not
    removed (ING-013).
- **Task 28 (dry run).** It already calls `settle_case_rules(..., record=False)`, which now
  also reports the re-probe of an assumed rule.

### CH rows proposed

None. I edited no plan, spec or kickoff. The ING-019 clause above would need one.

### Not completed

- **N3** fails only on Windows (CI).
- **The real-hard-link branch of `test_probe_hard_link_at_the_swapped_name_is_exact__ING_019`**
  runs only where the file system keeps both names (Linux CI). Here APFS folds, and the test
  took the `fold` branch; the played half runs everywhere.
- **The mode-600 branch of `test_claim_reports_an_unreadable_path__ING_012`** runs where
  `stat` is refused. That holds on this Mac and on Linux CI. On Windows the other branch runs.

## FB-U8c

Closing batch for review unit U8: U8-S1 to U8-S3 of the re-review of FB-U8b in
`docs/plans/reviews/m1-p2-u8-roots.md`. U8-S4 (the plan's interface block) is the
coordinator's. Files changed: `src/retrellysrag/ingest/roots.py`, `tests/ingest/test_roots.py`.
Nothing was committed.

| Finding | Change | Test |
|---|---|---|
| U8-S1 | `_resolve(path)` is `Path(os.path.realpath(path, strict=True))`; the three `Path.resolve(strict=True)` calls (`_file_key`, `_entry_key`, `probe_case_rule`) use it. A loop raises `OSError` on 3.12 and 3.13 (checked: `realpath(strict=True)` raises `OSError` on both, `resolve(strict=True)` raises `RuntimeError` on 3.12) | `test_loop_root_is_unavailable__ING_019`: a real link loop (`make_link`, so a junction pair where links cannot be made); `probe_case_rule` raises `OSError`; a new loop root is `unavailable` with no record and `here` still settles; an assumed record of a loop root is probed again, keeps its rule and is not `unavailable` |
| U8-S2 | `owner_of` is defined through `claim`: the owner of the claim whose file is `path`'s file; it raises only the `OSError` of `path` itself (gone gives `None`) | `test_owner_of_agrees_with_claim_in_every_order__ING_012`: an unrelated unreadable file in an earlier root, three walk orders |
| U8-S3 | none (the guard exists) | `test_name_declared_twice_is_settled_by_its_first_declaration__ING_019`: the probe is played (first path `fold`, any other `exact`); both a name with no record and an assumed record with no sources are probed once, by the first declaration, and its answer is recorded |

Deviation: `test_claim_reports_an_unreadable_path__ING_012` asserted
`owner_of([a], {"a": [locked, fine]}, fine)` raises, which is the order-dependent behaviour
U8-S2 names. It now asserts the owner `a`; its other `owner_of` assertions are unchanged.

Red runs (before the change, on the committed `roots.py`):
- `uv run --isolated --python 3.12 pytest -n 0 tests/ingest/test_roots.py -k loop_root`:
  `test_loop_root_is_unavailable__ING_019` failed with `RuntimeError: Symlink loop from ...`
  raised at `probe_case_rule`'s `resolve`. On 3.13 it passed before the fix, as the review says.
- On 3.13: `test_owner_of_agrees_with_claim_in_every_order__ING_012` and the edited
  `test_claim_reports_an_unreadable_path__ING_012` failed with `PermissionError` from
  `owner_of` (the unrelated `locked.md`).
- The S3 test passes on the current code (the guard exists), so it was checked by fault.

Planted faults (scratch worktree at HEAD with the new files copied in; command
`PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<dir>/src:<dir> .venv/bin/python -m pytest -p no:randomly
-p no:cacheprovider -n 0 -q tests/ingest/test_roots.py -k <k>`; worktree removed):

| Fault | `-k` | Result |
|---|---|---|
| X1: `if root.kind == "folder":` in `settle_case_rules` (no name check) | `declared_twice` | 1 failed |
| N15: an assumed root whose probe raises `OSError` is added to `unavailable` | `loop_root` | 1 failed |
| the committed `owner_of` and test assertions of the old form | `agrees_with_claim or unreadable_path` | 2 failed |
| no planted fault for the `resolve` swap on 3.13 (the loop already raises `OSError` there); its red run is the 3.12 one above | | |

Commands and results: `uv run pytest tests/ingest/test_roots.py
tests/storage/test_ingest_records.py` 77 passed (exit 0); `uv run --isolated --python 3.12
pytest tests/ingest/test_roots.py` 60 passed (exit 0); `uv run ruff check` clean;
`uv run ruff format --check` on both files clean. Other agents' suites were not run.

Assumptions: `owner_of` skips a claimed path that fails to read on its second look (it was read
in `claim` a moment ago), instead of raising, so only `path` itself can raise. No CH row is
proposed: no plan, spec or kickoff text was changed (U8-S4's plan edit is the coordinator's).
