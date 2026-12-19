"""The parser process pool (spec 03 ING-103; spec 15 SEC-090; M1 P2 plan Task 16, choice 4).

The test parsers live in `tests/support/parse_fakes.py`; a pool given that file through
`_test_parser_files` starts its children from it, so each fake runs in a real parse child under
the production loop (`parse_child.serve`). Every test that starts a child is `slow`. Children are
stopped tree and all: a pool's in the `make_pool` fixture's teardown, the processes a fake starts
in a `finally`, a child Python with `procs.stop`.

On POSIX a parse child leads its own process group and every way it ends itself kills that group,
itself included, so its status is then `-SIGKILL` (`_ended_by_itself`); only the kernel's alarm
(`-SIGALRM`) ends the child alone.
"""

from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
import tracemalloc
import types
import zipfile
from collections.abc import Callable, Iterator
from pathlib import Path

import psutil
import pytest

from retrellysrag.ingest import parse_child, parse_pool
from retrellysrag.ingest.blocks import ParseResult
from retrellysrag.ingest.formats import ParseOptions
from retrellysrag.ingest.parse_pool import (
    InlineParseRunner,
    ParsePool,
    resolve_workers,
)
from retrellysrag.ingest.parsers.text import TextParser
from retrellysrag.model.errors import RagError
from retrellysrag.security.subproc import kill_tree, scrubbed_env
from tests.support import parse_fakes, procs
from tests.support.timing import (
    PARSE_ALARM_TEST_S,
    PARSE_DEADLINE_SLACK_S,
    PARSE_DECODE_OVERLAP_S,
    PARSE_GENEROUS_TIMEOUT_S,
    PARSE_PARENT_GONE_S,
    PARSE_READER_LINGER_S,
    PARSE_READER_WAIT_TEST_S,
    PARSE_START_TEST_S,
    PARSE_TIMEOUT_TEST_S,
    PARSE_WATCHDOG_TEST_S,
    PROCESS_GONE_S,
)

WINDOWS = sys.platform == "win32"
WINDOWS_TICK_S = 0.016  # a lower bound in seconds allows one Windows timer tick
MIB = 1024 * 1024
FAKES_FILE = parse_fakes.THIS_FILE
PLAIN_TEXT = "first paragraph\n\nsecond paragraph\n"
# Names the system itself puts in every process it starts, whatever environment it is given:
# macOS's CoreFoundation sets `__CF_USER_TEXT_ENCODING`.
PLATFORM_ADDED = frozenset({"__CF_USER_TEXT_ENCODING"})
SRC = (
    Path(parse_child.__file__).resolve().parents[2]
)  # the tree under test (a scratch worktree's too)
HANG_S = 3600  # a test child's hang: far beyond any test


# --- helpers ------------------------------------------------------------------------------------


@pytest.fixture
def make_pool(tmp_path: Path) -> Iterator[Callable[..., ParsePool]]:
    """Pools with the test parsers and a generous timeout; every one is closed at teardown."""
    pools: list[ParsePool] = []

    def make(**kwargs: object) -> ParsePool:
        kwargs.setdefault("workers", 1)
        kwargs.setdefault("timeout_s", PARSE_GENEROUS_TIMEOUT_S)
        kwargs.setdefault("work_dir", tmp_path / "work")
        kwargs.setdefault("_test_parser_files", [FAKES_FILE])
        pool = ParsePool(**kwargs)  # type: ignore[arg-type]
        pools.append(pool)
        return pool

    yield make
    for pool in pools:
        pool.close()


@pytest.fixture
def plain(tmp_path: Path) -> Path:
    path = tmp_path / "plain.txt"
    path.write_text(PLAIN_TEXT, encoding="utf-8")
    return path


def _gone(pid: int) -> bool:
    """A process that has left the process table, or a zombie waiting for its reaper."""
    try:
        return psutil.Process(pid).status() == psutil.STATUS_ZOMBIE
    except psutil.NoSuchProcess:
        return True


def _kill_left(pids: list[int]) -> None:
    """Clean-up: kill every process of `pids` that is still running."""
    for pid in pids:
        if not _gone(pid):
            try:
                kill_tree(pid)
            except psutil.Error:
                pass


def _wait_gone(pids: list[int], *, timeout: float, what: str) -> None:
    procs.wait_for(lambda: all(_gone(p) for p in pids), timeout=timeout, what=what)


def _marker(folder: Path, name: str) -> dict[str, object]:
    procs.wait_for(lambda: any(folder.glob(f"{name}-*.json")), timeout=60, what=f"{name} marker")
    return json.loads(next(folder.glob(f"{name}-*.json")).read_text(encoding="utf-8"))  # type: ignore[no-any-return]


def _parse_error(pool: ParsePool, format_id: str, path: Path, options: ParseOptions) -> RagError:
    with pytest.raises(RagError) as info:
        pool.parse(format_id, path, options)
    return info.value


def _assert_plain(result: ParseResult) -> None:
    """The plain-text parse of `PLAIN_TEXT`: the real parser's answer, not a stale frame."""
    assert result == TextParser().parse(PLAIN_TEXT.encode(), ParseOptions())


def _markers(tmp_path: Path, **settings: object) -> ParseOptions:
    folder = tmp_path / "markers"
    folder.mkdir(exist_ok=True)
    return ParseOptions(settings={"test.marker_dir": str(folder), **settings})


def _ended_by_itself(code: int) -> int:
    """The status of a parse child that ended itself with `code`: on POSIX, as its group's
    leader, it kills the group, itself included."""
    return code if WINDOWS else -signal.SIGKILL


def _in_thread(call: Callable[[], object]) -> tuple[threading.Thread, dict[str, object]]:
    """Run `call` in a thread; the dict gets `value`, `error` (a `RagError`) or `other`, and
    `end` (the monotonic time it returned)."""
    outcome: dict[str, object] = {}

    def run() -> None:
        try:
            outcome["value"] = call()
        except RagError as error:
            outcome["error"] = error
        except BaseException as error:  # noqa: BLE001 - reported by the test
            outcome["other"] = error
        outcome["end"] = time.monotonic()

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    return thread, outcome


def _thread_class(monkeypatch: pytest.MonkeyPatch, cls: type[threading.Thread]) -> None:
    """Make the pool build its threads from `cls`, a `threading.Thread` subclass."""
    spied = types.SimpleNamespace(**{n: getattr(threading, n) for n in dir(threading)})
    spied.Thread = cls
    monkeypatch.setattr(parse_pool, "threading", spied)


class _PipeWatch:
    """White-box spies on the pool's pipe rule (module docstring of `parse_pool`; U12-R1): the
    children the pool starts, the descriptor each reader thread is inside (`_read_answer`), and
    each close of a child's pipes (`_close_pipes`) with what was using the child at that moment:
    a reader inside its stdout, or a parse inside `_request`. While `hold` is set, an answer
    reader that has finished its read stays inside its pipe until `let_go` is set, as a reader
    that has not yet noticed its stop flag would (`held` is set when that starts). With
    `linger_s`, an answer reader stays that long after its read, as a slow one would."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.lock = threading.Lock()
        self.started: list[int] = []  # each child's pid
        self.inside: dict[int, int] = {}  # descriptor: the readers inside it now
        self.readers: list[tuple[threading.Thread, int]] = []  # each reader and its descriptor
        self.parsing: set[int] = set()  # id() of each child a `_request` call is using
        self.closes: list[dict[str, object]] = []
        self.hold = threading.Event()
        self.held = threading.Event()
        self.let_go = threading.Event()
        self.linger_s = 0.0
        real_read, real_close = parse_pool._read_answer, parse_pool._close_pipes
        real_request, real_spawn = ParsePool._request, ParsePool._spawn

        def read(reader: object, limit: int, box: object) -> None:
            fd = reader._fd  # type: ignore[attr-defined]
            with self.lock:
                self.inside[fd] = self.inside.get(fd, 0) + 1
                self.readers.append((threading.current_thread(), fd))
            try:
                real_read(reader, limit, box)  # type: ignore[arg-type]
                if self.linger_s and threading.current_thread().name == "parse-answer":
                    time.sleep(self.linger_s)  # a reader slow to leave, not an assertion
                if self.hold.is_set() and threading.current_thread().name == "parse-answer":
                    self.held.set()
                    self.let_go.wait(60)
            finally:
                with self.lock:
                    self.inside[fd] -= 1

        def close(child: object) -> None:
            stdout = child.proc.stdout  # type: ignore[attr-defined]
            with self.lock:
                fd = -1 if stdout.closed else stdout.fileno()
                self.closes.append(
                    {
                        "pid": child.proc.pid,  # type: ignore[attr-defined]
                        "already_closed": stdout.closed,
                        "reader_inside": self.inside.get(fd, 0) > 0,
                        "parse_inside": id(child) in self.parsing,
                    }
                )
            real_close(child)  # type: ignore[arg-type]

        def request(pool: ParsePool, *args: object) -> object:
            child = next(a for a in args if isinstance(a, parse_pool._Child))
            with self.lock:
                self.parsing.add(id(child))
            try:
                return real_request(pool, *args)  # type: ignore[arg-type]
            finally:
                with self.lock:
                    self.parsing.discard(id(child))

        def spawn(pool: ParsePool) -> object:
            child = real_spawn(pool)
            with self.lock:
                self.started.append(child.proc.pid)
            return child

        monkeypatch.setattr(parse_pool, "_read_answer", read)
        monkeypatch.setattr(parse_pool, "_close_pipes", close)
        monkeypatch.setattr(ParsePool, "_request", request)
        monkeypatch.setattr(ParsePool, "_spawn", spawn)

    def readers_alive(self) -> list[str]:
        return [thread.name for thread, _ in self.readers if thread.is_alive()]

    def check_retired(self, pids: list[int]) -> None:
        """Each child of `pids` had its pipes closed exactly once, with no reader inside them and
        no parse using it, and no reader thread is left."""
        for pid in pids:
            mine = [close for close in self.closes if close["pid"] == pid]
            assert len(mine) == 1, f"child {pid}: its pipes were closed {len(mine)} times"
            assert mine[0] == {
                "pid": pid,
                "already_closed": False,
                "reader_inside": False,
                "parse_inside": False,
            }, "the pipes were closed while a reader or a parse was using them"
        assert self.readers_alive() == []


# --- SEC-090: the scrubbed environment ----------------------------------------------------------


@pytest.mark.slow
def test_child_gets_scrubbed_environment__ING_103__SEC_090(
    make_pool: Callable[..., ParsePool], plain: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    planted = {
        "RETRELLYSRAG_TEST_API_TOKEN": "planted",
        "SOME_PROVIDER_SECRET": "planted",
        "PYTHONPATH": str(plain.parent),
        "RETRELLYSRAG_PLANTED_SETTING": "planted",
    }
    for name, value in planted.items():
        monkeypatch.setenv(name, value)
    removed = set(os.environ) - set(scrubbed_env())  # every name SEC-090 keeps from a child
    assert set(planted) <= removed

    env = make_pool().parse("test:env", plain, ParseOptions()).properties["env"]
    assert isinstance(env, dict)

    def fold(names: object) -> set[str]:
        return {str(n).upper() for n in names} if WINDOWS else {str(n) for n in names}  # type: ignore[attr-defined]

    assert fold(env) & fold(removed) - PLATFORM_ADDED == set()
    assert env["HF_HUB_OFFLINE"] == "1" and env["TRANSFORMERS_OFFLINE"] == "1"  # SEC-121
    assert "PATH" in fold(env)


# --- ING-103: timeout, crash, malformed answers -------------------------------------------------


def _spy_answer_waits(monkeypatch: pytest.MonkeyPatch) -> tuple[list[float], list[float]]:
    """Spies for the timeout's bound: the times the pool sends a request, and for each answer
    reader's first `join`, the time it would give up (`now + timeout`; infinite for no timeout).
    The deadline is measured from the request (ING-103's per-file limit), so this is the wait the
    pool grants, whatever the runner's load does to the waking up."""
    sent: list[float] = []
    gives_up: list[float] = []
    write = parse_child.write_frame

    def spy_write(stream: object, body: bytes) -> None:
        sent.append(time.monotonic())
        write(stream, body)  # type: ignore[arg-type]

    class Thread(threading.Thread):
        joined = False

        def join(self, timeout: float | None = None) -> None:
            if self.name == "parse-answer" and not self.joined:
                self.joined = True
                gives_up.append(time.monotonic() + (float("inf") if timeout is None else timeout))
            super().join(timeout)

    spied = types.SimpleNamespace(**{n: getattr(threading, n) for n in dir(threading)})
    spied.Thread = Thread
    monkeypatch.setattr(parse_pool, "threading", spied)
    monkeypatch.setattr(parse_pool.parse_child, "write_frame", spy_write)
    return sent, gives_up


@pytest.mark.slow
def test_timeout_fails_document_and_kills_tree__ING_103(
    make_pool: Callable[..., ParsePool],
    plain: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pool = make_pool(timeout_s=PARSE_TIMEOUT_TEST_S)
    options = _markers(tmp_path, **{"test.grandchild": True})
    sent, gives_up = _spy_answer_waits(monkeypatch)
    tree: list[int] = []
    try:
        start = time.monotonic()
        error = _parse_error(pool, "test:sleep", plain, options)
        elapsed = time.monotonic() - start
        assert (error.code, error.detail.get("cause")) == ("ING_PARSE_TIMEOUT", "timeout")
        assert elapsed >= PARSE_TIMEOUT_TEST_S - WINDOWS_TICK_S
        # The pool waits `timeout_s` from the request, not more (U12-F5): twice the limit fails.
        assert len(sent) == 1 and len(gives_up) == 1
        assert gives_up[0] <= sent[0] + PARSE_TIMEOUT_TEST_S + PARSE_DEADLINE_SLACK_S
        found = list((tmp_path / "markers").glob("sleep-*.json"))
        assert found, "the fake had not started its process before the timeout (a slow runner)"
        tree = json.loads(found[0].read_text(encoding="utf-8"))["tree"]
        assert len(tree) >= 2  # the child and the process it started
        _wait_gone(tree, timeout=PROCESS_GONE_S, what="the timed-out child's tree")
        assert pool._child_pids() == []
        _assert_plain(pool.parse("text", plain, ParseOptions()))  # the next request parses
    finally:
        _kill_left(tree)


CRASHES = [
    ("test:exit", "child_exited"),  # os._exit(3)
    ("test:memory_error", "exception"),
    ("test:not_json", "malformed_answer"),
    ("test:wrong_shape", "malformed_answer"),
    ("test:foreign_code", "malformed_answer"),  # an error code a parse child may not send
    ("test:deep", "malformed_answer"),  # nesting past the decoder's recursion limit
    ("test:bad_name", "malformed_answer"),  # an exception "name" that is free text
    ("test:foreign_cause", "malformed_answer"),  # a cause that is not on the list (U16-F9)
    ("test:system_exit", "child_exited"),  # what no parse catches ends the child at once
    ("test:overflow", "malformed_answer"),  # a float field past the float range (U12-F6)
]


@pytest.mark.slow
def test_crash_and_malformed_answer_fail_only_that_document__ING_103(
    make_pool: Callable[..., ParsePool], plain: Path
) -> None:
    pool = make_pool()
    _assert_plain(pool.parse("text", plain, ParseOptions()))
    for format_id, cause in CRASHES:
        before = pool._child_pids()
        error = _parse_error(pool, format_id, plain, ParseOptions())
        assert (error.code, error.detail.get("cause")) == ("ING_PARSE_FAILED", cause), format_id
        assert error.detail.get("format_id") == format_id
        _wait_gone(before, timeout=PROCESS_GONE_S, what=f"the child after {format_id}")
        _assert_plain(pool.parse("text", plain, ParseOptions()))  # the pool goes on
        after = pool._child_pids()
        assert after and set(after).isdisjoint(before), format_id  # the child was replaced
    # A code the child may send passes through: a format with no parser.
    assert _parse_error(pool, "test:no_such", plain, ParseOptions()).code == (
        "ING_UNSUPPORTED_FORMAT"
    )


@pytest.mark.slow
def test_parser_output_cannot_reach_the_protocol__ING_103(
    make_pool: Callable[..., ParsePool], plain: Path
) -> None:
    """A parser that prints, writes to file descriptor 1 or reads stdin neither corrupts an
    answer nor takes a request: the protocol has its own copies of the streams."""
    pool = make_pool()
    result = pool.parse("test:noisy", plain, ParseOptions())
    assert result.properties == {"read": ""}
    _assert_plain(pool.parse("text", plain, ParseOptions()))


@pytest.mark.slow
def test_answer_size_bound__ING_103(
    make_pool: Callable[..., ParsePool],
    plain: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An answer is at most 64 MiB, whatever the input's size (plan choice 4, CH-101): the child
    stops encoding one past the bound (U17-R1); a larger frame is refused at its header, before
    any body is read or decoded, and one within the bound is held once while it is read."""
    decoded: list[int] = []
    read_peaks: list[int] = []  # the memory traced when decoding starts: the read's peak
    real = parse_pool._decode_answer

    def spy(body: bytes) -> object:
        decoded.append(len(body))
        if tracemalloc.is_tracing():
            read_peaks.append(tracemalloc.get_traced_memory()[1])
        return real(body)

    monkeypatch.setattr(parse_pool, "_decode_answer", spy)
    pool = make_pool()

    # A real answer over 64 MiB for a small input is refused by the child before it is built
    # (U17-R1): the pool decodes only the child's short failure answer.
    big = ParseOptions(settings={"test.size": 64 * MIB})
    error = _parse_error(pool, "test:big", plain, big)
    assert (error.code, error.detail.get("cause")) == ("ING_PARSE_FAILED", "answer_too_large")
    assert len(decoded) == 1 and decoded[0] < 1024
    decoded.clear()
    # A header one byte over the bound is refused at the header: the child sends no body and
    # hangs, so a pool that read on would wait for its timeout.
    claim = {"test.claim_bytes": 64 * MIB + 1}
    error = _parse_error(pool, "test:claim", plain, ParseOptions(settings=claim))
    assert (error.code, error.detail.get("cause")) == ("ING_PARSE_FAILED", "answer_too_large")
    assert decoded == []
    # The bound does not grow with the input (U12-F4): a 20 MiB input still allows 64 MiB.
    large = tmp_path / "large.txt"
    large.write_bytes(b"a" * (20 * MIB))
    error = _parse_error(pool, "test:claim", large, ParseOptions(settings=claim))
    assert (error.code, error.detail.get("cause")) == ("ING_PARSE_FAILED", "answer_too_large")
    assert decoded == []
    # Exactly 64 MiB is read and decoded, and the parent holds the body once while it reads it.
    within = {"test.claim_bytes": 64 * MIB, "test.claim_body": True}
    tracemalloc.start()
    try:
        error = _parse_error(pool, "test:claim", plain, ParseOptions(settings=within))
    finally:
        tracemalloc.stop()
    assert (error.code, error.detail.get("cause")) == ("ING_PARSE_FAILED", "malformed_answer")
    assert decoded == [64 * MIB] and len(read_peaks) == 1
    peak = read_peaks[0]
    assert peak < 64 * MIB * 5 // 4, f"{peak / MIB:.0f} MiB held to read a 64 MiB answer"
    assert parse_pool.ANSWER_LIMIT_BYTES == 64 * MIB
    _assert_plain(pool.parse("text", plain, ParseOptions()))


@pytest.mark.slow
def test_answers_are_decoded_one_at_a_time__ING_103(
    make_pool: Callable[..., ParsePool],
    plain: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Decoding takes about 25 times an answer's size, so the pool decodes one answer at a time
    (plan choice 4, CH-101; U12-F4): two answers that arrive together are never decoded at once.
    The first decode waits, inside the decoder, until the second answer has reached
    `_decode_answer`, then gives it `PARSE_DECODE_OVERLAP_S` to start decoding too."""
    arrived: list[int] = []
    inside = [0]
    most = [0]
    guard = threading.Lock()
    real_decode = parse_pool._decode_answer
    real_loads = json.loads

    def spy_decode(body: bytes) -> object:
        with guard:
            arrived.append(threading.get_ident())
        return real_decode(body)

    def spy_loads(body: object, *args: object, **kwargs: object) -> object:
        if not (isinstance(body, bytes | bytearray) and b'"ok"' in body[:16]):
            return real_loads(body, *args, **kwargs)  # type: ignore[arg-type]
        with guard:
            inside[0] += 1
            most[0] = max(most[0], inside[0])
        try:
            procs.wait_for(lambda: len(arrived) >= 2, timeout=60, what="the second answer")
            deadline = time.monotonic() + PARSE_DECODE_OVERLAP_S
            while inside[0] < 2 and time.monotonic() < deadline:
                time.sleep(0.01)
            return real_loads(body, *args, **kwargs)  # type: ignore[arg-type]
        finally:
            with guard:
                inside[0] -= 1

    spied_json = types.SimpleNamespace(**{n: getattr(json, n) for n in dir(json)})
    spied_json.loads = spy_loads
    monkeypatch.setattr(parse_pool, "_decode_answer", spy_decode)
    monkeypatch.setattr(parse_pool, "json", spied_json)
    pool = make_pool(workers=2)
    runs = [_in_thread(lambda: pool.parse("text", plain, ParseOptions())) for _ in range(2)]
    for thread, _ in runs:
        thread.join(PARSE_GENEROUS_TIMEOUT_S)
    for thread, outcome in runs:
        assert not thread.is_alive()
        _assert_plain(outcome["value"])  # type: ignore[arg-type]
    assert len(arrived) == 2 and len(set(arrived)) == 2
    assert most[0] == 1, "two answers were decoded at once"


@pytest.mark.slow
def test_child_memory_limit__ING_103(make_pool: Callable[..., ParsePool], plain: Path) -> None:
    limit = 1024 * MIB
    pool = make_pool(memory_limit_bytes=limit)
    alloc = ParseOptions(settings={"test.alloc_bytes": limit + limit // 2})
    probe = pool.parse("test:probe", plain, ParseOptions()).properties
    if sys.platform == "darwin":
        # The stated gap (plan choice 4): macOS enforces no limit, so none is set.
        assert probe["rlimit_as"] is None
        try:
            result = pool.parse("test:alloc", plain, alloc)
        except RagError as error:  # a machine short of memory may still fail it
            assert error.code == "ING_PARSE_FAILED"
        else:
            assert result.properties["allocated"] == limit + limit // 2
    else:
        if sys.platform.startswith("linux"):
            assert probe["rlimit_as"] == limit
        error = _parse_error(pool, "test:alloc", plain, alloc)
        assert error.code == "ING_PARSE_FAILED"
    _assert_plain(pool.parse("text", plain, ParseOptions()))  # the pool goes on


# --- spawning and replacing children ------------------------------------------------------------


@pytest.mark.slow
def test_spawn_failure_is_reported_apart__ING_103(
    make_pool: Callable[..., ParsePool],
    plain: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A child that cannot start is `ING_PARSE_FAILED` with the cause `spawn_failed`, which the
    job retries (plan, "Error boundaries"); the pool starts a child at the next request."""
    work = tmp_path / "work"
    pool = make_pool(work_dir=work, _test_parser_files=())
    with monkeypatch.context() as patch:
        patch.setattr(parse_pool, "_interpreter", lambda: str(tmp_path / "no-such-python"))
        error = _parse_error(pool, "text", plain, ParseOptions())
    assert (error.code, error.detail.get("cause")) == ("ING_PARSE_FAILED", "spawn_failed")
    assert list(work.iterdir()) == []  # its private directory is removed
    _assert_plain(pool.parse("text", plain, ParseOptions()))
    # A child that ends before it reports ready failed to start too.
    broken = tmp_path / "broken.py"
    broken.write_text("import sys\nsys.exit(5)\n", encoding="utf-8")
    error = _parse_error(make_pool(_test_parser_files=[broken]), "text", plain, ParseOptions())
    assert (error.code, error.detail.get("cause")) == ("ING_PARSE_FAILED", "spawn_failed")


def _start_script(tmp_path: Path, name: str, body: str) -> tuple[Path, Path]:
    """A child script that writes its pid to `<name>.pid`, runs `body`, then hangs."""
    pid_file = tmp_path / f"{name}.pid"
    script = tmp_path / f"{name}.py"
    script.write_text(
        "import os, pathlib, struct, sys, time\n"
        f"pathlib.Path({str(pid_file)!r}).write_text(str(os.getpid()))\n"
        f"{body}"
        f"time.sleep({HANG_S})\n",
        encoding="utf-8",
    )
    return script, pid_file


@pytest.mark.slow
def test_silent_or_wrong_start_is_spawn_failed__ING_103(
    make_pool: Callable[..., ParsePool],
    plain: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A child that stays alive and silent past `START_TIMEOUT_S`, or whose first frame is not
    `{"ready": true}`, failed to start: `spawn_failed` (the retry class), and it is killed
    (U12-F7)."""
    monkeypatch.setattr(parse_pool, "START_TIMEOUT_S", PARSE_START_TEST_S)
    silent, silent_pid = _start_script(tmp_path, "silent", "")
    frame = "body = b'{\"ready\": false}'\n"
    frame += "sys.stdout.buffer.write(struct.pack('>Q', len(body)) + body)\n"
    frame += "sys.stdout.buffer.flush()\n"
    wrong, wrong_pid = _start_script(tmp_path, "wrong", frame)
    for script, pid_file, bound in (
        (silent, silent_pid, PARSE_START_TEST_S + PROCESS_GONE_S),
        (wrong, wrong_pid, PROCESS_GONE_S),  # refused at once, not at the start limit
    ):
        # A short parse timeout: a pool that took the wrong frame as ready would time out.
        pool = make_pool(_test_parser_files=[script], timeout_s=PARSE_TIMEOUT_TEST_S)
        pid: list[int] = []
        try:
            start = time.monotonic()
            thread, outcome = _in_thread(lambda p=pool: p.parse("text", plain, ParseOptions()))  # type: ignore[misc]
            thread.join(bound)
            assert not thread.is_alive(), f"{script.name}: the start did not end"
            error = outcome.get("error")
            assert isinstance(error, RagError), (script.name, outcome)
            assert (error.code, error.detail.get("cause")) == ("ING_PARSE_FAILED", "spawn_failed")
            if script is silent:
                assert float(outcome["end"]) - start >= PARSE_START_TEST_S - WINDOWS_TICK_S  # type: ignore[arg-type]
            pid = [int(pid_file.read_text(encoding="utf-8"))]
            _wait_gone(pid, timeout=PROCESS_GONE_S, what=f"the {script.stem} child")
            assert pool._child_pids() == []
        finally:
            pool.close()
            _kill_left(pid)


@pytest.mark.slow
def test_dead_idle_child_is_replaced__ING_103(
    make_pool: Callable[..., ParsePool], plain: Path
) -> None:
    pool = make_pool()
    _assert_plain(pool.parse("text", plain, ParseOptions()))
    before = pool._child_pids()
    for pid in before:
        kill_tree(pid)
    _wait_gone(before, timeout=PROCESS_GONE_S, what="the killed idle child")
    _assert_plain(pool.parse("text", plain, ParseOptions()))  # not the document's fault
    assert set(pool._child_pids()).isdisjoint(before)


@pytest.mark.slow
def test_a_reaped_child_is_not_killed_by_its_number__ING_103(
    make_pool: Callable[..., ParsePool], plain: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A dead idle child whose pid another reaper has freed is not killed by that number: the
    number may belong to an unrelated process by then (POSIX; U12-S3)."""
    if WINDOWS:
        pytest.skip("POSIX pids and reapers; Windows ends the child through its job object")
    pool = make_pool()
    _assert_plain(pool.parse("text", plain, ParseOptions()))
    before = pool._child_pids()
    for pid in before:
        kill_tree(pid)  # kills and reaps: the pid is free again
    _wait_gone(before, timeout=PROCESS_GONE_S, what="the killed idle child")
    calls: list[int] = []
    real = parse_pool.kill_tree

    def spy(pid: int, **kwargs: object) -> None:
        calls.append(pid)
        real(pid, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(parse_pool, "kill_tree", spy)
    _assert_plain(pool.parse("text", plain, ParseOptions()))
    assert [pid for pid in calls if pid in before] == []


@pytest.mark.slow
def test_interrupt_while_a_dead_child_is_killed_retires_the_new_child__ING_103(
    make_pool: Callable[..., ParsePool], plain: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An interrupt while the pool kills a dead idle child retires the child it started in its
    place, so the next document is not answered by that child's unread ready frame (U12-S2)."""
    pool = make_pool()
    _assert_plain(pool.parse("text", plain, ParseOptions()))
    before = pool._child_pids()
    for pid in before:
        psutil.Process(pid).kill()  # killed from outside, not reaped
    _wait_gone(before, timeout=PROCESS_GONE_S, what="the killed idle child")
    real = ParsePool._kill
    calls: list[object] = []

    def interrupted(child: object) -> None:
        real(child)  # type: ignore[arg-type]
        if not calls:
            calls.append(child)
            raise KeyboardInterrupt

    monkeypatch.setattr(ParsePool, "_kill", staticmethod(interrupted))
    with pytest.raises(KeyboardInterrupt):
        pool.parse("text", plain, ParseOptions())
    assert len(calls) == 1
    _assert_plain(pool.parse("text", plain, ParseOptions()))  # not the stale ready frame


@pytest.mark.slow
@pytest.mark.parametrize("raised", [psutil.AccessDenied, KeyboardInterrupt])
def test_a_subtree_kill_error_still_kills_the_group__ING_103(
    make_pool: Callable[..., ParsePool],
    plain: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    raised: type[BaseException],
) -> None:
    """When a subtree under a timed-out child cannot be killed (`kill_tree` raises, as for a
    process that changed its user ids) or an interrupt arrives during that kill, the group is
    still killed: the child and its in-group grandchild do not stay stopped and alive (POSIX;
    U12-S1). The interrupt itself propagates."""
    if WINDOWS:
        pytest.skip("POSIX process groups; Windows ends the tree through its job object")
    pool = make_pool(timeout_s=PARSE_TIMEOUT_TEST_S)
    options = _markers(tmp_path, **{"test.grandchild": True})

    def refused(pid: int, **kwargs: object) -> None:
        raise raised(pid) if raised is psutil.AccessDenied else raised()

    monkeypatch.setattr(parse_pool, "kill_tree", refused)
    tree: list[int] = []
    try:
        if raised is KeyboardInterrupt:
            with pytest.raises(KeyboardInterrupt):
                pool.parse("test:sleep", plain, options)
        else:
            error = _parse_error(pool, "test:sleep", plain, options)
            assert (error.code, error.detail.get("cause")) == ("ING_PARSE_TIMEOUT", "timeout")
        found = list((tmp_path / "markers").glob("sleep-*.json"))
        assert found, "the fake had not started its process before the timeout (a slow runner)"
        tree = json.loads(found[0].read_text(encoding="utf-8"))["tree"]
        assert len(tree) >= 2  # the child and the process it started
        _wait_gone(tree, timeout=PROCESS_GONE_S, what="the group after a refused subtree kill")
    finally:
        _kill_left(tree)


# --- close and the context manager --------------------------------------------------------------


@pytest.mark.slow
def test_close_leaves_no_child__ING_103(
    make_pool: Callable[..., ParsePool], plain: Path, tmp_path: Path
) -> None:
    work = tmp_path / "work"
    pool = make_pool(work_dir=work)
    options = _markers(tmp_path, **{"test.grandchild": True})
    outcome: dict[str, object] = {}

    def busy() -> None:
        try:
            pool.parse("test:sleep", plain, options)
        except RagError as error:
            outcome["code"] = error.code
        except BaseException as error:  # noqa: BLE001 - reported below
            outcome["other"] = error

    tree: list[int] = []
    worker = threading.Thread(target=busy, daemon=True)
    worker.start()
    try:
        tree = [*pool._child_pids(), *_marker(tmp_path / "markers", "sleep")["tree"]]  # type: ignore[misc]
        pool.close()  # while a parse runs: its child and the process that child started go
        _wait_gone(tree, timeout=PROCESS_GONE_S, what="the busy child's tree after close")
        worker.join(PROCESS_GONE_S)
        assert not worker.is_alive()
        assert outcome == {"code": "ING_PARSE_FAILED"}
        assert list(work.iterdir()) == []  # the private directories are removed
        with pytest.raises(RuntimeError):
            pool.parse("text", plain, ParseOptions())
    finally:
        _kill_left(tree)

    # Through the context manager, after an exception in the caller.
    idle: list[int] = []
    with pytest.raises(KeyError):
        with make_pool() as second:
            _assert_plain(second.parse("text", plain, ParseOptions()))
            idle = second._child_pids()
            raise KeyError("the caller failed")
    assert idle
    _wait_gone(idle, timeout=PROCESS_GONE_S, what="the idle child after the with block")
    mine = {p.pid for p in psutil.Process().children(recursive=True)}
    assert mine.isdisjoint([*tree, *idle])


# --- workers ------------------------------------------------------------------------------------


def test_workers_default_cores_minus_one_at_most_four__ING_103(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    expected = {1: 1, 2: 1, 3: 2, 4: 3, 5: 4, 6: 4, 64: 4}
    assert {cores: resolve_workers(0, cores=cores) for cores in expected} == expected
    assert resolve_workers(3, cores=64) == 3  # a set value is the user's
    assert resolve_workers(7, cores=2) == 7
    with pytest.raises(ValueError):
        resolve_workers(-1, cores=4)
    monkeypatch.setattr(parse_pool, "_cpu_count", lambda: 6)
    pool = ParsePool(workers=0, timeout_s=PARSE_GENEROUS_TIMEOUT_S, work_dir=tmp_path)
    try:
        assert pool.workers == 4
        assert pool._child_pids() == []  # children start when work arrives
    finally:
        pool.close()


@pytest.mark.slow
def test_workers_parse_at_once__ING_103(
    make_pool: Callable[..., ParsePool], plain: Path, tmp_path: Path
) -> None:
    """Two workers run two parses at once: each fake waits until both have arrived."""
    pool = make_pool(workers=2)
    options = _markers(tmp_path, **{"test.count": 2})
    results: list[object] = []

    def run() -> None:
        try:
            results.append(pool.parse("test:rendezvous", plain, options).properties["pid"])
        except RagError as error:
            results.append(error)

    threads = [threading.Thread(target=run, daemon=True) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(PARSE_GENEROUS_TIMEOUT_S)
    assert len(results) == 2 and all(isinstance(pid, int) for pid in results), results
    assert len(set(results)) == 2


# --- isolation ----------------------------------------------------------------------------------


@pytest.mark.slow
def test_child_is_isolated_from_working_directory__ING_103__SEC_090(
    make_pool: Callable[..., ParsePool],
    plain: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    planted = tmp_path / "planted"
    marker = tmp_path / "planted-import.marker"
    trap = (
        f"import pathlib\npathlib.Path({str(marker)!r}).write_text('imported')\n"
        "raise ImportError('a planted module')\n"
    )
    (planted / "retrellysrag").mkdir(parents=True)
    (planted / "json.py").write_text(trap, encoding="utf-8")
    (planted / "retrellysrag" / "__init__.py").write_text(trap, encoding="utf-8")
    monkeypatch.chdir(planted)
    monkeypatch.setenv("PYTHONPATH", str(planted))
    work = tmp_path / "work"

    # A child started as production starts it parses with neither planted module, and runs
    # under `-I` (U12-F8: the planted modules alone would not show a missing flag, since the
    # scrubbed environment and the private directory keep them out too).
    production = make_pool(work_dir=work, _test_parser_files=())
    _assert_plain(production.parse("text", plain, ParseOptions()))
    assert not marker.exists()
    (pid,) = production._child_pids()
    command = psutil.Process(pid).cmdline()  # on Windows, the venv launcher's
    assert command[1:4] == ["-I", "-m", "retrellysrag.ingest.parse_child"], command

    probe = make_pool(work_dir=work).parse("test:probe", plain, ParseOptions()).properties
    assert probe["isolated"] == 1  # `-I`: no working directory or PYTHON* variable on the path
    assert probe["ignore_environment"] == 1 and probe["no_user_site"] == 1
    assert probe["safe_path"] is True
    cwd = Path(str(probe["cwd"])).resolve()
    assert cwd.parent == work.resolve()  # a private directory under the pool's work directory
    assert probe["cwd_entries"] == []
    if not WINDOWS:
        assert cwd.stat().st_mode & 0o777 == 0o700  # SEC-220
    assert Path(str(probe["json_file"])).resolve().parent != planted.resolve()
    assert not marker.exists()


# --- the child outlives nothing -----------------------------------------------------------------


def _direct_child(tmp_path: Path) -> subprocess.Popen[bytes]:
    """A parse child with this test as its parent: started as the pool starts one (on POSIX the
    leader of a new session and process group), ready. A failed handshake stops it before the
    error leaves (U12-F10)."""
    argv = parse_pool._child_command(
        timeout_s=PARSE_TIMEOUT_TEST_S, memory_limit_bytes=0, test_files=[FAKES_FILE]
    )
    cwd = tmp_path / "direct"
    cwd.mkdir()
    proc = subprocess.Popen(
        argv,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        env=scrubbed_env(),
        cwd=cwd,
        start_new_session=not WINDOWS,
    )
    try:
        assert proc.stdout is not None
        ready = parse_child.read_frame(proc.stdout, parse_child.REQUEST_LIMIT_BYTES)
        assert ready is not None and json.loads(ready)["ready"] is True
    except BaseException:
        procs.stop(proc)  # type: ignore[arg-type]
        raise
    return proc


def _send(
    proc: subprocess.Popen[bytes], format_id: str, plain: Path, options: ParseOptions
) -> float:
    """Send one request; return the time it was sent."""
    assert proc.stdin is not None
    sent = time.monotonic()
    parse_child.write_frame(proc.stdin, parse_pool._encode_request(format_id, plain, options))
    return sent


def _send_sleep(
    proc: subprocess.Popen[bytes], plain: Path, tmp_path: Path
) -> tuple[float, list[int]]:
    """Send a hanging request whose fake starts a process of its own; return the time it was
    sent and, once the fake has begun, the pids of the child's whole tree."""
    sent = _send(proc, "test:sleep", plain, _markers(tmp_path, **{"test.grandchild": True}))
    tree = _marker(tmp_path / "markers", "sleep")["tree"]
    assert isinstance(tree, list) and len(tree) >= 2  # the child and the process it started
    return sent, tree


@pytest.mark.slow
def test_child_watchdog_ends_a_hung_request__ING_103(plain: Path, tmp_path: Path) -> None:
    """With its parent alive and silent (stdin open, no kill), the child ends itself
    `parse_timeout_s` plus 10 s into the request (plan choice 4), and with it every process of
    its group (U12-F2): on POSIX the watchdog thread kills the group, before the alarm."""
    proc = _direct_child(tmp_path)
    tree: list[int] = []
    try:
        sent, tree = _send_sleep(proc, plain, tmp_path)
        code = proc.wait(timeout=PARSE_WATCHDOG_TEST_S + PROCESS_GONE_S)
        elapsed = time.monotonic() - sent
        assert code == _ended_by_itself(parse_child.EXIT_WATCHDOG)
        assert elapsed >= PARSE_WATCHDOG_TEST_S - WINDOWS_TICK_S
        if not WINDOWS:  # on Windows the job object holds the tree (the parent-dies test)
            _wait_gone(tree, timeout=PROCESS_GONE_S, what="the watchdog child's group")
    finally:
        procs.stop(proc)  # type: ignore[arg-type]
        _kill_left(tree)


@pytest.mark.slow
def test_child_exits_when_its_stdin_closes__ING_103(plain: Path, tmp_path: Path) -> None:
    """Even inside a hung parse, the end of stdin ends the child at once, long before its
    watchdog, and on POSIX every process of its group with it (U12-F2)."""
    proc = _direct_child(tmp_path)
    tree: list[int] = []
    try:
        _, tree = _send_sleep(proc, plain, tmp_path)
        assert proc.stdin is not None
        proc.stdin.close()
        code = proc.wait(timeout=PARSE_PARENT_GONE_S)
        assert code == _ended_by_itself(parse_child.EXIT_STDIN_CLOSED)
        if not WINDOWS:
            _wait_gone(tree, timeout=PROCESS_GONE_S, what="the child's group after stdin's end")
    finally:
        procs.stop(proc)  # type: ignore[arg-type]
        _kill_left(tree)


@pytest.mark.slow
def test_child_exits_when_parent_dies__ING_103(tmp_path: Path) -> None:
    """A child Python running a pool is killed while its parse child hangs in a parse that has
    started a process of its own; the parse child's whole tree is gone within
    `PARSE_PARENT_GONE_S` (below the watchdog's bound): on POSIX the child kills its process
    group when its stdin ends (U12-F2). On Windows the parse child is suspended first, so only
    the pool's kill-on-close job object can end the tree."""
    work = tmp_path / "work"
    markers = tmp_path / "markers"
    work.mkdir()
    markers.mkdir()
    parent = procs.run_py("parse_pool_parent", str(work), str(markers))
    parse_tree: list[int] = []
    try:
        info = json.loads(procs.read_line(parent))
        marker = _marker(markers, "sleep")
        tree = marker["tree"]
        assert isinstance(tree, list) and len(tree) >= 2  # the child and its grandchild
        parse_tree = sorted({*info["children"], *tree})
        if WINDOWS:
            procs.suspend_tree(info["children"][0])
        for pid in {parent.pid, info["pid"]}:  # the parent's own processes, not its children
            try:
                psutil.Process(pid).kill()
            except psutil.NoSuchProcess:
                pass
        _wait_gone(parse_tree, timeout=PARSE_PARENT_GONE_S, what="the orphaned parse tree")
    finally:
        procs.stop(parent)
        _kill_left(parse_tree)


@pytest.mark.slow
@pytest.mark.parametrize(("format_id", "close_stdin"), [("test:regex", False), ("test:gil", True)])
def test_parse_holding_the_gil_ends_at_the_bound__ING_103(
    make_pool: Callable[..., ParsePool],
    plain: Path,
    tmp_path: Path,
    format_id: str,
    close_stdin: bool,
) -> None:
    """A parse that holds the GIL in one C call stops every Python thread of its child, the
    watchdog and the stdin reader too (U12-F1). On POSIX the kernel's alarm, armed per request
    at its default action, still ends the child at the bound: with its parent alive and silent
    (`test:regex`) or gone (`test:gil`, stdin closed). On Windows the pool's timeout kills it
    (and the job object, when the parent dies)."""
    name = format_id.removeprefix("test:")
    if WINDOWS:
        pool = make_pool(timeout_s=PARSE_TIMEOUT_TEST_S)
        pid: list[int] = []
        try:
            error = _parse_error(pool, format_id, plain, _markers(tmp_path))
            assert (error.code, error.detail.get("cause")) == ("ING_PARSE_TIMEOUT", "timeout")
            pid = [int(str(_marker(tmp_path / "markers", name)["pid"]))]
            _wait_gone(pid, timeout=PROCESS_GONE_S, what="the child that held the GIL")
        finally:
            _kill_left(pid)
        return
    proc = _direct_child(tmp_path)
    try:
        sent = _send(proc, format_id, plain, _markers(tmp_path))
        _marker(tmp_path / "markers", name)  # the parse has begun
        if close_stdin:
            assert proc.stdin is not None
            proc.stdin.close()  # the parent is gone; the stdin reader cannot run
        code = proc.wait(timeout=PARSE_WATCHDOG_TEST_S + PROCESS_GONE_S)
        elapsed = time.monotonic() - sent
        assert code == -signal.SIGALRM  # the kernel's alarm, not a thread
        assert elapsed >= PARSE_ALARM_TEST_S - WINDOWS_TICK_S
    finally:
        procs.stop(proc)  # type: ignore[arg-type]


def _escapees(tmp_path: Path) -> list[int]:
    found: list[int] = []
    for path in (tmp_path / "markers").glob("escape-*.json"):
        found.extend(json.loads(path.read_text(encoding="utf-8"))["escapee"])
    return found


def _kill_escapees(tmp_path: Path) -> None:
    _kill_left(_escapees(tmp_path))
    for path in (tmp_path / "markers").glob("escapee-*.pids"):
        _kill_left(json.loads(path.read_text(encoding="utf-8")))


def _sleep_marker_pid(folder: Path) -> int:
    return int(str(_marker(folder, "sleep")["pid"]))


@pytest.mark.slow
def test_escaped_pipe_holder_cannot_hang_the_pool__ING_103(
    make_pool: Callable[..., ParsePool],
    plain: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A process outside the child's tree and process group that holds the answer pipe open
    (U12-F3) neither stretches a timeout nor holds the pool: the parse ends `ING_PARSE_TIMEOUT`
    within the limit plus `PROCESS_GONE_S`, the pool answers while the child is being killed (no
    kill under the pool lock), and `close` returns while a busy child's escapee still runs (on
    POSIX; on Windows the job object ends it). The escapee is set up by one request under a
    generous timeout (two interpreter starts), and a later request hangs (U12-R5)."""
    pool = make_pool()
    options = _markers(tmp_path)
    answered_in_kill: list[bool] = []
    real_kill = parse_pool._kill_child_tree

    def kill_asking(pid: int, **kwargs: object) -> None:
        if not answered_in_kill:  # the first kill: ask the pool something meanwhile
            asked, _ = _in_thread(pool._child_pids)
            asked.join(PROCESS_GONE_S)
            answered_in_kill.append(not asked.is_alive())
        real_kill(pid, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(parse_pool, "_kill_child_tree", kill_asking)
    try:
        pool.parse("test:escape", plain, options)  # the escapee now holds the answer pipe
        assert _escapees(tmp_path)
        monkeypatch.setattr(pool, "_timeout_s", float(PARSE_TIMEOUT_TEST_S))
        start = time.monotonic()
        thread, outcome = _in_thread(lambda: pool.parse("test:sleep", plain, options))
        thread.join(max(0.0, start + PARSE_TIMEOUT_TEST_S + PROCESS_GONE_S - time.monotonic()))
        assert not thread.is_alive(), "the timed-out parse waited for the escapee"
        error = outcome.get("error")
        assert isinstance(error, RagError), outcome
        assert (error.code, error.detail.get("cause")) == ("ING_PARSE_TIMEOUT", "timeout")
        assert answered_in_kill == [True], "the pool lock was held through a kill"
        assert pool._child_pids() == []

        # `close` while a child with an escapee is busy (a generous timeout: only close ends it).
        second = make_pool()
        for path in (tmp_path / "markers").glob("*.json"):
            path.unlink()
        second.parse("test:escape", plain, options)
        assert _escapees(tmp_path)
        busy, busy_outcome = _in_thread(lambda: second.parse("test:sleep", plain, options))
        _marker(tmp_path / "markers", "sleep")  # the hanging parse has begun
        closing, _ = _in_thread(second.close)
        closing.join(PROCESS_GONE_S)
        assert not closing.is_alive(), "close waited for the escapee"
        busy.join(PROCESS_GONE_S)
        assert not busy.is_alive()
        error = busy_outcome.get("error")
        assert isinstance(error, RagError) and error.code == "ING_PARSE_FAILED", busy_outcome
        if not WINDOWS:
            assert not any(_gone(pid) for pid in _escapees(tmp_path))  # close did not wait for it
    finally:
        _kill_escapees(tmp_path)


@pytest.mark.slow
def test_kill_reaches_the_group_beyond_the_tree__ING_103(
    make_pool: Callable[..., ParsePool],
    plain: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A process of the child's group whose parent has died is no longer in the child's tree;
    the pool's kill reaches it through the group (POSIX; U12-F2, U12-F3). On Windows such a
    process stays in the pool's job object, which `close` ends. The process is set up under a
    generous timeout, and a later request times out (U12-R5)."""
    pool = make_pool()
    options = _markers(tmp_path, **{"test.same_group": True})
    try:
        pool.parse("test:escape", plain, options)
        escapees = _escapees(tmp_path)
        assert escapees
        monkeypatch.setattr(pool, "_timeout_s", float(PARSE_TIMEOUT_TEST_S))
        error = _parse_error(pool, "test:sleep", plain, options)
        assert (error.code, error.detail.get("cause")) == ("ING_PARSE_TIMEOUT", "timeout")
        if WINDOWS:
            pool.close()
        _wait_gone(escapees, timeout=PROCESS_GONE_S, what="the group member outside the tree")
    finally:
        _kill_escapees(tmp_path)


@pytest.mark.slow
def test_kill_reaches_the_tree_beyond_the_group__ING_103(
    make_pool: Callable[..., ParsePool], plain: Path, tmp_path: Path
) -> None:
    """A process the child started in a session of its own is in the child's tree but not in
    its process group; the pool's kill reaches it through the tree (plan choice 4). The kill is
    `close`'s, under a generous timeout, so no process start races a short one (U12-R5)."""
    pool = make_pool()
    options = _markers(tmp_path, **{"test.grandchild": True, "test.own_session": True})
    tree: list[int] = []
    try:
        thread, outcome = _in_thread(lambda: pool.parse("test:sleep", plain, options))
        marker = _marker(tmp_path / "markers", "sleep")
        tree = [int(pid) for pid in marker["tree"]]  # type: ignore[attr-defined]
        assert len(tree) >= 2
        if not WINDOWS:
            groups = marker["groups"]
            assert groups[0] == tree[0] and groups[-1] != tree[0], groups  # out of the group
        pool.close()
        _wait_gone(tree, timeout=PROCESS_GONE_S, what="the tree member outside the group")
        thread.join(PROCESS_GONE_S)
        assert not thread.is_alive()
        error = outcome.get("error")
        assert isinstance(error, RagError) and error.code == "ING_PARSE_FAILED", outcome
    finally:
        _kill_left(tree)


# --- the invariant: every child is serving or retired, whichever way a parse ends (FB-U16b) -----


@pytest.mark.slow
def test_close_during_a_parse_closes_the_pipes_once_after_its_reader__ING_103(
    make_pool: Callable[..., ParsePool],
    plain: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`close` while a parse waits (U12-R1): the child is killed at once and `close` returns, but
    the child's pipes are closed only when both the parse and its reader thread are done with
    them, and only once. Here the reader stays inside its pipe after `close` has returned, as one
    that has not yet noticed its stop flag would: a close then would leave it polling a
    descriptor the process may give to the next file it opens."""
    watch = _PipeWatch(monkeypatch)
    pool = make_pool()
    watch.hold.set()
    thread, outcome = _in_thread(lambda: pool.parse("test:sleep", plain, _markers(tmp_path)))
    pid: list[int] = []
    try:
        pid = [_sleep_marker_pid(tmp_path / "markers")]  # the parse has begun
        closing, _ = _in_thread(pool.close)
        closing.join(PROCESS_GONE_S)
        assert not closing.is_alive(), "close waited for the reader"
        assert watch.held.wait(PROCESS_GONE_S), "the reader did not end its read after close"
        _wait_gone(pid, timeout=PROCESS_GONE_S, what="the closed pool's busy child")
        assert watch.closes == [], "the pipes were closed while the reader was inside them"
        watch.let_go.set()
        thread.join(PROCESS_GONE_S)
        assert not thread.is_alive()
        error = outcome.get("error")
        assert isinstance(error, RagError) and error.code == "ING_PARSE_FAILED", outcome
        watch.check_retired(watch.started)
    finally:
        watch.let_go.set()
        _kill_left(pid)


@pytest.mark.slow
def test_a_reader_still_in_the_pipe_keeps_it_open__ING_103(
    make_pool: Callable[..., ParsePool],
    plain: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A timed-out parse waits `KILL_WAIT_S` for its reader to leave, then returns without it
    (U12-R1). The child is retired, but its pipes stay open while the reader is still inside,
    and are closed once, after the reader has left."""
    monkeypatch.setattr(parse_pool, "KILL_WAIT_S", PARSE_READER_WAIT_TEST_S)
    watch = _PipeWatch(monkeypatch)
    pool = make_pool(timeout_s=PARSE_TIMEOUT_TEST_S)
    watch.hold.set()
    pid: list[int] = []
    try:
        error = _parse_error(pool, "test:sleep", plain, _markers(tmp_path))
        assert (error.code, error.detail.get("cause")) == ("ING_PARSE_TIMEOUT", "timeout")
        pid = [_sleep_marker_pid(tmp_path / "markers")]
        assert watch.held.is_set() and watch.readers_alive() == ["parse-answer"]
        assert pool._child_pids() == []
        assert watch.closes == [], "the pipes were closed while the reader was inside them"
        watch.let_go.set()
        for reader, _ in watch.readers:
            reader.join(PROCESS_GONE_S)
        watch.check_retired(watch.started)
        _wait_gone(pid, timeout=PROCESS_GONE_S, what="the timed-out child")
    finally:
        watch.let_go.set()
        _kill_left(pid)


def _raise_in_join(
    monkeypatch: pytest.MonkeyPatch, name: str, raised: type[BaseException]
) -> list[str]:
    """The first `join` on the pool's thread `name` raises `raised`, as an interrupt or a
    `SystemExit` from a signal handler does in the thread that waits."""
    fired: list[str] = []

    class Thread(threading.Thread):
        def join(self, timeout: float | None = None) -> None:
            if self.name == name and not fired:
                fired.append(self.name)
                raise raised()
            super().join(timeout)

    _thread_class(monkeypatch, Thread)
    return fired


@pytest.mark.slow
@pytest.mark.parametrize(
    ("name", "raised", "format_id"),
    [
        ("parse-answer", KeyboardInterrupt, "test:sleep"),
        ("parse-answer", SystemExit, "test:sleep"),
        ("parse-ready", KeyboardInterrupt, "text"),
    ],
)
def test_interrupt_while_waiting_leaves_the_slot_clean__ING_103(
    make_pool: Callable[..., ParsePool],
    plain: Path,
    monkeypatch: pytest.MonkeyPatch,
    name: str,
    raised: type[BaseException],
    format_id: str,
) -> None:
    """An interrupt or `SystemExit` while a parse waits for its answer, or for a new child's
    ready frame, propagates unchanged and retires the child (U12-R2): it leaves its slot, its
    process ends, its reader has left and its pipes are closed once. The next document gets a
    new child and parses normally, well within the short timeout (a child kept busy with the
    interrupted parse would time it out)."""
    pool = make_pool(timeout_s=PARSE_TIMEOUT_TEST_S)
    watch = _PipeWatch(monkeypatch)
    fired = _raise_in_join(monkeypatch, name, raised)
    with pytest.raises(raised):
        pool.parse(format_id, plain, ParseOptions())
    assert fired == [name]
    assert pool._child_pids() == []
    assert watch.readers_alive() == []  # the pool waited for its reader before it re-raised
    _wait_gone(watch.started, timeout=PROCESS_GONE_S, what="the interrupted child")
    watch.check_retired(watch.started)
    _assert_plain(pool.parse("text", plain, ParseOptions()))


@pytest.mark.slow
@pytest.mark.parametrize("ending", ["timeout", "interrupt"])
def test_a_parse_ends_after_its_reader_has_left__ING_103(
    make_pool: Callable[..., ParsePool],
    plain: Path,
    monkeypatch: pytest.MonkeyPatch,
    ending: str,
) -> None:
    """A parse that times out, or is interrupted while it waits, tells its reader to leave and
    waits for it (at most `KILL_WAIT_S`) before it returns or re-raises (U12-R2): the retired
    child's reader is gone when the call ends, even a reader slow to leave."""
    pool = make_pool(timeout_s=PARSE_TIMEOUT_TEST_S)
    watch = _PipeWatch(monkeypatch)
    watch.linger_s = PARSE_READER_LINGER_S
    if ending == "timeout":
        error = _parse_error(pool, "test:sleep", plain, ParseOptions())
        assert (error.code, error.detail.get("cause")) == ("ING_PARSE_TIMEOUT", "timeout")
    else:
        _raise_in_join(monkeypatch, "parse-answer", KeyboardInterrupt)
        with pytest.raises(KeyboardInterrupt):
            pool.parse("test:sleep", plain, ParseOptions())
    assert watch.readers_alive() == [], "the parse ended while its reader was in the pipe"
    _wait_gone(watch.started, timeout=PROCESS_GONE_S, what="the retired child")
    watch.check_retired(watch.started)


@pytest.mark.slow
@pytest.mark.parametrize("name", ["parse-ready", "parse-answer"])
def test_reader_thread_start_failure_leaves_the_slot_clean__ING_103(
    make_pool: Callable[..., ParsePool],
    plain: Path,
    monkeypatch: pytest.MonkeyPatch,
    name: str,
) -> None:
    """A reader thread that cannot start (a thread limit) is not the document's fault and not
    the child's: the `RuntimeError` propagates unchanged and the child is retired (U12-R2), its
    process ended and its pipes closed once. Its unread ready frame is never taken for the next
    document's answer: the next document parses normally."""
    fired: list[str] = []

    class Thread(threading.Thread):
        def start(self) -> None:
            if self.name == name and not fired:
                fired.append(self.name)
                raise RuntimeError("can't start new thread")
            super().start()

    pool = make_pool(timeout_s=PARSE_TIMEOUT_TEST_S)
    watch = _PipeWatch(monkeypatch)
    _thread_class(monkeypatch, Thread)
    with pytest.raises(RuntimeError, match="can't start new thread"):
        pool.parse("text", plain, ParseOptions())
    assert fired == [name]
    assert pool._child_pids() == []
    _wait_gone(watch.started, timeout=PROCESS_GONE_S, what="the child with no reader")
    watch.check_retired(watch.started)
    _assert_plain(pool.parse("text", plain, ParseOptions()))


@pytest.mark.slow
def test_a_reader_that_starts_after_its_child_is_retired_reads_nothing__ING_103(
    make_pool: Callable[..., ParsePool],
    plain: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An interrupt that arrives inside `Thread.start` after the reader's thread has begun, but
    before it reaches the pipe (U12-R2): the parse retires the child and, since no reader is
    inside, its pipes are closed. The late thread then finds them closed and never reads: a read
    there could reach whatever file the process opened under that descriptor since."""
    monkeypatch.setattr(parse_pool, "KILL_WAIT_S", PARSE_READER_WAIT_TEST_S)
    go = threading.Event()
    late: list[threading.Thread] = []

    class Thread(threading.Thread):
        def run(self) -> None:
            if self in late:
                go.wait(60)
            super().run()

        def start(self) -> None:
            first = self.name == "parse-answer" and not late
            if first:
                late.append(self)
            super().start()
            if first:
                raise KeyboardInterrupt

    pool = make_pool(timeout_s=PARSE_TIMEOUT_TEST_S)
    watch = _PipeWatch(monkeypatch)
    _thread_class(monkeypatch, Thread)
    try:
        with pytest.raises(KeyboardInterrupt):
            pool.parse("text", plain, ParseOptions())
        assert pool._child_pids() == []
        _wait_gone(watch.started, timeout=PROCESS_GONE_S, what="the interrupted child")
        assert len(watch.closes) == 1  # closed while the late thread had not reached the pipe
        go.set()
        late[0].join(PROCESS_GONE_S)
        assert not late[0].is_alive()
        assert [fd for thread, fd in watch.readers if thread is late[0]] == [], (
            "the late reader read a closed pipe"
        )
        watch.check_retired(watch.started)
        _assert_plain(pool.parse("text", plain, ParseOptions()))
    finally:
        go.set()


def _unreaped(pid: int) -> bool:
    """POSIX: whether `pid`, a child of this process, has not been waited for (running, or a
    zombie still holding its pid). The check reaps nothing; a pid freed by the reap and taken by
    another process in the instant between the reap and this check would read as unreaped, which
    could only hide a fault, never fail a correct pool."""
    try:
        psutil.Process(pid)
    except psutil.NoSuchProcess:
        return False
    return True


@pytest.mark.slow
def test_group_kill_comes_before_the_reap__ING_103(
    make_pool: Callable[..., ParsePool],
    plain: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The pool's `SIGKILL` to a child's process group is sent while the child is not yet reaped
    (U12-R3): until then its pid is still its group's id, so the kill cannot reach a process that
    took that number since. Shown for a timeout kill and for a child found dead while idle; the
    second also leaves a process in the dead child's group (a parser's helper), which the kill
    must reach though the child is gone. On Windows the job object holds that process until
    `close`."""
    sent: list[tuple[int, int, bool]] = []
    real = parse_pool._signal_group

    def spy(pgid: int, signum: int) -> None:
        sent.append((pgid, signum, _unreaped(pgid)))
        real(pgid, signum)

    if not WINDOWS:
        monkeypatch.setattr(parse_pool, "_signal_group", spy)
    member: list[int] = []
    timed_out: list[int] = []
    try:
        pool = make_pool(timeout_s=PARSE_TIMEOUT_TEST_S)
        error = _parse_error(pool, "test:sleep", plain, _markers(tmp_path))
        assert (error.code, error.detail.get("cause")) == ("ING_PARSE_TIMEOUT", "timeout")
        timed_out = [_sleep_marker_pid(tmp_path / "markers")]
        if not WINDOWS:
            assert (timed_out[0], signal.SIGKILL, True) in sent, sent
            assert (timed_out[0], signal.SIGKILL, False) not in sent, sent

        idle = make_pool()
        member = [int(str(idle.parse("test:linger", plain, ParseOptions()).properties["member"]))]
        (child,) = idle._child_pids()
        psutil.Process(child).kill()  # the child alone: the member of its group stays
        procs.wait_for(lambda: _gone(child), timeout=PROCESS_GONE_S, what="the killed idle child")
        _assert_plain(idle.parse("text", plain, ParseOptions()))  # a new child
        if WINDOWS:
            idle.close()
        _wait_gone(member, timeout=PROCESS_GONE_S, what="the dead child's group member")
        if not WINDOWS:
            assert (child, signal.SIGKILL, True) in sent, sent
    finally:
        _kill_left([*member, *timed_out])


@pytest.mark.slow
def test_child_thread_start_failure_ends_the_child__ING_103(tmp_path: Path) -> None:
    """A child whose stdin reader cannot start (a thread limit, the Linux address-space limit)
    after its watchdog thread has started still ends at once, `EXIT_ABORTED` (U12-F9): no thread
    is left to keep it alive. Started without a session of its own, it ends only itself."""
    script = tmp_path / "no_thread.py"
    script.write_text(
        "import sys, threading\n"
        f"sys.path.insert(0, {str(SRC)!r})\n"
        "from retrellysrag.ingest import parse_child\n"
        "real = threading.Thread.start\n"
        "def start(self):\n"
        "    if self.name == 'parse-stdin':\n"
        '        raise RuntimeError("can\'t start new thread")\n'
        "    real(self)\n"
        "threading.Thread.start = start\n"
        "parse_child.serve(['--timeout-s', '2', '--memory-limit', '0'], extra_parsers={})\n",
        encoding="utf-8",
    )
    proc = subprocess.Popen(
        [sys.executable, "-I", str(script)],
        stdin=subprocess.PIPE,  # left open: only the loop's own exit may end the child
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        env=scrubbed_env(),
        cwd=tmp_path,
    )
    try:
        assert proc.wait(timeout=PROCESS_GONE_S) == parse_child.EXIT_ABORTED
    finally:
        procs.stop(proc)  # type: ignore[arg-type]


# --- the inline runner --------------------------------------------------------------------------


@pytest.mark.slow
def test_inline_runner_matches_the_pool__ING_103(
    make_pool: Callable[..., ParsePool], plain: Path, tmp_path: Path
) -> None:
    """`InlineParseRunner` (for unit tests of later tasks) gives what a production child gives,
    and the same error codes."""
    inline = InlineParseRunner()
    assert inline.parse("text", plain, ParseOptions()) == make_pool(_test_parser_files=()).parse(
        "text", plain, ParseOptions()
    )
    with pytest.raises(RagError) as info:
        inline.parse("test:no_such", plain, ParseOptions())
    assert info.value.code == "ING_UNSUPPORTED_FORMAT"
    with pytest.raises(RagError) as info:
        inline.parse("text", tmp_path / "missing.txt", ParseOptions())
    assert (info.value.code, info.value.detail.get("cause")) == ("ING_PARSE_FAILED", "exception")


# --- a parser's cause crosses the child boundary (U16-F9) -----------------------------------------


def _zip_docx(tmp_path: Path, name: str, size: int) -> Path:
    """A minimal Word package with a member of `size` zero bytes (zeros expand far past
    SEC-092's default ratio of 100)."""
    path = tmp_path / name
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types/>')
        archive.writestr("word/document.xml", '<?xml version="1.0"?><w:document/>')
        archive.writestr("word/bomb.bin", b"\0" * size)
    return path


def _long_merge_sheet(tmp_path: Path) -> Path:
    """A workbook whose 2,000-character `A1` is merged over `A1:P65536`: within the Office
    parser's table limit, but over its document budget of characters (`document_too_large`)."""
    from openpyxl import Workbook

    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet["A1"] = "L" * 2000
    sheet["P65536"] = "end"
    sheet.merge_cells("A1:B2")
    path = tmp_path / "long-merge.xlsx"
    book.save(path)
    with zipfile.ZipFile(path) as archive:
        members = {name: archive.read(name) for name in archive.namelist()}
    part = "xl/worksheets/sheet1.xml"
    members[part] = members[part].replace(b'ref="A1:B2"', b'ref="A1:P65536"')
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in members.items():
            archive.writestr(name, content)
    return path


def _answer_for(fake: object, tmp_path: Path) -> dict[str, object]:
    """The child's answer frame, decoded, for one request to a parser that raises `fake`."""

    class Raising:
        name = "raising"
        version = "1"

        def parse(self, data: bytes, options: ParseOptions) -> ParseResult:
            raise fake  # type: ignore[misc]

    path = tmp_path / "any.bin"
    path.write_bytes(b"x")
    body = parse_pool._encode_request("test:raising", path, ParseOptions())
    return json.loads(parse_child._answer(body, {"test:raising": Raising()}))  # type: ignore[no-any-return]


def test_child_answer_carries_only_a_listed_cause__ING_103(tmp_path: Path) -> None:
    """The child answers a parser's `RagError` with its `detail["cause"]` only when the cause is
    on the list; any other cause (free text, not text, absent) is `exception`, a code a child may
    not send is `ING_PARSE_FAILED`, and any other exception keeps its type name."""
    from retrellysrag.model.errors import make_error

    def answer(exc: BaseException) -> tuple[object, object, object]:
        got = _answer_for(exc, tmp_path)
        assert set(got) == {"ok", "code", "exception", "cause"} and got["ok"] is False
        return got["code"], got["exception"], got["cause"]

    failed = "ING_PARSE_FAILED"
    assert answer(make_error(failed, detail={"cause": "archive_ratio"})) == (
        failed,
        "RagError",
        "archive_ratio",
    )
    assert answer(make_error("ING_FILE_ENCRYPTED", detail={"cause": "password_required"})) == (
        "ING_FILE_ENCRYPTED",
        "RagError",
        "password_required",
    )
    for cause in ("free text: the words of a document", 7, None, ["archive_ratio"]):
        assert answer(make_error(failed, detail={"cause": cause})) == (
            failed,
            "RagError",
            "exception",
        ), cause
    assert answer(make_error(failed)) == (failed, "RagError", "exception")
    # A code the child may not send becomes a parse failure; its cause does not cross either.
    assert answer(make_error("ING_FILE_TOO_LARGE", detail={"cause": "archive_ratio"})) == (
        failed,
        "RagError",
        "exception",
    )
    assert answer(KeyError("word/document.xml")) == (failed, "KeyError", "exception")
    # Every listed cause is a short name, never text a document could supply.
    assert all(re.fullmatch(r"[a-z][a-z0-9_]{0,39}", c) for c in parse_child.CHILD_CAUSES)
    assert "exception" in parse_child.CHILD_CAUSES


def test_parent_refuses_an_answer_with_an_unlisted_cause__ING_103() -> None:
    """The parent checks the cause too: an answer whose cause is not on the list, or that has
    none, is malformed (a compromised child cannot pass free text)."""
    base = {"ok": False, "code": "ING_PARSE_FAILED", "exception": "RagError"}
    good = json.dumps({**base, "cause": "archive_ratio"}).encode()
    assert parse_pool._decode_answer(good) == ("ING_PARSE_FAILED", "RagError", "archive_ratio")
    for bad in ({**base, "cause": "free text"}, {**base, "cause": 3}, base):
        with pytest.raises(ValueError):
            parse_pool._decode_answer(json.dumps(bad).encode())


@pytest.mark.slow
def test_parser_cause_crosses_the_child_boundary__ING_103__SEC_092(
    make_pool: Callable[..., ParsePool], tmp_path: Path
) -> None:
    """Through a real child a parser's listed cause reaches the parent (a zip bomb is
    `archive_ratio`, not `exception`), and `InlineParseRunner` gives the same code and detail;
    an unlisted cause is `exception`."""
    pool = make_pool()  # the fakes file: a scratch worktree's child runs that tree's code
    inline = InlineParseRunner()
    cases = [
        ("docx", _zip_docx(tmp_path, "bomb.docx", 4 * MIB), "archive_ratio"),
        ("docx", tmp_path / "plain.docx", "not_a_zip"),
        ("xlsx", _long_merge_sheet(tmp_path), "document_too_large"),  # FB-U16c's budget
    ]
    (tmp_path / "plain.docx").write_bytes(b"not a zip archive at all")
    for format_id, path, cause in cases:
        error = _parse_error(pool, format_id, path, ParseOptions())
        assert error.code == "ING_PARSE_FAILED", path.name
        assert error.detail == {"format_id": format_id, "cause": cause, "exception": "RagError"}
        with pytest.raises(RagError) as info:
            inline.parse(format_id, path, ParseOptions())
        assert (info.value.code, info.value.detail) == (error.code, error.detail), path.name
    plain = tmp_path / "plain.txt"
    plain.write_text(PLAIN_TEXT, encoding="utf-8")
    free = ParseOptions(settings={"test.cause": "free text: the words of a document"})
    error = _parse_error(pool, "test:rag_cause", plain, free)
    assert error.detail == {
        "format_id": "test:rag_cause",
        "cause": "exception",
        "exception": "RagError",
    }
    listed = ParseOptions(settings={"test.cause": "malformed_xml"})
    assert _parse_error(pool, "test:rag_cause", plain, listed).detail["cause"] == "malformed_xml"
    # An exception that is not a `RagError`: the same detail inline and through the child.
    missing = tmp_path / "missing.txt"
    error = _parse_error(pool, "text", missing, ParseOptions())
    with pytest.raises(RagError) as info:
        inline.parse("text", missing, ParseOptions())
    assert (
        info.value.detail
        == error.detail
        == {
            "format_id": "text",
            "cause": "exception",
            "exception": "FileNotFoundError",
        }
    )
