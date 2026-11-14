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
- Tests come first. Each test names the requirement it verifies, in the test name
  or a marker, for example `test_ing_012_unchanged_sync_makes_no_llm_calls`.
- Tests never call a paid API or download a model. Use fakes behind the
  protocols. Tests that need a real model are marked and skipped by default.
- Check a dependency's license before adding it (CLAUDE.md rule 5).
- No personal names, email addresses or local user paths in code, tests or
  fixtures.
