# M1 I1 close: ruff scope (Q-21, RDM-225 (1))

## Change

- `pyproject.toml`: `extend-exclude = ["docs"]` is now `["./docs"]`, which skips only the root
  `docs/` directory. `tests/docs/` is linted and formatted again.
- `tests/docs/test_publishable.py`, `tests/docs/test_roadmap_rules.py`: five findings fixed (four
  E501 by rewrapping a comment and splitting string literals into adjacent literals with the same
  text; one UP033, `lru_cache(maxsize=None)` to `cache`), then `ruff format`. No test logic changed.
- New `tests/tools/test_ruff_scope.py::test_ruff_sees_every_tracked_python_file__RDM_225`: runs
  `python -m ruff check --show-files` (via `sys.executable`) and fails when a git-tracked `*.py`
  file outside the root `docs/` is missing. Suite `docs` (tests/tools). Unmarked: 0.04 s call,
  starts `git` and `ruff` children only.

## Red run (before the exclude change)

`1 failed`: `AssertionError: ruff skips tracked files (RDM-225 (1)): ['tests/docs/test_policy.py',
'tests/docs/test_publishable.py', 'tests/docs/test_roadmap_rules.py']`.

## Green run

`uv run pytest tests/tools/test_ruff_scope.py -n 0 -q`: `1 passed`.

## Mutant

Fault: `extend-exclude = ["docs"]` put back. Command: same pytest line. Result: `1 failed`, the
same three files named. Restored to `"./docs"` afterwards.

## Suites (exit codes)

| Command | Before | After |
|---|---|---|
| `uv run pytest --suite docs -q` | 0 | 0 |
| `uv run pytest tests/tools -q` | 0 | 0 (includes the new test) |
| `uv run ruff check` | n/a | 0 |
| `uv run ruff format --check` | n/a | 0 (280 files) |

`uv run pytest tests/docs/test_publishable.py -n 0` is run last; see the hand-back summary.

## Assumptions and open items

- The test treats a tracked file as expected unless it is under the root `docs/`; a new tracked
  Python file under another excluded path would need that rule extended.
- Ran on the local Python (3.13) only; the coordinator runs 3.12 and `--serial`.
- No CH row needed: no plan or spec text changed.
