# Spec 03 rewrite, pass 1 (M1 P2, toward check-in C3)

Writer's report, recorded by the coordinator. The spec writer revised
`docs/specs/03-ingestion.md` in place from the fix reports FB-U15, FB-U15b, FB-U15c,
FB-U16a and FB-U16b, the audits of reviews U15 and U16, and Task 19's report. Rows
CH-118 to CH-129 in `docs/changes.md` record each change. No requirement ID was
added or removed (145 rows).

## Checks

| Check | Result |
|---|---|
| `spec_check`, `doc_check decisions`, `doc_check open-items`, `trace_check --milestone M1 --report-only` | Exit 0 |
| `uv run pytest --suite docs --suite config --suite pipeline` | 2,316 passed; 27 failed, all in `tests/ingest/parsers/test_office.py`: fix batch FB-U16c's tests, written first and not yet green. No test that parses spec tables failed |

## New open points

| No. | Point |
|---|---|
| 6 | Whether HTML and EPUB drop an oversized table with a warning, as Office does, instead of failing the document |
| 7 | The numbers for the Office per-document budgets (FB-U16c sets them), and whether HTML and EPUB get budgets |
| 8 | Whether the code parser's version carries the `tree-sitter` and grammar versions |

## Notes for the coordinator

| Note | Handling |
|---|---|
| U16-R3's audit gives an example that reverses its finding's scenario; ING-095 cites ECMA-376 17.7.3 without an example | FB-U16c settles the case; the second pass checks ING-095 against its tests |
| ING-095's Word text follows the U16-R3 behaviour, not FB-U16a's "first level that states it decides" | FB-U16c implements R3 |
| `formats.py` gives `epub` no `has_tables`, while D-076, ING-131 and the 9.1 toggle table say EPUB has tables, so the processing fingerprint misses `ingest.tables.*` for EPUB | Code fix in the U17 fix batch |
| ING-170 leaves out title and author sources the parsers already use (XMP and EPUB `dc:title` and `dc:creator`, HTML `<meta name=author>`) | The second pass |
| The changes carry owner and coordinator decisions | A `spec-reviewer` pass before the file stays `approved` |
