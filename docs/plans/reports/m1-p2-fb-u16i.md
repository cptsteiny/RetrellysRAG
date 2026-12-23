# M1 P2 fix batch FB-U16i: report

Task: FB-U16i, review unit U16 (Office parsers), from `docs/plans/reviews/m1-p2-u16.md`, "Re-review
of FB-U16h" (U16-Z1, Z2) and "Audit of the FB-U16h re-review" with its four-point invariant for the
prolog scan. Requirements: SEC-091, ING-103, ING-100. Nothing committed. Python 3.13.18 locally;
the test files also run on 3.12. FB-U16h is `a5882fe`.

## Files

| File | Change |
|---|---|
| `src/retrellysrag/ingest/parsers/office.py` | `_ascii` (Python's round trip), `_MARKUP` and `_ASCII_BYTES` replaced by the allow-list `_DECLARABLE` and `_declared_encoding_allowed` (names compared with case, `-`, `_` and white space dropped); `_check_prolog` uses it; docstrings of the module and `_check_prolog`; `PARSER_REVISION` "10" |
| `tests/ingest/parsers/test_office.py` | New tests below; two `REFUSED_PROLOGS` rows; the probe `docx_johab_hides_a_pi_end`; version test "10" |
| `tests/ingest/parsers/test_office_work.py` | Not changed |

## Items handed over (the audit's invariant)

| Point | How met | Test |
|---|---|---|
| 1. The scan and `libxml2` read the same characters: UTF-8 (BOM optional), UTF-16 and UTF-32 found as `libxml2` finds them, and single-byte ASCII supersets on a `[CAL]` allow-list; every other declared encoding, every multi-byte one included, fails `malformed_xml` | `_DECLARABLE`: UTF-8, US-ASCII, ISO-8859-1 to -16 (no -12 exists), windows-1250 to -1254, -1256 and -1257, and the aliases of them `libxml2` accepts (LATINn, Ln, CPnnnn, ISO8859-n, ISO_8859-n, IBM819, CP819, ISO-IR-100, CSISOLATIN1, CYRILLIC, ARABIC, GREEK, HEBREW, ASCII, ANSI_X3.4-1968, ISO646-US, US). A declaration is checked only on a member read byte by byte; after a BOM, or with UTF-16 or UTF-32 found by the first characters, `libxml2` ignores it, as before | `test_allowed_single_byte_encodings_read_one_byte_as_one_character__SEC_091` (23 encodings, each checked in `libxml2`, aliases included); `test_an_allowed_declared_encoding_reads_and_a_doctype_in_it_is_refused__SEC_091` (5 names); `test_a_declared_encoding_off_the_allow_list_is_refused__SEC_091` (30 names); `REFUSED_PROLOGS[johab_hides_a_pi_end]`; the probe `docx_johab_hides_a_pi_end` (93 KB) |
| 2. A declaration not closed within the scan's limit is refused (fault Fc) | Unchanged code, now tested | `REFUSED_PROLOGS[declaration_longer_than_read]`, the reviewer's file: 2,000 spaces, then `encoding="UTF-7"`, then the UTF-7-encoded DOCTYPE |
| 3. The scan's work charged per chunk, linear (fault Fa) | Unchanged code, now tested | `test_prolog_scan_charges_the_characters_it_reads__ING_103` (a 1,000,000-character comment costs at least 15,625 steps) |
| 4. Every earlier case still holds | All of FB-U16h's planted faults re-run against the new code, each still failing (table below); the Y1 files and the earlier probes pass | the earlier tests, unchanged |
| `PARSER_REVISION` | "9" to "10": failure behaviour changes (declared encodings off the list are refused) | the version test |

## The allow-list, checked in `libxml2`

The decoding that matters is the one `libxml2` does (through iconv), not Python's. For each
candidate the test parses, in `libxml2` 2.14.6:
- every byte 0x20 to 0x7F alone (it must read as that ASCII character);
- for each defined high byte, that byte followed by every defined high byte, then by `a`, `-` and `>`, each pair followed by `?`. Each pair must read as two characters, the second unchanged.

Measured on the candidates the coordinator named:

| Encoding | Result |
|---|---|
| US-ASCII, ISO-8859-1 to -11, -13 to -16, windows-1250 to -1254, -1256, -1257 | Every ASCII byte is itself; no high byte combines with the next (0 of the defined first bytes) |
| windows-1255 | 23 first bytes combine with the following byte (Hebrew points composed onto a letter) |
| windows-1258 | 31 first bytes combine (Vietnamese tone marks composed onto a letter); a Latin letter followed by a mark combines too |

Neither windows-1255 nor windows-1258 ever swallows a markup character, but both combine bytes,
which point 1 rules out, so both are off the list (deviation 1). No ISO-8859-12 exists, and
`libxml2` refuses that name. `LATIN9` is not a name `libxml2` knows; it reads ISO-8859-15 under
its other names. TIS-620 and KOI8-R were not named; they are off the list and refused, as is any
name not on it.

## Red runs (step 1)

Scratch worktree at HEAD (`<scratchpad>/fb-u16i-wt`, `git worktree add --detach`), HEAD's
`office.py`, the new test file copied in; `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<wt>/src:<wt>
.venv/bin/python -m pytest -p no:randomly -p no:cacheprovider -n 4 -q --tb=line -rfp ...`.

1. The new tests, 63 selected: **55 failed, 8 passed**.
   - `probe[docx_johab_hides_a_pi_end]` overran the watchdog: `'rss': 108314624, 'seconds': 0.056`.
   - `REFUSED_PROLOGS[johab_hides_a_pi_end]` failed `DID NOT RAISE`.
   - The 23 single-byte tests failed on the missing `_declared_encoding_allowed` (API only; their `libxml2` checks are a property of `libxml2`).
   - The eight that passed: the five allowed-encoding cases (HEAD already read them), `declaration_longer_than_read` (HEAD has the guard: power shown by Fc), the charge test (HEAD has the charge: Fa), and one unrelated test the `-k` matched.
2. With the refused-encoding test reordered to parse first, at HEAD: **30 failed**. 21 `DID NOT RAISE RagError`, names HEAD's round-trip test accepted: JOHAB, CP1361, UHC, CP949, Shift_JIS, SJIS, CP932, EUC-JP, EUC-KR, EUC-CN, EUC-TW, GB2312, GBK, GB18030, Big5, Big5-HKSCS, HZ-GB-2312, windows-1255, windows-1258, CP1258, KOI8-R. Nine failed only on the missing function, names HEAD already refused: UTF-7, UTF-16, UTF-32, ISO-2022-JP, -KR, -CN, ISO-10646-UCS-2, ISO-8859-12, TIS-620.

## Planted faults

Scratch worktree at HEAD with my three files copied in; baseline `344 passed`. Each fault applied
alone to `office.py` by a script and restored; `pytest -p no:randomly -p no:cacheprovider -n 4 -q
--tb=line -rf <both Office test files> -k <expr>`. Every fault fails (exit 1). Worktree removed.

New in this batch:

| # | Fault | Result |
|---|---|---|
| Z1a | the allow-list check removed | 29 failed (the refused names, the JOHAB cases, UTF-7) |
| Z1b | JOHAB added to the allow-list | 3 failed: `REFUSED_PROLOGS[johab_hides_a_pi_end]`, `refused[JOHAB]`, `probe[docx_johab_hides_a_pi_end]` |
| Z1c | names not normalized (`encoding in _DECLARABLE`) | 31 failed (the aliases and the allowed names in their written forms) |
| Z1d | windows-1255 added | 1 failed: `refused[windows-1255]` |
| Fc | the refusal of an unclosed declaration made `pass` | 1 failed: `REFUSED_PROLOGS[declaration_longer_than_read]`, `DID NOT RAISE` |
| Fa | `_Prolog.more`'s `self.work.chars(len(chunk))` removed | 1 failed: `assert 20 >= (1000000 // 64)` |
| V1 | revision "9" | 1 failed |

FB-U16h's faults, re-run against this code (invariant point 4):

| # | Fault | Result |
|---|---|---|
| D1 | the scan removed | 35 failed |
| D2 | `<!` other than a comment accepted | 32 failed |
| D3 | a first character other than `<` accepted | 3 failed |
| D6 | the comment branch removed | 2 failed |
| D7 | a processing instruction read as the root | 21 failed |
| D8 | no carry-over between chunks | 35 failed |
| E1 to E7 | each signature removed | 1 failed each |
| F1x | an unreadable counted member skipped | 2 failed |
| L3 | both lowerings removed | 2 failed |
| C1 | `[Content_Types].xml` not counted | 11 failed |
| C2 | every content-types entry kept | 1 failed |
| G5 | the rich-string join not charged | 1 failed |
| N2 | namespace declarations not counted | 12 failed |
| C6 | the node budget removed | 2 failed |

FB-U16h's D4 (the declared-encoding check off) is Z1a here, and D5 (the read-back clause) went
with `_ascii`.

Error classes: no new boundary and no new cause (`malformed_xml`, on `CHILD_CAUSES`).

## Measurements

One laptop, each file parsed once in a fresh process after a warm-up parse, inside the parse
child's 64 MiB answer budget. Before = HEAD (`a5882fe`'s `office.py`), after = the working tree.

| File (bytes) | Before | After |
|---|---|---|
| Word body declared JOHAB, 1,000,000 references (93,091), the probe | 0.60 s, 273 MiB, parses | 0.001 s, 0.1 MiB, `malformed_xml` |
| The same, 3,000,000 references (206,057), the review's file | 1.78 s, 811 MiB, parses | 0.001 s, 0.0 MiB, `malformed_xml` |
| Word, 3,000 paragraphs of four formatted runs | 0.232 s, 39.5 MiB, 493,071 steps, 3,100 blocks | 0.233 s, 39.4 MiB, 493,071 steps, 3,100 blocks |
| PowerPoint, 200 slides | 0.093 s, 73,932 steps, 1,600 blocks | 0.091 s, 73,932 steps, 1,600 blocks |
| Excel, ten sheets of 5,000 x 10 | 3.67 s, 191 MiB, 5,060,847 steps | 3.69 s, 191 MiB, 5,060,847 steps |
| Word, 220 pages of dense tables in Word's markup | 1.50 s, 334 MiB, 2,715,392 steps | 1.49 s, 334 MiB, 2,715,392 steps |

Honest files: the same outputs (block counts, steps), and the full Office suite passes.

## Commands and results

- `uv run ruff check` on the three files: `All checks passed!`. `uv run ruff format --check`: `3 files already formatted`.
- `timeout 900 uv run pytest -n 4 -q -p no:randomly tests/ingest/parsers/test_office.py tests/ingest/parsers/test_office_work.py tests/ingest/test_child_causes.py`: `359 passed`.
- `timeout 1200 uv run --isolated --python 3.12 pytest -q` on the same three files: `359 passed`.
- `timeout 1500 uv run pytest -q --suite pipeline`: `1980 passed`.
- `--durations` over the new tests (`-n 0`): every one 0.01 s or less; 60 passed in 0.39 s.
- Collected in the two Office files: 344 tests.
- Full parallel and `--serial` runs of the whole tree: not run, because other agents work in parallel.
- `timeout 300 uv run pytest tests/docs/test_publishable.py -n 0 -q`: `167 passed`, run after this report was written.

## Deviations and assumptions

1. **windows-1255 and windows-1258 are off the list**, though the coordinator named windows-1250
   to -1258. Measured in `libxml2`, their decoders compose a letter with a following mark (23 and
   31 first bytes), and point 1 of the invariant requires that no byte combines with the next.
   Neither swallows a markup character, so adding them back would be safe for markup, but not
   within the invariant as written.
2. **Names are compared with case, `-`, `_` and white space dropped.** A spelling the list
   accepts but `libxml2` does not know (for example `ISO88591`) is refused by `libxml2` in turn,
   as `malformed_xml`. A spelling `libxml2` knows for an encoding off the list is refused by the
   scan.
3. **Checked on one `libxml2` (2.14.6, macOS, iconv).** The allow-list test runs on each
   platform in CI, so a platform whose iconv decodes a listed encoding differently fails it there.
4. **Allowed but not used by Office:** Office writes UTF-8 or UTF-16. The single-byte encodings
   are kept for other producers of Office files. Each is checked.

## Draft spec wording (spec text not edited)

- **Spec 15, SEC-091**, the encoding sentence of FB-U16h's draft becomes:

  "A member read byte by byte (no byte order mark, not UTF-16 or UTF-32 by its first characters) may declare only an encoding on an allow-list `[CAL]`: UTF-8, US-ASCII, ISO-8859-1 to -16, windows-1250 to -1254, -1256 and -1257, and their aliases. In each of these, as `libxml2` decodes it, every byte below 0x80 is that ASCII character and no byte combines with the next. Any other declared encoding fails `malformed_xml`, every multi-byte one (Shift_JIS, EUC, GB, Big5, JOHAB, UHC, ISO-2022, UTF-7) and windows-1255 and -1258 included, since a lead byte or a shift could hide markup from the scan. So does an XML declaration that does not close within 1,024 characters `[CAL]`."
- **Spec 03, ING-103**: "The prolog scan charges a step for every 64 characters it reads and stops at the root element's start, so its cost is linear in the member and is held by `MAX_DOCUMENT_WORK`."

Proposed CH row (for the spec pass): `docs/specs/15-security-and-privacy.md`,
`docs/specs/03-ingestion.md` | SEC-091: the allow-list of declared encodings, the unclosed-declaration
refusal; ING-103: the scan's charge | U16-Z1, U16-Z2 (audit of the FB-U16h re-review,
`docs/plans/reviews/m1-p2-u16.md`), FB-U16i.

## Not done

- Whole-tree parallel and serial runs (other agents in flight).
- Spec text: drafted above.
