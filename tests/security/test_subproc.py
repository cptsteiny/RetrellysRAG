"""The scrubbed child environment and the process-tree kill (SEC-090, M1 P2 plan Task 8)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import psutil
import pytest

from retrellysrag.security import subproc
from retrellysrag.security.subproc import kill_tree, scrubbed_env
from tests.support.procs import read_line, stop, wait_for

WINDOWS = sys.platform == "win32"
OFFLINE = {"HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1"}  # SEC-121's two flags
# Variables the test sets that SEC-090 removes: secrets, a provider variable and hub settings.
REMOVED = {
    "MY_API_KEY": "k",
    "GH_TOKEN": "t",
    "ANTHROPIC_API_KEY": "a",
    "OPENAI_BASE_URL": "http://localhost:1",
    "AWS_SECRET_ACCESS_KEY": "s",
    "DB_PASSWORD": "p",
    "HF_HUB_DISABLE_TELEMETRY": "1",
    "HF_TOKEN": "h",
}
WINDOWS_NAMES = {
    "SYSTEMROOT",
    "WINDIR",
    "COMSPEC",
    "PATHEXT",
    "PROCESSOR_ARCHITECTURE",
    "PROCESSOR_ARCHITEW6432",
}


def _allowed_shape(name: str, *, windows: bool) -> bool:
    """SEC-090's names, as the test reads the spec (not the module's own table)."""
    key = name.upper() if windows else name
    if key in {"PATH", "TMPDIR", "LANG", "LANGUAGE"} or key.startswith("LC_"):
        return True
    if windows and key in {"TEMP", "TMP", *WINDOWS_NAMES}:
        return True
    return key in OFFLINE


def test_scrubbed_env_keeps_only_allowed_names__SEC_090(monkeypatch: pytest.MonkeyPatch) -> None:
    for name, value in REMOVED.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("LC_SECRET_PHRASE", "x")  # a locale-shaped name holding a secret word
    monkeypatch.setenv("LANG", "C.UTF-8")
    monkeypatch.setenv("TMPDIR", "tmpdir-value")
    monkeypatch.delenv("HF_HUB_OFFLINE", raising=False)
    monkeypatch.delenv("TRANSFORMERS_OFFLINE", raising=False)

    env = scrubbed_env()

    assert not set(REMOVED) & set(env)
    assert "LC_SECRET_PHRASE" not in env  # the secret-word rule wins over the locale names
    assert env["LANG"] == "C.UTF-8" and env["TMPDIR"] == "tmpdir-value"
    assert any(name.upper() == "PATH" for name in env)
    for name, value in OFFLINE.items():  # set whether or not the server set them (SEC-121)
        assert env[name] == value
    assert all(_allowed_shape(name, windows=WINDOWS) for name in env), sorted(env)

    monkeypatch.setenv("HF_HUB_OFFLINE", "0")  # a server value never turns the child online
    assert scrubbed_env()["HF_HUB_OFFLINE"] == "1"


def test_scrubbed_env_follows_the_platform__SEC_090(monkeypatch: pytest.MonkeyPatch) -> None:
    """`scrubbed_env` applies this system's rules (U3-F3). On Windows it keeps `SYSTEMROOT`
    (always set there; sockets and hash randomisation need it) and `TEMP`; on POSIX the
    Windows names are not passed even when set, and names compare exactly."""
    if WINDOWS:
        monkeypatch.setenv("TEMP", "temp-value")
        env = {name.upper(): value for name, value in scrubbed_env().items()}
        assert env["SYSTEMROOT"] == os.environ["SYSTEMROOT"]
        assert env["TEMP"] == "temp-value"
    else:
        for name in ("SYSTEMROOT", "TEMP", "ComSpec", "lang"):
            monkeypatch.setenv(name, "x")
        env = scrubbed_env()
        assert not {"SYSTEMROOT", "TEMP", "ComSpec", "lang"} & set(env)


@pytest.mark.parametrize("windows", [False, True], ids=["posix", "windows"])
def test_scrub_rules_per_platform__SEC_090(windows: bool) -> None:
    """The platform rules of SEC-090, checked on every system through the module's rule
    function: Windows names compare without regard to case and add the interpreter's
    variables, each only when set; POSIX compares exactly."""
    source = {
        "Path": "p",
        "systemroot": "c:/windows",
        "Tmp": "t",
        "TEMP": "t2",
        "ComSpec": "cmd",
        "PATHEXT": ".EXE",
        "PROCESSOR_ARCHITECTURE": "AMD64",
        "My_Api_Key": "k",
        "gh_token": "t",
        "TMPDIR": "d",
        "LC_ALL": "C",
        "LC_CREDENTIAL_FILE": "c",
        "lc_all": "C",
        "OPENAI_BASE_URL": "u",
        "HOME": "h",
    }
    env = subproc.scrub(source, windows=windows)
    if windows:
        expected = {
            "Path",
            "systemroot",
            "Tmp",
            "TEMP",
            "ComSpec",
            "PATHEXT",
            "PROCESSOR_ARCHITECTURE",
            "TMPDIR",
            "LC_ALL",
            "lc_all",
        }
    else:
        expected = {"TMPDIR", "LC_ALL"}
    assert set(env) == expected | set(OFFLINE)
    assert "WINDIR" not in env  # only when set
    # A secret word wins over every listed name, in any case.
    assert subproc.scrub({"PATH_TOKEN": "x", "Path": "p"}, windows=True).keys() == {
        "Path",
        *OFFLINE,
    }


_CHILD = """
import subprocess, sys, time
grandchild = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
print(grandchild.pid, flush=True)
time.sleep(120)
"""


def _gone(pid: int) -> bool:
    try:
        return psutil.Process(pid).status() == psutil.STATUS_ZOMBIE
    except psutil.NoSuchProcess:
        return True


@pytest.mark.slow
def test_kill_tree_ends_child_and_grandchild__SEC_090(tmp_path: Path) -> None:
    proc = subprocess.Popen(
        [sys.executable, "-c", _CHILD],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        cwd=tmp_path,
    )
    tree: list[psutil.Process] = []
    try:
        grandchild = int(read_line(proc))
        # On Windows each interpreter of a venv is a launcher with the real one as its child,
        # so the tree is wider than two processes there; every member must end.
        tree = [psutil.Process(proc.pid), *psutil.Process(proc.pid).children(recursive=True)]
        pids = {p.pid for p in tree}
        assert grandchild in pids
        kill_tree(proc.pid)
        assert proc.poll() is not None or proc.wait(timeout=30) is not None
        wait_for(lambda: all(_gone(pid) for pid in pids), timeout=30, what="the tree ending")
    finally:
        for member in tree:
            try:
                member.kill()
            except psutil.Error:
                pass
        stop(proc)


@pytest.mark.slow
def test_kill_tree_of_a_missing_process_returns__SEC_090() -> None:
    proc = subprocess.Popen([sys.executable, "-c", "pass"])
    proc.wait(timeout=30)
    kill_tree(proc.pid)  # already reaped: nothing to do, no error


class _FakeProc:
    """A process whose `children()` starts one more child after its answer, unless it is
    suspended: a process that keeps starting children while the tree is being collected."""

    made: list[_FakeProc] = []

    def __init__(self, pid: int, *, spawns: bool) -> None:
        self.pid = pid
        self.spawns = spawns
        self.kids: list[_FakeProc] = []
        self.suspended = False
        self.killed = False
        _FakeProc.made.append(self)

    def suspend(self) -> None:
        self.suspended = True

    def children(self, recursive: bool = False) -> list[_FakeProc]:
        answer = list(self.kids)
        if recursive:
            answer = [d for kid in self.kids for d in (kid, *kid.children(recursive=True))]
        if self.spawns and not self.suspended:
            self.kids.append(_FakeProc(1000 + len(_FakeProc.made), spawns=False))
        return answer

    def kill(self) -> None:
        self.killed = True


def test_kill_tree_stops_a_parent_before_reading_its_children__SEC_090(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A child started between reading a parent's children and killing the parent escapes the
    kill; `kill_tree` suspends each parent before it reads its children."""
    monkeypatch.setattr(_FakeProc, "made", [])
    root = _FakeProc(1, spawns=True)
    root.kids.append(_FakeProc(2, spawns=True))
    monkeypatch.setattr(subproc.psutil, "Process", lambda pid: root)
    monkeypatch.setattr(subproc.psutil, "wait_procs", lambda procs, timeout: (procs, []))
    kill_tree(1)
    assert [p.pid for p in _FakeProc.made if not p.killed] == []


def test_kill_tree_does_not_swallow_an_unknown_error__SEC_090(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Denied(_FakeProc):
        def suspend(self) -> None:
            raise psutil.AccessDenied(self.pid)

    monkeypatch.setattr(_FakeProc, "made", [])
    root = Denied(1, spawns=False)
    monkeypatch.setattr(subproc.psutil, "Process", lambda pid: root)
    with pytest.raises(psutil.AccessDenied):
        kill_tree(1)
