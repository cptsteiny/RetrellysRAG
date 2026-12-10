"""The MCP server: toolset filter, toolset arguments, protocol faults (M0 plan Task 23)."""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
from pathlib import Path

import pytest
from mcp import Client, MCPError, StdioServerParameters

from retrellysrag.engine.session import Session
from retrellysrag.mcp.server import main
from tests.support.engine_fixtures import make_engine
from tests.support.mcp_client import call, scripted
from tests.support.procs import REPO_ROOT

DEFAULT_TOOLS = {"t_echo", "t_page"}
ADMIN_TOOLS = {"t_act", "t_gate", "t_fail"}


async def _names(client: Client) -> set[str]:
    return {t.name for t in (await client.list_tools()).tools}


def test_toolset_filter__API_112(data_home: Path) -> None:
    engine = make_engine(data_home)

    async def script(client: Client) -> None:
        for tool in (await client.list_tools()).tools:
            assert tool.description and tool.input_schema["type"] == "object"
        assert await _names(client) == DEFAULT_TOOLS
        failed, body, _ = await call(client, "t_act", {"action": "get"})
        assert failed and body["error"]["code"] == "API_TOOL_NOT_ENABLED"
        assert "admin" in body["error"]["hint"] and "CLI" in body["error"]["hint"]
        assert body["notices"] == []

    scripted(engine, {"query"}, script)

    async def admin(client: Client) -> None:
        assert await _names(client) == DEFAULT_TOOLS | ADMIN_TOOLS
        failed, body, _ = await call(client, "t_act", {"action": "get"})
        assert not failed and body["action"] == "get"
        failed, body, _ = await call(client, "t_work", {})
        assert failed and body["error"]["code"] == "API_TOOL_NOT_ENABLED"

    scripted(engine, {"query", "admin"}, admin)

    async def work(client: Client) -> None:
        assert await _names(client) == DEFAULT_TOOLS | {"t_work"}
        failed, body, _ = await call(client, "t_work", {})
        assert not failed and body == {"notices": []}

    scripted(engine, {"query", "work"}, work)


def test_disabled_tool_never_reaches_the_engine__API_112(data_home: Path) -> None:
    """A disabled gated tool records no pending approval and creates nothing."""
    engine = make_engine(data_home)

    async def script(client: Client) -> None:
        failed, body, _ = await call(client, "t_gate", {"target": "x"})
        assert failed and body["error"]["code"] == "API_TOOL_NOT_ENABLED"

    scripted(engine, {"query"}, script)
    assert not (data_home / "registry.db").exists()


def test_tools_capability_is_fixed__API_111(data_home: Path) -> None:
    async def script(client: Client) -> None:
        tools = client.server_capabilities.tools
        assert tools is not None and not tools.list_changed

    scripted(make_engine(data_home), {"query"}, script)


def test_protocol_faults_are_jsonrpc_errors__API_035(data_home: Path) -> None:
    engine = make_engine(data_home)

    async def script(client: Client) -> None:
        with pytest.raises(MCPError) as unknown:
            await client.call_tool("no_such_tool", {})
        assert unknown.value.code == -32602
        # A catalog tool that is not enabled is a result, not a protocol fault.
        failed, body, _ = await call(client, "t_act", {"action": "get"})
        assert failed and body["error"]["code"] == "API_TOOL_NOT_ENABLED"
        with pytest.raises(MCPError) as method:
            await client.session._dispatcher.send_raw_request("no/such_method", None, {})  # noqa: SLF001
        assert method.value.code == -32601
        # The server keeps serving.
        assert await _names(client) == DEFAULT_TOOLS

    scripted(engine, {"query"}, script, session=Session())


def _server_env(**extra: str) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("RETRELLYSRAG_")}
    env.update(PYTHONUTF8="1", PYTHONPATH=str(REPO_ROOT), **extra)
    return env


def _run_main(*args: str, **env: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "retrellysrag.mcp", *args],
        input="",
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=_server_env(**env),
        cwd=str(REPO_ROOT),
        timeout=60,
    )


def test_unknown_toolset_exits_2__API_111(
    data_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """One real launch of `python -m retrellysrag.mcp` for the exit code; the other two ways to
    name an unknown toolset run `main` in this process on the same argument and environment."""
    by_argument = _run_main("--toolsets", "bogus", "--data-home", str(data_home))
    assert by_argument.returncode == 2
    assert "PLG_USAGE" in by_argument.stderr and by_argument.stdout == ""
    capsys.readouterr()
    assert main(["--data-home", str(data_home)], env={"RETRELLYSRAG_TOOLSETS": "bogus"}) == 2
    by_variable = capsys.readouterr()
    assert "PLG_USAGE" in by_variable.err and by_variable.out == ""
    assert main(["--no-such-flag"], env={}) == 2
    unknown_flag = capsys.readouterr()
    assert "PLG_USAGE" in unknown_flag.err and unknown_flag.out == ""


def test_main_reports_usage_error_in_process__API_111(
    data_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--toolsets", "query,bogus", "--data-home", str(data_home)]) == 2
    out = capsys.readouterr()
    assert out.out == "" and "PLG_USAGE" in out.err


async def _list_over_stdio(module: str, data_home: Path, *args: str) -> set[str]:
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", module, "--data-home", str(data_home), *args],
        env=_server_env(),
        cwd=str(REPO_ROOT),
    )
    async with Client(params) as client:
        return await _names(client)


@pytest.mark.slow
def test_toolsets_flag_starts_and_lists__API_111(data_home: Path) -> None:
    listed = asyncio.run(
        _list_over_stdio("tests.support.mcp_entry", data_home, "--toolsets", "query,admin,work")
    )
    assert listed == DEFAULT_TOOLS | ADMIN_TOOLS | {"t_work"}
    default = asyncio.run(_list_over_stdio("tests.support.mcp_entry", data_home))
    assert default == DEFAULT_TOOLS


def test_production_server_answers_tools_list_with_empty_catalog__API_111(
    data_home: Path,
) -> None:
    assert (
        asyncio.run(_list_over_stdio("retrellysrag.mcp", data_home, "--toolsets", "query")) == set()
    )


# --- Review fixes (M0 review R2-F4, R2-F5) -------------------------------------------------------


@pytest.mark.parametrize(
    "argv",
    [
        ["--bogus", "/Users/someone/Private Notes/query about salaries"],
        ["--data-hme", "/Users/someone/Private/notes"],
        ["/Users/someone/Private/notes"],
        ["--toolsets"],
    ],
)
def test_usage_error_does_not_echo_the_command_line__API_034__PLG_311(
    argv: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(argv, env={}) == 2
    out = capsys.readouterr()
    assert out.out == "" and "PLG_USAGE" in out.err
    assert "someone" not in out.err and "Private" not in out.err and "salaries" not in out.err


def test_tool_not_enabled_names_the_toolset_that_enables_it__API_112__D_072(
    data_home: Path,
) -> None:
    engine = make_engine(data_home)

    async def script(client: Client) -> None:
        failed, body, _ = await call(client, "t_work", {})
        assert failed and body["error"]["code"] == "API_TOOL_NOT_ENABLED"
        assert "`work`" in body["error"]["hint"] and "`admin`" not in body["error"]["hint"]
        failed, body, _ = await call(client, "t_act", {"action": "get"})
        assert failed and body["error"]["code"] == "API_TOOL_NOT_ENABLED"
        assert "`admin`" in body["error"]["hint"] and "`work`" not in body["error"]["hint"]

    scripted(engine, {"query"}, script, session=Session())


def test_abbreviated_flag_is_a_usage_error__API_111(capsys: pytest.CaptureFixture[str]) -> None:
    # `--data-hom` must not be read as `--data-home`: only the flags spec 11 names are accepted.
    assert main(["--data-hom", "x"], env={}) == 2
    out = capsys.readouterr()
    assert out.out == "" and "PLG_USAGE" in out.err
