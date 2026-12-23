# M1 P2 batch FB-S3: the declared encoding after a UTF-8 byte order mark

## Task

Finding F9 of `docs/specs/reviews/p2-specs-01-15-16-pass-2-review.md` (audit: "Fix in code:
after a UTF-8 byte order mark the declared encoding is checked against the allow-list too, with a
test (batch FB-S3)"), against point 1 of the prolog-scan invariant in the last audits of
`docs/plans/reviews/m1-p2-u16.md`. Option (a) of F9 is taken.

## Handed-over items

| Item | How it was met | Test |
|---|---|---|
| F9: after a UTF-8 byte order mark a declared encoding must pass `_DECLARABLE` and its comparison rule | `_check_prolog` checks the declaration when `prolog.codec in (None, "utf-8")` (was `is None`); the same `_declared_encoding_allowed` is used, so the comparison rule (case, `-`, `_`, white space dropped) is unchanged | `test_prologs_the_scan_cannot_read_as_ascii_markup_are_refused__SEC_091[utf8_bom_johab_declared]`, `[utf8_bom_utf7_declared]` |
| Honest Office files give the same output | Office writes UTF-8 or nothing, and UTF-8 is on the list; a UTF-8 BOM with `encoding="UTF-8"` parses and still refuses a DOCTYPE | `test_doctype_is_refused_in_every_encoding_before_libxml2_reads_it__SEC_091[utf8_bom_declared]` (new form), `[utf8_bom]`, and every other Office test (365 passed) |
| PARSER_REVISION to 11, docstring updated | `PARSER_REVISION = "11"`; module docstring, `_check_prolog` docstring, `_declared_encoding_allowed` docstring and the `_DECLARABLE` comment now say "read byte by byte or after a UTF-8 byte order mark", with the reason (`libxml2` before 2.12 switched to the declared encoding) | `test_office_parsers_declare_name_and_version_from_the_library__ING_100` (now expects `11+`) |

## Files changed

- `src/retrellysrag/ingest/parsers/office.py`: the condition, the revision, the docstrings and comment.
- `tests/ingest/parsers/test_office.py`: two `REFUSED_PROLOGS` rows, one `ENCODED_FORMS` form
  (`utf8_bom_declared`), the version expectation `10+` to `11+`.

## Requirements covered by passing tests

SEC-091 (the new rows and form). ING-100 (parser version). ING-103 is not touched: the change adds
no loop or read, only a wider condition on a check already charged.

## Red run (step 1, at HEAD's code with the new tests)

```
FAILED tests/ingest/parsers/test_office.py::test_prologs_the_scan_cannot_read_as_ascii_markup_are_refused__SEC_091[utf8_bom_johab_declared]
FAILED tests/ingest/parsers/test_office.py::test_prologs_the_scan_cannot_read_as_ascii_markup_are_refused__SEC_091[utf8_bom_utf7_declared]
E       Failed: DID NOT RAISE RagError
2 failed, 2 passed, 268 deselected in 0.33s
```

The two passes are `utf8_bom` and `utf8_bom_declared` of the DOCTYPE test (both pass at HEAD and
after the change, as they should). The red is behavioural: the member parsed (the installed
`libxml2` 2.14 ignores the declaration after the BOM), not a signature error.

## Guards added

| Guard | Failure it closes | Test | Mutant it fails on |
|---|---|---|---|
| `prolog.codec in (None, "utf-8")` on the allow-list check | A `libxml2` before 2.12 (a source-built or distribution `lxml`) reads a BOM'd member in a declared multi-byte encoding while the scan reads UTF-8 | `REFUSED_PROLOGS[utf8_bom_johab_declared]`, `[utf8_bom_utf7_declared]` | condition back to `prolog.codec is None` |
| (over-refusal) an allowed name after the BOM still passes | Refusing every declaration after a BOM would refuse honest files | `ENCODED_FORMS[utf8_bom_declared]` | `and (prolog.codec == "utf-8" or not _declared_encoding_allowed(...))` |

## Planted faults

Both run in one scratch worktree under the session scratchpad (`git worktree add --detach`, HEAD
`cae77b1`), with the changed `office.py` and `test_office.py` copied in, then removed with
`git worktree remove --force`; `git worktree list` afterwards shows only the main tree.

| Fault | Command | Result |
|---|---|---|
| `and prolog.codec in (None, "utf-8")` changed back to `and prolog.codec is None` | `timeout 600 uv run pytest -n 0 -p no:cacheprovider tests/ingest/parsers/test_office.py -k "utf8_bom or REFUSED or cannot_read_as_ascii" -q` | `2 failed, 74 passed`: `[utf8_bom_johab_declared]`, `[utf8_bom_utf7_declared]`; exit 1 |
| condition made `(prolog.codec == "utf-8" or not _declared_encoding_allowed(...))` (refuse any declaration after a UTF-8 BOM) | `timeout 600 uv run pytest -n 0 -p no:cacheprovider tests/ingest/parsers/test_office.py -k "utf8_bom" -q` | `1 failed, 3 passed`: `test_doctype_is_refused_in_every_encoding_before_libxml2_reads_it__SEC_091[utf8_bom_declared]`; exit 1 |

The version test change (`10+` to `11+`) is a value update, not a merged or rewritten test.

## Commands run (macOS)

| Command | Result |
|---|---|
| `uv run ruff check src/retrellysrag/ingest/parsers/office.py tests/ingest/parsers/test_office.py` | All checks passed, exit 0 |
| `uv run ruff format --check` (same two files) | 2 files already formatted, exit 0 |
| `timeout 900 uv run pytest` on the three Office files (Python 3.13) | 365 passed, exit 0 |
| `timeout 900 uv run --isolated --python 3.12 pytest` on the three Office files | 365 passed, exit 0 |
| `uv run pytest --serial` on the three Office files | 365 deselected, exit 5 (the files hold no `serial` test) |
| `timeout 900 uv run pytest --suite pipeline` | 1987 passed, exit 0 |
| `uv run pytest tests/docs/test_publishable.py -n 0` | 167 passed, exit 0 |

The three Office files are `tests/ingest/parsers/test_office.py`,
`tests/ingest/parsers/test_office_work.py` and `tests/ingest/test_child_causes.py`. Other agents
were editing spec files, so the whole tree was not run; the coordinator runs it.

## Deviations and assumptions

- The new rows carry a plain `<worksheet/>` body, not the JOHAB `\xd9?` trick: that byte pair is
  not valid UTF-8, so the scan (decoding UTF-8 after the BOM) refuses it at HEAD already and the
  row could not be shown red. The rows test the rule (the declared name is checked after the BOM),
  which is what F9 asks.
- A declared single-byte name after a UTF-8 BOM (for example `ISO-8859-1`) still passes. The scan
  reads UTF-8; an old `libxml2` that switched to the declared single-byte encoding reads the same
  ASCII markup, since UTF-8's multi-byte sequences use bytes from 0x80 only (the `_DECLARABLE`
  comment's own argument). Not tested separately; the allow-list's own tests cover the names.
- SEC-091 in spec 15 is not edited (out of scope for this batch). F9's option (a) also asks that
  SEC-091 say a UTF-8 member's declaration after a BOM must be on the list; the spec writer of the
  F10 split should carry that sentence (the row "byte order mark | the mark's encoding | ignored"
  proposed in F10 would be wrong for a UTF-8 mark after this change: it should read "UTF-8 byte
  order mark | UTF-8 | must be on the list").

## Proposed CH rows

None: no plan, spec or kickoff was changed.

## Not completed

Nothing in scope. The spec sentence above is left to the spec pass.
