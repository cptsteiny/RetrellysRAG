"""The command line is generated from the tool specs (M0 plan Task 24; spec 11 section 11)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from retrellysrag.cli.commands import PRODUCTION_COMMANDS
from retrellysrag.cli.parser import GLOBAL_FLAGS
from retrellysrag.engine.facade import Engine
from retrellysrag.mcp.catalog import PRODUCTION_CATALOG
from tests.support.cli_entry import run_main
from tests.support.fixture_tools import FIXTURE_CATALOG, FIXTURE_COMMANDS


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, dict]]:
    """Record each ``Engine.call`` (tool, parameters) and still run it."""
    seen: list[tuple[str, dict]] = []
    real = Engine.call

    def spy(self: Engine, tool: str, params: object, ctx: object) -> object:
        seen.append((tool, dict(params or {})))  # type: ignore[call-overload]
        return real(self, tool, params, ctx)  # type: ignore[arg-type]

    monkeypatch.setattr(Engine, "call", spy)
    return seen


def _error(run_err: str) -> list[str]:
    return [line for line in run_err.splitlines() if line.startswith("error ")]


def test_command_for_every_tool_and_no_other__PLG_200() -> None:
    assert {c.tool for c in PRODUCTION_COMMANDS} == {t.name for t in PRODUCTION_CATALOG.all()}
    assert {c.tool for c in FIXTURE_COMMANDS} == {t.name for t in FIXTURE_CATALOG.all()}
    assert len({c.words for c in FIXTURE_COMMANDS}) == len(FIXTURE_COMMANDS)
    # Each positional of a command is a parameter of its tool.
    for command in FIXTURE_COMMANDS:
        tool = FIXTURE_CATALOG.get(command.tool)
        assert tool is not None
        assert set(command.positionals) <= {p.name for p in tool.params}


def test_cli_ignores_toolsets__PLG_201(data_home: Path) -> None:
    run = run_main(["test", "act", "get"], data_home, env={"RETRELLYSRAG_TOOLSETS": "query"})
    assert run.code == 0, run.err
    assert json.loads(run.out)["action"] == "get"
    # The admin and work tools are all reachable.
    assert run_main(["test", "work"], data_home, env={"RETRELLYSRAG_TOOLSETS": "query"}).code == 0


def test_flag_forms__PLG_202(data_home: Path, tmp_path: Path, calls: list) -> None:
    def echo(*flags: str, stdin: str = "") -> dict:
        calls.clear()
        run = run_main(["test", "echo", "hi", "--left", "x", *flags], data_home, stdin=stdin)
        assert run.code == 0, run.err
        return calls[0][1]

    assert echo("--flag")["flag"] is True
    assert echo("--no-flag")["flag"] is False
    assert echo("--tags", "a", "--tags", "b")["tags"] == ["a", "b"]
    assert echo("--tags", "a,b")["tags"] == ["a", "b"]
    assert echo("--tags", "a,b", "--tags", "c")["tags"] == ["a", "b", "c"]
    assert echo("--count", "7")["count"] == 7
    assert echo("--age-hours", "5")["age_hours"] == 5
    document = tmp_path / "options é.json"
    document.write_text('{"k": [1, 2]}', encoding="utf-8")
    assert echo("--options-file", str(document))["options"] == {"k": [1, 2]}
    assert echo("--options-file", "-", stdin='{"from": "stdin"}')["options"] == {"from": "stdin"}


def test_no_global_flag_equals_a_parameter_name__PLG_202() -> None:
    names = {
        "--" + p.name.replace("_", "-")
        for tool in [*FIXTURE_CATALOG.all(), *PRODUCTION_CATALOG.all()]
        for p in tool.params
    }
    assert not names & set(GLOBAL_FLAGS)
    assert {"--output", "--debug"} <= set(GLOBAL_FLAGS)


def test_global_flags_work_before_and_after_the_command__PLG_202(data_home: Path) -> None:
    before = run_main(["--json", "test", "work"], data_home)
    after = run_main(["test", "work", "--json"], data_home)
    assert before.code == after.code == 0
    assert json.loads(before.out)["notices"] == json.loads(after.out)["notices"]
    assert before.out.startswith("{") and before.out.count("\n") == 1


def test_absent_flag_not_sent__PLG_203(data_home: Path, calls: list) -> None:
    run = run_main(["test", "echo", "hi", "--left", "x"], data_home)
    assert run.code == 0, run.err
    assert calls == [("t_echo", {"text": "hi", "left": "x"})]
    echoed = json.loads(run.out)["echo"]
    assert echoed["count"] == 3 and echoed["flag"] is False  # the engine's defaults, not the CLI's


def test_engine_checks_groups_cli_checks_syntax__PLG_204(data_home: Path) -> None:
    both = run_main(["test", "echo", "hi", "--left", "a", "--right", "b", "--json"], data_home)
    assert both.code == 1
    assert json.loads(both.out)["error"]["code"] == "API_INVALID_PARAMETER"
    unknown = run_main(["test", "echo", "hi", "--left", "a", "--bogus", "b"], data_home)
    assert unknown.code == 2
    assert unknown.out == ""
    assert _error(unknown.err)[0].startswith("error PLG_USAGE:")
    missing = run_main(["test", "echo", "--left", "a"], data_home)
    assert missing.code == 2 and _error(missing.err)[0].startswith("error PLG_USAGE:")
    assert run_main(["test", "nope"], data_home).code == 2
    assert run_main([], data_home).code == 2


def test_enum_and_type_errors_reach_the_engine__PLG_204(data_home: Path) -> None:
    run = run_main(["test", "echo", "hi", "--left", "a", "--mode", "zzz", "--json"], data_home)
    assert run.code == 1 and json.loads(run.out)["error"]["code"] == "API_INVALID_PARAMETER"
    run = run_main(["test", "echo", "hi", "--left", "a", "--count", "many", "--json"], data_home)
    assert run.code == 1 and json.loads(run.out)["error"]["code"] == "API_INVALID_PARAMETER"


@pytest.mark.parametrize(
    "content",
    [b"\xff\xfe\x00bad", b"", b"   \n", b"{not json"],
    ids=["not-utf8", "empty", "blank", "invalid-json"],
)
def test_bad_json_file_is_usage_error__PLG_204(
    data_home: Path, tmp_path: Path, content: bytes, calls: list
) -> None:
    path = tmp_path / "options.json"
    path.write_bytes(content)
    run = run_main(["test", "echo", "hi", "--left", "a", "--options-file", str(path)], data_home)
    assert run.code == 2
    assert _error(run.err)[0].startswith("error PLG_USAGE:")
    assert calls == []  # nothing ran


def test_bad_json_on_standard_input_and_missing_file_are_usage_errors__PLG_204(
    data_home: Path, tmp_path: Path, calls: list
) -> None:
    base = ["test", "echo", "hi", "--left", "a", "--options-file"]
    assert run_main([*base, "-"], data_home, stdin="").code == 2
    assert run_main([*base, "-"], data_home, stdin="[1,").code == 2
    assert run_main([*base, str(tmp_path / "missing.json")], data_home).code == 2
    assert calls == []


def test_json_file_with_byte_order_mark_is_read__PLG_204(
    data_home: Path, tmp_path: Path, calls: list
) -> None:
    path = tmp_path / "options.json"
    path.write_bytes(b"\xef\xbb\xbf" + b'{"a": 1}')
    run = run_main(["test", "echo", "hi", "--left", "a", "--options-file", str(path)], data_home)
    assert run.code == 0, run.err
    assert calls[0][1]["options"] == {"a": 1}
