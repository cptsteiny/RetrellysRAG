"""Output modes, error lines and exit codes (M0 plan Task 24; PLG-300, PLG-310, PLG-311)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from retrellysrag.engine.facade import Engine
from retrellysrag.engine.session import Session
from retrellysrag.mcp.envelope import outcome_to_wire
from tests.support.cli_entry import run_cli, run_main
from tests.support.engine_fixtures import cli_ctx, make_engine

ECHO = ["test", "echo", "hi", "--left", "x"]


def test_exit_codes__PLG_300(data_home: Path) -> None:
    """The codes 0 to 4 of PLG-300, each provoked against the test-only tools: this is the clause
    of PLG-906 part A that says so (the real-process launch is the next test)."""
    assert run_main(ECHO, data_home).code == 0
    assert run_main(["test", "fail", "STO_DB_CORRUPT"], data_home).code == 1
    assert run_main(["test", "echo", "hi", "--bogus"], data_home).code == 2
    assert run_main(["test", "echo"], data_home).code == 2  # a missing argument is a usage error
    assert run_main(["test", "gate", "t"], data_home).code == 3  # no terminal: pending
    assert run_main(["test", "fail", "STO_DB_BUSY"], data_home).code == 4
    assert (
        run_main(["test", "gate", "t", "--dry-run"], data_home).code == 0
    )  # a dry run is a success


def test_exit_codes_in_a_child_process__PLG_300(data_home: Path) -> None:
    # The real entry point: one launch for a success and one for what only a real process can
    # show, no terminal on standard input (pending, 3). Every other code is `test_exit_codes`.
    for argv, expected in ((ECHO, 0), (["test", "gate", "t"], 3)):
        run = run_cli(argv, data_home)
        assert run.code == expected, (argv, run.err)


def test_declined_consent_exits_3__PLG_300(data_home: Path) -> None:
    from tests.support.engine_fixtures import FakeConfirmer

    run = run_main(["test", "gate", "t"], data_home, confirmer=FakeConfirmer(answer=False))
    assert run.code == 3
    assert "error OPS_CONSENT_DECLINED:" in run.err


def test_output_modes__PLG_310(data_home: Path) -> None:
    human = run_main(ECHO, data_home)
    assert human.code == 0 and human.err == ""
    assert human.out.startswith('{\n  "echo": {')
    assert "notices" not in json.loads(human.out)
    for argv, env in [
        (["--json", *ECHO], {}),
        (["--output", "json", *ECHO], {}),
        (ECHO, {"RETRELLYSRAG_FORMAT": "json"}),
    ]:
        run = run_main(argv, data_home, env=env)
        assert run.code == 0 and run.err == ""
        assert run.out.endswith("\n") and run.out.count("\n") == 1  # one object, one line
        assert json.loads(run.out)["echo"]["text"] == "hi"
    # The argument beats the variable.
    forced = run_main(["--output", "human", *ECHO], data_home, env={"RETRELLYSRAG_FORMAT": "json"})
    assert forced.out.startswith("{\n")
    bad = run_main(["--output", "xml", *ECHO], data_home)
    assert bad.code == 2 and bad.out == ""


def test_json_failure_is_one_object_and_diagnostics_go_to_stderr__PLG_310(
    data_home: Path,
) -> None:
    run = run_main(["--json", "test", "fail", "STO_DB_CORRUPT"], data_home)
    assert run.code == 1 and run.err == ""
    body = json.loads(run.out)
    assert set(body) == {"error", "notices"}
    assert {"code", "message", "retryable", "hint"} <= set(body["error"])
    usage = run_main(["--json", "test", "echo", "hi", "--bogus"], data_home)
    assert usage.code == 2
    assert json.loads(usage.out)["error"]["code"] == "PLG_USAGE"  # still one object on stdout


def test_error_and_notice_lines__PLG_311(data_home: Path) -> None:
    failed = run_main(["test", "fail", "STO_DB_BUSY"], data_home)
    assert failed.out == ""
    lines = failed.err.splitlines()
    assert lines[0].startswith("error STO_DB_BUSY: ")
    assert lines[1].startswith("hint: ")
    assert lines[2] == "retryable: yes"
    final = run_main(["test", "fail", "STO_DB_CORRUPT"], data_home).err.splitlines()
    assert final[2] == "retryable: no"
    noticed = run_main([*ECHO, "--notice"], data_home)
    assert noticed.code == 0
    assert noticed.err.startswith("notice STO_NO_WORKER: ")
    assert "notices" not in json.loads(noticed.out)
    quiet = run_main([*ECHO, "--notice", "--quiet"], data_home)
    assert quiet.err == ""
    as_json = run_main(["--json", *ECHO, "--notice"], data_home)
    assert as_json.err == ""
    assert json.loads(as_json.out)["notices"][0]["code"] == "STO_NO_WORKER"
    # An error line holds no longer than the 300 characters of API-034.
    assert all(len(line) <= 320 for line in failed.err.splitlines())


def test_help_names_tool__PLG_325(data_home: Path) -> None:
    run = run_main(["test", "echo", "--help"], data_home)
    assert run.code == 0
    first = run.out.splitlines()[0]
    assert first == "Tool `t_echo`"
    assert "--left" in run.out and "text" in run.out
    assert "é" not in run.out and str(data_home) not in run.out  # the test data home's name
    top = run_main(["--help"], data_home)
    assert top.code == 0 and "test" in top.out


@pytest.mark.parametrize(
    ("argv", "tool", "params"),
    [
        (["test", "echo", "hi", "--left", "l"], "t_echo", {"text": "hi", "left": "l"}),
        (["test", "page"], "t_page", {}),
        (["test", "act", "get"], "t_act", {"action": "get"}),
        (["test", "gate", "t", "--dry-run"], "t_gate", {"target": "t", "dry_run": True}),
        (["test", "fail", "STO_DB_BUSY"], "t_fail", {"code": "STO_DB_BUSY"}),
        (["test", "fail", "STO_DB_CORRUPT"], "t_fail", {"code": "STO_DB_CORRUPT"}),
        (["test", "work"], "t_work", {}),
        (["test", "echo", "hi", "--left", "l", "--notice"], "t_echo", None),
    ],
)
def test_output_and_exit_codes_part_a__PLG_906(
    data_home: Path, argv: list[str], tool: str, params: dict | None
) -> None:
    if params is None:
        params = {"text": "hi", "left": "l", "notice": True}
    run = run_main(["--json", *argv], data_home)
    engine: Engine = make_engine(data_home)
    outcome = engine.call(tool, params, cli_ctx())
    _is_error, wire = outcome_to_wire(outcome, Session())  # a fresh session, as the CLI has
    assert run.out == wire + "\n"
    assert run.out.count("\n") == 1
    body = json.loads(run.out)
    if outcome.ok:
        assert run.code == 0
    else:
        assert run.code in (1, 4)
        assert {"code", "message", "retryable", "hint"} <= set(body["error"])


LOWERED_NOFILE = 128


def test_entry_raises_the_open_file_limit_then_exits_with_main__STO_235(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`entry()` raises the soft limit for real before `main` runs, and exits with its code.

    Off Windows the test lowers the soft limit, lets `entry()` run with a `main` that records the
    limit it sees, and restores the old limit; on Windows the raise is a no-op (STO-235), so the
    test checks that `main` ran and its code was used. The raise itself is checked by
    `tests/storage/test_maintenance.py`."""
    from retrellysrag.cli import main as cli_main

    seen: list[int] = []
    monkeypatch.setattr(sys, "argv", ["retrellys"])
    # The process's logging set-up is not this test's subject and would outlive it (U7-F2).
    monkeypatch.setattr(cli_main, "setup_logging", lambda: None)
    if sys.platform == "win32":
        monkeypatch.setattr(cli_main, "main", lambda *a, **k: seen.append(0) or 7)
        with pytest.raises(SystemExit) as exit_info:
            cli_main.entry()
        assert exit_info.value.code == 7 and seen == [0]
        return

    import resource

    old = resource.getrlimit(resource.RLIMIT_NOFILE)
    hard = old[1]
    # Lower the soft limit below both what it is now and the hard limit, whatever this runner's
    # limits are, so the raise to the hard limit has something to do.
    finite = [limit - 1 for limit in (old[0], hard) if limit not in (resource.RLIM_INFINITY, -1)]
    lowered = min([LOWERED_NOFILE, *finite])
    assert lowered > 0
    monkeypatch.setattr(
        cli_main,
        "main",
        lambda *a, **k: seen.append(resource.getrlimit(resource.RLIMIT_NOFILE)[0]) or 7,
    )
    resource.setrlimit(resource.RLIMIT_NOFILE, (lowered, hard))
    try:
        with pytest.raises(SystemExit) as exit_info:
            cli_main.entry()
    finally:
        resource.setrlimit(resource.RLIMIT_NOFILE, old)
    assert exit_info.value.code == 7
    assert len(seen) == 1 and (seen[0] > lowered or seen[0] in (resource.RLIM_INFINITY, -1))
