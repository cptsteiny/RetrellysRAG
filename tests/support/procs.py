"""Start child Python processes for multi-process tests (M0 plan Task 7).

A child is a module of `tests.support`, run as `python -m tests.support.<module>` with the
repository root on `PYTHONPATH`. Children talk to the test through single lines on standard
output and by standard input being closed.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

import psutil

REPO_ROOT = Path(__file__).resolve().parents[2]


def wait_for(
    predicate: Callable[[], bool], *, timeout: float, what: str, interval: float = 0.1
) -> None:
    """Poll `predicate` every `interval` seconds until it is true (M1 P1 plan Task 7).

    Raises `AssertionError` naming `what` when `timeout` seconds pass first. Tests that race
    processes or threads use this, with a generous timeout, in place of a bare sleep.
    """
    deadline = time.monotonic() + timeout
    while not predicate():
        if time.monotonic() >= deadline:
            raise AssertionError(f"timed out after {timeout} s waiting for {what}")
        time.sleep(interval)


def run_py(
    code_module: str, *args: str, env: dict[str, str] | None = None
) -> subprocess.Popen[str]:
    """Start `sys.executable -m tests.support.<code_module> <args>` and return the process.

    Standard input and output are text pipes (UTF-8) so the test can exchange lines.
    """
    child_env = dict(os.environ)
    child_env["PYTHONUTF8"] = "1"
    child_env["PYTHONPATH"] = os.pathsep.join(
        part for part in (str(REPO_ROOT), child_env.get("PYTHONPATH", "")) if part
    )
    if env:
        child_env.update(env)
    return subprocess.Popen(
        [sys.executable, "-m", f"tests.support.{code_module}", *args],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        env=child_env,
        cwd=str(REPO_ROOT),
    )


def _process_tree(pid: int) -> list[psutil.Process]:
    root = psutil.Process(pid)
    return [root, *root.children(recursive=True)]


def suspend_tree(pid: int) -> None:
    """Suspend a child and every process under it.

    On Windows `sys.executable` of a uv virtual environment is a launcher that runs the real
    interpreter as its own child, so suspending only the launcher's pid leaves the code running.
    """
    for process in _process_tree(pid):
        process.suspend()


def resume_tree(pid: int) -> None:
    """Resume a child and every process under it (the inverse of `suspend_tree`)."""
    for process in reversed(_process_tree(pid)):
        process.resume()


def read_line(proc: subprocess.Popen[str]) -> str:
    """Read one line from the child's standard output; fail with its error text if it ended."""
    assert proc.stdout is not None
    line = proc.stdout.readline().strip()
    if not line:
        proc.wait(timeout=30)
        stderr = proc.stderr.read() if proc.stderr else ""
        raise AssertionError(f"child ended without a line (exit {proc.returncode}): {stderr}")
    return line


def send_line(proc: subprocess.Popen[str], text: str = "go") -> None:
    """Write one line to the child's standard input."""
    assert proc.stdin is not None
    proc.stdin.write(text + "\n")
    proc.stdin.flush()


def close_stdin(proc: subprocess.Popen[str]) -> None:
    """Close the child's standard input, which a waiting child reads as 'finish'."""
    assert proc.stdin is not None
    proc.stdin.close()


def finish(proc: subprocess.Popen[str], timeout: float = 60) -> tuple[str, str]:
    """Wait for the child, require exit code 0, and return the rest of its output."""
    if proc.stdin is not None and not proc.stdin.closed:
        proc.stdin.close()
    out = proc.stdout.read() if proc.stdout else ""
    err = proc.stderr.read() if proc.stderr else ""
    code = proc.wait(timeout=timeout)
    assert code == 0, f"child exited {code}: {err}"
    return out, err


def stop(*procs: subprocess.Popen[str]) -> None:
    """Kill and reap children that are still running, and close their pipes."""
    for proc in procs:
        if proc.poll() is None:
            # Kill the processes under it too and wait for each: on Windows the real interpreter
            # is a child of the venv launcher, and it may still hold files and locks after the
            # launcher has gone.
            try:
                descendants = psutil.Process(proc.pid).children(recursive=True)
            except psutil.Error:
                descendants = []
            proc.kill()
            for child in descendants:
                try:
                    child.kill()
                except psutil.Error:
                    pass
            psutil.wait_procs(descendants, timeout=30)
        try:
            proc.wait(timeout=30)
        finally:
            for pipe in (proc.stdin, proc.stdout, proc.stderr):
                if pipe is not None:
                    pipe.close()
