"""Approval at a terminal (M0 plan Task 25): PLG-313, PLG-905 part A, SEC-197, API-095.

The pseudo-terminal tests start ``tests.support.cli_entry`` under a pseudo-terminal
(``pty.fork`` on POSIX, ``winpty.PtyProcess`` on Windows) and bound every read with a timeout.
"""

from __future__ import annotations

import io
import json
import os
import queue
import sqlite3
import sys
import threading
import time
from pathlib import Path

import pytest

from retrellysrag.cli.terminal import PROMPT, TerminalConfirmer, approval_screen
from tests.support.cli_entry import REPO_ROOT, run_main
from tests.support.fixture_tools import FIXTURE_CATALOG

FIRST_LINE = "RetrellysRAG asks for approval: t_gate"
READ_TIMEOUT = 60.0


def _pending_rows(data_home: Path) -> list[tuple[str, str, str]]:
    db = data_home / "registry.db"
    if not db.exists():
        return []
    con = sqlite3.connect(db)
    try:
        return con.execute("SELECT tool, requested_by, state FROM pending_approvals").fetchall()
    finally:
        con.close()


def _done_file(data_home: Path, target: str) -> Path:
    return data_home / "tmp" / f"{target}.done"


# --- a pseudo-terminal child --------------------------------------------------------------------


def _child_env(data_home: Path) -> dict[str, str]:
    env = {
        name: value
        for name, value in os.environ.items()
        if not name.startswith(("RETRELLYSRAG_", "CLAUDE_PLUGIN_OPTION_"))
    }
    env["PYTHONUTF8"] = "1"
    env["PYTHONPATH"] = os.pathsep.join(
        part for part in (str(REPO_ROOT), env.get("PYTHONPATH", "")) if part
    )
    env["RETRELLYSRAG_HOME"] = str(data_home)
    return env


class PtyChild:
    """The CLI running under a pseudo-terminal; every wait has a deadline."""

    def __init__(self, argv: list[str], data_home: Path) -> None:
        self._argv = [sys.executable, "-m", "tests.support.cli_entry", *argv]
        self._env = _child_env(data_home)
        self.output = ""
        if sys.platform == "win32":
            self._start_windows()
        else:
            self._start_posix()

    # POSIX
    def _start_posix(self) -> None:
        import pty

        self._chunks: queue.Queue[str | None] = queue.Queue()
        pid, fd = pty.fork()
        if pid == 0:  # child: the pseudo-terminal is its controlling terminal
            try:
                os.chdir(REPO_ROOT)
                os.execve(sys.executable, self._argv, self._env)
            finally:
                os._exit(127)
        self._pid, self._fd = pid, fd
        threading.Thread(target=self._pump_posix, daemon=True).start()

    def _pump_posix(self) -> None:
        while True:
            try:
                data = os.read(self._fd, 4096)
            except OSError:  # EIO once the child closed its side
                data = b""
            if not data:
                self._chunks.put(None)
                return
            self._chunks.put(data.decode("utf-8", "replace"))

    # Windows
    def _start_windows(self) -> None:
        from winpty import PtyProcess  # pywinpty, Windows only (dev group)

        self._chunks = queue.Queue()
        self._proc = PtyProcess.spawn(
            self._argv, cwd=str(REPO_ROOT), env=self._env, dimensions=(40, 200)
        )
        threading.Thread(target=self._pump_windows, daemon=True).start()

    def _pump_windows(self) -> None:
        while True:
            try:
                data = self._proc.read(4096)
            except EOFError:
                data = ""
            except OSError:
                data = ""
            if not data:
                self._chunks.put(None)
                return
            self._chunks.put(data)

    # shared
    def read_until(self, text: str, timeout: float = READ_TIMEOUT) -> str:
        deadline = time.monotonic() + timeout
        while text not in self.output:
            left = deadline - time.monotonic()
            if left <= 0:
                self.kill()
                pytest.fail(f"timed out waiting for {text!r}; saw {self.output!r}")
            try:
                chunk = self._chunks.get(timeout=left)
            except queue.Empty:
                continue
            if chunk is None:
                self._chunks.put(None)
                pytest.fail(f"child ended before {text!r}; saw {self.output!r}")
            self.output += chunk
        return self.output

    def send(self, text: str) -> None:
        if sys.platform == "win32":
            self._proc.write(text)
        else:
            os.write(self._fd, text.encode())

    def finish(self, timeout: float = READ_TIMEOUT) -> int:
        """Collect the rest of the output until end of stream, then the exit status."""
        deadline = time.monotonic() + timeout
        while True:
            left = deadline - time.monotonic()
            if left <= 0:
                self.kill()
                pytest.fail(f"child did not exit; saw {self.output!r}")
            try:
                chunk = self._chunks.get(timeout=left)
            except queue.Empty:
                continue
            if chunk is None:
                break
            self.output += chunk
        if sys.platform == "win32":
            while self._proc.isalive() and time.monotonic() < deadline:
                time.sleep(0.05)
            return int(self._proc.exitstatus if self._proc.exitstatus is not None else -1)
        _pid, status = os.waitpid(self._pid, 0)
        os.close(self._fd)
        return os.waitstatus_to_exitcode(status)

    def kill(self) -> None:
        try:
            if sys.platform == "win32":
                self._proc.terminate(force=True)
            else:
                os.kill(self._pid, 9)
                os.waitpid(self._pid, 0)
        except (OSError, ChildProcessError):
            pass


# --- PLG-905 part A and PLG-313 ------------------------------------------------------------------


def test_gated_without_terminal_records_pending__PLG_905(data_home: Path) -> None:
    run = run_main(["test", "gate", "t1"], data_home)  # standard input is not a terminal
    assert run.code == 3
    assert "OPS_APPROVAL_NEEDS_TERMINAL" in run.err
    assert "ap_" in run.err
    assert "retrellys approve ap_" in run.err
    assert "in a terminal" in run.err
    rows = _pending_rows(data_home)
    assert rows == [("t_gate", "cli", "pending")]
    assert not _done_file(data_home, "t1").exists()


@pytest.mark.serial
def test_gated_at_pseudo_terminal_answer_y_runs__PLG_905(data_home: Path) -> None:
    child = PtyChild(["test", "gate", "t2"], data_home)
    seen = child.read_until("Approve? [y/N]")
    assert FIRST_LINE in seen
    child.send("y\r")
    assert child.finish() == 0, child.output
    assert _done_file(data_home, "t2").exists()
    assert _pending_rows(data_home) == []


@pytest.mark.serial
def test_gated_at_pseudo_terminal_answer_n_declines__PLG_905(data_home: Path) -> None:
    child = PtyChild(["test", "gate", "t2n"], data_home)
    child.read_until("Approve? [y/N]")
    child.send("n\r")
    assert child.finish() == 3, child.output
    assert "OPS_CONSENT_DECLINED" in child.output
    assert not _done_file(data_home, "t2n").exists()
    assert _pending_rows(data_home) == []


def test_no_yes_flag_and_dry_run_asks_nothing__PLG_313(data_home: Path) -> None:
    for flag in ("--yes", "-y", "--force-approve"):
        refused = run_main(["test", "gate", "t3", flag], data_home)
        assert refused.code == 2, flag
        assert not _done_file(data_home, "t3").exists()
    assert _pending_rows(data_home) == []

    dry = run_main(["test", "gate", "t3", "--dry-run"], data_home)
    assert dry.code == 0, dry.err
    assert PROMPT.strip() not in dry.out + dry.err
    assert _pending_rows(data_home) == []
    assert not _done_file(data_home, "t3").exists()


def test_no_environment_variable_answers_yes__SEC_197(data_home: Path) -> None:
    env = {
        name: "1"
        for name in (
            "YES",
            "RETRELLYSRAG_YES",
            "RETRELLYSRAG_APPROVE",
            "RETRELLYS_ASSUME_YES",
            "CI",
        )
    }
    run = run_main(["test", "gate", "t4"], data_home, env=env)  # the process reads exactly `env`
    assert run.code == 3
    assert "OPS_APPROVAL_NEEDS_TERMINAL" in run.err
    assert not _done_file(data_home, "t4").exists()


def test_screen_first_line_has_the_api_form__API_095__PLG_313() -> None:
    tool = FIXTURE_CATALOG.get("t_gate")
    assert tool is not None
    screen = approval_screen(tool, {"target": "t5"})
    lines = screen.split("\n")
    assert lines[0] == FIRST_LINE
    assert lines[1] == "Write the marker for t5"
    named = approval_screen(tool, {"target": "t5"}, "docs")
    assert named.split("\n")[0] == f"{FIRST_LINE} on docs"


# --- TerminalConfirmer on fake streams -----------------------------------------------------------


class _Stream(io.StringIO):
    def __init__(self, text: str = "", *, tty: bool) -> None:
        super().__init__(text)
        self._tty = tty

    def isatty(self) -> bool:
        return self._tty


def test_available_needs_both_streams_to_be_terminals__PLG_313(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A terminal device opens, so the screen can be shown (SEC-194); the streams decide.
    monkeypatch.setattr("retrellysrag.cli.terminal._open_device", _Device().open)
    assert TerminalConfirmer(_Stream(tty=True), _Stream(tty=True)).available()
    assert not TerminalConfirmer(_Stream(tty=False), _Stream(tty=True)).available()
    assert not TerminalConfirmer(_Stream(tty=True), _Stream(tty=False)).available()
    assert not TerminalConfirmer(io.StringIO(), io.StringIO()).available()


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        ("y\n", True),
        ("Y\n", True),
        ("yes\n", True),
        ("YES\n", True),
        (" Yes \n", True),
        ("n\n", False),
        ("no\n", False),
        ("\n", False),
        ("", False),
        ("yep\n", False),
        ("ok\n", False),
        ("yes please\n", False),
    ],
)
def test_only_y_or_yes_approves__PLG_313(
    monkeypatch: pytest.MonkeyPatch, answer: str, expected: bool
) -> None:
    # No controlling terminal is assumed: the confirmer reads standard input and shows the
    # screen and the prompt on standard error, never on standard output (PLG-310).
    monkeypatch.setattr("retrellysrag.cli.terminal._open_device", lambda: None)
    stdin = _Stream(answer, tty=True)
    stdout = _Stream(tty=True)
    stderr = _Stream(tty=True)
    assert TerminalConfirmer(stdin, stdout, stderr).confirm("THE SCREEN") is expected
    assert "THE SCREEN" in stderr.getvalue()
    assert PROMPT in stderr.getvalue()
    assert stdout.getvalue() == ""


# --- Review fixes (M0 review R2-F1, R2-F8, R2-F9, R3-F10) -----------------------------------------


class _Device:
    """A fake terminal device: ``reader`` answers, ``writer`` collects what the person sees."""

    def __init__(self, answer: str = "y\n", *, raises: type[BaseException] | None = None) -> None:
        self.reader = _Stream(answer, tty=True)
        self.writer = _Stream(tty=True)
        self.writer.close = lambda: None  # type: ignore[method-assign]  # keep it readable
        self.reader.close = lambda: None  # type: ignore[method-assign]
        if raises is not None:

            def readline(*_args: object) -> str:
                raise raises()

            self.reader.readline = readline  # type: ignore[method-assign]

    def open(self) -> tuple[_Stream, _Stream]:
        return self.reader, self.writer


def _run_at_fake_terminal(
    monkeypatch: pytest.MonkeyPatch,
    argv: list[str],
    data_home: Path,
    device: _Device | None,
    stdin_text: str = "",
) -> tuple[int, str, str]:
    from retrellysrag.cli.main import main
    from tests.support.fixture_tools import FIXTURE_COMMANDS

    monkeypatch.setattr(
        "retrellysrag.cli.terminal._open_device", device.open if device else (lambda: None)
    )
    out, err = _Stream(tty=True), _Stream(tty=True)
    code = main(
        argv,
        catalog=FIXTURE_CATALOG,
        commands=FIXTURE_COMMANDS,
        env={"RETRELLYSRAG_HOME": str(data_home)},
        stdin=_Stream(stdin_text, tty=True),
        stdout=out,
        stderr=err,
    )
    return code, out.getvalue(), err.getvalue()


def test_json_at_terminal_writes_one_object__PLG_310__PLG_313(
    monkeypatch: pytest.MonkeyPatch, data_home: Path
) -> None:
    device = _Device("y\n")
    code, out, _err = _run_at_fake_terminal(
        monkeypatch, ["--json", "test", "gate", "t1"], data_home, device
    )
    assert code == 0
    assert json.loads(out) == {"target": "t1", "done": True, "notices": []}
    assert FIRST_LINE not in out and PROMPT not in out
    # The person who answers sees the screen, then the prompt, on the same device (SEC-194).
    seen = device.writer.getvalue()
    assert seen.index(FIRST_LINE) < seen.index("Write the marker for t1") < seen.index(PROMPT)


def test_screen_never_goes_to_standard_output__PLG_310__PLG_313(
    monkeypatch: pytest.MonkeyPatch, data_home: Path
) -> None:
    device = _Device("n\n")
    code, out, err = _run_at_fake_terminal(monkeypatch, ["test", "gate", "t1n"], data_home, device)
    assert code == 3 and "OPS_CONSENT_DECLINED" in err
    assert out == "" and FIRST_LINE in device.writer.getvalue()
    # No device opens: the answer is read from standard input, and the screen and the prompt go
    # to standard error, never to standard output.
    code, out, err = _run_at_fake_terminal(
        monkeypatch, ["--json", "test", "gate", "t1f"], data_home, None, "y\n"
    )
    assert code == 0
    assert json.loads(out) == {"target": "t1f", "done": True, "notices": []}
    assert err.index(FIRST_LINE) < err.index(PROMPT)


@pytest.mark.parametrize("interrupt", [KeyboardInterrupt, EOFError])
@pytest.mark.parametrize("with_device", [True, False], ids=["device", "streams"])
def test_interrupt_or_eof_at_prompt_declines__PLG_300__PLG_313(
    monkeypatch: pytest.MonkeyPatch,
    data_home: Path,
    interrupt: type[BaseException],
    with_device: bool,
) -> None:
    target = f"t9{interrupt.__name__}{with_device}"
    device = _Device(raises=interrupt)
    if not with_device:
        # The fallback reads standard input; make it raise as the device would.
        monkeypatch.setattr(_Stream, "readline", device.reader.readline, raising=False)
    code, out, err = _run_at_fake_terminal(
        monkeypatch, ["test", "gate", target], data_home, device if with_device else None
    )
    assert code == 3
    assert "error OPS_CONSENT_DECLINED:" in err and "Traceback" not in err + out
    assert not _done_file(data_home, target).exists()
    assert _pending_rows(data_home) == []


def test_interrupt_outside_the_prompt_prints_no_traceback__PLG_311(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from retrellysrag.cli import main as cli_main

    def interrupted(*_args: object, **_kwargs: object) -> int:
        raise KeyboardInterrupt

    monkeypatch.setattr(cli_main, "main", interrupted)
    # The process's logging set-up is not this test's subject and would outlive it (U7-F2).
    monkeypatch.setattr(cli_main, "setup_logging", lambda: None)
    with pytest.raises(SystemExit) as stop:
        cli_main.entry()
    assert stop.value.code == 130
    captured = capsys.readouterr()
    assert "Traceback" not in captured.out + captured.err


def test_null_device_is_not_a_terminal__PLG_313__SEC_197() -> None:
    # On Windows the C runtime may call NUL a terminal; it must not count as one (R2-F9).
    with (
        open(os.devnull, encoding="utf-8") as stdin,
        open(os.devnull, "w", encoding="utf-8") as out,
    ):
        assert TerminalConfirmer(stdin, out, out).available() is False


def test_windows_needs_a_console_handle__PLG_313__SEC_197(monkeypatch: pytest.MonkeyPatch) -> None:
    """On Windows a stream counts as a terminal only when `GetConsoleMode` succeeds on its handle
    (the C runtime's `isatty` is true for NUL). The Windows calls are replaced by a fake that
    answers as Windows does, so the real `_is_console` and `_is_tty` run on every platform: a
    console handle passes, NUL (a handle with no console mode) and a descriptor with no handle
    do not."""
    import ctypes
    import types

    from retrellysrag.cli import terminal

    console_handle, nul_handle = 100, 200
    handles = {0: console_handle, 1: nul_handle}

    def get_osfhandle(fd: int) -> int:
        if fd not in handles:
            raise OSError(9, "bad file descriptor")
        return handles[fd]

    def get_console_mode(handle: ctypes.c_void_p, mode: object) -> int:
        return 1 if handle.value == console_handle else 0

    monkeypatch.setitem(sys.modules, "msvcrt", types.SimpleNamespace(get_osfhandle=get_osfhandle))
    kernel32 = types.SimpleNamespace(GetConsoleMode=get_console_mode)
    monkeypatch.setattr(ctypes, "windll", types.SimpleNamespace(kernel32=kernel32), raising=False)
    monkeypatch.setattr(terminal, "_open_device", _Device().open)  # the screen can be shown
    monkeypatch.setattr(terminal, "_WINDOWS", True)

    class _FdStream(_Stream):
        def __init__(self, fd: int) -> None:
            super().__init__(tty=True)  # the C runtime calls every one of them a terminal
            self._fd = fd

        def fileno(self) -> int:
            return self._fd

    console, nul, orphan = _FdStream(0), _FdStream(1), _FdStream(2)
    assert terminal._is_console(0) is True
    assert terminal._is_console(1) is False  # NUL: no console mode
    assert terminal._is_console(2) is False  # no handle behind the descriptor
    assert TerminalConfirmer(console, console).available()
    assert not TerminalConfirmer(nul, console).available()
    assert not TerminalConfirmer(console, nul).available()
    assert not TerminalConfirmer(orphan, console).available()
    # A stream with no descriptor is trusted on its own answer.
    assert TerminalConfirmer(_Stream(tty=True), _Stream(tty=True)).available()


# --- Re-review fix (FIXAPI-F3) ------------------------------------------------------------------


def test_no_device_and_screen_not_on_answer_terminal_does_not_ask__SEC_194__PLG_313(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # No device opens, the answer would come from the terminal on standard input, but standard
    # error (where the screen would go) is a log file: the person would answer an unseen screen.
    monkeypatch.setattr("retrellysrag.cli.terminal._open_device", lambda: None)
    stdin, stdout, stderr = _Stream("y\n", tty=True), _Stream(tty=True), _Stream(tty=False)
    confirmer = TerminalConfirmer(stdin, stdout, stderr)
    assert confirmer.available() is False
    # Even if asked, it neither shows the screen nor reads an answer, and never approves.
    assert confirmer.confirm("THE SCREEN") is False
    assert stderr.getvalue() == "" and stdout.getvalue() == ""
    assert stdin.read() == "y\n"


def test_no_device_and_screen_not_on_answer_terminal_records_pending__SEC_194__PLG_313(
    monkeypatch: pytest.MonkeyPatch, data_home: Path
) -> None:
    from retrellysrag.cli.main import main
    from tests.support.fixture_tools import FIXTURE_COMMANDS

    monkeypatch.setattr("retrellysrag.cli.terminal._open_device", lambda: None)
    out, err = _Stream(tty=True), _Stream(tty=False)
    code = main(
        ["test", "gate", "t9"],
        catalog=FIXTURE_CATALOG,
        commands=FIXTURE_COMMANDS,
        env={"RETRELLYSRAG_HOME": str(data_home)},
        stdin=_Stream("y\n", tty=True),
        stdout=out,
        stderr=err,
    )
    assert code == 3
    assert "OPS_APPROVAL_NEEDS_TERMINAL" in err.getvalue()
    assert FIRST_LINE not in err.getvalue() + out.getvalue()
    assert PROMPT not in err.getvalue() + out.getvalue()
    assert _pending_rows(data_home) == [("t_gate", "cli", "pending")]
    assert not _done_file(data_home, "t9").exists()


@pytest.mark.serial
def test_no_device_and_screen_on_another_terminal_does_not_ask__SEC_194__PLG_313(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("retrellysrag.cli.terminal._open_device", lambda: None)
    if sys.platform == "win32":
        # Windows gives a process one console, so two console streams are the same terminal
        # and standard error can carry the screen; a stream that is not a console cannot
        # (the NUL case is test_null_device_is_not_a_terminal__PLG_313__SEC_197 above).
        stderr = _Stream(tty=True)
        assert TerminalConfirmer(_Stream(tty=True), _Stream(tty=True), stderr).available()
        assert not TerminalConfirmer(
            _Stream(tty=True), _Stream(tty=True), _Stream(tty=False)
        ).available()
        return
    # POSIX: standard input and standard error are both terminals, but different ones.
    fds = [*os.openpty(), *os.openpty()]
    try:
        with (
            open(fds[1], encoding="utf-8", closefd=False) as stdin,
            open(fds[1], "w", encoding="utf-8", closefd=False) as stdout,
            open(fds[3], "w", encoding="utf-8", closefd=False) as other,
            open(fds[1], "w", encoding="utf-8", closefd=False) as same,
        ):
            assert TerminalConfirmer(stdin, stdout, other).available() is False
            assert TerminalConfirmer(stdin, stdout, same).available() is True
    finally:
        for fd in fds:
            os.close(fd)


def test_device_shows_screen_whatever_standard_error_is__SEC_194__PLG_313(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # With a terminal device, screen, prompt and answer share it: standard error does not count.
    device = _Device("y\n")
    monkeypatch.setattr("retrellysrag.cli.terminal._open_device", device.open)
    stderr = _Stream(tty=False)
    confirmer = TerminalConfirmer(_Stream(tty=True), _Stream(tty=True), stderr)
    assert confirmer.available() is True
    assert confirmer.confirm("THE SCREEN") is True
    assert "THE SCREEN" in device.writer.getvalue() and stderr.getvalue() == ""


@pytest.mark.parametrize("flag", ["--dry-run", "--estimate-only", "--inspect-only"])
def test_dry_flags_ask_nothing_at_a_terminal__PLG_313__API_097(
    monkeypatch: pytest.MonkeyPatch, data_home: Path, flag: str
) -> None:
    """At a terminal that would answer `y`, a dry flag shows no screen and no prompt, writes no
    marker and records nothing. The flags are handled by the engine, not by the terminal, so
    three runs on a fake terminal cover them; the real pseudo-terminal run is the next test."""
    target = "t3" + flag.strip("-").replace("-", "")
    device = _Device("y\n")
    code, out, err = _run_at_fake_terminal(
        monkeypatch, ["test", "gate", target, flag], data_home, device
    )
    assert code == 0, err
    assert device.writer.getvalue() == "" and device.reader.tell() == 0  # nothing shown or read
    assert "Approve?" not in out + err and FIRST_LINE not in out + err
    assert '"done": false' in out
    assert _pending_rows(data_home) == []
    assert not _done_file(data_home, target).exists()


@pytest.mark.serial
def test_dry_run_asks_nothing_at_a_pseudo_terminal__PLG_313__API_097(data_home: Path) -> None:
    child = PtyChild(["test", "gate", "t3real", "--dry-run"], data_home)
    assert child.finish() == 0, child.output
    assert "Approve?" not in child.output and FIRST_LINE not in child.output
    assert '"done": false' in child.output
    assert _pending_rows(data_home) == []
    assert not _done_file(data_home, "t3real").exists()
