"""The nested-quantifier check of SEC-065, shared by the secret rules (Task 4) and the
injection rules (Task 6) of M1 P2.

The check itself is `retrellysrag.security.secrets.nested_quantifier`, where `load_rules` also
uses it, with `repeated_alternation`, to refuse a user's extra rule or allow-list regex; its
docstring states what it reports and its known limits, each with a test in
`tests/security/test_secrets.py`. This module keeps
the test-side names: `nested_quantifier` and the assertion `assert_no_nested_quantifier`.
"""

from __future__ import annotations

from retrellysrag.security.secrets import nested_quantifier

__all__ = ["assert_no_nested_quantifier", "nested_quantifier"]


def assert_no_nested_quantifier(pattern: str, flags: int = 0) -> None:
    problem = nested_quantifier(pattern, flags)
    assert problem is None, f"nested quantifier ({problem}) in pattern {pattern!r}"
