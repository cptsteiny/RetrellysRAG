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
