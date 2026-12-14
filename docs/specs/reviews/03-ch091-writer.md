# Spec writer report: spec 03, CH-091

| | |
|---|---|
| File | `docs/specs/03-ingestion.md` (602 lines; status stays `in review`; Last changed `2026-12-13 (CH-091)`) |
| Closes | Spec 03 findings of `docs/specs/reviews/p2-ch088-090.md` |
| Inputs | The review; D-075, D-077, D-101; owner decisions on 2026-12-13 (names across an `ingest` call and `ingest.sources`; names unique across kinds); `src/retrellysrag/ingest/roots.py` (FB-U8); `src/retrellysrag/models/sizing.py` (FB-U9, FB-U9b) |

## Findings and how they were closed

| Finding | Where | How it was closed |
|---|---|---|
| M1 (status) | Header | The header already read `in review`. Only "Last changed" was updated |
| M2 (name scope, rebase) | ING-014, `ingest` tool | Stated the owner's rule. An `ingest` call's roots are checked against each other and against `ingest.sources`. A remembered root's name with an explicit `name` at another path is a rebase: the entry takes the call's `path` and keeps every identifier. An unnamed root whose default name is a remembered root's at another path is refused with `ING_SOURCE_INVALID`, asking for a `name`. `remember` writes each root's name, explicit or default. Two explicit names in one list are refused. Added test clauses |
| M3, M4, S8, S9, S12 | Specs 07, 09, 10, 15 | Not in spec 03; the coordinator handles them. Section 11 step 1 now cites MOD-075's name form for `invalid_fact` |
| S1 (slug) | Section 3.1, ING-014 | New "Default name" paragraph: the four slug steps from `default_name`, the result in the `Slug` form, `root` when nothing is left, and examples (`My Notes`/`my-notes`, `日本語`/`中文`). ING-014's test now says "whose base names have distinct slugs" and adds a pair with one slug that is refused |
| S2 (a letter) | ING-019 | Defined a letter as `_swappable` uses it: its `swapcase` is one other character that swaps back. Gave the excluded examples. Only ASCII letters are swapped when the name has one. Added the `kısa` test |
| S3 (device, `st_ino` 0) | ING-019 | The comparison uses `lstat`. Where `st_ino` is 0, resolved paths are compared (CH-057). A link or junction at the swapped name is never the same file. The test sentence now reaches step (2)'s device condition (`probed` 0 against 1) and a link with `st_ino` 0 |
| S4 (undecodable) | ING-011, ING-013, ING-352, `ingest` | The skip reason is `undecodable_name` (ING-294). There is one warning per skipped entry, carrying the root's name and the root-relative path with `backslashreplace` escapes. A folder with such a name is not descended into. A root `path` that is not valid Unicode is refused with `ING_SOURCE_INVALID`. TOML cannot carry one, but a JSON `\ud800` escape or an undecodable command-line argument can |
| S5 (additions) | Report only | Listed below for the approval request |
| S6 (hint) | ING-014 | The code's one hint (MST-101) asks for an explicit `name`, and `detail` names the refused entry and the reason. The FB-U8 code already has this hint |
| S7 (tokenizer refusals) | Section 11 step 1 | Lists `absent`, `hash_mismatch`, `unreadable` (the library panic included) and `invalid_fact`, with each one's message and hint. An OS read error or a memory error propagates as an unexpected error (API-006) and never falls back to `chars4` |
| S10 (placement) | ING-011, ING-013 | ING-011 now ends with the URL and git clauses, then "has no identifier" and its test. The skip, count, warning and root-path rules moved to ING-013 with their test. ING-352 now cites ING-013 |
| S11 | ING-012 | The test sentence adds "(with explicit, distinct names, ING-014)" |
| Minor 4 | ING-014 | An unnamed entry takes its name from its current base name; give `name` to keep identity across a rename |
| Minors 1, 2, 3, 5 | `changes.md`, spec 01, plan, spec 10 | Not spec 03; the coordinator handles them |

## Beyond a decision (list these for the owner)

1. **Names unique across kinds: the reason given.** `sync` selects roots by name, and `root_identities` is keyed by name (ING-014).
2. **The base name of `.` and `..`.** The default name uses the last component of the path made absolute and normalized without following links. The code takes the declared text's last component (`Path(path).name`), so `.` and `..` give `root`. This looks wrong against "the folder's base name". **Code change needed** in `default_name` or `parse_roots`, with a test.
3. **Same name at the same path** declares the root again. With `remember`, the call's declaration replaces the remembered entry.
4. **Paths are compared by file identity after resolution** (ING-012) when telling "same path" from "another path".
5. **A remembered root's name with another kind** is refused (`ING_SOURCE_INVALID`).
6. **A rebase with `remember` false** is refused (`ING_SOURCE_INVALID`): a one-run rebase would be undone by the next sync. The owner may prefer another rule.
7. **Skip reason `undecodable_name`, one warning per entry, and the warning's escape form** (S4's recommendation).
8. **A root whose `path` is not valid Unicode** is refused with `ING_SOURCE_INVALID`.
9. **ING-019 details written from the code.** A root on the file system's top level, or whose parent cannot be read, skips step (2). An unavailable root records nothing and is probed later. A missing swapped name, or a path through a non-folder, is "not the same file".
10. **OS read and memory errors on the tokenizer file** propagate as unexpected errors (API-006). This follows S7's recommendation and the code.

## Code that differs from the text

| Code | Spec text | Needed |
|---|---|---|
| `roots.assign_uris`: `rel.encode("utf-8", "backslashreplace").decode("ascii", "backslashreplace")` | ING-013: only lone surrogates escaped, every other character as itself | `.decode("utf-8")`. As written, a valid `é` becomes `\xc3\xa9`, mixed with `\udce9` for raw bytes. The test uses ASCII-only names, so it needs a case with a valid non-ASCII character |
| `roots.default_name(path)` uses `path.name` as declared | Section 3.1: absolute, normalized without following links | Normalize first (point 2 above) |
| `roots.parse_roots` does not check that `path` encodes as UTF-8 | ING-013: refused with `ING_SOURCE_INVALID` | Add the check and a test |
| `ingest`-call checks against `ingest.sources` (rebase, refusal) | ING-014 | Task 31 (not yet built) |
| Counting under `undecodable_name`; a folder not descended into | ING-013 | Task 14 (discovery) |
| `tests/ingest/test_roots.py::test_undecodable_name_is_skipped_with_a_warning__ING_011` | The skip and warning clauses now sit in ING-013 | The test still verifies ING-011's "no identifier". The coordinator may add ING-013 to its name or split it when Task 14 adds the discovery test |

## Checks

| Command | Exit | Result |
|---|---|---|
| `uv run python tools/spec_check.py` | 0 | 1893 defined, 0 undefined, 0 range problems |
| `uv run python tools/doc_check.py open-items` | 0 | Nothing new from spec 03 |
| `uv run python tools/doc_check.py decisions` | 0 | |
| `uv run pytest -q --suite docs --suite config --suite pipeline` | 1 | 1 failed, 1689 passed. The one failure is the expected `test_m0_order_of_work__RDM_210` |

## Proposed CH row

| CH | Files | Change | Why |
|---|---|---|---|
| CH-091 | `docs/specs/03-ingestion.md` | Section 3.1: the default-name slug steps. ING-014: names checked across an `ingest` call and `ingest.sources`. An explicit remembered name at another path is a rebase; an unnamed root whose default name is a remembered root's at another path is refused; another kind, or a rebase with `remember` false, is refused; names are unique across kinds because `sync` selects by name; an unnamed entry's name follows its base name. ING-019: a letter defined, `st_ino` 0 and links, device test clauses. ING-011 and ING-013: undecodable names counted under `undecodable_name`, one warning per entry with an escaped path, and a root `path` that is not valid Unicode refused. ING-012: test with explicit names. Section 11 step 1: every `ING_TOKENIZER_MISSING` reason, and OS errors propagate. `ingest` tool text | Spec review `docs/specs/reviews/p2-ch088-090.md` (M2, S1 to S4, S6, S7, S10, S11, minor 4); owner, 2026-12-13 |

No open point was removed. Open points 2 and 5 are unchanged.
