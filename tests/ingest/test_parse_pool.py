"""The parser process pool (spec 03 ING-103; spec 15 SEC-090; M1 P2 plan Task 16, choice 4).

The test parsers live in `tests/support/parse_fakes.py`; a pool given that file through
`_test_parser_files` starts its children from it, so each fake runs in a real parse child under
the production loop (`parse_child.serve`). Every test that starts a child is `slow`. Children are
stopped tree and all: a pool's in the `make_pool` fixture's teardown, the processes a fake starts
in a `finally`, a child Python with `procs.stop`.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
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
    answer_limit,
    resolve_workers,
)
from retrellysrag.ingest.parsers.text import TextParser
from retrellysrag.model.errors import RagError
from retrellysrag.security.subproc import kill_tree, scrubbed_env
from tests.support import parse_fakes, procs
from tests.support.timing import (
    PARSE_GENEROUS_TIMEOUT_S,
    PARSE_PARENT_GONE_S,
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


@pytest.mark.slow
def test_timeout_fails_document_and_kills_tree__ING_103(
    make_pool: Callable[..., ParsePool], plain: Path, tmp_path: Path
) -> None:
    pool = make_pool(timeout_s=PARSE_TIMEOUT_TEST_S)
    options = _markers(tmp_path, **{"test.grandchild": True})
    tree: list[int] = []
    try:
        start = time.monotonic()
        error = _parse_error(pool, "test:sleep", plain, options)
        elapsed = time.monotonic() - start
        assert (error.code, error.detail.get("cause")) == ("ING_PARSE_TIMEOUT", "timeout")
        assert elapsed >= PARSE_TIMEOUT_TEST_S - WINDOWS_TICK_S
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
    ("test:system_exit", "child_exited"),  # what no parse catches ends the child at once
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
    assert answer_limit(0) == 64 * MIB
    assert answer_limit(16 * MIB) == 64 * MIB
    assert answer_limit(20 * MIB) == 80 * MIB
    decoded: list[int] = []
    real = parse_pool._decode_answer

    def spy(body: bytes) -> object:
        decoded.append(len(body))
        return real(body)

    monkeypatch.setattr(parse_pool, "_decode_answer", spy)
    pool = make_pool()

    # A real answer over 64 MiB for a small input is refused before it is decoded.
    big = ParseOptions(settings={"test.size": 64 * MIB})
    error = _parse_error(pool, "test:big", plain, big)
    assert (error.code, error.detail.get("cause")) == ("ING_PARSE_FAILED", "answer_too_large")
    assert decoded == []
    # A header one byte over the bound is refused at the header: the child sends no body and
    # hangs, so a pool that read on would wait for its timeout.
    claim = {"test.claim_bytes": 64 * MIB + 1}
    error = _parse_error(pool, "test:claim", plain, ParseOptions(settings=claim))
    assert (error.code, error.detail.get("cause")) == ("ING_PARSE_FAILED", "answer_too_large")
    assert decoded == []
    # Four times the input: a 20 MiB input allows an 80 MiB answer, not one byte more.
    large = tmp_path / "large.txt"
    large.write_bytes(b"a" * (20 * MIB))
    claim = {"test.claim_bytes": 80 * MIB + 1}
    error = _parse_error(pool, "test:claim", large, ParseOptions(settings=claim))
    assert (error.code, error.detail.get("cause")) == ("ING_PARSE_FAILED", "answer_too_large")
    assert decoded == []
    within = {"test.claim_bytes": 64 * MIB + 1, "test.claim_body": True}
    error = _parse_error(pool, "test:claim", large, ParseOptions(settings=within))
    assert (error.code, error.detail.get("cause")) == ("ING_PARSE_FAILED", "malformed_answer")
    assert decoded == [64 * MIB + 1]  # read and decoded: within the bound
    _assert_plain(pool.parse("text", plain, ParseOptions()))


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

    # A child started as production starts it parses with neither planted module.
    _assert_plain(
        make_pool(work_dir=work, _test_parser_files=()).parse("text", plain, ParseOptions())
    )
    assert not marker.exists()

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
    """A parse child with this test as its parent: started as the pool starts one, ready."""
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
    )
    assert proc.stdout is not None
    ready = parse_child.read_frame(proc.stdout, parse_child.REQUEST_LIMIT_BYTES)
    assert ready is not None and json.loads(ready)["ready"] is True
    return proc


def _send_sleep(proc: subprocess.Popen[bytes], plain: Path, tmp_path: Path) -> float:
    """Send a hanging request; return the time it was sent, once the fake has begun."""
    assert proc.stdin is not None
    options = _markers(tmp_path)
    sent = time.monotonic()
    parse_child.write_frame(proc.stdin, parse_pool._encode_request("test:sleep", plain, options))
    _marker(tmp_path / "markers", "sleep")
    return sent


@pytest.mark.slow
def test_child_watchdog_ends_a_hung_request__ING_103(plain: Path, tmp_path: Path) -> None:
    """With its parent alive and silent (stdin open, no kill), the child ends itself
    `parse_timeout_s` plus 10 s into the request (plan choice 4)."""
    proc = _direct_child(tmp_path)
    try:
        sent = _send_sleep(proc, plain, tmp_path)
        code = proc.wait(timeout=PARSE_WATCHDOG_TEST_S + PROCESS_GONE_S)
        elapsed = time.monotonic() - sent
        assert code == parse_child.EXIT_WATCHDOG
        assert elapsed >= PARSE_WATCHDOG_TEST_S - WINDOWS_TICK_S
    finally:
        procs.stop(proc)  # type: ignore[arg-type]


@pytest.mark.slow
def test_child_exits_when_its_stdin_closes__ING_103(plain: Path, tmp_path: Path) -> None:
    """Even inside a hung parse, the end of stdin ends the child at once, long before its
    watchdog."""
    proc = _direct_child(tmp_path)
    try:
        _send_sleep(proc, plain, tmp_path)
        assert proc.stdin is not None
        proc.stdin.close()
        assert proc.wait(timeout=PARSE_PARENT_GONE_S) == parse_child.EXIT_STDIN_CLOSED
    finally:
        procs.stop(proc)  # type: ignore[arg-type]


@pytest.mark.slow
def test_child_exits_when_parent_dies__ING_103(tmp_path: Path) -> None:
    """A child Python running a pool is killed while its parse child hangs; the parse child is
    gone within `PARSE_PARENT_GONE_S` (below the watchdog's bound). On Windows the parse child
    is suspended first, so only the pool's kill-on-close job object can end it."""
    work = tmp_path / "work"
    markers = tmp_path / "markers"
    work.mkdir()
    markers.mkdir()
    parent = procs.run_py("parse_pool_parent", str(work), str(markers))
    parse_tree: list[int] = []
    try:
        info = json.loads(procs.read_line(parent))
        marker = _marker(markers, "sleep")
        parse_tree = sorted({*info["children"], int(str(marker["pid"]))})
        if WINDOWS:
            procs.suspend_tree(info["children"][0])
        for pid in {parent.pid, info["pid"]}:  # the parent's own processes, not its children
            try:
                psutil.Process(pid).kill()
            except psutil.NoSuchProcess:
                pass
        _wait_gone(parse_tree, timeout=PARSE_PARENT_GONE_S, what="the orphaned parse child")
    finally:
        procs.stop(parent)
        _kill_left(parse_tree)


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
