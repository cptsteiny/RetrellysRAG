"""Shared pieces of the configuration tests (M0 plan Task 9).

Extra test-only keys beyond ``tests/support/key_fixtures.py``: a table key with a default of two
leaves (CFG-012), a list key with a non-empty default (CFG-011), a key that the user layer
may not hold (CFG-110, wrong layer), and two more restrictive shapes (CFG-116, CFG-118): a
restrictive table key whose default leaves are the strict values, and a restrictive key whose
default is derived from a key that is not restrictive (CFG-014).
"""

from __future__ import annotations

from pathlib import Path

from retrellysrag.config.registry import Derived, KeyRegistry, KeySpec
from tests.support.key_fixtures import registry_with_test_keys

_OWNER = "tests (Task 9 test-only key)"

EXTRA_SPECS: tuple[KeySpec, ...] = (
    KeySpec(
        key="test.merge",
        type="table",
        default={"a": 1, "b": 2},
        basis="none",
        layers=frozenset({"default", "user"}),
        klass="A",
        aq=False,
        takes_effect="call",
        item_type="int",
        owner=_OWNER,
    ),
    KeySpec(
        key="test.deflist",
        type="list",
        default=["a", "b"],
        basis="none",
        layers=frozenset({"default", "user"}),
        klass="A",
        aq=False,
        takes_effect="call",
        item_type="text",
        owner=_OWNER,
    ),
    KeySpec(
        key="test.corpus_only",
        type="int",
        default=1,
        basis="CAL",
        layers=frozenset({"default", "corpus"}),
        klass="B",
        aq=False,
        takes_effect="call",
        owner=_OWNER,
    ),
    # A restrictive table: each leaf is a cap, 0 (the default) allows nothing.
    KeySpec(
        key="test.caps",
        type="table",
        default={"a": 0, "b": 0},
        basis="none",
        layers=frozenset({"default", "user"}),
        klass="S",
        aq=False,
        takes_effect="call",
        item_type="int",
        restrictive=True,
        held_value={"a": 0, "b": 0},
        owner=_OWNER,
    ),
    # A key that is not restrictive, and a restrictive key whose default follows it.
    KeySpec(
        key="test.base",
        type="bool",
        default=False,
        basis="none",
        layers=frozenset({"default", "user"}),
        klass="A",
        aq=False,
        takes_effect="call",
        owner=_OWNER,
    ),
    KeySpec(
        key="test.strict",
        type="bool",
        default=Derived("equal to test.base", lambda ctx: bool(ctx.get("test.base"))),
        basis="none",
        layers=frozenset({"default", "user"}),
        klass="S",
        aq=False,
        takes_effect="call",
        restrictive=True,
        held_value=True,
        owner=_OWNER,
    ),
)


def config_test_registry() -> KeyRegistry:
    """The M0 keys, the Task 8 test keys and the extra keys above."""
    return KeyRegistry([*registry_with_test_keys().keys(), *EXTRA_SPECS])


def write_config(data_home: Path, text: str | bytes) -> Path:
    """Create the data home if needed and write ``config.toml`` byte for byte."""
    data_home.mkdir(parents=True, exist_ok=True)
    path = data_home / "config.toml"
    path.write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))
    return path
