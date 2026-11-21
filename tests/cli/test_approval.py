"""Approval at a terminal (M0 plan Task 25): PLG-313, PLG-905 part A, SEC-197, API-095.

The pseudo-terminal tests start ``tests.support.cli_entry`` under a pseudo-terminal
(``pty.fork`` on POSIX, ``winpty.PtyProcess`` on Windows) and bound every read with a timeout.
"""

from __future__ import annotations

import io
import os
import queue
import sqlite3
import sys
import threading
import time
from pathlib import Path

import pytest

from retrellysrag.cli.terminal import PROMPT, TerminalConfirmer, approval_screen
from tests.support.cli_entry import REPO_ROOT, run_cli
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
    run = run_cli(["test", "gate", "t1"], data_home)
    assert run.code == 3
    assert "OPS_APPROVAL_NEEDS_TERMINAL" in run.err
    assert "ap_" in run.err
    assert "retrellys approve ap_" in run.err
    assert "in a terminal" in run.err
    rows = _pending_rows(data_home)
    assert rows == [("t_gate", "cli", "pending")]
    assert not _done_file(data_home, "t1").exists()


def test_gated_at_pseudo_terminal_answer_y_runs__PLG_905(data_home: Path) -> None:
    child = PtyChild(["test", "gate", "t2"], data_home)
    seen = child.read_until("Approve? [y/N]")
    assert FIRST_LINE in seen
    child.send("y\r")
    assert child.finish() == 0, child.output
    assert _done_file(data_home, "t2").exists()
    assert _pending_rows(data_home) == []


def test_gated_at_pseudo_terminal_answer_n_declines__PLG_905(data_home: Path) -> None:
    child = PtyChild(["test", "gate", "t2n"], data_home)
    child.read_until("Approve? [y/N]")
    child.send("n\r")
    assert child.finish() == 3, child.output
    assert "OPS_CONSENT_DECLINED" in child.output
    assert not _done_file(data_home, "t2n").exists()
    assert _pending_rows(data_home) == []


def test_pseudo_terminal_empty_answer_declines__PLG_313(data_home: Path) -> None:
    child = PtyChild(["test", "gate", "t2e"], data_home)
    child.read_until("Approve? [y/N]")
    child.send("\r")  # an empty answer is not yes (the default is N)
    assert child.finish() == 3, child.output
    assert not _done_file(data_home, "t2e").exists()


def test_no_yes_flag_and_dry_run_asks_nothing__PLG_313(data_home: Path) -> None:
    for flag in ("--yes", "-y", "--force-approve"):
        refused = run_cli(["test", "gate", "t3", flag], data_home)
        assert refused.code == 2, flag
        assert not _done_file(data_home, "t3").exists()
    assert _pending_rows(data_home) == []

    dry = run_cli(["test", "gate", "t3", "--dry-run"], data_home)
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
    run = run_cli(["test", "gate", "t4"], data_home, env=env)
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


def test_available_needs_both_streams_to_be_terminals__PLG_313() -> None:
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
    # No controlling terminal is assumed: the confirmer falls back to its own streams.
    monkeypatch.setattr("retrellysrag.cli.terminal._open_device", lambda: None)
    stdin = _Stream(answer, tty=True)
    stdout = _Stream(tty=True)
    assert TerminalConfirmer(stdin, stdout).confirm("THE SCREEN") is expected
    assert "THE SCREEN" in stdout.getvalue()
    assert PROMPT in stdout.getvalue()
