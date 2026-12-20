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
   "exception": <type name>, "cause": <cause>}` when the parse raises (`failure_of`): for a
   `RagError` whose code a child may send (`CHILD_CODES`), that code, and its
   `detail["cause"]` when the cause is on the list `CHILD_CAUSES`, else `exception`; for a
   `MemoryError` (the static memory limit below) `ING_PARSE_FAILED`, `document_too_large`; for
   any other exception (a `RagError` of another code included) `ING_PARSE_FAILED` with the cause
   `exception`. No exception text crosses: it may hold document text, and so may a cause
   that is not on the list (U16-F9).
3. The answer is bounded by `ANSWER_LIMIT_BYTES` (64 MiB `[CAL]`, the pool's bound) twice
   (owner, U17-S1). The parse runs inside a `blocks.output_budget` of that size: every block,
   cell and other part is charged its size in the answer as the parser makes it, repeated
   fields included (a heading path, column names, an EPUB member name), and past the bound the
   parse fails `ING_PARSE_FAILED`, cause `answer_too_large`, before more is built, even when the
   parser caught the error. The answer is then written by `blocks.encode_json`, one block at a
   time with no copy of the whole result, each piece counted, escapes included, before it is
   built (U17-S4); past the bound it fails the same way. So a small document whose blocks repeat
   a long field cannot make the child build gigabytes. The pool refuses a larger frame at its
   header too.

It never outlives its parent by more than its watchdog's bound:

- Its stdin ends (the parent closed it or died), even inside a parse: a reader thread sees it
  and exits at once, `EXIT_STDIN_CLOSED`.
- A request runs `timeout_s + WATCHDOG_GRACE_S` (`parse_timeout_s` plus 10 s `[CAL]`): the
  watchdog thread exits, `EXIT_WATCHDOG` (the parent's own timeout kills it first when the
  parent is alive and running).
- A request frame over `REQUEST_LIMIT_BYTES`, or a frame cut short: exits, `EXIT_PROTOCOL`.
- A parser raises what no parse catches (`SystemExit`, `KeyboardInterrupt`), or a thread of the
  loop cannot start: exits, `EXIT_ABORTED`.
- A parse that holds the GIL in one C call (a backtracking regular expression, a builtin loop)
  stops both threads above. On POSIX each request also arms a real-time alarm (`setitimer`),
  `ALARM_LAG_S` after the watchdog's bound, with `SIGALRM` at its default action, so the kernel
  ends the child then, GIL or not (U12-F1). On Windows the pool's timeout and its job object
  end such a child.

On POSIX the pool starts the child as the leader of a new session and process group, and every
way the child ends itself (`_leave`) first kills that group, itself included, so a parser's own
processes do not outlive it; the child's status is then `SIGKILL`, not its exit code (U12-F2).
The alarm lags the watchdog so that, while the GIL is free, the watchdog's group kill comes
first; the alarm ends the child alone. A process that leaves the group (a new session) is out of
the child's reach. A child that does not lead its group (started by hand) ends only itself.

Its threads are not daemon threads (MST-020): every way out of the loop, a failure to set the
loop up included, ends the process with `os._exit`, so no thread is left to keep it alive.

Its memory is held to one limit on every system by the pool, which samples the child's resident
memory while a request runs (`parse_pool`, U17-T2): a parse that grows past a multiple of
`ANSWER_LIMIT_BYTES` plus its input's size is ended there and fails `document_too_large`. The
sampling runs in the parent, so a parser that holds the GIL in one C call cannot stall it. A
static limit stays as a backstop for one allocation faster than the sampling: on Linux the
child sets its own address-space limit (`RLIMIT_AS`, soft and hard) to `--memory-limit` before
it reports ready, so a parser cannot raise it again; on Windows the pool's job object holds it;
macOS has the sampled limit alone. An allocation past the static limit raises `MemoryError`,
answered `ING_PARSE_FAILED`, cause `document_too_large`.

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
import signal
import struct
import sys
import threading
import time
from collections.abc import Mapping
from pathlib import Path
from typing import BinaryIO, NoReturn

from retrellysrag.ingest.blocks import ParseResult, encode_json, output_budget
from retrellysrag.ingest.formats import ParseOptions
from retrellysrag.ingest.parsers import Parser, choose_parser
from retrellysrag.model.errors import RagError, make_error

__all__ = [
    "ALARM_LAG_S",
    "ANSWER_LIMIT_BYTES",
    "CHILD_CAUSES",
    "CHILD_CODES",
    "EXIT_ABORTED",
    "EXIT_PROTOCOL",
    "EXIT_STDIN_CLOSED",
    "EXIT_WATCHDOG",
    "FRAME_HEADER",
    "REQUEST_LIMIT_BYTES",
    "WATCHDOG_GRACE_S",
    "failure_of",
    "main",
    "read_exact",
    "read_frame",
    "run_request",
    "serve",
    "write_frame",
]

FRAME_HEADER = struct.Struct(">Q")
REQUEST_LIMIT_BYTES = 1024 * 1024  # a request is a format id, a path and the parse options
# [CAL] plan choice 4 (CH-101): the most bytes of an answer frame's body, and the output budget
# of one parse. Defined here once; the pool takes it from this module (`parse_pool` imports it).
ANSWER_LIMIT_BYTES = 64 * 1024**2
# [CAL] plan choice 4: the child ends parse_timeout_s plus this into a request
WATCHDOG_GRACE_S = 10.0
# [CAL] the POSIX alarm comes this long after the watchdog's bound: while the GIL is free the
# watchdog thread, which kills the whole group, wins (U12-F1, U12-F2)
ALARM_LAG_S = 2.0
EXIT_STDIN_CLOSED = 0
EXIT_WATCHDOG = 75
EXIT_PROTOCOL = 76
EXIT_ABORTED = 77  # the loop ended by an exception no parse catches (`SystemExit`, an interrupt)
_POSIX = os.name == "posix"

# The codes a child may answer with; any other is a malformed answer.
CHILD_CODES = frozenset({"ING_PARSE_FAILED", "ING_UNSUPPORTED_FORMAT", "ING_FILE_ENCRYPTED"})
# The causes a parser's `RagError` may carry across (U16-F9): fixed names the parsers raise,
# never text; any other cause crosses as `exception`. A parser that adds a cause adds it here;
# `tests/ingest/test_child_causes.py` scans the parser modules for causes missing (U16-R5).
CHILD_CAUSES = frozenset(
    {
        "exception",
        # Office (`parsers.office`) and SEC-092 (`security.zipcheck` reasons)
        "archive_total_size",
        "archive_ratio",
        "archive_member_name",
        "not_a_zip",
        "malformed_xml",
        "missing_part",
        "table_too_large",
        "document_too_large",  # also a `MemoryError` at the memory limit (U17-T2)
        # PDF (`parsers.pdf`): PDFium needs a password (`ING_FILE_ENCRYPTED`)
        "password_required",
        # RTF, JSON and YAML (`parsers.rtf`, `parsers.structured`)
        "not_rtf",
        "malformed_rtf",
        "malformed_json",
        "malformed_yaml",
        "too_deep",
        # HTML, EPUB and XML through `parsers.safe_lxml` (libxml2's limits, attribute count)
        "resource_limit",
        "too_many_attributes",
        # this module: an answer past ANSWER_LIMIT_BYTES (U17-R1)
        "answer_too_large",
    }
)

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
    parser choice (an extra passed over, a pin not available) come first in the result's. The
    parse runs inside an output budget of `ANSWER_LIMIT_BYTES` (module docstring); past it,
    raises `RagError` `ING_PARSE_FAILED`, `answer_too_large`, whatever the parser did with the
    error."""
    parser = extra_parsers.get(format_id)
    warnings: tuple[str, ...] = ()
    if parser is None:
        choice = choose_parser(format_id, options)
        parser, warnings = choice.parser, choice.warnings
    with output_budget(ANSWER_LIMIT_BYTES) as budget:
        try:
            result = parser.parse(data, options)
        finally:
            tripped = budget.tripped
    if tripped:
        raise make_error("ING_PARSE_FAILED", detail={"cause": "answer_too_large"})
    if not isinstance(result, ParseResult):
        raise TypeError("a parser returned something other than a ParseResult")
    if warnings:
        result = dataclasses.replace(result, warnings=(*warnings, *result.warnings))
    return result


def failure_of(exc: BaseException) -> tuple[str, str, str]:
    """The (code, exception type name, cause) a child answers for `exc` (module docstring)."""
    if isinstance(exc, MemoryError):  # the static memory limit (U17-T2)
        return "ING_PARSE_FAILED", type(exc).__name__, "document_too_large"
    if isinstance(exc, RagError) and exc.code in CHILD_CODES:
        cause = exc.detail.get("cause")
        listed = cause if isinstance(cause, str) and cause in CHILD_CAUSES else "exception"
        return exc.code, type(exc).__name__, listed
    return "ING_PARSE_FAILED", type(exc).__name__, "exception"


def _encode(payload: dict[str, object]) -> bytes:
    return json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")


_ANSWER_HEAD = b'{"ok": true, "result": '


def _encode_answer(result: ParseResult) -> bytes:
    """The success answer's bytes for `result`, the same as `_encode` gives for `{"ok": true,
    "result": to_json(result)}`; raises `RagError` `answer_too_large` before a piece that would
    pass `ANSWER_LIMIT_BYTES` is built (module docstring)."""
    return encode_json(result, limit=ANSWER_LIMIT_BYTES, head=_ANSWER_HEAD, tail=b"}")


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
        return _encode_answer(result)
    except Exception as exc:  # any failure of the parse is that document's (ING-103)
        code, name, cause = failure_of(exc)
        return _encode({"ok": False, "code": code, "exception": name, "cause": cause})


# --- ending: the group, the alarm, the watchdog and the stdin reader -----------------------------


def _leave(code: int) -> NoReturn:
    """End this process with `code`. On POSIX, when it leads its process group (the pool starts
    it so), the whole group is killed first, this process with it (module docstring)."""
    if _POSIX and os.getpgrp() == os.getpid():
        try:
            os.killpg(os.getpid(), signal.SIGKILL)
            # The kill of this process lands at its next system call (macOS delivers it late),
            # not after an exit with `code`: the status says the group was killed.
            time.sleep(1.0)
        except OSError:
            pass  # nothing left to kill but this process
    os._exit(code)


def _arm_alarm(seconds: float) -> None:
    """POSIX: the kernel ends this process `seconds` from now unless disarmed (0 disarms)."""
    if _POSIX:
        signal.setitimer(signal.ITIMER_REAL, seconds)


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
                    _leave(EXIT_WATCHDOG)
                self._cond.wait(left)


def _read_requests(stream: BinaryIO, requests: queue.Queue[bytes]) -> NoReturn:
    """Hand each request frame to the main thread; end the process when stdin ends."""
    while True:
        try:
            body = read_frame(stream, REQUEST_LIMIT_BYTES)
        except (ValueError, EOFError, OSError):
            _leave(EXIT_PROTOCOL)
        if body is None:
            _leave(EXIT_STDIN_CLOSED)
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
    bound = args.timeout_s + WATCHDOG_GRACE_S
    try:  # from here every way out ends the process (U12-F9)
        if _POSIX:
            signal.signal(signal.SIGALRM, signal.SIG_DFL)  # the kernel ends the process
        _limit_memory(args.memory_limit)
        proto_in, proto_out = _private_streams()
        _channel = proto_out
        watchdog = _Watchdog()
        threading.Thread(target=watchdog.run, name="parse-watchdog").start()
        requests: queue.Queue[bytes] = queue.Queue()
        reader = threading.Thread(
            target=_read_requests, args=(proto_in, requests), name="parse-stdin"
        )
        reader.start()
        write_frame(proto_out, _encode({"ready": True, "pid": os.getpid()}))
        while True:
            body = requests.get()
            watchdog.arm(bound)
            _arm_alarm(bound + ALARM_LAG_S)
            answer = _answer(body, extra_parsers)
            try:
                write_frame(proto_out, answer)
            except OSError:  # the parent is gone
                _leave(EXIT_STDIN_CLOSED)
            _arm_alarm(0)
            watchdog.disarm()
    finally:
        _leave(EXIT_ABORTED)


def main() -> NoReturn:
    serve(sys.argv[1:], extra_parsers={})


if __name__ == "__main__":
    main()
