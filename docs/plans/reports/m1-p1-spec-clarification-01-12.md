# M1 P1 end-of-phase spec clarification: specs 01 and 12

Source: review `docs/plans/reviews/m1-p1-r3-records-corpus-layer.md`, findings R3-F4 and R3-F6 and their audit outcomes. No decision in the decision log changes. No requirement ID is renumbered; one new ID (DAT-104) is added in a free slot.

| Item | File | Section | Change |
|---|---|---|---|
| R3-F4 | `docs/specs/01-data-model-and-provenance.md` | 7.1, new row DAT-104 | `line_count` is the number of lines of DAT-101, the highest line number a locator can name. Empty text: 0. Otherwise `\n` count plus 1, except that a final `\n` ends a line and opens none (`"a"` 1, `"a\nb"` 2, `"a\nb\n"` 2, `"\n"` 1). The repository refuses a text whose count differs. Matches `line_count_of` in `src/retrellysrag/storage/chunks.py`. The review's reading was right. The `text.count("\n") + 1` form in `tests/storage/test_schema.py:243` is the convention the code rejects. |
| R3-F4 | same | 2.2 table, row `char_count`, `line_count` | Meaning cell filled: code points of `text` (DAT-100); lines as DAT-104 counts them. |
| R3-F6 | `docs/specs/12-configuration.md` | CFG-122 | States that the fixed-key check comes before the registry, class, layer and value checks. `corpus_uid` (not a registry key) returns `COR_KEY_FIXED`, not `CFG_KEY_UNKNOWN`. `ingest.chunk.tokenizer` returns it, not `CFG_KEY_NOT_WRITABLE`. |
| R3-F6 | same | CFG-251 | Order is now: (1) corpus and access, (2) not fixed (`COR_KEY_FIXED`), (3) in the registry, (4) writable (class, layer, scope, owner), (5) value valid. Before, "not fixed" was step 4. The embedder assignment keys' `CFG_KEY_NOT_WRITABLE` (reason `owner`) is placed after step 2 and before step 3, as `check_corpus_write` does. Adds that the corpus-layer check shared by every writer follows this order, so the `config` tool keeps no second order. |
| Header | both files | header table | `Last changed` set to 2026-12-04. |

Notes for the reader:

- As built, `check_corpus_write` (`src/retrellysrag/config/corpus_layer.py`) runs: fixed key, assignment key, unknown key, barred prefix, JSON parse, then `KeyRegistry.validate` (layer, value, cross-key). The class and scope checks of CFG-251 step 4 are not in it; P6's `config` tool adds them where they apply. The spec text states the order of steps only and does not claim the function does class checks.
- Dependent specs: spec 10 (`config` tool error list) cites CFG-251 by ID only and needs no edit. Tests citing CFG-122 and CFG-251 are unchanged in meaning; P2 should use `line_count_of` for DAT-104.
