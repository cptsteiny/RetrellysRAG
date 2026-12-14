# M1 P2 U8 review: roots and source identity

| | |
|---|---|
| Unit | U8 of `docs/plans/2026-12-10-m1-p2-ingestion.md`: Task 12 (commit 5a67efd) |
| Report | `docs/plans/reports/m1-p2-task-12.md` |
| Requirements | ING-011, ING-012, ING-013 (links), ING-014, ING-019, ING-032 (dry run); D-075, D-077, D-101, D-112; CH-044, CH-056, CH-057 |
| Result | 2 blocker (must-fix), 5 major (should-fix), 3 minor; all confirmed |

The committed versions were reviewed. Probes ran on macOS (case-insensitive APFS) with Python
3.13:

- six probe tests under `tests/_review_u8/`;
- interpreter probes of `probe_case_rule`, run in a scratch directory;
- a 20 MB case-sensitive APFS disk image, attached at a mount point in a scratch directory (so a
  case-sensitive volume sat under a case-insensitive parent), then detached and deleted;
- one scratch worktree at HEAD for planted faults. The run was checked to import the
  worktree's `src/`: the planted fault `casefold()` to `lower()` failed one test there.

The probe directory, the image and the worktree were removed afterwards. Severity maps to the
coordinator's terms: blocker is must-fix, major is should-fix.

## U8-F1: the probe tests the parent's file system, so a case-sensitive volume under a folding parent is recorded `fold` for good, and files are skipped

| Field | Content |
|---|---|
| ID | U8-F1 |
| Severity | blocker (must-fix): a wrong rule recorded permanently, with files never ingested. Fixing it changes ING-019's text, which carries D-077, so it goes to the owner |
| Status | confirmed |
| Requirement | D-077 ("the plugin probes whether **that file system** ignores case"); ING-019 ("looks up the root directory, or failing that its first entry with a letter in its name, with the letters' case swapped"); ING-019's collision rule |
| Where | `src/retrellysrag/ingest/roots.py:345-347`: the root's own name, case-swapped, is looked up in `real.parent`, before any entry of the root is tried |
| Scenario | A root is the top of a case-sensitive volume whose mount point sits in a case-insensitive directory. Examples: a case-sensitive APFS volume at `/Volumes/<name>` on macOS; any mount point inside a scratch or home directory; on Windows, a directory with per-directory case sensitivity (`fsutil file setCaseSensitiveInfo`, WSL) under an ordinary parent. The swapped name is looked up in the parent, which folds, so it finds the mount point. `os.stat` follows into the mounted root, the identity matches, and the rule is `fold`, `probed = 1`. Inside, `Readme.md` and `README.md` both exist. Under `fold` they share one identifier, so `Readme.md` is skipped with `ING_CASE_COLLISION` on every sync. The record is never probed again (ING-019), so the only cure is a new root name. The reverse case (a FAT or exFAT volume mounted on ext4 on Linux, the implementer's spec question 3) records `exact` on a folding volume, which is milder. The report calls the effect "mild"; that holds only for this reverse case |
| Evidence | On the case-sensitive image: the volume listed `['README.md', 'Readme.md']`; `probe_case_rule(Root(path=<mount point>))` returned `('fold', True)`; `assign_uris(root, ['Readme.md', 'README.md'], 'fold')` kept `README.md` and reported `Readme.md` as `ING_CASE_COLLISION`. As a control, a plain subdirectory `Plain` on the same volume probed `('exact', True)`. Planted fault P2 (try the lettered entry first, the root's name last): all 37 tests passed, so the order "root first, then entry" in the plan's Task 12 has no test either way |
| Suggested fix | Probe what lies on the root's own file system. Try the root's first lettered entry first, checking that the entry's `st_dev` is the root's. Fall back to the root's own name only when the root's `st_dev` equals its parent's (not a mount point). Otherwise use the assumed default with `probed = 0`. Bring the ING-019 rewording to the owner, as the plan's open point for the implementer's spec question 3. The minimal alternative keeps root first but skips it when `st_dev` differs from the parent's. That cures mount points but not Windows per-directory case sensitivity |
| Exit test | `test_probe_tests_the_roots_own_file_system__ING_019`. Monkeypatch `os.stat` so that the root reports a different `st_dev` from its parent, and the parent's lookup of the swapped root name returns the root's identity (as a folding parent would). The root holds a lettered entry whose swapped name is not found. Expect `('exact', True)`. The current code gives `('fold', True)` on every system |

## U8-F2: default root names depend on the order and membership of the list, so removing or adding a root renames another and moves its identifiers

| Field | Content |
|---|---|
| ID | U8-F2 |
| Severity | blocker (must-fix): identity changes. Sources take over another folder's history, and the case-rule record passes to another folder |
| Status | confirmed |
| Requirement | D-075 ("A root's name cannot change once it has sources"); ING-014; spec 03 section 3.1 (`name`: "defaults to the folder's base name, made unique **within the corpus**"); ING-019 (the record is per name) |
| Where | `src/retrellysrag/ingest/roots.py:202-209` (`parse_roots` gives defaults in list order, unique only against the names in the list); `default_name` at `:227-242` |
| Scenario | `ingest.sources` holds two unnamed folders, `<dir>/work/Notes` and `<dir>/personal/Notes`. Their names are `notes` and `notes-2`, and both have sources. The user deletes the first entry, and `personal/Notes` is now named `notes`. Every source of `personal/Notes` changes identifier (`folder:notes-2:*` becomes `folder:notes:*`). Its files are classified against the old `work/Notes` sources at the same relative paths: changed or unchanged by hash, inheriting another file's versions and history. The old `notes-2` sources look removed. `personal/Notes` also inherits `work/Notes`'s case-rule record, which may come from another file system. Putting a new unnamed `Notes` root first in the list does the same to the existing one. `check_rename` cannot catch either case: nothing pairs the old and the new declaration, and the plan gives it no caller |
| Evidence | Probe `test_default_name_shifts_when_a_root_is_removed`: before, `[('work', 'notes'), ('personal', 'notes-2')]`; after, `[('personal', 'notes')]`. Probe `test_default_name_shifts_when_a_root_is_prepended`: `work/Notes` moved from `notes` to `notes-2`. Both failed their assertion that the name is stable, so the defect holds |
| Suggested fix | Bring a rule to the owner. Recommended: a default name is the slug of the base name with no suffix. Two declarations that would share one are refused with `ING_SOURCE_INVALID`, asking for an explicit `name`. A name then never depends on the order or on other roots. The `ingest` tool (Task 31, `remember`) writes the name it used into `ingest.sources`. The alternative is to write every default name at first declaration and refuse an unnamed entry in a hand-edited list once the corpus has sources. Either way, state how `check_rename` is reached (which task pairs the old and new declaration of a root), or drop it from the interface |
| Exit test | `test_default_name_does_not_depend_on_other_roots__ING_014`. For each sublist and each reordering of a list of unnamed roots, every root that parses gets the same name. Two unnamed roots with one base name are refused with `ING_SOURCE_INVALID`, or get the rule the owner chooses |

## U8-F3: the probe follows a link at the swapped name, so a sibling link on a case-sensitive file system records `fold`

| Field | Content |
|---|---|
| ID | U8-F3 |
| Severity | major (should-fix): the same permanent outcome as U8-F1, through a rarer input. A code-only fix |
| Status | confirmed |
| Requirement | ING-019 ("the rule is `fold` when that resolves to the same file"; the lookup asks whether the **file system** folds); D-077 |
| Where | `src/retrellysrag/ingest/roots.py:300-314`: `_file_key` uses `os.stat`, which follows links, for the swapped name |
| Scenario | On ext4, or any case-sensitive volume, a root `Docs` has a sibling link `dOCS -> Docs`, or a root `123` has an entry `Beta.txt` beside a link `bETA.TXT -> Beta.txt`. Windows junctions behave the same, since `os.stat` follows them. The swapped lookup reaches the link, `os.stat` follows it to the same file, and the rule is `fold`. Files differing only in case then collide and are skipped, as in U8-F1 |
| Evidence | On the case-sensitive APFS image, root `Docs` with a sibling symbolic link `dOCS -> Docs`: `probe_case_rule` returned `('fold', True)` |
| Suggested fix | Compare `os.lstat` of the swapped name with `os.lstat` of the known name, so a link entry is its own file. On a folding system the swapped name is the entry itself, so the answer there is unchanged. Keep `stat` for the overlap checks of ING-012 |
| Exit test | `test_probe_does_not_follow_a_link_at_the_swapped_name__ING_019`: on a file system that keeps both names (oracle), a link at the swapped name gives `exact`; on a folding one the oracle shows no link can be made, and the test asserts the probe's `fold`. Simulate the case-sensitive half on every system by monkeypatching `os.lstat` and `os.stat` for the swapped name |

## U8-F4: `claim` decides reach by resolved ancestors, so a file reached through a followed link has no owner or the wrong one

| Field | Content |
|---|---|
| ID | U8-F4 |
| Severity | major (should-fix): ING-012's ownership is wrong for `follow_symlinks = true`, and Task 14 would inherit it |
| Status | confirmed |
| Requirement | ING-012 ("A file reachable through two roots is one source, owned by the root declared first ... reached through a link, still overlaps"); ING-013 (links followed when `follow_symlinks` is true) |
| Where | `src/retrellysrag/ingest/roots.py:404-432`: `claim` resolves the file and checks whether each root is one of the **resolved** file's ancestors |
| Scenario | (a) Root `a` (`follow_symlinks = true`) holds `link -> <dir>/outside`. Discovery under `a` finds `a/link/f.md`. `claim([a], a/link/f.md)` returns `None` ("no root reaches it"), because `outside` is not under `a`. (b) The link points into root `b`, declared second. The file is reachable through both, but `claim([a, b], ...)` says the owner is `b`, with roots `['b']`, against "owned by the root declared first". The tags of `a` are lost |
| Evidence | Probe `test_claim_through_followed_link_inside_root`: `claim` returned `None`. Probe `test_claim_followed_link_into_later_root`: owner `b`, roots `['b']`. Both failed their assertions, so the defect holds. The unit's ING-012 test covers only a root whose own `path` is the link |
| Suggested fix | Decide ownership from what discovery found: each root's walk yields `(root, file key)` pairs; group them by file key and give each file to the first declared root among the roots that found it, merging their tags. Then `claim` takes the roots that found the file, not a path to resolve. Or keep `claim`, but have it take each root's found path and test containment along that unresolved path. Record the obligation in Task 14's dispatch |
| Exit test | `test_followed_link_overlap_owned_by_first_declared__ING_012`: root `a` (follow links) holding a link into root `b`'s folder, declared `[a, b]` and `[b, a]`. The owner is the first declared each time and the tags merge. With only `a` declared, the file is owned by `a` |

## U8-F5: no test fails when `claim` ignores `file` roots

| Field | Content |
|---|---|
| ID | U8-F5 |
| Severity | major (should-fix): an ING-012 clause untested (D-112) |
| Status | confirmed |
| Requirement | ING-012; D-112; ING-017 (an explicit `file` root overrides the default excludes, so a file root inside a folder root is the common overlap) |
| Where | `src/retrellysrag/ingest/roots.py:421-422`; `tests/ingest/test_roots.py:538-587` uses only folder roots |
| Scenario | Planted fault P6: `hit = key == file_key` becomes `hit = False`. A file declared as a `file` root and also inside a folder root is then owned by the folder root even when the file root is declared first, and the file root's tags are lost |
| Evidence | P6 in the scratch worktree: 37 passed |
| Suggested fix | Add a file root to the ING-012 test, declared before and after a folder root that contains the file, reached directly and through a link |
| Exit test | the extended `test_first_declared_root_owns_overlap_and_tags_merge__ING_012` fails on P6 |

## U8-F6: under `fold` the identifier is not NFC for 26 code points, against D-077

| Field | Content |
|---|---|
| ID | U8-F6 |
| Severity | major (should-fix): it breaks a decision's text, and the encoding freezes at the first release (D-101), so this is the last cheap moment. The wording of ING-011 goes to the owner |
| Status | confirmed |
| Requirement | D-077 ("Every path segment in a source identifier is normalized to Unicode NFC"); ING-011 ("normalized to Unicode NFC and ... then case-folded"); D-101 |
| Where | `src/retrellysrag/ingest/roots.py:262-265` (`fold_segment`: NFC, then `casefold`, nothing after) |
| Scenario | `str.casefold` of an NFC string can produce a decomposed sequence. Polytonic Greek names (`ῶ`, `ΐ`, `ᾶ`, `ῆ`) and `ǰ` under a `fold` root therefore give identifiers that are not NFC. This is stable, since the input is NFC first, but it contradicts D-077. Any later code or tool that NFC-normalizes a URI before looking it up (a user-supplied URI filter, an import tool) misses the source. The test's `unicodedata.is_normalized("NFC", ...)` assertions use only ASCII and `é`, so they pass with this clause broken |
| Evidence | Probe `test_fold_output_not_nfc`: `canonical_uri(root, "ǰ.md", "fold")` is `'folder:d:ǰ.md'`, with `is_normalized('NFC') == False`. 26 code points have this property: U+01F0, U+0390, U+03B0, U+1E96 to U+1E99, U+1F50, U+1F52, U+1F54, U+1F56, U+1FB6, U+1FB7, U+1FC6, U+1FC7, U+1FD2, U+1FD3, U+1FD6, U+1FD7, U+1FE2 to U+1FE4, U+1FE6, U+1FE7, U+1FF6, U+1FF7 |
| Suggested fix | Under `fold`, `NFC(casefold(NFC(segment)))`; ING-011 says "then case-folded and normalized to NFC again" (CH row). Before the first release no stored identifier changes |
| Exit test | `test_identifier_is_nfc_under_both_rules__ING_011`: for every code point (or the 26 above plus `é`), `canonical_uri(..., rule)` is NFC under both rules |

## U8-F7: a name that is not valid Unicode passes `canonical_uri` and crashes `source_id`

| Field | Content |
|---|---|
| ID | U8-F7 |
| Severity | major (should-fix): one file stops the run on Linux and Windows, and the spec gives no rule |
| Status | confirmed |
| Requirement | ING-011 (identity); D-101 (UTF-8 bytes of the JSON array); ING-063 and ING-103 spirit (one bad file fails that file, not the run). The spec does not say what an undecodable file name is |
| Where | `src/retrellysrag/ingest/roots.py:268-277` accepts any `str`; the failure appears later in `src/retrellysrag/model/ids.py:54` |
| Scenario | On Linux a file named with Latin-1 bytes (`caf\xe9.md`) is listed by `os.scandir` as `'caf\udce9.md'` (surrogateescape). On Windows, NTFS allows unpaired UTF-16 surrogates in names. `canonical_uri` returns a URI holding a lone surrogate; `source_id` raises `UnicodeEncodeError`, and so would an SQLite insert. If discovery or the document step does not catch it, the job ends on one file |
| Evidence | Probe `test_surrogate_name_identity`: `source_id(uid, canonical_uri(root, 'caf\udce9.md', 'exact'))` raised `UnicodeEncodeError: ... surrogates not allowed` |
| Suggested fix | `canonical_uri` raises `ValueError` for a path that does not encode as UTF-8 (`str.encode('utf-8')` check), as it does for a malformed path. Spec 03 gains a skip reason for an undecodable name (counted, reported with the path in escaped form). Task 14 skips such files. Route the spec line through the coordinator |
| Exit test | `test_undecodable_name_is_refused__ING_011` (roots) and a Task 14 test where a file with an undecodable name is skipped with its reason and the rest of the root is discovered. On macOS, APFS refuses such names, so the discovery half branches on whether the file could be created |

## U8-F8: the probe answers `exact` on a folding file system for a name whose swapped letter is not a case variant (`ı`)

| Field | Content |
|---|---|
| ID | U8-F8 |
| Severity | minor: the wrong answer is the mild direction (`exact` on a folding file system) |
| Status | confirmed |
| Requirement | ING-019; D-077 |
| Where | `src/retrellysrag/ingest/roots.py:317-329` (`_swap_case` swaps every character whose `swapcase` is one other character) |
| Scenario | A root named `kısa` (Turkish dotless `ı`) on case-insensitive APFS. The swapped name is `KISA`. APFS folds `I` to `i`, not to `ı`, so the lookup fails and the rule is recorded `exact`. A tool that later renames `Readme.md` to `README.md` changes the identifier, where D-077 wanted it kept |
| Evidence | Interpreter probe on this Mac's APFS volume (which folds, by the exclusive-create oracle): `probe_case_rule` for `kısa` gave `('exact', True)`, and for `Docs` gave `('fold', True)` |
| Suggested fix | Swap a character only when `c.swapcase().casefold() == c.casefold()`, so its swap is a plain case variant. Better still, prefer an ASCII letter when the name or entry has one |
| Exit test | `test_probe_swaps_only_case_variants__ING_019`: `_swap_case("kısa")` leaves `ı` alone. On a folding file system (oracle), a root `kısa` probes `fold` |

## U8-F9: the "links passed over" guard of the entry fallback survives its removal

| Field | Content |
|---|---|
| ID | U8-F9 |
| Severity | minor |
| Status | confirmed |
| Requirement | ING-019; D-112; `.claude/rules/testing.md` (every guard for a named failure has a test that fails when the guard alone is removed) |
| Where | `src/retrellysrag/ingest/roots.py:349-351` |
| Scenario | Planted fault P8: the filter `if not (entry.is_symlink() or entry.is_junction())` is removed. A root `123` whose first lettered entry is a dangling link `Alpha`: on a folding file system, `os.stat` of the swapped name `aLPHA` raises `FileNotFoundError`, so the probe says "not the same file" and records `exact` for good. The docstring and report name this failure ("a dangling link cannot be identified") |
| Evidence | P8 in the scratch worktree: 37 passed |
| Suggested fix | Add a dangling link that sorts first to the `123` fixture of `test_case_rule_probed_once_and_recorded__ING_019` (a junction where the account cannot make a symbolic link) |
| Exit test | that test fails on P8 on a folding file system and still passes on the code |

## U8-F10: `settle_case_rules` always writes, so a dry run cannot get rules without writing to the corpus

| Field | Content |
|---|---|
| ID | U8-F10 |
| Severity | minor: an interface gap that Task 28 must work around |
| Status | confirmed (by reading) |
| Requirement | ING-032 (a dry run makes "no write to the corpus database"); ING-019 |
| Where | `src/retrellysrag/ingest/roots.py:359-398`: every root probed for the first time is recorded in `write()`, and there is no switch to leave the record out |
| Scenario | `ingest(dry_run=true)` with a new root: the dry run needs the case rule to compute identifiers and collisions. Calling `settle_case_rules` writes a `root_identities` row, against ING-032. Passing a no-op `write` cannot work, since `RootIdentities(txn).record` needs a real transaction |
| Evidence | Code reading: `if pending: with write() as txn: ... records.record(identity)` runs whenever a root was probed |
| Suggested fix | Add `record: bool = True`. With `False`, the probed answers are returned and not stored, and a later real run probes again. Note it in Task 28's dispatch |
| Exit test | `test_dry_run_settles_rules_without_a_record__ING_032`: `settle_case_rules(..., record=False)` returns the probed rule and `RootIdentities.get` is still `None` |

## Checked and found sound

- **Identity across moves and rule changes.** `canonical_uri` holds no path of the root. It
  uses `/` and validates segments. The record wins over a new probe: the spy shows no probe for
  a recorded name, and a record of the opposite rule is used on this file system. The
  moved-fixture test cannot see a change of raw name form on a real move between systems, but
  each mutant tried against it (no NFC, no fold, NFC only under one rule) failed it or another
  test.
- **Collision order.** Sorting whole raw relative paths gives the same winner as sorting the
  colliding segment, because colliding paths have equal segment counts and no colliding
  segment is a proper prefix of the other. `Collision` carries kept, skipped and the code. The
  NFC and `ß` collision tests branch on what the directory lists, not on the platform. Linux
  and NTFS take the two-name branch, APFS the one-name branch; the branch expectations were
  checked by reasoning for each.
- **The record race and transactions.** The probe runs with no transaction open (spy). The
  write re-reads and keeps a record another declaration wrote first (M5 of the report). An
  `OSError` makes the root unavailable with no record, and other errors propagate.
- **`has_source_with_uri_prefix`.** `sources.canonical_uri` has `BINARY` collation and a unique
  index (`0001_base.sql:36,47`). The `>=` seek plus `startswith` is exact for any prefix: a
  string at or above the prefix that does not start with it sorts above every string that
  does. `folder:a:` against `folder:ab:`, `folder:a-b:` and `folder:a0:` is decided correctly
  (`-` and digits sort below `:`). There is no `LIKE`, so `%` and `_` need no escaping.
  Removed sources count.
- **`st_ino == 0`.** It falls back to resolved paths in overlap and probe. Planted faults M2
  and M2b of the report hold.
- **Test cost.** 37 items run in 0.76 s on parallel workers; the slowest set-up is 0.29 s. None
  starts a process, and none needs a marker. The `set_lease_verifier` reset follows
  `tests/support/lease_kit.py`.
- **Interface.** The plan's signatures are kept. The additions (`assign_uris`,
  `settle_case_rules`, `claim`, `CaseRules`, `Collision`) are listed in the report. Task 14
  must also honour U8-F4 (ownership), U8-F7 (undecodable names) and a missing rule meaning the
  root is unavailable.
