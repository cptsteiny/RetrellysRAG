"""The parse process's memory limit (spec 03 ING-103; owner, U17-T2).

One limit on every system: while a request runs, the pool samples the resident memory of the
child's interpreter every `MEMORY_POLL_S`, and a parse that grows past `PARSE_MEMORY_BYTES` (a
multiple of the answer cap) plus the input's size, counted from where the child stood when the
request was sent, is ended and fails `ING_PARSE_FAILED`, cause `document_too_large`. A child that
holds more than `HELD_MEMORY_BYTES` above where it stood when it was ready is replaced before its
next request. The static limits (Linux `RLIMIT_AS`, the Windows job object) stay as a backstop.

The fakes are in `tests/support/parse_memory_fakes.py`; every test that starts a child is `slow`
and its pool is closed by the fixture.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from retrellysrag.ingest import parse_pool
from retrellysrag.ingest.discover import MAX_FILE_BYTES_DEFAULT
from retrellysrag.ingest.formats import ParseOptions
from retrellysrag.ingest.parse_pool import ParsePool
from retrellysrag.model.errors import RagError
from tests.support import parse_fakes, parse_memory_fakes
from tests.support.timing import PARSE_GENEROUS_TIMEOUT_S

MIB = 1024 * 1024
FILES = [parse_fakes.THIS_FILE, parse_memory_fakes.THIS_FILE]
HOLD_LONG_S = 20  # a fake over the limit holds its memory this long: far beyond the sampling


@pytest.fixture
def make_pool(tmp_path: Path) -> Iterator[Callable[..., ParsePool]]:
    pools: list[ParsePool] = []

    def make(**kwargs: object) -> ParsePool:
        kwargs.setdefault("workers", 1)
        kwargs.setdefault("timeout_s", PARSE_GENEROUS_TIMEOUT_S)
        kwargs.setdefault("work_dir", tmp_path / "work")
        kwargs.setdefault("_test_parser_files", FILES)
        pool = ParsePool(**kwargs)  # type: ignore[arg-type]
        pools.append(pool)
        return pool

    yield make
    for pool in pools:
        pool.close()


def _file(tmp_path: Path, name: str, size: int) -> Path:
    path = tmp_path / name
    path.write_bytes(b"x" * size)
    return path


def _grow(grow: int, hold_s: float) -> ParseOptions:
    return ParseOptions(settings={"test.grow_bytes": grow, "test.hold_s": hold_s})


@pytest.mark.slow
def test_parse_memory_limit_follows_the_input__ING_103(
    make_pool: Callable[..., ParsePool], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With a room of 48 MiB: a parse that grows 96 MiB over a tiny input fails
    `document_too_large` on every system, long before the fake would have answered, and the
    pool goes on; one that grows 16 MiB passes; and one that holds a 96 MiB input and grows
    16 MiB passes, since the limit is the room plus the input's size."""
    monkeypatch.setattr(parse_pool, "PARSE_MEMORY_BYTES", 48 * MIB)
    pool = make_pool()
    tiny = _file(tmp_path, "tiny.bin", 10)
    large = _file(tmp_path, "large.bin", 96 * MIB)
    before = pool.parse("test:grow", tiny, _grow(0, 0)).properties["pid"]
    with pytest.raises(RagError) as caught:
        pool.parse("test:grow", tiny, _grow(96 * MIB, HOLD_LONG_S))
    assert caught.value.code == "ING_PARSE_FAILED"
    assert caught.value.detail == {"format_id": "test:grow", "cause": "document_too_large"}
    small = pool.parse("test:grow", tiny, _grow(16 * MIB, 0.5)).properties
    assert small["grown"] == 16 * MIB and small["pid"] != before  # a new child
    big = pool.parse("test:grow", large, _grow(16 * MIB, 0.5)).properties
    assert big["grown"] == 16 * MIB and big["input"] == 96 * MIB


@pytest.mark.slow
def test_child_holding_memory_is_replaced_before_the_next_request__ING_103(
    make_pool: Callable[..., ParsePool], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Memory a child keeps after an answer (freed but held by the allocator, or kept by a
    library) is not the next document's: a child holding more than `HELD_MEMORY_BYTES` above
    where it stood when ready is replaced before its next request; one holding less is kept."""
    monkeypatch.setattr(parse_pool, "HELD_MEMORY_BYTES", 64 * MIB)
    pool = make_pool()
    tiny = _file(tmp_path, "tiny.bin", 10)

    def hold(size: int) -> object:
        return pool.parse("test:hold", tiny, ParseOptions(settings={"test.hold_bytes": size}))

    first = hold(8 * MIB).properties["pid"]  # type: ignore[attr-defined]
    assert hold(8 * MIB).properties["pid"] == first  # type: ignore[attr-defined]
    assert hold(128 * MIB).properties["pid"] == first  # type: ignore[attr-defined]
    after = hold(0).properties  # type: ignore[attr-defined]
    assert after["pid"] != first and after["held"] == 0


def test_memory_backstop_is_above_the_sampled_limit__ING_103() -> None:
    """The static limit (Linux's address space, the Windows job object) is a backstop: it is at
    least twice what the sampled limit lets a child reach for the largest default input (held
    memory, the room and a 100 MiB file; an address space is larger than the resident set), so
    it does not fire first for an input ING-020 allows."""
    reach = parse_pool.HELD_MEMORY_BYTES + parse_pool.PARSE_MEMORY_BYTES + MAX_FILE_BYTES_DEFAULT
    assert parse_pool.DEFAULT_MEMORY_LIMIT_BYTES >= 2 * reach
    assert parse_pool.PARSE_MEMORY_BYTES == (
        parse_pool.MEMORY_CAP_MULTIPLE * parse_pool.ANSWER_LIMIT_BYTES
    )


@pytest.mark.slow
def test_parse_memory_limit_counts_from_the_request__ING_103(
    make_pool: Callable[..., ParsePool], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The room is counted from where the child stood when the request was sent: after a request
    that left 64 MiB held (under `HELD_MEMORY_BYTES`, so the child is kept), a parse that grows
    48 MiB passes a room of 96 MiB, though the child is then 112 MiB above its memory at ready."""
    monkeypatch.setattr(parse_pool, "PARSE_MEMORY_BYTES", 96 * MIB)
    pool = make_pool()
    tiny = _file(tmp_path, "tiny.bin", 10)
    held = pool.parse("test:hold", tiny, ParseOptions(settings={"test.hold_bytes": 64 * MIB}))
    grown = pool.parse("test:grow", tiny, _grow(48 * MIB, 0.5)).properties
    assert grown["pid"] == held.properties["pid"] and grown["grown"] == 48 * MIB


_FORGED_READY = """\
import json, os, struct, sys, time
body = json.dumps({{"ready": True, "pid": {pid}}}).encode()
out = os.fdopen(1, "wb")
out.write(struct.pack(">Q", len(body)) + body)
out.flush()
time.sleep(60)
"""


@pytest.mark.slow
def test_ready_pid_outside_the_child_fails_the_start__ING_103(
    make_pool: Callable[..., ParsePool], tmp_path: Path
) -> None:
    """The process whose memory is sampled is the one the child reports ready with, so it must
    be the child or a process under it: a ready frame naming another process (here the test's
    own) fails the start, `spawn_failed`, rather than letting the child's memory go unwatched.
    The same script naming itself starts, and its request then times out."""
    import os

    def script(pid: str) -> Path:
        path = tmp_path / f"ready_{len(list(tmp_path.glob('ready_*')))}.py"
        path.write_text(_FORGED_READY.format(pid=pid), encoding="utf-8")
        return path

    tiny = _file(tmp_path, "tiny.bin", 10)
    foreign = make_pool(_test_parser_files=[script(str(os.getpid()))], timeout_s=1)
    with pytest.raises(RagError) as caught:
        foreign.parse("text", tiny, ParseOptions())
    assert caught.value.detail.get("cause") == "spawn_failed"
    own = make_pool(_test_parser_files=[script("os.getpid()")], timeout_s=1)
    with pytest.raises(RagError) as caught:
        own.parse("text", tiny, ParseOptions())
    assert caught.value.code == "ING_PARSE_TIMEOUT"


@pytest.mark.slow
def test_child_past_the_limit_is_stopped_at_once__ING_103(
    make_pool: Callable[..., ParsePool], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The child is stopped as soon as a sample finds it past the limit, before the pool tells
    its reader to leave and kills its tree, so it allocates nothing more meanwhile: the count of
    pieces the fake has made does not move after the stop (one write may be in flight)."""
    monkeypatch.setattr(parse_pool, "PARSE_MEMORY_BYTES", 48 * MIB)
    marker = tmp_path / "pieces"
    seen: list[int] = []
    real = parse_pool._suspend

    def spy(child: object) -> None:
        real(child)  # type: ignore[arg-type]
        seen.append(int(marker.read_text(encoding="utf-8")))

    monkeypatch.setattr(parse_pool, "_suspend", spy)
    pool = make_pool()
    tiny = _file(tmp_path, "tiny.bin", 10)
    options = ParseOptions(
        settings={
            "test.grow_bytes": 1024 * MIB,
            "test.hold_s": HOLD_LONG_S,
            "test.marker": str(marker),
            "test.piece_sleep_s": 0.001,
        }
    )
    with pytest.raises(RagError) as caught:
        pool.parse("test:grow", tiny, options)
    assert caught.value.detail.get("cause") == "document_too_large"
    assert len(seen) == 1
    after = int(marker.read_text(encoding="utf-8"))
    assert seen[0] <= after <= seen[0] + 1, (seen, after)


@pytest.mark.slow
def test_sample_of_a_gone_child_is_none__ING_103() -> None:
    """A child that ends while a request runs has no memory to sample: the sample is None, not
    an error, so the parse ends as the reader finds it (the pipe's end, `child_exited`). This
    holds for a process that is gone and, on POSIX, for one not yet reaped (a zombie: None, or
    nothing resident)."""
    import subprocess
    import sys
    import time
    import types
    from typing import cast

    import psutil

    def watched(proc: subprocess.Popen[bytes]) -> parse_pool._Child:
        return cast(parse_pool._Child, types.SimpleNamespace(process=psutil.Process(proc.pid)))

    proc = subprocess.Popen([sys.executable, "-c", "pass"])
    child = watched(proc)
    proc.wait()
    assert parse_pool._resident(child) is None
    if sys.platform != "win32":
        zombie = subprocess.Popen([sys.executable, "-c", "pass"])
        child = watched(zombie)
        try:
            deadline = time.monotonic() + PARSE_GENEROUS_TIMEOUT_S
            while psutil.Process(zombie.pid).status() != psutil.STATUS_ZOMBIE:
                assert time.monotonic() < deadline, "the process never ended"
                time.sleep(0.01)
            assert parse_pool._resident(child) in (None, 0)
        finally:
            zombie.wait()
