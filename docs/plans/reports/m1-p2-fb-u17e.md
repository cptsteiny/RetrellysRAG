# M1 P2 FB-U17e: the stated memory bound, `superseded`'s refusals, the code parser's check order

| | |
|---|---|
| Batch | FB-U17e, from `docs/plans/reviews/m1-p2-u17.md`, "Re-review of FB-U17d" and "Audit of the re-review of FB-U17d" |
| Scope | U17-Y1 (text), U17-Y2, U17-Y3, U17-Y5. Not U17-Y4 (deferred to P2 close as U17-D3) |
| Result | Done. 4 new tests, no changed test; one docstring rewritten; one report line corrected. No code change. Tests pass on Python 3.13 and 3.12. Nothing committed |

## Items and how each was met

| Item | What changed | Test |
|---|---|---|
| U17-Y1: the real bound under parent stalls | `parse_pool.py` module docstring, "The memory limit": the parent's own GIL can stall sampling, and no sample is taken while another thread holds it in one long C call. The longest such hold on the pool's path is decoding another child's answer: 0.20 s for 64 MiB of block objects, 0.36 s for 64 MiB of integer columns, longer on a slower machine. With 0.18 s stalls, the Markdown N1 file grew 151 MiB past the limit (669 MiB against 518 MiB). One stall can let a child pass the limit by about 0.4 to 1 GB at 1 to 3 GB a second. With the parent free, the overshoot stays one interval and the stop (1 to 21 MiB measured). On Linux and Windows the static limit still holds it; on macOS nothing else does. The sampling code is unchanged | None (text only, as the audit decided) |
| U17-Y2: `superseded`'s two refusals | Tests only | `test_superseded_refuses_a_change_past_the_limit__ING_103`: under a 2 MiB budget, a 3 MiB text change raises `answer_too_large`; `used` is unchanged (the old block's charge); the budget is tripped. `test_superseded_refuses_once_the_budget_is_passed__ING_103`: after a trip, even a one-field change that fits raises |
| U17-Y3: the order generated, missing grammar, syntax bound | Tests only | `test_minified_file_over_the_syntax_bound_is_skipped_as_generated__ING_245`: a JavaScript bundle over 2 MiB with 40,000-character lines is flagged `generated` (warnings exactly `("generated",)`, `skip_reason` `generated`). `test_file_over_the_syntax_bound_with_no_grammar_gives_the_notice__ING_246`: a COBOL file over 2 MiB gives exactly `("grammar_missing=cobol",)`, `missing_grammars` `("cobol",)` and `grammar` `missing` |
| U17-Y5: the FB-U17d report's "Files" line | Corrected as an error: the code parser goes from revision 1 to 2; HTML none. The correction is marked | n/a |

## Files

- `src/retrellysrag/ingest/parse_pool.py`: docstring only.
- `tests/ingest/test_parse_child.py`: 2 new tests.
- `tests/ingest/parsers/test_code.py`: 2 new tests, and `missing_grammars` imported.
- `docs/plans/reports/m1-p2-fb-u17d.md`: the "Files" line corrected (U17-Y5).

## Red runs

The four tests cover checks that already exist, so they pass on the current code: `4 passed` (each
in 0.01 s). Their red is each check removed (below).

## Planted faults

Scratch worktree of 6bced4d (`git worktree add --detach <scratch>/fb-u17e-wt HEAD`), with my two
test files and `parse_pool.py` copied in; baseline `61 passed` for the two test files. One textual
edit at a time, restored by the script (`plant3.py`, session scratch folder). Command, from `<wt>`:
`PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<wt>/src:<wt> timeout 300 <repo>/.venv/bin/python -m pytest
-p no:randomly -p no:cacheprovider -n 0 -q --tb=line <tests>`. No new test starts a pool child, so
the `parse_fakes.py` route is not needed. The worktree is removed.

| Fault (one-line change) | File | Tests | Result |
|---|---|---|---|
| S1 `superseded`'s `if budget.tripped: raise` removed | `blocks.py` | `test_parse_child.py -k superseded_refuses` | 1 failed, 1 passed: `refuses_once_the_budget_is_passed`, `DID NOT RAISE RagError` |
| S2 `superseded`'s limit check `if False:` | `blocks.py` | same | 1 failed, 1 passed: `refuses_a_change_past_the_limit`, `DID NOT RAISE RagError` |
| K1 `if grammar is None and len(data) <= SYNTAX_MAX_BYTES:` (the bound before the missing grammar) | `code.py` | `test_code.py -k 'gives_the_notice or skipped_as_generated'` | 1 failed, 1 passed: `gives_the_notice`, `('syntax_too_large',) == ('grammar_missing=cobol',)` |
| K2 `if len(data) <= SYNTAX_MAX_BYTES and _has_long_line(text):` (the bound before generated) | `code.py` | same | 1 failed, 1 passed: `skipped_as_generated`, `assert False is True` |

These are the reviewer's S1, S2, K1 and K2. Each now fails exactly the test written for it.

## Commands run (Python 3.13 unless stated)

| Command | Result |
|---|---|
| `uv run ruff check` on `parse_pool.py`, `test_parse_child.py`, `test_code.py` | All checks passed (exit 0) |
| `uv run ruff format --check` on the same | 3 files already formatted (exit 0) |
| `timeout 900 uv run pytest --suite pipeline -q` | 1860 passed in 33.11 s (exit 0); no failure, so none in other agents' files |
| `uv run --isolated --python 3.12 pytest -q -p no:randomly tests/ingest/test_parse_child.py tests/ingest/parsers/test_code.py` | 61 passed (exit 0) |
| `uv run pytest tests/docs/test_publishable.py -n 0 -q` (after this file) | 167 passed (exit 0) |

Other agents had uncommitted changes in `office.py`, `tables.py` and their tests during the batch.
I did not touch them, and the `pipeline` run passed with them in place.

## Deviations and assumptions

None. Y1 is text only, as the audit decided. The watcher process for a hard bound on macOS (the
reviewer's option (b)) goes to the owner at C3.

## Draft for spec 03 (not edited here): the stated bound

To follow the "Parse memory" row drafted in `docs/plans/reports/m1-p2-fb-u17d.md`:

"The parent samples while it waits, so the overshoot past the limit is what the child allocates
between two samples. With the parent free, that is about one interval (1 to 21 MiB measured;
up to about 200 MiB for one allocation written at memory speed). While another thread of the
parent holds the interpreter lock in one long call, chiefly decoding another child's answer
(0.2 to 0.4 s for a 64 MiB answer measured), no sample is taken, and a child can pass the limit
by about 0.4 to 1 GB. On Linux and Windows the static limit (2 GiB `[CAL]`) still bounds it;
on macOS the sampled limit is the only one."

## Proposed CH row (for the coordinator)

| Files | Change | Why |
|---|---|---|
| `docs/specs/03-*.md` (ING-103, the "Parse memory" row) | Add the overshoot under parent stalls to the drafted row | U17-Y1, `docs/plans/reviews/m1-p2-u17.md` |

## Not completed

- U17-Y4: deferred by the audit (U17-D3, P2 close).
