---
paths:
  - "src/**"
  - "tests/**"
---

# Python code and tests

- Python 3.12 or 3.13, managed by uv. Type hints on every public function.
  `ruff check` and `ruff format` must pass.
- Package layout follows master spec section 3.3: one subpackage per subsystem. A
  subpackage imports another only through that subpackage's public interface.
- Storage, embedding, reranking, LLM access, parsing and vector search are each
  used through a `Protocol` (MST-040). Callers never import an implementation.
- Wrap every third-party library in one place and normalize its return shapes
  there (MST-041). Callers never depend on a third-party return type.
- Parsing of LLM output tolerates malformed and wrongly shaped responses, retries
  once, then records the item on a dead-letter list and continues (MST-042).
- An error classifier maps by an allow-list of what it knows: a library error code,
  plus a message prefix where the code is shared. Anything else keeps its own class
  or propagates. Test each class with an error the real library raises (a real busy,
  read-only or damaged database), not an exception built by hand, and test that an
  unknown error is not swallowed.
- A protocol's contract suite covers every obligation the protocol states: each
  refusal, error, notice and type or byte rule, for every backend and storage type.
  An obligation written only in a docstring is untested until the suite checks it.
- On a table with guard triggers or fixed columns, never use `INSERT OR REPLACE`,
  `UPDATE OR REPLACE` or an upsert: REPLACE deletes the old row without firing its
  UPDATE triggers. Guard triggers refuse the REPLACE path too, with a test for each.
- Tests come first. Each test names the requirement it verifies, in the test name
  or a marker, for example `test_ing_012_unchanged_sync_makes_no_llm_calls`.
- Tests never call a paid API or download a model. Use fakes behind the
  protocols. Tests that need a real model are marked and skipped by default.
- Check a dependency's license before adding it (CLAUDE.md rule 5).
- No personal names, email addresses or local user paths in code, tests or
  fixtures.
