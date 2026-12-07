# Review: spec 02 change (STO-348, STO-282 clause, M1 row, CH-015)

Scope: `git diff docs/specs/02-storage.md` only. Checked against the decision log (no decision touched), MST-123, STO-151, STO-345, STO-279, STO-143, STO-340 and `src/retrellysrag/storage/corpus.py` (`_WriteWatch`).

## Must fix

None.

## Should fix

1. **STO-282, new clause, grammar.** The inserted text ends with a semicolon and then the old "then deletes:" continues the same sentence ("...never deletes a `tmp/purge-*` file (STO-279), then deletes: ..."). It reads as if the temporary-file rule "then deletes". Fix: end the sentence after STO-279 and start a new one, for example "It first runs `recover_moved` (STO-143), which completes or undoes each move left in `tmp/purge-*`. It then deletes: the corpus's own temporary files ... (STO-279; the rule never deletes a `tmp/purge-*` file), ...".
2. **STO-348, duplicated test sentence.** "a planted-file test shows the scan catches one" and "Tests: the scan test, red on a planted `set_authorizer(None)` ..." say the same thing twice. Keep one: drop the first and keep the "Tests:" sentence.
3. **STO-348, scan scope.** The scan must allow the one legitimate call site (the `_WriteWatch` constructor and `before` in `storage/corpus.py`). Say so ("the two calls in `_WriteWatch` are the only ones allowed"), or the test author has to decide. Tests (`tests/storage/test_embeddings.py` calls `set_authorizer` itself) are outside `src/`, so the scope is right; no change needed there.
4. **STO-348, `[CAL]` style.** Other figures in the file are written `50% [CAL]` / `24 [CAL]`; this one is `10 % [CAL]`. Use `10% [CAL]`. The `[CAL]` mark is otherwise correct: the figure is a starting value, and STO-340 requires a benchmark that reports it. Also name the benchmark the figure belongs to ("the keyword bulk-write benchmark of STO-340") so the M1 plan has one to schedule.
5. **STO-348, placement.** It sits right after STO-345 (as the owner asked) but before STO-346 and STO-347 elsewhere in the file, so numbering is out of order in the section. Acceptable (STO-344 to STO-347 are already scattered by topic); no action unless you want it moved.

## Checked and correct

- **Mechanism.** The real guard matches the text. `_WriteWatch.__init__` and `before()` are the only `set_authorizer` calls in `src/`. `before()` re-installs the authorizer only for a text not in `_reached`, which expires prepared statements. Another `set_authorizer` call (including `None`) replaces the callback, so a text already in `_reached` is never re-prepared under the watch and its later reports are lost, which is "switches the guard off for statement texts it has already seen". "At most the cost of re-installing per new text" matches the class docstring.
- **MST-123, STO-151, STO-345.** The cross-references are right and STO-348 adds no new visible-change rule; it protects the mechanism STO-345 relies on. No decision conflicts.
- **STO-279 reference in STO-282.** Correct: STO-279 is `collect_tmp` and holds the `purge-*` skip; STO-143 is the purge/`recover_moved` requirement. (The open-questions row Q-18 says STO-280; the spec's STO-279 is the right ID.)
- **M1 row.** "STO-341 to STO-348" is consistent with the new requirement; STO-348 appears nowhere else that needs updating (the open-questions file's "STO 341-349" range note is outside this file).
- **Header.** `Last changed` reads `2026-12-06 (CH-015)`; status stays `approved` as the owner decided. The "Implements decisions" row needs no change.

Result: none must-fix, 5 should-fix.

Ready for approval
