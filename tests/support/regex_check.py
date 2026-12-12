"""The nested-quantifier check of SEC-065, shared by the secret rules (Task 4) and the
injection rules (Task 6) of M1 P2.

A pattern is parsed with `re._parser` (present on Python 3.12 and 3.13) and fails when a
repeat (`*`, `+`, `{m,n}`, lazy or possessive) holds another repeat anywhere inside it, through
groups, alternations and lookarounds: the shape that backtracks catastrophically, `(a+)+`.

An outer repeat whose maximum is 1 (`?`, `{0,1}`) is not counted as a repeat: `(?:a+)?` runs
its inner repeat at most once and cannot backtrack beyond it.

Known limits (the check is a heuristic):
- an alternation under one repeat whose branches overlap, `(?:a|a)*`, also backtracks
  exponentially and is not reported (`test_known_limit_overlapping_alternation_passes`);
- two adjacent unbounded repeats over the same characters, `a*a*b`, cost quadratic time and
  are not reported (`test_known_limit_adjacent_repeats_pass`). The rule sets keep such runs
  bounded or behind a lookbehind instead.
"""

from __future__ import annotations

import re
from re import _constants as _c  # type: ignore[attr-defined]
from re import _parser  # type: ignore[attr-defined]

_REPEATS = frozenset(
    op
    for op in (
        getattr(_c, "MAX_REPEAT", None),
        getattr(_c, "MIN_REPEAT", None),
        getattr(_c, "POSSESSIVE_REPEAT", None),
    )
    if op is not None
)


def _subpatterns(av: object) -> list[object]:
    """Every parsed sub-pattern held in an opcode's argument, at any depth of tuples."""
    found: list[object] = []
    if isinstance(av, _parser.SubPattern):
        found.append(av)
    elif isinstance(av, tuple | list):
        for item in av:
            found.extend(_subpatterns(item))
    return found


def _contains_repeat(sub: object) -> bool:
    for op, av in sub:  # type: ignore[attr-defined]
        if op in _REPEATS:
            return True
        if any(_contains_repeat(inner) for inner in _subpatterns(av)):
            return True
    return False


def _find(sub: object) -> str | None:
    for op, av in sub:  # type: ignore[attr-defined]
        if op in _REPEATS:
            _min, high, body = av
            if high > 1 and _contains_repeat(body):
                return f"a repeat {{{_min},{'' if high == _c.MAXREPEAT else high}}} holds a repeat"
            found = _find(body)
        else:
            found = None
            for inner in _subpatterns(av):
                found = _find(inner)
                if found:
                    break
        if found:
            return found
    return None


def nested_quantifier(pattern: str, flags: int = 0) -> str | None:
    """A description of the first repeat inside a repeat in ``pattern``, or None."""
    re.compile(pattern, flags)  # a pattern that does not compile is not checked here
    return _find(_parser.parse(pattern, flags))


def assert_no_nested_quantifier(pattern: str, flags: int = 0) -> None:
    problem = nested_quantifier(pattern, flags)
    assert problem is None, f"nested quantifier ({problem}) in pattern {pattern!r}"
