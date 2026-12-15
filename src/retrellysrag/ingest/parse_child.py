"""The parse child: one process of the parser pool (spec 03 ING-103; M1 P2 plan choice 4).

The pool starts it as `python -I -m retrellysrag.ingest.parse_child --timeout-s <s>
--memory-limit <bytes>`, in a private empty working directory, with the scrubbed environment of
SEC-090 (`ingest.parse_pool`). It speaks one protocol on its standard streams, each message one
frame: an 8-byte big-endian length, then that many bytes of UTF-8 JSON.

1. Once its modules are loaded and its limit set, it sends `{"ready": true, "pid": <pid>}`.
2. Each request is `{"format_id", "path", "options"}`: it reads the file at `path` (the acquired
   temporary copy), chooses the parser through `parsers.choose_parser` (the pin of
   `ingest.parsers.<format_id>`, ING-102; parser modules load by static import, SEC-305) and
   answers `{"ok": true, "result": <blocks.to_json>}`, or `{"ok": false, "code": <code>,
   "exception": <type name>}` when the parse raises: the error's code for a `RagError`, else
   `ING_PARSE_FAILED`. No exception text crosses: it may hold document text.

It never outlives its parent:

- Its stdin ends (the parent closed it or died), even inside a parse: a reader thread sees it
  and exits at once, `EXIT_STDIN_CLOSED`.
- A request runs `timeout_s + WATCHDOG_GRACE_S` (`parse_timeout_s` plus 10 s `[CAL]`): the
  watchdog thread exits, `EXIT_WATCHDOG` (the parent's own timeout kills it first when the
  parent is alive and running).
- A request frame over `REQUEST_LIMIT_BYTES`, or a frame cut short: exits, `EXIT_PROTOCOL`.
- A parser raises what no parse catches (`SystemExit`, `KeyboardInterrupt`): exits,
  `EXIT_ABORTED`.

Its threads are not daemon threads (MST-020): every way out of the loop ends the process with
`os._exit`, so no thread is left to keep it alive.

On Linux it sets its own address-space limit (`RLIMIT_AS`, soft and hard) to `--memory-limit`
before it reports ready, so a parser cannot raise it again; on Windows the pool's job object
holds the limit; macOS enforces no such limit (a known gap, plan choice 4). An allocation past
the limit raises `MemoryError`, which is answered like any exception.

The protocol keeps private copies of the standard streams; file descriptors 0 and 1 are pointed
at the null device and at stderr, so a library that reads stdin or prints cannot corrupt a frame.
`_channel` is the protocol's output stream, which a test parser may use to forge an answer.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import os
import queue
import struct
import sys
import threading
import time
from collections.abc import Mapping
from pathlib import Path
from typing import BinaryIO, NoReturn

from retrellysrag.ingest.blocks import ParseResult, to_json
from retrellysrag.ingest.formats import ParseOptions
from retrellysrag.ingest.parsers import Parser, choose_parser
from retrellysrag.model.errors import RagError

__all__ = [
    "EXIT_ABORTED",
    "EXIT_PROTOCOL",
    "EXIT_STDIN_CLOSED",
    "EXIT_WATCHDOG",
    "FRAME_HEADER",
    "REQUEST_LIMIT_BYTES",
    "WATCHDOG_GRACE_S",
    "main",
    "read_exact",
    "read_frame",
    "run_request",
    "serve",
    "write_frame",
]

FRAME_HEADER = struct.Struct(">Q")
REQUEST_LIMIT_BYTES = 1024 * 1024  # a request is a format id, a path and the parse options
# [CAL] plan choice 4: the child ends parse_timeout_s plus this into a request
WATCHDOG_GRACE_S = 10.0
EXIT_STDIN_CLOSED = 0
EXIT_WATCHDOG = 75
EXIT_PROTOCOL = 76
EXIT_ABORTED = 77  # the loop ended by an exception no parse catches (`SystemExit`, an interrupt)

_channel: BinaryIO | None = None


# --- frames -------------------------------------------------------------------------------------


def write_frame(stream: BinaryIO, body: bytes) -> None:
    """Write one frame and flush it."""
    stream.write(FRAME_HEADER.pack(len(body)))
    stream.write(body)
    stream.flush()


def read_exact(stream: BinaryIO, size: int) -> bytes | None:
    """Exactly `size` bytes, or None when the stream ends first."""
    parts: list[bytes] = []
    left = size
    while left:
        part = stream.read(left)
        if not part:
            return None
        parts.append(part)
        left -= len(part)
    return b"".join(parts)


def read_frame(stream: BinaryIO, limit: int) -> bytes | None:
    """One frame's body; None when the stream ends at a frame boundary. Raises `ValueError` for
    a frame over `limit` (its body is not read) and `EOFError` for a frame cut short."""
    head = read_exact(stream, FRAME_HEADER.size)
    if head is None:
        return None
    (size,) = FRAME_HEADER.unpack(head)
    if size > limit:
        raise ValueError(f"a frame of {size} bytes is over the limit of {limit}")
    body = read_exact(stream, size)
    if body is None:
        raise EOFError("the stream ended inside a frame")
    return body


# --- one request --------------------------------------------------------------------------------


def run_request(
    format_id: str,
    data: bytes,
    options: ParseOptions,
    extra_parsers: Mapping[str, Parser],
) -> ParseResult:
    """Parse `data` as `format_id`. `extra_parsers` (format id to parser) is empty in
    production; only a test's child script passes it (plan choice 4). The warnings of the
    parser choice (an extra passed over, a pin not available) come first in the result's."""
    parser = extra_parsers.get(format_id)
    warnings: tuple[str, ...] = ()
    if parser is None:
        choice = choose_parser(format_id, options)
        parser, warnings = choice.parser, choice.warnings
    result = parser.parse(data, options)
    if not isinstance(result, ParseResult):
        raise TypeError("a parser returned something other than a ParseResult")
    if warnings:
        result = dataclasses.replace(result, warnings=(*warnings, *result.warnings))
    return result


def _encode(payload: dict[str, object]) -> bytes:
    return json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")


def _answer(body: bytes, extra_parsers: Mapping[str, Parser]) -> bytes:
    """The answer frame's body for one request frame's body."""
    try:
        request = json.loads(body)
        if not isinstance(request, dict) or set(request) != {"format_id", "path", "options"}:
            raise ValueError("a request must hold format_id, path and options")
        format_id, path = request["format_id"], request["path"]
        if not isinstance(format_id, str) or not isinstance(path, str):
            raise ValueError("format_id and path must be text")
        options = ParseOptions.from_json(request["options"])
        result = run_request(format_id, Path(path).read_bytes(), options, extra_parsers)
        return _encode({"ok": True, "result": to_json(result)})
    except RagError as exc:
        return _encode({"ok": False, "code": exc.code, "exception": "RagError"})
    except Exception as exc:  # any failure of the parse is that document's (ING-103)
        return _encode({"ok": False, "code": "ING_PARSE_FAILED", "exception": type(exc).__name__})


# --- the watchdog and the stdin reader ----------------------------------------------------------


class _Watchdog:
    """Ends the process when an armed deadline passes."""

    def __init__(self) -> None:
        self._cond = threading.Condition()
        self._deadline: float | None = None

    def arm(self, seconds: float) -> None:
        with self._cond:
            self._deadline = time.monotonic() + seconds
            self._cond.notify()

    def disarm(self) -> None:
        with self._cond:
            self._deadline = None
            self._cond.notify()

    def run(self) -> None:
        with self._cond:
            while True:
                if self._deadline is None:
                    self._cond.wait()
                    continue
                left = self._deadline - time.monotonic()
                if left <= 0:
                    os._exit(EXIT_WATCHDOG)
                self._cond.wait(left)


def _read_requests(stream: BinaryIO, requests: queue.Queue[bytes]) -> NoReturn:
    """Hand each request frame to the main thread; end the process when stdin ends."""
    while True:
        try:
            body = read_frame(stream, REQUEST_LIMIT_BYTES)
        except (ValueError, EOFError, OSError):
            os._exit(EXIT_PROTOCOL)
        if body is None:
            os._exit(EXIT_STDIN_CLOSED)
        requests.put(body)


def _limit_memory(limit: int) -> None:
    """Linux: cap the address space at `limit` bytes, soft and hard (plan choice 4)."""
    if limit <= 0 or not sys.platform.startswith("linux"):
        return
    import resource

    hard = resource.getrlimit(resource.RLIMIT_AS)[1]
    if hard != resource.RLIM_INFINITY:
        limit = min(limit, hard)
    resource.setrlimit(resource.RLIMIT_AS, (limit, limit))


def _private_streams() -> tuple[BinaryIO, BinaryIO]:
    """The protocol's own copies of stdin and stdout; fds 0 and 1 then point at the null device
    and at stderr."""
    proto_in = os.fdopen(os.dup(0), "rb")
    proto_out = os.fdopen(os.dup(1), "wb")
    null = os.open(os.devnull, os.O_RDONLY)
    os.dup2(null, 0)
    os.close(null)
    os.dup2(2, 1)
    return proto_in, proto_out


def serve(argv: list[str], *, extra_parsers: Mapping[str, Parser]) -> NoReturn:
    """Run the child loop until stdin ends. `extra_parsers` is a test child's (see
    `run_request`)."""
    global _channel
    parser = argparse.ArgumentParser(prog="parse_child")
    parser.add_argument("--timeout-s", type=float, required=True)
    parser.add_argument("--memory-limit", type=int, required=True)
    args = parser.parse_args(argv)
    _limit_memory(args.memory_limit)
    proto_in, proto_out = _private_streams()
    _channel = proto_out
    watchdog = _Watchdog()
    threading.Thread(target=watchdog.run, name="parse-watchdog").start()
    requests: queue.Queue[bytes] = queue.Queue()
    threading.Thread(target=_read_requests, args=(proto_in, requests), name="parse-stdin").start()
    try:
        write_frame(proto_out, _encode({"ready": True, "pid": os.getpid()}))
        while True:
            body = requests.get()
            watchdog.arm(args.timeout_s + WATCHDOG_GRACE_S)
            answer = _answer(body, extra_parsers)
            try:
                write_frame(proto_out, answer)
            except OSError:  # the parent is gone
                os._exit(EXIT_STDIN_CLOSED)
            watchdog.disarm()
    finally:
        os._exit(EXIT_ABORTED)


def main() -> NoReturn:
    serve(sys.argv[1:], extra_parsers={})


if __name__ == "__main__":
    main()
