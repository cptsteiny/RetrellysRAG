"""Parameter validation (M0 plan Task 21; spec 10 API-012 to API-018)."""

from __future__ import annotations

from pathlib import Path

import pytest

from retrellysrag.config.registry import default_registry
from retrellysrag.config.resolver import ConfigSnapshot
from retrellysrag.config.service import ConfigService
from retrellysrag.mcp.toolspec import ConfigDefault, ParamSpec, ToolSpec
from retrellysrag.mcp.validate import validate_params
from retrellysrag.model.errors import RagError
from retrellysrag.model.notices import NoticeLog
from tests.support.config_fixtures import write_config
from tests.support.fixture_tools import FIXTURE_CATALOG


def _tool(name: str) -> ToolSpec:
    tool = FIXTURE_CATALOG.get(name)
    assert tool is not None
    return tool


def _cfg(data_home: Path, text: str | None = None) -> ConfigSnapshot:
    if text is not None:
        write_config(data_home, text)
    return ConfigService(data_home / "config.toml", default_registry(), NoticeLog()).snapshot()


def _fail(tool: str, raw: object, cfg: ConfigSnapshot | None = None) -> RagError:
    with pytest.raises(RagError) as exc:
        validate_params(_tool(tool), raw, cfg)  # type: ignore[arg-type]
    return exc.value


def test_unknown_parameter__API_012() -> None:
    err = _fail("t_echo", {"text": "x", "left": "l", "bogus": 1})
    assert err.code == "API_UNKNOWN_PARAMETER"
    assert err.detail["parameter"] == "bogus"
    assert "bogus" in err.message
    # The unknown name wins over an invalid known one (schema errors come in one pass).
    assert _fail("t_echo", {"bogus": 1}).code == "API_UNKNOWN_PARAMETER"


def test_unknown_parameter_name_is_truncated_in_message__API_012() -> None:
    err = _fail("t_echo", {"x" * 500: 1})
    assert err.code == "API_UNKNOWN_PARAMETER"
    assert len(err.message) <= 300


@pytest.mark.parametrize(
    ("raw", "parameter"),
    [
        ({"left": "l"}, "text"),
        ({"text": "x", "left": "l", "count": "3"}, "count"),
        ({"text": "x", "left": "l", "count": 11}, "count"),
        ({"text": "x", "left": "l", "count": 0}, "count"),
        ({"text": "x", "left": "l", "count": True}, "count"),
        ({"text": "x", "left": "l", "mode": "c"}, "mode"),
        ({"text": "x", "left": "l", "flag": "yes"}, "flag"),
        ({"text": "x", "left": "l", "text2": 1}, None),
        ({"text": 5, "left": "l"}, "text"),
        ({"text": "x", "left": "l", "tags": "a"}, "tags"),
        ({"text": "x", "left": "l", "tags": [1]}, "tags"),
        ({"text": "x", "left": "l", "options": []}, "options"),
        ({"text": "x", "left": "l", "day": "2026-13-01"}, "day"),
        ({"text": "x", "left": "l", "day": "20260101"}, "day"),
        ({"text": "x", "left": "l", "corpus": "Bad Corpus"}, "corpus"),
        ({"text": "x", "left": "l", "age_hours": 1.5}, "age_hours"),
        ({"text": "x"}, "left/right"),
        ({"text": "x", "left": "l", "right": "r"}, "left/right"),
    ],
)
def test_invalid_parameter__API_013(raw: dict, parameter: str | None) -> None:
    err = _fail("t_echo", raw)
    if parameter is None:
        assert err.code == "API_UNKNOWN_PARAMETER"
        return
    assert err.code == "API_INVALID_PARAMETER"
    assert err.detail["parameter"] == parameter
    assert isinstance(err.detail["expected"], str) and err.detail["expected"]
    assert len(err.message) <= 300


def test_invalid_parameter_expected_text__API_013() -> None:
    err = _fail("t_echo", {"text": "x", "left": "l", "count": 11})
    assert err.detail["expected"] == "an integer from 1 to 10"
    err = _fail("t_echo", {"text": "x", "left": "l", "mode": "c"})
    assert err.detail["expected"] == "one of: a, b"


def test_owner_checked_slug_returns_owner_code__API_013() -> None:
    err = _fail("t_echo", {"text": "x", "left": "l", "slug": "Bad Slug"})
    assert err.code == "COR_ID_INVALID"
    for reserved in ("all", "default", "none"):
        assert (
            _fail("t_echo", {"text": "x", "left": "l", "slug": reserved}).code == "COR_ID_INVALID"
        )
    assert _fail("t_echo", {"text": "x", "left": "l", "slug": "a" * 49}).code == "COR_ID_INVALID"
    ok = validate_params(_tool("t_echo"), {"text": "x", "left": "l", "slug": "good-slug-1"}, None)
    assert ok["slug"] == "good-slug-1"


def test_valid_call_returns_typed_dict__API_013() -> None:
    raw = {
        "text": "x",
        "right": "r",
        "count": 4.0,
        "mode": "b",
        "tags": ["a", "b"],
        "options": {"k": 1},
        "day": "2026-02-28",
        "corpus": "c1",
        "flag": True,
    }
    out = validate_params(_tool("t_echo"), raw, None)
    assert out["count"] == 4 and type(out["count"]) is int
    assert out["mode"] == "b" and out["tags"] == ["a", "b"] and out["flag"] is True
    assert out["day"] == "2026-02-28" and out["corpus"] == "c1" and out["right"] == "r"


def test_non_mapping_arguments_are_invalid__API_013() -> None:
    err = _fail("t_echo", ["text"])
    assert err.code == "API_INVALID_PARAMETER"


def test_null_is_absent_and_server_defaults__API_014(data_home: Path) -> None:
    cfg = _cfg(data_home)
    base = {"text": "x", "left": "l"}
    out = validate_params(_tool("t_echo"), {**base, "count": None, "mode": None}, cfg)
    assert out["count"] == 3 and out["mode"] == "a" and out["flag"] is False
    assert out["age_hours"] == 24
    assert "tags" not in out and "options" not in out and "day" not in out
    # A null required parameter is a missing one.
    assert _fail("t_echo", {"text": None, "left": "l"}, cfg).detail["parameter"] == "text"
    # A null in a group is not "given".
    out = validate_params(_tool("t_echo"), {"text": "x", "left": "l", "right": None}, cfg)
    assert out["left"] == "l"
    # None and {} are the same call.
    assert validate_params(_tool("t_work"), None, None) == {}
    assert validate_params(_tool("t_work"), {}, None) == {}


def test_config_default_follows_user_layer__API_014(data_home: Path) -> None:
    cfg = _cfg(data_home, "[data.tmp]\nmax_age_hours = 48\n")
    out = validate_params(_tool("t_echo"), {"text": "x", "left": "l"}, cfg)
    assert out["age_hours"] == 48
    out = validate_params(_tool("t_echo"), {"text": "x", "left": "l", "age_hours": 5}, cfg)
    assert out["age_hours"] == 5


def test_config_default_without_snapshot_is_left_absent__API_014() -> None:
    out = validate_params(_tool("t_echo"), {"text": "x", "left": "l"}, None)
    assert "age_hours" not in out and out["count"] == 3


def test_defaults_are_copies__API_014() -> None:
    tool = ToolSpec(
        "t_defaults",
        "query",
        "tests",
        (ParamSpec("items", "list", "no", default=["a"], item_type="string"),),
        lambda params, ctx: {},
    )
    first = validate_params(tool, {}, None)
    first["items"].append("b")
    assert validate_params(tool, {}, None)["items"] == ["a"]
    assert ConfigDefault("data.tmp.max_age_hours").key == "data.tmp.max_age_hours"


def test_one_of_group__API_015() -> None:
    base = {"text": "x"}
    for raw in (base, {**base, "left": "l", "right": "r"}):
        err = _fail("t_echo", raw)
        assert (err.code, err.detail["parameter"]) == ("API_INVALID_PARAMETER", "left/right")
    assert validate_params(_tool("t_echo"), {**base, "right": "r"}, None)["right"] == "r"


def test_group_with_default_allows_none_and_forbids_two__API_015() -> None:
    tool = ToolSpec(
        "t_group",
        "query",
        "tests",
        (
            ParamSpec("by_id", "string", "no", group="sel"),
            ParamSpec("by_tag", "string", "no", group="sel"),
            ParamSpec("scope", "enum", "no", default="all", enum=("all", "some"), group="sel"),
        ),
        lambda params, ctx: {},
    )
    assert validate_params(tool, {}, None) == {"scope": "all"}
    assert validate_params(tool, {"by_tag": "t"}, None) == {"by_tag": "t"}
    with pytest.raises(RagError) as exc:
        validate_params(tool, {"by_id": "i", "by_tag": "t"}, None)
    assert exc.value.code == "API_INVALID_PARAMETER"
    assert exc.value.detail["parameter"] == "by_id/by_tag/scope"


def test_one_of_group_with_default_none_given_uses_default__API_015() -> None:
    tool = ToolSpec(
        "t_group2",
        "query",
        "tests",
        (
            ParamSpec("a", "string", "one of", group="g"),
            ParamSpec("b", "integer", "one of", default=7, group="g"),
        ),
        lambda params, ctx: {},
    )
    assert validate_params(tool, {}, None) == {"b": 7}
    with pytest.raises(RagError):
        validate_params(tool, {"a": "x", "b": 1}, None)


def test_per_action__API_015() -> None:
    err = _fail("t_act", {"action": "put"})
    assert (err.code, err.detail["parameter"]) == ("API_INVALID_PARAMETER", "value")
    err = _fail("t_act", {"action": "get", "value": "v"})
    assert (err.code, err.detail["parameter"]) == ("API_INVALID_PARAMETER", "value")
    assert validate_params(_tool("t_act"), {"action": "put", "value": "v"}, None) == {
        "action": "put",
        "value": "v",
    }
    assert validate_params(_tool("t_act"), {"action": "get"}, None) == {"action": "get"}
    assert _fail("t_act", {}).detail["parameter"] == "action"
    assert _fail("t_act", {"action": "zap"}).detail["parameter"] == "action"


def test_default_length_limits__API_016() -> None:
    base = {"left": "l"}
    ok = validate_params(_tool("t_echo"), {**base, "text": "x" * 4096}, None)
    assert len(ok["text"]) == 4096
    err = _fail("t_echo", {**base, "text": "x" * 4097})
    assert (err.code, err.detail["parameter"]) == ("API_INVALID_PARAMETER", "text")
    assert validate_params(_tool("t_echo"), {**base, "text": "x", "tags": ["a"] * 1000}, None)
    err = _fail("t_echo", {**base, "text": "x", "tags": ["a"] * 1001})
    assert (err.code, err.detail["parameter"]) == ("API_INVALID_PARAMETER", "tags")
    err = _fail("t_echo", {**base, "text": "x", "tags": ["a" * 4097]})
    assert err.detail["parameter"] == "tags"
    assert _fail("t_page", {"cursor": "c" * 513}).detail["parameter"] == "cursor"
    assert (
        _fail("t_echo", {**base, "text": "x", "corpus": "c" * 49}).detail["parameter"] == "corpus"
    )


def test_stated_limits_override_defaults__API_016() -> None:
    tool = ToolSpec(
        "t_limits",
        "query",
        "tests",
        (
            ParamSpec("s", "string", "no", max_length=5),
            ParamSpec("big", "string", "no", max_length=10000),
            ParamSpec("l", "list", "no", item_type="integer", max_items=2),
        ),
        lambda params, ctx: {},
    )
    assert validate_params(tool, {"big": "x" * 10000, "l": [1, 2]}, None)
    assert _fail_tool(tool, {"s": "123456"}) == "s"
    assert _fail_tool(tool, {"l": [1, 2, 3]}) == "l"
    assert _fail_tool(tool, {"l": ["1"]}) == "l"


def _fail_tool(tool: ToolSpec, raw: dict) -> str:
    with pytest.raises(RagError) as exc:
        validate_params(tool, raw, None)
    return str(exc.value.detail["parameter"])


def test_validation_order__API_017() -> None:
    # An unknown parameter and a schema-valid unknown corpus: the schema error is returned and
    # nothing names the corpus.
    err = _fail("t_echo", {"text": "x", "left": "l", "bogus": 1, "corpus": "no-such-corpus"})
    assert err.code == "API_UNKNOWN_PARAMETER"
    assert "no-such-corpus" not in err.message
    assert "no-such-corpus" not in str(err.detail)
    # A schema error elsewhere wins over an owner-checked value.
    err = _fail("t_echo", {"text": "x", "left": "l", "slug": "Bad Slug", "count": 99})
    assert (err.code, err.detail["parameter"]) == ("API_INVALID_PARAMETER", "count")
    # Validation never looks a corpus up: a well-formed name passes through.
    out = validate_params(_tool("t_echo"), {"text": "x", "left": "l", "corpus": "no-such"}, None)
    assert out["corpus"] == "no-such"


def test_owner_checked_parameters__API_018() -> None:
    from retrellysrag.mcp.schema import input_schema

    slug = input_schema(_tool("t_echo"))["properties"]["slug"]
    assert slug == {"type": "string"}  # no pattern, enum, range or length
    for bad in ("Bad Slug", "UPPER", "-lead", "", "x" * 5000):
        err = _fail("t_echo", {"text": "x", "left": "l", "slug": bad})
        assert err.code == "COR_ID_INVALID", bad
    # A wrong JSON type is still a schema error.
    err = _fail("t_echo", {"text": "x", "left": "l", "slug": 5})
    assert (err.code, err.detail["parameter"]) == ("API_INVALID_PARAMETER", "slug")


# --- Review fixes (M0 review R2-F3, R3-F14) -----------------------------------------------------


@pytest.mark.parametrize(
    "name",
    ["/home/someone/secret.txt", "C:\\Users\\someone\\notes.txt", "a/b", "a\\b"],
)
def test_unknown_parameter_with_path_separator_only_in_detail__API_012__API_034(
    name: str,
) -> None:
    err = _fail("t_echo", {"text": "x", "left": "l", name: 1})
    assert err.code == "API_UNKNOWN_PARAMETER"
    assert err.detail["parameter"] == name
    assert "/" not in err.message and "\\" not in err.message
    assert "someone" not in err.message and "secret" not in err.message


@pytest.mark.parametrize("value", [10**400, -(10**400), 10**309], ids=["e400", "-e400", "e309"])
def test_huge_integer_for_a_number_is_invalid_parameter__API_013(value: int) -> None:
    err = _fail("t_echo", {"text": "x", "left": "l", "ratio": value})
    assert err.code == "API_INVALID_PARAMETER"
    assert err.detail == {"parameter": "ratio", "expected": "a number from 0 to 1"}


def test_number_parameter_accepts_int_and_float_in_range__API_013() -> None:
    tool = _tool("t_echo")
    for value in (0, 1, 0.5):
        assert (
            validate_params(tool, {"text": "x", "left": "l", "ratio": value}, None)["ratio"]
            == value
        )
    for bad in (1.5, -0.1, float("inf"), float("nan"), "0.5", True):
        assert _fail("t_echo", {"text": "x", "left": "l", "ratio": bad}).code == (
            "API_INVALID_PARAMETER"
        ), bad


def test_huge_integer_for_an_unbounded_number_is_invalid__API_013() -> None:
    tool = ToolSpec("t_num", "query", "tests", (ParamSpec("x", "number", "no"),), lambda p, c: {})
    with pytest.raises(RagError) as exc:
        validate_params(tool, {"x": 10**400}, None)
    assert exc.value.code == "API_INVALID_PARAMETER"
    assert validate_params(tool, {"x": 10**20}, None)["x"] == 10**20
