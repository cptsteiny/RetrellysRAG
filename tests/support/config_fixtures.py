"""Shared pieces of the configuration tests (M0 plan Task 9).

Extra test-only keys beyond ``tests/support/test_keys.py``: a table key with a default of two
leaves (CFG-012), a list key with a non-empty default (CFG-011) and a key that the user layer
may not hold (CFG-110, wrong layer).
"""

from __future__ import annotations

from pathlib import Path

from retrellysrag.config.registry import KeyRegistry, KeySpec
from tests.support.test_keys import registry_with_test_keys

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
