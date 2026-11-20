"""Tests for key syntax and value mapping (M0 plan Task 8; CFG-040 to CFG-042, CFG-904)."""

import math
from datetime import UTC, date, datetime

import pytest

from retrellysrag.config.keys import (
    KeyValueError,
    canonical_key,
    from_json_value,
    parse_key,
    to_json_value,
    toml_get,
    toml_set,
)
from tests.support.spec_tables import master_switches


def test_key_quoting__CFG_040() -> None:
    assert canonical_key(("tiers", "switches", "index.dense")) == 'tiers.switches."index.dense"'
    assert parse_key('tiers.switches."index.dense"') == ("tiers", "switches", "index.dense")
    # A bare segment is never quoted; a segment with a space is, with TOML escapes.
    assert canonical_key(("data", "sqlite", "busy_timeout_ms")) == "data.sqlite.busy_timeout_ms"
    assert canonical_key(("a-b_9", "x y")) == 'a-b_9."x y"'
    odd = ("p", 'q"r\\s\tt', "é", "")
    assert parse_key(canonical_key(odd)) == odd
    assert canonical_key(('q"r',)) == '"q\\"r"'
    assert canonical_key(("a\x7fb",)) == '"a\\u007fb"'


def test_key_parser_follows_toml__CFG_040() -> None:
    assert parse_key(" a . \"b c\" . 'd.e' ") == ("a", "b c", "d.e")
    assert parse_key('"\\u00e9x".y') == ("éx", "y")
    for bad in ("", ".", "a.", ".a", "a..b", 'a."b', "a b", "a=1", "a #c", "a\nb", "é"):
        with pytest.raises(ValueError):
            parse_key(bad)
    with pytest.raises(ValueError):
        canonical_key(())


@pytest.mark.parametrize("switch", [s for s in master_switches() if s != "conflicts.detection"])
def test_switch_keys_form__CFG_041(switch: str) -> None:
    key = canonical_key(("tiers", "switches", switch))
    assert key == f'tiers.switches."{switch}"'
    assert parse_key(key) == ("tiers", "switches", switch)


def test_conflicts_detection_is_not_a_tiers_switch_key__CFG_041() -> None:
    assert "conflicts.detection" in master_switches()
    assert canonical_key(("conflicts", "detection")) == "conflicts.detection"


def test_value_type_mapping__CFG_042() -> None:
    assert from_json_value(5.0, "int") == 5 and type(from_json_value(5.0, "int")) is int
    assert from_json_value(5, "number") == 5
    assert from_json_value(2.5, "number") == 2.5
    assert from_json_value("2026-11-20", "date") == date(2026, 11, 20)
    assert from_json_value(date(2026, 11, 20), "date") == date(2026, 11, 20)
    assert to_json_value(date(2026, 11, 20)) == "2026-11-20"
    assert from_json_value(to_json_value(date(2026, 11, 20)), "date") == date(2026, 11, 20)
    assert from_json_value(True, "bool") is True
    assert from_json_value(["a", 1], "list") == ["a", 1]
    assert from_json_value({"a": 1}, "table") == {"a": 1}
    assert to_json_value({"a": [1, 2.5, "x", True, date(2026, 1, 2)]}) == {
        "a": [1, 2.5, "x", True, "2026-01-02"]
    }


@pytest.mark.parametrize(
    ("value", "type_"),
    [
        (None, "int"),
        (None, "text"),
        ("5", "int"),
        (5.5, "int"),
        (True, "int"),
        (True, "number"),
        (1, "bool"),
        (5, "text"),
        (math.inf, "number"),
        (math.nan, "number"),
        (math.inf, "int"),
        ("2026-13-45", "date"),
        ("2026-11-20T10:00:00", "date"),
        (datetime(2026, 11, 20, tzinfo=UTC), "date"),
        ("x", "list"),
        (("a",), "list"),
        ([1], "table"),
    ],
)
def test_json_value_refusals__CFG_042(value: object, type_: str) -> None:
    with pytest.raises(KeyValueError):
        from_json_value(value, type_)  # type: ignore[arg-type]


def test_json_null_is_never_a_value__CFG_042() -> None:
    with pytest.raises(ValueError):
        to_json_value(None)
    with pytest.raises(ValueError):
        to_json_value({"a": None})


def test_toml_get_and_set_walk_segments__CFG_040() -> None:
    doc: dict[str, object] = {"a": {"b": {"c": 1}}}
    assert toml_get(doc, ("a", "b", "c")) == 1
    assert toml_get(doc, ("a", "x")) is None
    assert toml_get(doc, ("a", "b", "c", "d")) is None
    toml_set(doc, ("a", "b", "d.e"), 2)
    toml_set(doc, ("n", "m"), 3)
    assert doc == {"a": {"b": {"c": 1, "d.e": 2}}, "n": {"m": 3}}
    with pytest.raises(ValueError):
        toml_set(doc, ("a", "b", "c", "z"), 4)


@pytest.mark.parametrize("switch", master_switches())
def test_switch_names_round_trip__CFG_904(switch: str) -> None:
    # TOML text -> segments -> JSON key -> canonical form, unchanged.
    import tomllib

    key = canonical_key(("tiers", "switches", switch))
    doc = tomllib.loads(f"[tiers.switches]\n{canonical_key((switch,))} = true\n")
    assert toml_get(doc, ("tiers", "switches", switch)) is True
    segments = parse_key(key)
    assert segments == ("tiers", "switches", switch)
    json_key = key  # a JSON key is the canonical text itself (CFG-040)
    assert canonical_key(parse_key(json_key)) == key
    # The dotted TOML form parses to the same nesting.
    assert tomllib.loads(f"{key} = true") == {"tiers": {"switches": {switch: True}}}
    # A switch value survives the JSON mapping.
    assert from_json_value(to_json_value(True), "bool") is True
