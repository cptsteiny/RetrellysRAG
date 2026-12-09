"""Test-only configuration keys (M0 plan Task 8, CFG-014, CFG-103, CFG-116).

They exercise registry mechanisms that no M0 production key needs: derived defaults,
cross-key rules, restrictive keys, placeholders and narrower layer sets. They are
never part of ``default_registry()``. The module is not named ``test_*`` (it was
``test_keys.py``), so pytest and the trace check do not take it for a test file.
"""

from __future__ import annotations

from datetime import date

from retrellysrag.config.registry import (
    Derived,
    EffectiveView,
    KeyRegistry,
    KeySpec,
    default_registry,
)

_OWNER = "tests (Task 8 test-only key)"
_ALL_LAYERS = frozenset({"default", "user", "corpus", "project", "call"})


def _scalar_not_above_limit(_value: object, view: EffectiveView) -> str | None:
    """Cross-key rule (CFG-103): ``test.scalar`` may not exceed ``max`` of ``test.table.limits``."""
    scalar = view.get("test.scalar")
    limits = view.get("test.table.limits")
    if isinstance(scalar, int) and isinstance(limits, dict) and "max" in limits:
        if scalar > limits["max"]:
            return "test.scalar must not exceed the max of test.table.limits"
    return None


def _spec(key: str, type_: str, default: object, **kw: object) -> KeySpec:
    kw.setdefault("layers", _ALL_LAYERS)
    kw.setdefault("klass", "A")
    kw.setdefault("aq", False)
    kw.setdefault("takes_effect", "call")
    kw.setdefault("basis", "none")
    kw.setdefault("owner", _OWNER)
    return KeySpec(key=key, type=type_, default=default, **kw)  # type: ignore[arg-type]


TEST_KEY_SPECS: tuple[KeySpec, ...] = (
    _spec(
        "test.scalar",
        "int",
        5,
        basis="CAL",
        minimum=0,
        validator=_scalar_not_above_limit,
    ),
    _spec("test.list", "list", [], item_type="text"),
    _spec(
        "test.table.<name>",
        "table",
        {},
        item_type="int",
        validator=_scalar_not_above_limit,
    ),
    _spec(
        "test.derived",
        "int",
        Derived("twice test.scalar", lambda ctx: 2 * int(ctx.get("test.scalar"))),  # type: ignore[call-overload]
    ),
    _spec("test.restrictive", "bool", False, restrictive=True, held_value=True, klass="S"),
    _spec("test.user_only", "int", 1, basis="CAL", layers=frozenset({"default", "user"})),
    _spec("test.role.<role>", "text", ""),
    _spec("test.enum", "enum", "a", enum=("a", "b")),
    _spec("test.date", "date", date(2026, 1, 1)),
    _spec(
        "test.narrow",
        "enum",
        "x",
        enum=("x", "y", "z"),
        layer_values={"project": ("x", "y")},
    ),
)


def registry_with_test_keys() -> KeyRegistry:
    """The M0 keys plus the test-only keys."""
    return KeyRegistry([*default_registry().keys(), *TEST_KEY_SPECS])
