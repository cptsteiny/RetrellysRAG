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

## Re-review of FB-U8

| | |
|---|---|
| Unit | Fix batch FB-U8 (commit b8031a8) for U8-F1 to F10; report `docs/plans/reports/m1-p2-task-12.md`, section "FB-U8" |
| Requirements | ING-011, ING-012, ING-013, ING-014, ING-019, ING-032 as edited by CH-089 and CH-091; D-075, D-077, D-101, D-112 |
| Result | 0 must-fix, 5 should-fix (U8-R1 to U8-R5), 2 minor (U8-R6, U8-R7). U8-F1 to F10 are fixed, each with a test that fails with its fix removed |

Method: macOS (case-insensitive APFS), Python 3.13. `tests/ingest/test_roots.py` and
`tests/ingest/test_codes.py`: 55 passed. The full parallel run: 2 failed, 2950 passed; the
failures are `test_m0_order_of_work__RDM_210` (expected) and `test_publishable.py` on another
agent's uncommitted review file (`m1-p2-u7-redaction.md`), not on this batch. Planted faults ran
in one scratch worktree at HEAD (`PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<dir>/src:<dir>
.venv/bin/python -m pytest -p no:randomly -p no:cacheprovider -n 0 -q tests/ingest/test_roots.py
-k <tests>`), removed afterwards. Probe scripts ran against the code in a scratch directory, and a
20 MB case-sensitive APFS image was attached at a scratch mount point for the real-file-system
probes, then detached and deleted. No project file other than this one was changed.

### The ten findings: fixed, and the fault that shows it

| Finding | Fixed | Planted fault (one line of `src/`) and result |
|---|---|---|
| U8-F1 | yes | P2 (the root's own name tried before the entries): 1 failed (`first_lettered_entry_first`). Device check removed (`if swapped is not None:`): 1 failed (`roots_own_file_system`) |
| U8-F2 | yes | `if name in taken:` made `if False:`: 3 failed |
| U8-F3 | yes | `_entry_key` with `os.stat`: 1 failed. Real file system: on the case-sensitive image a symbolic link `bETA.TXT -> Beta.txt` in a root `789` probes `('exact', True)` |
| U8-F4 | yes | file key made the unresolved path: 2 failed; `owner = reached[-1]`: 2 failed |
| U8-F5 | yes | P6 (`claim` loops over the roots that are not `file`): 1 failed |
| U8-F6 | yes | no NFC after `casefold`: 1 failed |
| U8-F7 | yes | encode with `surrogatepass`: 1 failed; `except UndecodableName` made `except LookupError`: 1 failed |
| U8-F8 | yes | round-trip clause dropped: 1 failed; `ascii_only = False`: 1 failed |
| U8-F9 | yes | P8 (the link filter of the entries removed): 1 failed here. As the report says, it fails only where the file system folds (macOS and Windows CI), which CI covers |
| U8-F10 | yes | `if not record:` made `if False:`: 1 failed |

Three faults survived; they are U8-R1, U8-R2 and U8-R7 below.

### Answers to the points pressed

- **A parent that cannot be read counted as another device.** Right, and spec 03 now says so
  (ING-019 step 2, CH-091): the step cannot tell which file system it would test. On POSIX it
  hardly happens, since `resolve(strict=True)` already looked up the root in its parent. On
  Windows, `os.stat` of a parent with denied access falls back to the directory listing and
  reports `st_dev` 0, so the device test fails without an exception. The `except OSError` branch
  has no test (U8-R7). The `real.parent == real` guard cannot be reached: a file-system root
  has an empty name, so `_swap_case` returns `None` first. It does no harm.
- **F8's letter rule.** It matches ING-019 as edited by CH-091. `kısa` swaps to `KıSA`; `ı`, `ς`,
  `ſ`, `µ`, the Kelvin sign, `ǅ`, `ϐ`, `ẞ` and `ﬀ` are not letters; `ǆ`, `σ`, Georgian `ა` and
  Cherokee `ꭰ` are. Names in CJK only have no letter and are passed over. On this APFS volume
  the swapped Georgian and Cherokee names were found (it folds them). A file system whose fold
  table is older than Python's can miss a non-ASCII swap. The result is then `exact` on a
  folding file system, which is the mild direction. A name with an ASCII letter swaps only
  those letters, which every folding file system folds.
- **`lstat` and `st_ino == 0`.** A link or junction at the swapped name is keyed as itself, so
  neither comparison follows it. Where `st_ino` is 0, the resolved paths decide. POSIX
  resolution keeps the typed case, so a folding POSIX volume reporting inode 0 probes `exact`
  (mild; the test states that branch). One identity hole remains: a hard link at the swapped
  name (U8-R6).
- **`claim(roots, found)` and `owner_of(roots, found, path)`.** Ownership no longer depends on
  where a file resolves: grouping is by `_file_key` over what each walk found. First declared
  wins, tags merge with the owner's first, and file roots take part. The only resolution left
  is the CH-057 path fallback for inode 0, which the spec states. No ancestry test remains. Two
  gaps remain: one root reaching one file by two paths (U8-R1), and a found path that cannot be
  read (U8-R3). `owner_of` has no caller in `src/`.
- **`UndecodableName` and the escaped path.** No raw byte and no absolute path reaches the
  record: the path is relative to the root, and a lone surrogate becomes `\udce9` text. But every
  valid non-ASCII character is written as UTF-8 byte escapes, against ING-013 as edited by
  CH-091 (U8-R2).
- **`settle_case_rules(record=False)`.** It writes nothing: `write` is never entered (the test
  wraps it), no record appears, and a later real run probes again. It opens one read
  transaction, which is no write (ING-032).
- **Tests across systems.** No test skips. The branches follow observed behaviour (the
  exclusive-create oracle, what a directory lists, whether `dOCS` could be made). The one
  platform condition is ING-019's default table. Junctions stand in where symbolic links cannot
  be made. The on-disk half of the undecodable test creates a byte name on Linux and a lone
  surrogate on Windows; each system refuses the other form, and APFS refuses both.

## U8-R1: one root reaching one file by two paths gives one claim, and its path, so its identifier, depends on the walk's order

| Field | Content |
|---|---|
| ID | U8-R1 |
| Severity | should-fix: identity depends on input order, and the rule is in no spec |
| Status | confirmed |
| Requirement | ING-012 (speaks of two roots only), ING-011 (the identifier comes from the path), D-075; D-112 |
| Where | `src/retrellysrag/ingest/roots.py:500` (`by_key.setdefault(key, {}).setdefault(root.name, path)`), `:506` (`path=paths[owner.name]`) |
| Scenario | Root `a` (`follow_symlinks = true`) holds `v3.md` and a link `latest.md -> v3.md`, or two hard links to one file. Before FB-U8 each path was claimed on its own, so there were two sources. Now both paths are one claim, and `Claim.path`, from which Task 14 derives the URI, is whichever path the walk passed first. If the walk order changes (`os.scandir` order differs by system and is not sorted), the source's identifier moves between `folder:a:latest.md` and `folder:a:v3.md`. When `latest.md` is repointed to `v4.md`, the URI `latest.md` passes from v3's history to v4's. No spec says that two paths of one root are one source, or which path names it |
| Evidence | Probe: `claim([a], {"a": [v3, copy, latest]})` gives one claim at `v3.md`, and the reversed list gives one claim at `latest.md`. Planted fault: keep the last path instead of the first (`[root.name] = path`): `-k ING_012` 2 passed |
| Suggested fix | Choose the owner's path without regard to order: the first in sorted order of the raw relative paths, as ING-019 does for collisions. Have the coordinator state in ING-012 that the paths by which one root reaches one file give one source, named by that path (CH row). Otherwise keep one claim per path and state that |
| Exit test | `test_one_root_two_paths_to_one_file__ING_012`: a hard link and a followed link inside one root, `found` given in both orders, give the same single claim with the same `path` |

## U8-R2: the escaped path of `ING_NAME_UNDECODABLE` writes every non-ASCII character as UTF-8 byte escapes

| Field | Content |
|---|---|
| ID | U8-R2 |
| Severity | should-fix: breaks ING-013 as edited by CH-091, and the warning cannot tell the user which entry to rename |
| Status | confirmed |
| Requirement | ING-013 ("each lone surrogate written as Python's `backslashreplace` escape ... and every other character as itself"; CH-091), ING-011 |
| Where | `src/retrellysrag/ingest/roots.py:330` (`rel.encode("utf-8", "backslashreplace").decode("ascii", "backslashreplace")`) |
| Scenario | A Linux folder `日本` holds a file with a Latin-1 byte name. The warning's path is `\xe6\x97\xa5\xe6\x9c\xac/caf\udce9.md`, not `日本/caf\udce9.md`. `Ärger/\ud800.md` on Windows becomes `\xc3\x84rger/\ud800.md` |
| Evidence | Probe of `assign_uris` with those two paths printed exactly those forms. Planted fault: `rel.encode("ascii", "backslashreplace").decode("ascii")`: the undecodable test passes (1 passed), because its names are ASCII apart from the surrogates |
| Suggested fix | `rel.encode("utf-8", "backslashreplace").decode("utf-8")`: a lone surrogate becomes `\udce9`, and every other character stays itself and encodes |
| Exit test | the undecodable test gains `日本/caf\udce9.md`, expecting `日本/caf\\udce9.md` (written with a doubled backslash in Python source) |

## U8-R3: `claim` silently drops a found path it cannot read, so the caller cannot tell an unreadable file from a gone one

| Field | Content |
|---|---|
| ID | U8-R3 |
| Severity | should-fix: maps an error to the wrong class, since an unreadable file looks deleted |
| Status | confirmed |
| Requirement | ING-352 (`ING_FILE_UNREADABLE`, retryable: "a permission or I/O error"), ING-013 (a `file` root whose file cannot be read is `unavailable`, and sync never removes its source), ING-292 |
| Where | `src/retrellysrag/ingest/roots.py:496-499` (`except OSError: continue`) |
| Scenario | On POSIX, a folder with read but no search permission (mode 600) lists its files, but `stat` of each fails with `EACCES`. The walk finds the files, and `claim` leaves them out with no trace. If Task 14 builds the discovered set from the claims, which is what `claim` is for, their sources are `removed` (or trip the mass-removal guard) instead of being recorded `ING_FILE_UNREADABLE` and kept. The same holds for a `file` root whose path becomes a dangling link, or a network share that fails `stat` with `EIO`. `FileNotFoundError` (the file vanished after the walk) is the only case in which dropping is right |
| Evidence | Probe: a folder of mode 600 holding `f.md`; `os.listdir` gave `['f.md']`; `claim([a], {"a": [that path]})` returned 0 claims and no other result. The test asserts the drop (`vanished.md`), and no test separates a vanished path from an unreadable one |
| Suggested fix | Return the paths that could not be read, with the error, beside the claims (for example `Claims(claims, unreadable)`). Drop only on `FileNotFoundError` and `NotADirectoryError`. Record in Task 14's dispatch that an unreadable path is `ING_FILE_UNREADABLE` |
| Exit test | `test_claim_reports_an_unreadable_path__ING_012`: `os.stat` monkeypatched to raise `PermissionError` for one found path (every system), and a real mode-600 folder where the oracle shows `stat` fails. The path is reported unreadable, not absent, and a vanished path is absent |

## U8-R4: a root at the top of another volume with no lettered entry records the assumed rule for good, even before it has a source

| Field | Content |
|---|---|
| ID | U8-R4 |
| Severity | should-fix, for the owner: a wrong permanent record in the harmful direction, made more likely by U8-F1's fix. Changing it touches ING-019's text, which carries D-077 |
| Status | confirmed |
| Requirement | ING-019 steps 2 and 3, "a root declared again with a recorded name uses the record and is not probed"; D-077 |
| Where | `src/retrellysrag/ingest/roots.py:430-433` (step 3) with `:451-456` (a recorded name is never probed again) |
| Scenario | On macOS a user declares a new, empty folder root (or one holding only `2024`, `2025` folders) at the top of a case-sensitive volume. Step 2 is skipped by the device check, so the rule is the system default `fold`, recorded with `probed = 0`. Later the root fills with `Readme.md` and `README.md`. They collide under `fold`, and one is skipped with `ING_CASE_COLLISION` on every sync. Before FB-U8 the root's own name was probed (wrongly, U8-F1); now no probe can ever replace the default. On Linux the same case at the top of an exFAT drive records `exact` (the mild direction) |
| Evidence | On the case-sensitive image, the mount point itself as a root, holding only `123`, `456` and `789`: `probe_case_rule` gave `('fold', False)`. `test_case_rule_probed_once_and_recorded__ING_019` asserts that the `bare` root (assumed) is not probed again |
| Suggested fix | Propose to the owner: a record with `probed = 0` whose root has no source (active or removed, as `check_rename` tests) is probed again at the next declaration, and replaced when the probe now gives `probed = 1`. No identifier exists yet, so nothing changes identity. Otherwise state in ING-019 that an assumed rule is final, so the user is told to declare a root once it holds a lettered entry |
| Exit test | `test_assumed_record_is_probed_again_while_the_root_has_no_source__ING_019`: an assumed record, a lettered entry added, and no source: the next settle probes and records `probed = 1`. With one source seeded, it does not probe |

## U8-R5: `parse_roots` accepts a root `path` that is not valid Unicode

| Field | Content |
|---|---|
| ID | U8-R5 |
| Severity | should-fix: a requirement unmet. CH-091 came after this batch, so this is new work, not a defect of the fix |
| Status | confirmed |
| Requirement | ING-013 ("a `path` that is not valid Unicode ... is refused with `ING_SOURCE_INVALID`, so the absolute path of ING-061 always encodes"; CH-091); the `ingest` tool's error list |
| Where | `src/retrellysrag/ingest/roots.py:227-229` (only type and emptiness are checked) |
| Scenario | `ingest.sources` holds a path such as `/x/caf\udce9` (a JSON `\udce9` escape, or a command-line argument holding the byte `0xE9`). It parses, and the first origin record holding the absolute path fails to encode, as U8-F7 described for a file name |
| Evidence | Probe: `parse_roots([{"kind": "folder", "path": "/x/caf\udce9", "name": "a"}, {"kind": "file", "path": "/y/\ud800.md", "name": "b"}])` returned both roots |
| Suggested fix | In `parse_roots`, `path.encode("utf-8")` and refuse a `UnicodeEncodeError` with `ING_SOURCE_INVALID` (reason "path is not valid Unicode") |
| Exit test | `test_parse_roots_refuses_invalid_declarations__ING_011` gains a folder and a file case, each with a lone surrogate in `path` |

## U8-R6: a hard link at the swapped name, on a file system that keeps both names, probes `fold`

| Field | Content |
|---|---|
| ID | U8-R6 |
| Severity | minor: the harmful direction (a permanent `fold`), but the input is rare |
| Status | confirmed |
| Requirement | ING-019 step 1 ("the rule is `fold` when the swapped name is the same file"); D-077 ("whether that file system ignores case") |
| Where | `src/retrellysrag/ingest/roots.py:365-370` (`_same_file` compares `lstat` identity only) |
| Scenario | On ext4 or a case-sensitive APFS volume, a root's first lettered entry `Beta.txt` has a hard link `bETA.TXT` beside it (a backup or deduplicating tool that links files under other names). `lstat` of both gives one device and inode, so the rule is `fold`, recorded for good. The two names then collide, and one is skipped on every sync |
| Evidence | On the case-sensitive image: a root `123` listing `['Beta.txt', 'bETA.TXT']` (hard link) probed `('fold', True)`, while a control root with `Beta.txt` alone probed `('exact', True)` |
| Suggested fix | Count a match as `fold` only when the swapped name is also absent from the root's listing (an exact string compare): a folding file system lists one form, a case-sensitive one lists both. The listing is already read. One clause in ING-019 step 1 (CH row) |
| Exit test | `test_probe_hard_link_at_the_swapped_name_is_exact__ING_019`: a real hard link where the oracle shows the file system keeps both names; on every system, a monkeypatched `os.scandir` listing that holds both names with `lstat` giving one identity, which expects `exact` |

## U8-R7: no test catches the "parent that cannot be read" branch

| Field | Content |
|---|---|
| ID | U8-R7 |
| Severity | minor: a guard for a named failure with no test (D-112; `.claude/rules/testing.md`) |
| Status | confirmed |
| Requirement | ING-019 step 2 ("or whose parent cannot be read, skips this step"; CH-091) |
| Where | `src/retrellysrag/ingest/roots.py:402-403` |
| Scenario | Fault: `except OSError: return False` made `except OSError: raise`. A root with no lettered entry whose parent's `stat` fails then raises, so `settle_case_rules` reports it `unavailable` on every sync, against the spec's "skips this step" |
| Evidence | That fault in the scratch worktree: `-k ING_019`, 14 passed |
| Suggested fix | Add a case to `test_probe_tests_the_roots_own_file_system__ING_019`: `os.stat` of the parent raises `PermissionError` (through `fake_lookups`), and the expected result is `(default, False)` |
| Exit test | that case fails on the fault above |

### Checked and found sound

- **Default names (U8-F2, ING-014 as edited by CH-091).** A name depends only on the declared
  path. Every subset and order of four roots is tested. A shared default, a default equal to
  an explicit name, and two explicit names are refused across kinds. The hint and the `detail`
  reason ask for a name. The slug steps match section 3.1 as edited by CH-091. The remembered-root rules
  (`ingest` cases 1 to 3) belong to Task 31; `parse_roots` cannot see remembered roots.
- **NFC after the fold (U8-F6).** The test scans every code point from this Python's tables, so
  it follows a later Unicode version.
- **The probe's order and device check (U8-F1).** Step 1 looks the name up in the root, so it
  tests the root's own file system even when the entry is a mount point. Step 2 runs only on
  the parent's device, and the review's exit scenario (a different `st_dev`, a folding parent,
  a lettered entry not found) gives `exact`. Windows per-directory case sensitivity on one
  volume is not caught by step 2. The owner accepted that (U8-F1's minimal alternative), and
  it applies only to a root with no lettered entry.
- **Codes.** `ING_NAME_UNDECODABLE` is a notice, not retryable, and its hint names no path.
  `test_codes.py` counts 23 codes, as ING-352 lists.
- **Test cost.** 48 items in about 0.4 s on one process. Nothing starts a process, and nothing
  needs a marker.

## Re-review of FB-U8b

| | |
|---|---|
| Unit | Fix batch FB-U8b (commit 8d436d7), the last round on U8, for U8-R1 to U8-R7 and the CH-091 writer's notes; report `docs/plans/reports/m1-p2-task-12.md`, section "FB-U8b" |
| Requirements | ING-011, ING-012, ING-013, ING-014, ING-019, ING-032 as edited by CH-093 and CH-094; D-075, D-077, D-112 |
| Result | 0 must-fix, 1 should-fix (U8-S1), 3 minor (U8-S2 to U8-S4). No finding breaks the batch's five-point invariant. U8-R1 to U8-R7 are fixed, each with a test that fails with its guard removed |

Method: macOS (case-insensitive APFS), Python 3.13 and 3.12. `tests/ingest/test_roots.py`,
`tests/storage/test_ingest_records.py` and `tests/ingest/test_codes.py`: 81 passed on 3.13.
The first two files passed on 3.12 too (74 passed). `test_roots.py` has 57 items and runs in
0.46 s; its slowest call takes 0.07 s. No test skips. The one platform branch is ING-019's
default table.

Planted faults ran in one scratch worktree at HEAD, which matches 8d436d7 for these files.
Each run used `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<dir>/src:<dir> .venv/bin/python -m pytest
-p no:randomly -p no:cacheprovider -n 0 -q tests/ingest/test_roots.py
tests/storage/test_ingest_records.py -k <k>`. Probe tests ran under `tests/_review_u8b/`. The
worktree and the probe folder were removed afterwards, and no project file other than this
one was changed.

### The invariant cases, re-run

I re-ran eight of the report's faults, and each failed as the report says:
- N5, N7: the `claim` and `owner_of` error classes;
- N10, N11, N12: the source check at read, the source check at write, and the
  `present.probed` check;
- N15: an unreadable assumed root kept off the `unavailable` list;
- N22: the listing check (CH-094);
- N23: a parent that cannot be read.

I also planted faults of my own:

| # | Fault (one change in `src/`) | `-k` | Result |
|---|---|---|---|
| X2 | read-side prefix without the closing `:` (`folder:<name>`) | `probed_again` | 1 failed (`held` beside `held-active`) |
| X3 | the same on the write side | `probed_again` | 1 failed |
| X4 | replace only when the probed rule differs from the assumed one | `ING_019 or ING_032` | 1 failed |
| X5 | `NotADirectoryError` counted as unreadable | `unreadable_path` | 1 failed |
| X6 | escape decoded as ASCII (`.decode("ascii", "backslashreplace")`) | `undecodable` | 1 failed (`日本/…`) |
| X7 | storage: the UPDATE leaves `probed = 0` | `replaced_only or probed_again` | 2 failed |
| X8 | the root `path` Unicode check off | `refuses_invalid or not_unicode` | 4 failed |
| X9 | `default_name` with `os.path.normpath` instead of `abspath` | `dot_and_dotdot` | 1 failed |
| X1 | the de-duplication of folder names in `settle_case_rules` removed | `ING_019 or ING_032` | 19 passed: U8-S3 |

Two branches have no test that can fail on macOS:
- **N3 (ranking by `str(path)`).** I confirmed by reasoning that only Windows CI can show it.
  On POSIX, `str(path)` and the POSIX relative path order alike, because every path of one root
  shares its prefix and the separator is `/`. On Windows the test's `x\f.md` against `x0.md`
  case differs: `\` (U+005C) sorts after `0` (U+0030), so N3 picks `x0.md` and the assertion
  `only.path == plain` fails. The test runs on Windows with no skip, and its fake `stat` gives
  an NTFS inode that is not 0. `PureWindowsPath.relative_to` matches the root's case without
  regard to case and keeps the found path's case (checked on 3.12 and 3.13), so `_raw_rel`
  gives the same rank there.
- **The real hard link at the swapped name.** That branch runs only where the file system keeps
  both names (Linux CI). The played listing runs on every system.

## U8-S1: on Python 3.12 a root that is a symbolic-link loop crashes `settle_case_rules` instead of being `unavailable`, and the new re-probe of an assumed rule adds a second path to the crash

| Field | Content |
|---|---|
| ID | U8-S1 |
| Severity | should-fix: an error mapped to the wrong class on a supported Python. It is not a breach of the batch's five-point invariant: no identifier is wrong, nothing is recorded, nothing is dropped. It does breach the batch's error-boundary table ("re-probe of an assumed rule: `OSError` → the recorded rule is kept") and ING-019's "a root that cannot be resolved ... is reported `unavailable`" |
| Status | confirmed |
| Requirement | ING-019 (a root that cannot be resolved is `unavailable`, nothing recorded), ING-013, CH-093 (an assumed rule is probed again); `.claude/rules/testing.md` (Python 3.12 and 3.13 differ) |
| Where | `src/retrellysrag/ingest/roots.py:464` (`real = root.path.resolve(strict=True)`), reached from `settle_case_rules`, whose `except OSError` does not catch it |
| Scenario | A folder root's path is a link loop (`la -> lb`, `lb -> la`): a mistaken link, or a root folder replaced by a link that points back. On Python 3.12, `Path.resolve` turns `ELOOP` (and the Windows error 1921) into `RuntimeError("Symlink loop from ...")`. Python 3.13 raises `OSError`. The `RuntimeError` passes through `settle_case_rules`, so the whole ingestion job fails at its start, and no root of the corpus syncs until the user fixes the link. On 3.13 the same root is reported `unavailable` and the other roots sync. Before this batch, only a root with no record reached the probe. Now an assumed root with no sources is probed again at every declaration, so an assumed root that later becomes a loop also crashes, though the batch says such a root keeps its rule |
| Evidence | A probe test with the real `settle_case_rules` and a real store (the `fx` fixture of `test_roots.py`) gave these results:<br>- 3.13: 3 passed. A new loop root is `unavailable == ("loopy",)`; an assumed loop root keeps `{"loopy": "fold"}`.<br>- `uv run --isolated --python 3.12`: 2 failed, each with `RuntimeError: Symlink loop from '<tmp>/la'`.<br>A direct check shows the same split: `resolve(strict=True)` raises `RuntimeError` on 3.12 and `OSError` on 3.13, while `os.stat` raises `OSError` on both.<br>`_file_key` and `_entry_key` call `os.stat` or `os.lstat` before any `resolve`, so `claim` maps a loop to `unreadable` on both versions. Only the probe is affected |
| Suggested fix | In `probe_case_rule`, resolve with `os.path.realpath(root.path, strict=True)`, which raises `OSError` on both versions. Otherwise catch `RuntimeError` from `resolve` and raise `OSError(errno.ELOOP, ...)`. Since this is the last U8 round, the coordinator may give it to Task 14, which owns links, loops and unreadable roots (plan, U11 review focus). Task 14 will resolve roots itself and must not repeat the defect. Sibling `Path.resolve()` calls in `storage/` and `config/` (`paths.py`, `slots.py`, `oslock.py`, `migrate.py`, `sqlite.py`, `config/service.py`) raise the same `RuntimeError` on 3.12 for a loop, including non-strict ones. They are outside U8; each needs its own triage |
| Exit test | `test_loop_root_is_unavailable__ING_019`: a real loop root (a symbolic link pair, or a junction pair where links cannot be made) with no record is `unavailable` and nothing is recorded, and an assumed loop root keeps its rule. The test must run on 3.12 in CI and fail there on the current code |

## U8-S2: `owner_of` raises when any earlier root holds one unreadable file, even one that has nothing to do with the path asked about, and whether it raises depends on the walk's order

| Field | Content |
|---|---|
| ID | U8-S2 |
| Severity | minor: `owner_of` has no caller in `src/`, and Task 14 uses `claim`. It disagrees with `claim` on the same input |
| Status | confirmed |
| Requirement | ING-012 (first declared root owns a file); the batch's invariant 1 (nothing depends on the walk's order) |
| Where | `src/retrellysrag/ingest/roots.py:610-625` (a candidate's non-"gone" `OSError` propagates) |
| Scenario | Root `a` holds one file that is locked or cannot be searched. Root `b` holds `f.md`, which only `b` found. `claim([a, b], ...)` says `b` owns `f.md`, but `owner_of([a, b], ..., f.md)` raises `PermissionError`. With `found = {"a": [fine, locked]}`, `owner_of(..., fine)` returns `a`; with `[locked, fine]` it raises. The answer depends on the order of the walk |
| Evidence | Probe: the `claim` call above gave owner `b`, and `owner_of` raised `PermissionError`. The batch's own test asserts the order-dependent raise (`owner_of([a], {"a": [locked, fine]}, fine)` raises) |
| Suggested fix | Remove `owner_of` from the public interface, since `claim` answers the question and reports unreadable paths. Otherwise define it through `claim`: the owner of the claim holding `path`, `None` when `path` is vanished, and a raise only when `path` itself is unreadable. Update the plan's interface block to match (U8-S4) |
| Exit test | If kept: with an unrelated unreadable file in an earlier root, `owner_of` returns the same owner as `claim`, for every order of `found` |

## U8-S3: no test covers "a name declared twice is settled once, by its first declaration"

| Field | Content |
|---|---|
| ID | U8-S3 |
| Severity | minor: a guard the batch added with no test (D-112). The input arises only through Task 31's repeat declarations |
| Status | confirmed |
| Requirement | ING-019 (the record is keyed by name), ING-014 case (1) (an `ingest` call declares a remembered root again); `.claude/rules/testing.md` (every added guard has a test) |
| Where | `src/retrellysrag/ingest/roots.py:502-504` |
| Scenario | Fault X1: `if root.kind == "folder":` without the name check. Two declarations of one name with no record, or with an assumed record and no sources, are both probed, and the last one's answer is recorded instead of the first's. With different paths, as in a rebase that Task 31 passes beside the remembered root, the recorded rule comes from the later path |
| Evidence | X1: `-k "ING_019 or ING_032"`, 19 passed |
| Suggested fix | Add a case to `test_case_rule_probed_once_and_recorded__ING_019`. Use two folder roots with one name: the first at a root whose probe gives one rule, the second played (`fake_lookups`) to give the other. Expect one probe and the first root's rule recorded |
| Exit test | That case fails on X1 |

## U8-S4: the plan's interface block still gives `claim` the old return type

| Field | Content |
|---|---|
| ID | U8-S4 |
| Severity | minor: interface drift in a living document. The kickoff's Task 12 row already says `Claims(claims, unreadable, vanished)` |
| Status | confirmed |
| Requirement | Plan `docs/plans/2026-12-10-m1-p2-ingestion.md`, interface block for Task 12; `docs/README.md` conventions (living documents say what is true now) |
| Where | `docs/plans/2026-12-10-m1-p2-ingestion.md:385-386` |
| Scenario | Task 14's implementer reads `claim(...) -> tuple[Claim, ...]` and `owner_of(...) -> Root \| None` with no raise. They may iterate the result as a tuple and never read `unreadable` or `vanished`. An unreadable file would then look gone, and its source would be removed: U8-R3 again, one layer up |
| Evidence | The plan's line 385 and the code's `claim(...) -> Claims` differ. The report states the obligation, but only the report and the kickoff hold it |
| Suggested fix | Coordinator: edit the interface lines in place (`-> Claims`, with `Claims` and `Unclaimed`; `owner_of`'s raise, or its removal per U8-S2), with a CH row. Add to Task 14's tests a case where an unreadable found file keeps its source (`ING_FILE_UNREADABLE`) and a vanished `file` root is `unavailable` |
| Exit test | Task 14: `test_unreadable_found_file_keeps_its_source__ING_013` |

### Points pressed, answered

- **`Claims` and what Task 14 needs.** Every found path of a declared root ends in exactly one
  of `claims`, `unreadable` or `vanished`, and the tests show each. `Unclaimed` carries the
  root's name, so Task 14 can treat a vanished path of a `file` root as `unavailable` and one of
  a `folder` root as absent (ING-013).
- **`PermissionError` on a parent directory.** On POSIX, a parent directory that may not be
  searched makes `os.stat` raise `EACCES`, and the path goes to `unreadable`. That is right: the
  walk listed the file, so it exists, and its source is kept (ING-352).
- **Other errors in `claim`.**
  - `ENOTDIR` (a path through a file) goes to `vanished`.
  - `ELOOP`, `EIO`, `ENAMETOOLONG`, and on Windows the errors for a delete-pending file
    (access denied) and an unready drive, go to `unreadable`. Each is conservative: the source
    stays and the next sync decides.
  - A non-`OSError` propagates. A walk's paths cannot hold a NUL or a lone surrogate outside
    `surrogateescape`, so none arises here.
- **The "no sources" check.**
  - It is a prefix test, `folder:<name>:`, on the `sources` table, active or removed. That
    matches `check_rename`. `canonical_uri` has the default BINARY collation
    (`0002_m1.sql:189`), so the one-seek test is sound.
  - The closing `:` matters, and X2 and X3 show it is tested.
  - Nothing in `src/` deletes a `sources` row, so "removed" stays visible.
  - The read check is repeated inside the write, and N10 and N11 both fail.
- **The race in the short write.** Each name in `replacing` is checked inside one write
  transaction (the record found probed, or a source present) before `replace_assumed`. The
  UPDATE's `AND probed = 0` and its one-row check make a double replacement impossible (N17,
  N18).
  - Content writes need the ingest lease, so two real runs cannot settle and discover one root
    at once.
  - A dry run (`record=False`) opens no write and creates no source.
- **`replace_assumed`.** It is a plain UPDATE that only moves `probed = 0` to `probed = 1`
  (X7, N16 to N18). `root_identities` has no trigger and no fixed column (spec 02 table, last
  column "none"), so an UPDATE breaks no guard rule.
- **`record=False`.** It writes nothing: `written == []` in the test, and the record keeps
  `NOW`. It returns the rule a real run would use (N14).
- **An unreadable root keeps its record.**
  - An assumed root whose re-probe raises `OSError` keeps its recorded rule and is not
    `unavailable` (N15).
  - A probed root is never probed, so it never reaches that branch.
  - U8-S1 is the 3.12 exception.
- **The escaped warning path.** `encode("utf-8", "backslashreplace").decode("utf-8")` escapes
  only lone surrogates, since only they fail to encode. `日本/caf\udce9.md` keeps `日本` (X6).
  ING-013 accepts that the escape can be confused with a literal backslash in a name.
- **`default_name` through `os.path.abspath`.** It matches spec 03 section 3.1 ("made absolute
  and normalized without following links").
  - `.` and `..` name their folder. A trailing separator is dropped.
  - `/`, and `C:\` on Windows, give an empty base name and so `root`. The test's
    `abspath(os.sep)` case covers both on CI.
  - `Alias/..` is taken lexically, so it can name a folder other than the one the system
    would reach through the link. The spec asks for exactly that, and the name only needs to be
    stable.
  - A relative path's name depends on the working directory, as the root's own folder does.
- **The listing check for a swapped name, and its cost.** `probe_case_rule` reads the whole
  top-level listing (one `scandir`, not recursive) and keeps a set of its names. The listing
  was read whole before this batch too, since the first lettered entry needs a sort. The set
  adds memory in proportion to the listing, not a second pass.
  - The probe runs only for a name with no record, or for an assumed record whose root has no
    sources. An assumed record exists only when the top level holds no lettered name, which
    in practice means a few numbered folders.
  - The repeated cost is one listing of the top level and one index seek per sync, while the
    root stays empty of sources.
  - A link at the swapped name counts as listed, which gives `exact`, the same answer as
    `lstat` would give.
- **What CH-093 leaves open.** An assumed record becomes final at the root's first source. A
  root at the top of a case-sensitive volume that holds only numbered folders with lettered
  files inside therefore keeps the assumed `fold` for good on macOS. The spec states this, and
  the owner chose it. It is no defect of the code.

### Checked and found sound

- Each of the batch's 18 cases has a test. The faults re-run here and X2 to X9 fail; X1 is the
  one gap (U8-S3).
- `claim` ranks by `_raw_rel`. The rank does not depend on the order of the walk or of other
  roots, and a path outside the root is still claimed (N24).
- The Unicode check on `parse_roots`: `ING_SOURCE_INVALID`, with the entry's index in the
  error's `detail`.
- `_entry_key` and `_file_key` call `lstat` or `stat` before any `resolve`, so `claim` maps
  loops and errors on the inode-0 path correctly on both Python versions.
- Test cost and parallel safety:
  - No process is started, and no test needs a marker.
  - `monkeypatch.chdir` is used, which is allowed (CH-076).
  - Mode changes are restored in `finally`.
  - Every scratch name lives under `tmp_path`.

## Audit of the FB-U8b re-review

| Finding | Outcome |
|---|---|
| U8-S1 | Fixed in FB-U8c (`9d2d0d4`): one `_resolve` through `os.path.realpath(strict=True)`, which raises `OSError` for a loop on 3.12 and 3.13. The loop test is red on 3.12 on the old code; planted fault N15 fails it. The same form outside roots (`storage/`, `config/`) is U8-S1b, deferred to P2's close in the kickoff. |
| U8-S2 | Fixed in FB-U8c: `owner_of` is defined through `claim` and raises only for `path` itself. The test of three walk orders is red on the old code. |
| U8-S3 | Fixed in FB-U8c: a test of the first declaration, proved by planted fault X1. |
| U8-S4 | Fixed by the coordinator in `a716f3a`: the plan's `claim` line returns `Claims`. |

U8 is closed.
