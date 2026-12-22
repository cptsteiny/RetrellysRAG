"""The parser process pool (spec 03 ING-103; spec 15 SEC-090; M1 P2 plan choice 4).

Parsers run in `subprocess` children (`ingest.parse_child`), never in the worker's process and
never through `multiprocessing` (whose children inherit the parent's environment). Each child is
started as `python -I -m retrellysrag.ingest.parse_child` (isolated mode: no working directory
and no `PYTHON*` variable on its import path) with `security.subproc.scrubbed_env()` (SEC-090),
its working directory a private empty directory (SEC-220) under the pool's `work_dir` (the
corpus's temporary directory), its stderr the null device. On Windows it starts suspended with
`CREATE_NO_WINDOW`, joins the pool's job object (kill-on-close, a per-process memory limit) and
only then runs, so the interpreter the venv launcher starts is in the job too. On POSIX it leads a
new session and process group, which the child kills whenever it ends itself (`parse_child`).

A request goes as one frame (`parse_child`'s protocol) naming the acquired temporary copy's path;
the answer is a frame of at most `ANSWER_LIMIT_BYTES` (64 MiB `[CAL]`, whatever the input's
size), refused at its header when larger, read into one buffer, then decoded as JSON,
shape-checked by `blocks.from_json` and its code unit tables rebuilt into unit blocks
(`codechunk.expand_units`, U18-F1), one answer at a time in the process (decoding takes about
25 times the answer's size, so four at once could take the 16 GB baseline; plan choice 4,
CH-101). JSON, not pickle: a compromised child cannot run code in the parent.

What a request can end in (plan, "Error boundaries"):

- No answer within `timeout_s` (`ingest.limits.parse_timeout_s`), measured from the request:
  `ING_PARSE_TIMEOUT`, cause `timeout`. Fail the document, not retried.
- The child exits or its pipe breaks before answering: `ING_PARSE_FAILED`, cause
  `child_exited`. Fail, not retried.
- The child's resident memory passes the memory limit (below) while it parses:
  `ING_PARSE_FAILED`, cause `document_too_large`. Fail, not retried.
- The child reports an exception (`MemoryError` at the static limit, cause
  `document_too_large`, included): `ING_PARSE_FAILED`, or the child's `ING_UNSUPPORTED_FORMAT`
  or `ING_FILE_ENCRYPTED` (CH-116),
  with the child's cause: a parser's own listed cause (`parse_child.CHILD_CAUSES`, for example
  `archive_ratio`), else `exception` (U16-F9). Fail, not retried; `ING_FILE_ENCRYPTED` is
  recorded as skipped `encrypted` (ING-022).
- An answer that is not JSON, of the wrong shape, nested past the decoder's limit, with a number
  past the float range, with an error code a child may not send (`CHILD_CODES`) or a cause that
  is not on the list; any failure to decode or shape-check the child's bytes:
  `ING_PARSE_FAILED`, cause `malformed_answer`. Fail, not retried.
- An answer over the bound: `ING_PARSE_FAILED`, cause `answer_too_large`. Fail, not retried.
- A child that cannot be started (`OSError` at spawn or job assignment), or that ends or stays
  silent before it reports ready within `START_TIMEOUT_S`: `ING_PARSE_FAILED`, cause
  `spawn_failed`. **Retry** the document; the job counts spawn failures in a row (Task 29).
- Anything that is neither the child's nor the document's: an interrupt or `SystemExit` raised
  in the caller's thread while it waits, or a reader thread that cannot start (`RuntimeError`, a
  thread limit). It propagates unchanged (U12-R2).

**The memory limit** (ING-103; owner, U17-T2), the same on every system. When a child reports
ready, the pool takes the pid it reports (the child itself, or on Windows the interpreter the venv
launcher starts under it; any other pid fails the start) and notes its resident memory. While a
request runs, the waiting caller samples that resident memory every `MEMORY_POLL_S` (0.01 s
`[CAL]`); past the memory as the request was sent plus `PARSE_MEMORY_BYTES` (8 times
`ANSWER_LIMIT_BYTES`, 512 MiB `[CAL]`) plus the input file's size, the parse is stopped at once
and ended. The parent samples, so a parser holding the child's GIL in a C call cannot stall the
check; the parent's own GIL can. The overshoot past the limit is what the child allocates
between two samples. With the parent free, that is one interval and the stop: a parser builds
at most a few hundred MiB a second (about 1 to 5 MiB an interval; 1 to 21 MiB past the limit
measured), and a single C allocation written at memory speed (about 20 GiB a second measured)
passes by up to some 200 MiB. While another thread of the parent holds the GIL in one long C
call, no sample is taken. The longest such hold on the pool's path is decoding another child's
answer (`json.loads` of up to 64 MiB, one at a time): measured at 0.20 s for an answer of block
objects and 0.36 s for one of integer columns (a code unit table), longer on a slower machine.
With 0.18 s stalls, a Markdown file of 2,000,000 paragraphs grew 151 MiB past the limit (669 MiB
against 518 MiB). At a C-level build rate (1 to 3 GB a second) one such stall can let a child
pass the limit by about 0.4 to 1 GB. That is the bound with more than one worker: on Linux and
Windows the static limit below still holds it; on macOS nothing else does (U17-Y1).
Resident memory counts what a child keeps of memory it freed, so a child idle with more than
`HELD_MEMORY_BYTES` (128 MiB `[CAL]`) above its memory at ready is replaced before its next
request, like a dead one (that memory is not the next document's). The static limit,
`memory_limit_bytes` (2 GiB `[CAL]`: Linux's address space, the Windows job object's commit), is a
backstop against an allocation faster than the sampling; it is at least twice what the sampled
limit lets a child reach with a 100 MiB input, and a user who raises `ingest.limits.max_file_bytes`
far past that meets it first, with the same failure. The pid sampled is checked at the start
only: should the child die and its number be reused, a sample reads another process until the
reader sees the pipe's end.

After any outcome but a good answer the child is retired: taken from its slot, killed, its
private directory removed; the next request starts a new child. A kill stops the child's process
group (POSIX), kills the tree under the child (`security.subproc.kill_tree` on each subtree, so a
process in another group is reached too), kills the group, which reaches the processes whose
parent died and which the tree no longer shows, and only then waits for the child and reaps it:
until the reap the child's pid still names its group, so the group kill cannot reach a process
that took that number since (U12-R3). A child found dead before a request (killed while idle) is
found so without reaping it, for the same reason, and is retired and replaced first, since that
is not the document's fault. Each error's `detail` holds `format_id`, `cause` and, for a child's
exception, its type name; never a path or any document text (a parser's other detail keys do not
cross).

`ParsePool` is thread-safe: `workers` children (the `ingest.parse_workers` value, `resolve_workers`)
serve as many callers at once; children start when work arrives. `close` (and leaving a `with`
block) kills every child's tree, a busy one included, removes the private directories and closes
the job object; a parse after `close` raises `RuntimeError`.

The pool lock guards only the slots and the closed flag: no kill, close or wait happens under it,
with one exception: a Windows child that cannot join the job object is killed under it, a new
suspended process with no tree and no reader, so that kill's waits end at once and are bounded.
A process that leaves the child's tree and group while holding the answer pipe (U12-F3) must not
hold the pool, so a child's stdout is never read through a blocking call: its reader thread polls
the raw pipe (`poll` on POSIX, `PeekNamedPipe` on Windows) every `READ_POLL_S` and reads only
what is there, and leaves when told to (the child's `stop` flag, set by a timeout, an exception
while waiting, or `close`).

The pool's invariant: every child it starts is either serving (in its slot, running, idle, no
reader in its pipe) or retired (out of every slot, its group and tree killed, its pipes closed
exactly once, its reader gone), whichever way a `parse` call ends. The pipes of a killed child
are closed by whichever of three is last done with it: the killer, the parse that held it
(`busy`), or its reader thread (`reading`); a reader enters the pipe only while it is still
open. So no reader ever polls a closed descriptor, which the process could reuse for another
file, and no parse uses a closed pipe. A parse waits at most `KILL_WAIT_S` for its reader to
leave; a reader that leaves later closes the pipes itself.

Its reader threads are not daemon threads (MST-020): each ends when its child answers, its pipe
ends, or it is told to leave, and every wait on one is bounded.

`InlineParseRunner` parses in the calling process through the same request code and JSON round
trip, and fails with the code and `detail` a child's answer gives (`parse_child.failure_of`); it
is for unit tests of later tasks only and has no isolation.
"""

from __future__ import annotations

import json
import logging
import os
import queue
import re
import select
import shutil
import signal
import subprocess
import sys
import threading
import time
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

import psutil

from retrellysrag.ingest import parse_child
from retrellysrag.ingest.blocks import ParseResult, from_json, to_json
from retrellysrag.ingest.codechunk import expand_units
from retrellysrag.ingest.formats import ParseOptions
from retrellysrag.model.errors import RagError, make_error
from retrellysrag.security.files import private_dir
from retrellysrag.security.subproc import kill_tree, scrubbed_env

__all__ = [
    "ANSWER_LIMIT_BYTES",
    "CHILD_CODES",
    "DEFAULT_MEMORY_LIMIT_BYTES",
    "HELD_MEMORY_BYTES",
    "MAX_AUTO_WORKERS",
    "MEMORY_CAP_MULTIPLE",
    "MEMORY_POLL_S",
    "PARSE_MEMORY_BYTES",
    "START_TIMEOUT_S",
    "InlineParseRunner",
    "ParsePool",
    "ParseRunner",
    "resolve_workers",
]

_log = logging.getLogger(__name__)

ANSWER_LIMIT_BYTES = parse_child.ANSWER_LIMIT_BYTES  # [CAL] plan choice 4 (CH-101), the child's
# The parse memory limit (owner, U17-T2; module docstring). A request may grow the child's
# resident memory by PARSE_MEMORY_BYTES plus its input's size. [CAL] 8: the heaviest honest
# documents measured with an answer near the cap grew 5.4 to 7.8 times it (an xlsx sheet, a PDF,
# a generated Python module, whose syntax tree alone is 145 bytes a byte of input).
MEMORY_CAP_MULTIPLE = 8
PARSE_MEMORY_BYTES = MEMORY_CAP_MULTIPLE * ANSWER_LIMIT_BYTES
# [CAL] a child holding more than this above where it stood when ready is replaced before its
# next request; every parser library loaded holds about 66 MiB
HELD_MEMORY_BYTES = 2 * ANSWER_LIMIT_BYTES
MEMORY_POLL_S = 0.01  # [CAL] how often a busy child's memory is sampled
# [CAL] plan choice 4: the static backstop (Linux address space, the Windows job object), at least
# twice what the sampled limit lets a child reach with a 100 MiB input
DEFAULT_MEMORY_LIMIT_BYTES = 2 * 1024**3
MAX_AUTO_WORKERS = 4  # [CAL] ING-103
START_TIMEOUT_S = 60.0  # [CAL] a child's start-up, before it reports ready
KILL_WAIT_S = 10.0  # [CAL] how long a killed child, and its reader, are waited on
READ_POLL_S = 0.05  # [CAL] how often a reader of a silent pipe checks its stop flag
READ_CHUNK_BYTES = 1024 * 1024  # the most one read takes: a body is held once, plus this
CHILD_CODES = parse_child.CHILD_CODES  # the codes a child may answer with
_TYPE_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_.]{0,99}")
_WINDOWS = sys.platform == "win32"
_CREATE_NO_WINDOW = 0x08000000
_CREATE_SUSPENDED = 0x00000004


class ParseRunner(Protocol):
    def parse(self, format_id: str, path: Path, options: ParseOptions) -> ParseResult:
        """Parse the file at `path` as `format_id`; raises `ING_PARSE_*` (or
        `ING_UNSUPPORTED_FORMAT`) as a `RagError`."""
        ...


def _cpu_count() -> int:
    return os.cpu_count() or 1


def resolve_workers(setting: int, *, cores: int | None = None) -> int:
    """The number of parse children for `ingest.parse_workers` (ING-103): a set value is used
    as it is; 0 means the cores minus one, at least 1 and at most `MAX_AUTO_WORKERS`."""
    if setting < 0:
        raise ValueError("ingest.parse_workers must be 0 or more")
    if setting:
        return setting
    count = _cpu_count() if cores is None else cores
    return max(1, min(MAX_AUTO_WORKERS, count - 1))


def _interpreter() -> str:
    return sys.executable


def _child_command(
    *, timeout_s: float, memory_limit_bytes: int, test_files: Sequence[Path] = ()
) -> list[str]:
    """The child's command line. With `test_files` (tests only) the first is run as the child's
    script and the rest follow `--` (`tests/support/parse_fakes.py`)."""
    entry = [str(test_files[0])] if test_files else ["-m", "retrellysrag.ingest.parse_child"]
    limits = ["--timeout-s", repr(float(timeout_s)), "--memory-limit", str(memory_limit_bytes)]
    rest = ["--", *(str(p) for p in test_files[1:])] if len(test_files) > 1 else []
    return [_interpreter(), "-I", *entry, *limits, *rest]  # one `-I` for both forms


def _encode_request(format_id: str, path: Path, options: ParseOptions) -> bytes:
    payload = {"format_id": format_id, "path": str(path), "options": options.to_json()}
    return json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")


_DECODE_LOCK = threading.Lock()  # one answer decoded at a time in the process (CH-101)


def _decode_answer(body: bytes | bytearray) -> ParseResult | tuple[str, str, str]:
    """A child's answer: the result, or its error's (code, exception type name, cause). Raises
    `ValueError` for anything else: every failure to decode or shape-check the child's bytes
    (nesting past the decoder's limit, a number past the float range, ...) is the child's."""
    with _DECODE_LOCK:
        try:
            return _decode(body)
        except ValueError:
            raise
        except Exception as exc:  # `RecursionError`, `OverflowError`, ... (U12-F6)
            raise ValueError(f"an answer that cannot be decoded ({type(exc).__name__})") from exc


def _decode(body: bytes | bytearray) -> ParseResult | tuple[str, str, str]:
    answer = json.loads(body)
    if not isinstance(answer, dict) or not isinstance(answer.get("ok"), bool):
        raise ValueError("an answer is an object with a boolean `ok`")
    if answer["ok"]:
        if set(answer) != {"ok", "result"}:
            raise ValueError("a result answer holds `ok` and `result` only")
        return expand_units(from_json(answer["result"]))
    code, name, cause = answer.get("code"), answer.get("exception"), answer.get("cause")
    if set(answer) != {"ok", "code", "exception", "cause"} or code not in CHILD_CODES:
        raise ValueError("an error answer with fields or a code a child may not send")
    if not isinstance(name, str) or not _TYPE_NAME.fullmatch(name):
        raise ValueError("an exception type name that is not a name")
    if not isinstance(cause, str) or cause not in parse_child.CHILD_CAUSES:
        raise ValueError("a cause that is not on the list")
    return code, name, cause


def _failed(format_id: str, cause: str, **more: object) -> RagError:
    return make_error("ING_PARSE_FAILED", detail={"format_id": format_id, "cause": cause, **more})


def _child_error(format_id: str, code: str, name: str, cause: str) -> RagError:
    """The error of a child's (or `InlineParseRunner`'s) failure answer."""
    return make_error(code, detail={"format_id": format_id, "cause": cause, "exception": name})


# --- Windows: the job object ------------------------------------------------------------------


class _Job:
    """A Windows job object: kill-on-close and a per-process memory limit. Its handle is the
    pool's only one, so it closes when the pool closes or the process dies, and every process in
    the job is then killed."""

    def __init__(self, memory_limit_bytes: int) -> None:
        import ctypes
        from ctypes import wintypes

        class BasicLimits(ctypes.Structure):
            _fields_ = [
                ("PerProcessUserTimeLimit", ctypes.c_int64),
                ("PerJobUserTimeLimit", ctypes.c_int64),
                ("LimitFlags", wintypes.DWORD),
                ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t),
                ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t),
                ("PriorityClass", wintypes.DWORD),
                ("SchedulingClass", wintypes.DWORD),
            ]

        class IoCounters(ctypes.Structure):
            _fields_ = [
                (name, ctypes.c_uint64)
                for name in (
                    "ReadOperationCount",
                    "WriteOperationCount",
                    "OtherOperationCount",
                    "ReadTransferCount",
                    "WriteTransferCount",
                    "OtherTransferCount",
                )
            ]

        class ExtendedLimits(ctypes.Structure):
            _fields_ = [
                ("BasicLimitInformation", BasicLimits),
                ("IoInfo", IoCounters),
                ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t),
            ]

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
        kernel32.CreateJobObjectW.restype = wintypes.HANDLE
        kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        kernel32.SetInformationJobObject.restype = wintypes.BOOL
        kernel32.SetInformationJobObject.argtypes = [
            wintypes.HANDLE,
            ctypes.c_int,
            ctypes.c_void_p,
            wintypes.DWORD,
        ]
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.AssignProcessToJobObject.restype = wintypes.BOOL
        kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        self._ctypes = ctypes
        self._kernel32 = kernel32
        handle = kernel32.CreateJobObjectW(None, None)
        if not handle:
            raise ctypes.WinError(ctypes.get_last_error())  # type: ignore[attr-defined]
        self._handle: int | None = handle
        limits = ExtendedLimits()
        flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if memory_limit_bytes > 0:
            flags |= 0x100  # JOB_OBJECT_LIMIT_PROCESS_MEMORY
            limits.ProcessMemoryLimit = memory_limit_bytes
        limits.BasicLimitInformation.LimitFlags = flags
        info_class = 9  # JobObjectExtendedLimitInformation
        size = ctypes.sizeof(limits)
        if not kernel32.SetInformationJobObject(handle, info_class, ctypes.byref(limits), size):
            error = ctypes.WinError(ctypes.get_last_error())  # type: ignore[attr-defined]
            self.close()
            raise error

    def assign(self, pid: int) -> None:
        ctypes, kernel32 = self._ctypes, self._kernel32
        access = 0x0100 | 0x0001  # PROCESS_SET_QUOTA | PROCESS_TERMINATE
        process = kernel32.OpenProcess(access, False, pid)
        if not process:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            if not kernel32.AssignProcessToJobObject(self._handle, process):
                raise ctypes.WinError(ctypes.get_last_error())
        finally:
            kernel32.CloseHandle(process)

    def close(self) -> None:
        if self._handle is not None:
            self._kernel32.CloseHandle(self._handle)
            self._handle = None


# --- reading a child's stdout without blocking ----------------------------------------------------


class _Stopped(Exception):
    """The reader was told to leave the pipe: its child was killed."""


_peek_named_pipe: object = None


def _waiting_windows(fd: int) -> int | None:
    """Windows: the bytes waiting in the pipe `fd`; None once every writer has closed it (or the
    pipe failed)."""
    global _peek_named_pipe
    import ctypes
    import msvcrt
    from ctypes import wintypes

    if _peek_named_pipe is None:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
        peek = kernel32.PeekNamedPipe
        peek.restype = wintypes.BOOL
        peek.argtypes = [
            wintypes.HANDLE,
            ctypes.c_void_p,
            wintypes.DWORD,
            ctypes.c_void_p,
            ctypes.POINTER(wintypes.DWORD),
            ctypes.c_void_p,
        ]
        _peek_named_pipe = peek
    waiting = wintypes.DWORD(0)
    handle = msvcrt.get_osfhandle(fd)  # type: ignore[attr-defined]
    if not _peek_named_pipe(handle, None, 0, None, ctypes.byref(waiting), None):  # type: ignore[operator]
        return None  # ERROR_BROKEN_PIPE: the writers are gone
    return int(waiting.value)


class _PipeReader:
    """Reads a child's stdout through its raw descriptor, never blocking for longer than
    `READ_POLL_S`, and raises `_Stopped` once `stop` is set (module docstring)."""

    def __init__(self, fd: int, stop: threading.Event) -> None:
        self._fd = fd
        self._stop = stop
        self._poll: select.poll | None = None
        if not _WINDOWS:
            self._poll = select.poll()
            self._poll.register(fd, select.POLLIN | select.POLLHUP | select.POLLERR)

    def _some(self, size: int) -> bytes:
        """Up to `size` bytes; b"" at the pipe's end."""
        size = min(size, READ_CHUNK_BYTES)
        while True:
            if self._stop.is_set():
                raise _Stopped
            if self._poll is not None:
                if self._poll.poll(READ_POLL_S * 1000):
                    return os.read(self._fd, size)
                continue
            waiting = _waiting_windows(self._fd)
            if waiting is None:
                return b""
            if waiting:
                return os.read(self._fd, min(size, waiting))
            self._stop.wait(READ_POLL_S)

    def fill(self, buffer: bytearray) -> bool:
        """Fill `buffer` from the pipe; False when the pipe ends first."""
        view = memoryview(buffer)
        got = 0
        while got < len(buffer):
            part = self._some(len(buffer) - got)
            if not part:
                return False
            view[got : got + len(part)] = part
            got += len(part)
        return True


@dataclass
class _Box:
    """What a reader thread found: ("answer", body), ("too_large", size), ("eof", None) or
    ("stopped", None)."""

    found: tuple[str, object] | None = None


def _read_answer(reader: _PipeReader, limit: int, box: _Box) -> None:
    try:
        head = bytearray(parse_child.FRAME_HEADER.size)
        if not reader.fill(head):
            box.found = ("eof", None)
            return
        (size,) = parse_child.FRAME_HEADER.unpack(head)
        if size > limit:  # refused at the header: the body is never read or decoded
            box.found = ("too_large", size)
            return
        body = bytearray(size)  # the body is held once (U12-F4)
        box.found = ("answer", body) if reader.fill(body) else ("eof", None)
    except _Stopped:
        box.found = ("stopped", None)
    except (OSError, ValueError):  # the pipe broke
        box.found = ("eof", None)


def _reader_main(child: _Child, reader: _PipeReader, limit: int, box: _Box) -> None:
    """A reader thread's body: it enters the pipe only while the pipe is open, and the last to
    leave a killed child closes its pipes (module docstring)."""
    with child.guard:
        if child.closed:  # retired before this thread ran: never touch the descriptor
            box.found = ("stopped", None)
            return
        child.reading = True
    try:
        _read_answer(reader, limit, box)
    finally:
        _settle(child, reading=False)


# --- the pool -----------------------------------------------------------------------------------


@dataclass
class _Child:
    proc: subprocess.Popen[bytes]
    work_dir: Path
    handle: psutil.Process | None = None  # POSIX: the child, watched without reaping it
    # The interpreter whose memory is sampled (on Windows the venv launcher's child), and its
    # resident memory when it reported ready.
    process: psutil.Process | None = None
    ready_rss: int = 0
    stop: threading.Event = field(default_factory=threading.Event)  # its reader leaves the pipe
    guard: threading.Lock = field(default_factory=threading.Lock)  # for the four flags below
    busy: bool = True  # a parse (or the start handshake) holds the child and uses its pipes
    reading: bool = False  # a reader thread is inside its stdout
    killed: bool = False
    closed: bool = False  # its pipes are closed, or are being closed


def _settle(
    child: _Child,
    *,
    busy: bool | None = None,
    reading: bool | None = None,
    killed: bool | None = None,
) -> None:
    """Change the child's flags. Whoever leaves a killed child with no parse holding it and no
    reader inside closes its pipes, once (module docstring)."""
    with child.guard:
        if busy is not None:
            child.busy = busy
        if reading is not None:
            child.reading = reading
        if killed is not None:
            child.killed = killed
        close = child.killed and not child.busy and not child.reading and not child.closed
        if close:
            child.closed = True
    if close:
        _close_pipes(child)


@dataclass
class _Slot:
    child: _Child | None = None


def _signal_group(pgid: int, signum: int) -> None:
    try:
        os.killpg(pgid, signum)
    except OSError:
        pass  # the group is gone


def _unreaped(child: _Child) -> bool:
    """POSIX: whether the child still holds its pid (running, or ended and not waited for), so
    its pid still names its process group. The check reaps nothing: `is_running` is true for a
    zombie, and false once the pid is free or another process's (psutil compares start times)."""
    return child.proc.returncode is None and child.handle is not None and child.handle.is_running()


def _has_ended(child: _Child) -> bool:
    """Whether the child has ended; on POSIX without reaping it (U12-R3)."""
    if _WINDOWS or child.handle is None:
        return child.proc.poll() is not None
    try:
        return not child.handle.is_running() or child.handle.status() == psutil.STATUS_ZOMBIE
    except psutil.NoSuchProcess:
        return True


def _kill_child_tree(pid: int, *, group: bool) -> None:
    """Kill the child `pid`, every process under it and, with `group` (POSIX, the child not yet
    reaped), its process group; the caller then reaps the child. The group is stopped first, so
    none of its members starts a process meanwhile; each subtree under the child is killed with
    `kill_tree`, which suspends each process before it reads its children (no wait there: a
    killed process stays a zombie while its stopped parent lives); then the group is killed while
    the child's pid still names it (U12-R3), the child with it (it leads its session, so it
    cannot leave that group), and the processes under it are waited for, at most `KILL_WAIT_S`.
    A subtree that cannot be killed does not stop the others, and the group is killed whatever
    the tree kill raised (U12-S1). Raises the first `psutil.Error` other than a process already
    gone, after the group kill."""
    if not group:
        kill_tree(pid)  # Windows: the venv launcher and the interpreter under it
        return
    _signal_group(pid, signal.SIGSTOP)
    below: list[psutil.Process] = []
    first: psutil.Error | None = None
    try:
        try:
            below = psutil.Process(pid).children()
        except psutil.NoSuchProcess:
            pass
        for process in below:
            try:
                kill_tree(process.pid, timeout_s=0)  # a process in another group is reached too
            except psutil.Error as exc:
                first = first or exc  # go on with the other subtrees
    finally:
        _signal_group(pid, signal.SIGKILL)  # the child, and members whose parent died
    psutil.wait_procs(below, timeout=KILL_WAIT_S)
    if first is not None:
        raise first


def _watch(child: _Child, pid: object) -> bool:
    """Take the process whose memory is sampled: the pid the child reported ready with, when it
    is the child itself or a process under it (on Windows the venv launcher starts the
    interpreter as its child); note its resident memory. False when it is neither, or is gone."""
    if isinstance(pid, bool) or not isinstance(pid, int):
        return False
    try:
        if pid != child.proc.pid:
            below = psutil.Process(child.proc.pid).children(recursive=True)
            if pid not in {p.pid for p in below}:
                return False
        process = psutil.Process(pid)
        child.ready_rss = process.memory_info().rss
    except psutil.NoSuchProcess:
        return False
    child.process = process
    return True


def _resident(child: _Child) -> int | None:
    """The child's resident memory now; None when it has none to sample (it is gone: its reader
    then finds the end of its pipe). Any other `psutil` error propagates."""
    if child.process is None:
        return None
    try:
        return int(child.process.memory_info().rss)
    except psutil.NoSuchProcess:
        return None


def _suspend(child: _Child) -> None:
    """Stop the child's interpreter where it is, so it allocates nothing more while the pool
    tells its reader to leave (up to `READ_POLL_S`) and kills its tree (`_kill`, which stops each
    process before it kills it). `psutil` checks the process is still the one it found."""
    if child.process is None:
        return
    try:
        child.process.suspend()
    except psutil.NoSuchProcess:
        pass  # gone already


def _holds_too_much(child: _Child) -> bool:
    """Whether an idle child holds more than `HELD_MEMORY_BYTES` above its memory when ready."""
    rss = _resident(child)
    return rss is not None and rss - child.ready_rss > HELD_MEMORY_BYTES


class ParsePool:
    """A `ParseRunner` over `workers` parse children (module docstring)."""

    def __init__(
        self,
        *,
        workers: int,
        timeout_s: float,
        work_dir: Path,
        memory_limit_bytes: int = DEFAULT_MEMORY_LIMIT_BYTES,
        _test_parser_files: Sequence[Path] = (),
    ) -> None:
        if timeout_s < 0:
            raise ValueError("timeout_s must be 0 or more")
        self.workers = resolve_workers(workers)
        self._timeout_s = float(timeout_s)
        self._work_dir = Path(work_dir)
        self._memory_limit = memory_limit_bytes
        self._test_files = tuple(Path(p) for p in _test_parser_files)
        self._lock = threading.Lock()
        self._closed = False
        self._job: _Job | None = None
        self._slots = [_Slot() for _ in range(self.workers)]
        self._idle: queue.Queue[_Slot] = queue.Queue()
        for slot in self._slots:
            self._idle.put(slot)

    # -- public ---------------------------------------------------------------------------------

    def parse(self, format_id: str, path: Path, options: ParseOptions) -> ParseResult:
        """Parse the file at `path` as `format_id` in a child (module docstring for the errors)."""
        if self._closed:
            raise RuntimeError("the parse pool is closed")
        request = _encode_request(format_id, Path(path), options)
        try:
            input_size = os.stat(path).st_size
        except OSError:
            input_size = 0  # the child cannot read it either, and answers so
        slot = self._idle.get()
        try:
            child = self._ready_child(slot, format_id)
            try:
                return self._request(child, format_id, request, input_size)
            except BaseException:
                self._retire(slot, child)  # every outcome but a good answer
                raise
            finally:
                self._release(child)
        finally:
            self._idle.put(slot)

    def close(self) -> None:
        """Kill every child's tree, a busy one too, remove their directories, close the job."""
        with self._lock:
            self._closed = True
            children = [slot.child for slot in self._slots if slot.child is not None]
            for slot in self._slots:
                slot.child = None
            for child in children:
                child.stop.set()  # a busy child's reader leaves its pipe now
            job, self._job = self._job, None
        for child in children:
            self._kill(child)
        if job is not None:
            job.close()

    def __enter__(self) -> ParsePool:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # -- tests ----------------------------------------------------------------------------------

    def _child_pids(self) -> list[int]:
        """The pids of the live children (on Windows, each venv launcher's)."""
        with self._lock:
            return [s.child.proc.pid for s in self._slots if s.child is not None]

    # -- one request ----------------------------------------------------------------------------

    def _exchange(
        self,
        child: _Child,
        *,
        name: str,
        limit: int,
        wait_s: float,
        request: bytes | None,
        memory_limit: int | None = None,
    ) -> tuple[str, object] | None:
        """Start a reader of the child's stdout, send `request` if there is one, and wait up to
        `wait_s` from now for one frame: the reader's finding, or None when the wait ran out.
        With `memory_limit`, the child's resident memory is sampled every `MEMORY_POLL_S` while
        it works, and past the limit the finding is ("memory", <bytes>). When the wait runs out,
        the limit is passed or anything is raised, the reader is told to leave and waited for
        (at most `KILL_WAIT_S`) before this returns or re-raises; the caller retires the child.
        Only a parse holding the child (`busy`) calls this."""
        stdin, stdout = child.proc.stdin, child.proc.stdout
        assert stdin is not None and stdout is not None
        box = _Box()
        reader = threading.Thread(
            target=_reader_main,
            args=(child, _PipeReader(stdout.fileno(), child.stop), limit, box),
            name=name,
        )
        deadline = time.monotonic() + wait_s
        try:
            reader.start()
            if request is not None:
                try:
                    parse_child.write_frame(stdin, request)  # type: ignore[arg-type]
                except OSError:
                    pass  # the child is gone: the reader sees the end of its stdout
            over: int | None = None
            while True:
                left = deadline - time.monotonic()
                if memory_limit is None:
                    reader.join(max(0.0, left))
                else:
                    reader.join(max(0.0, min(left, MEMORY_POLL_S)))
                if not reader.is_alive():
                    return box.found or ("eof", None)  # a reader that died found nothing
                if memory_limit is not None:
                    rss = _resident(child)
                    if rss is not None and rss > memory_limit:
                        _suspend(child)  # before the reader is told to leave and the kill
                        over = rss
                        break
                if time.monotonic() >= deadline:
                    break
        except BaseException:
            _stop_reader(child, reader)
            raise
        _stop_reader(child, reader)
        return None if over is None else ("memory", over)

    def _request(
        self, child: _Child, format_id: str, request: bytes, input_size: int
    ) -> ParseResult:
        """One request to a ready child: its result, or the request's `RagError`. The caller
        retires the child unless this returns. The memory limit counts from the child's resident
        memory as the request is sent (module docstring)."""
        start = _resident(child)
        found = self._exchange(
            child,
            name="parse-answer",
            limit=ANSWER_LIMIT_BYTES,
            wait_s=self._timeout_s,
            request=request,
            memory_limit=None if start is None else start + PARSE_MEMORY_BYTES + input_size,
        )
        if found is None:
            raise make_error(
                "ING_PARSE_TIMEOUT",
                detail={"format_id": format_id, "cause": "timeout", "timeout_s": self._timeout_s},
            )
        kind, value = found
        if kind == "memory":
            raise _failed(format_id, "document_too_large")
        if kind != "answer":
            raise _failed(format_id, "answer_too_large" if kind == "too_large" else "child_exited")
        try:
            answer = _decode_answer(value)  # type: ignore[arg-type]
        except ValueError:
            raise _failed(format_id, "malformed_answer") from None
        if isinstance(answer, ParseResult):
            return answer
        raise _child_error(format_id, *answer)

    # -- children -------------------------------------------------------------------------------

    def _ready_child(self, slot: _Slot, format_id: str) -> _Child:
        """The slot's child, started (and replaced when found dead) and ready, marked busy."""
        dead: _Child | None = None
        with self._lock:
            if self._closed:
                raise RuntimeError("the parse pool is closed")
            child = slot.child
            if child is not None and _has_ended(child):  # not reaped: see `_kill`
                _log.debug("parse child found dead before a request; replaced")
                dead, slot.child, child = child, None, None
            elif child is not None and _holds_too_much(child):
                _log.debug("parse child holding memory from earlier requests; replaced")
                dead, slot.child, child = child, None, None
            if child is not None:
                with child.guard:
                    child.busy = True
                return child
            try:
                child = self._spawn()
            except OSError as exc:
                spawn_error: OSError | None = exc
            else:
                spawn_error = None
                slot.child = child
        if dead is not None:
            try:
                self._kill(dead)
            except BaseException:  # an interrupt: the new child has not given its ready frame
                if child is not None:
                    self._retire(slot, child)
                    self._release(child)
                raise
        if spawn_error is not None:
            raise _failed(
                format_id, "spawn_failed", exception=type(spawn_error).__name__
            ) from spawn_error
        assert child is not None
        try:
            if not self._await_ready(child):
                raise _failed(format_id, "spawn_failed")
        except BaseException:
            self._retire(slot, child)  # a failed start, an interrupt, a thread that cannot start
            self._release(child)
            raise
        return child

    def _spawn(self) -> _Child:
        """Start one child, busy (the caller holds the lock). Raises `OSError`."""
        work_dir = self._work_dir / f"parse-{uuid.uuid4().hex}"
        private_dir(work_dir)
        argv = _child_command(
            timeout_s=self._timeout_s,
            memory_limit_bytes=self._memory_limit,
            test_files=self._test_files,
        )
        try:
            proc = subprocess.Popen(
                argv,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                cwd=work_dir,
                env=scrubbed_env(),
                creationflags=_CREATE_NO_WINDOW | _CREATE_SUSPENDED if _WINDOWS else 0,
                start_new_session=not _WINDOWS,  # its own process group (parse_child, U12-F2)
            )
        except BaseException:
            shutil.rmtree(work_dir, ignore_errors=True)
            raise
        child = _Child(proc, work_dir)
        if not _WINDOWS:
            try:  # our unwaited child has a process entry (a zombie at worst)
                child.handle = psutil.Process(proc.pid)
            except psutil.Error:
                pass  # never seen: the child is then watched by `poll`, which reaps it
        if _WINDOWS:
            try:
                if self._job is None:
                    self._job = _Job(self._memory_limit)
                self._job.assign(proc.pid)
                psutil.Process(proc.pid).resume()
            except (OSError, psutil.Error) as exc:
                # A new, suspended process with no tree and no reader: its kill does not wait.
                child.busy = False
                self._kill(child)
                raise OSError(f"the parse child could not join its job object: {exc}") from exc
        return child

    def _await_ready(self, child: _Child) -> bool:
        """Whether the child reported ready within `START_TIMEOUT_S`."""
        found = self._exchange(
            child,
            name="parse-ready",
            limit=parse_child.REQUEST_LIMIT_BYTES,
            wait_s=START_TIMEOUT_S,
            request=None,
        )
        if found is None or found[0] != "answer":
            return False
        try:
            hello = json.loads(found[1])  # type: ignore[arg-type]
        except ValueError:
            return False
        if not isinstance(hello, dict) or hello.get("ready") is not True:
            return False
        return _watch(child, hello.get("pid"))

    def _retire(self, slot: _Slot, child: _Child) -> None:
        """Kill `child` unless `close` has taken it (and kills it itself)."""
        with self._lock:
            mine = slot.child is child
            if mine:
                slot.child = None
        if mine:
            self._kill(child)

    @staticmethod
    def _release(child: _Child) -> None:
        """The parse that held `child` is done with it (module docstring: who closes the pipes)."""
        _settle(child, busy=False)

    @staticmethod
    def _kill(child: _Child) -> None:
        """Kill the child's tree and group (outside the pool lock), then reap it, close its pipes
        when no parse holds it and no reader is inside, and remove its directory. A reader still
        in the pipe was told to leave by the caller (`_exchange`, `close`)."""
        try:
            if _WINDOWS or (child.handle is None and child.proc.returncode is None):
                _kill_child_tree(child.proc.pid, group=False)  # no handle: the pid is unwaited
            elif _unreaped(child):
                _kill_child_tree(child.proc.pid, group=True)
            # Otherwise the pid is no longer the child's: nothing is killed by number (U12-S3).
        except psutil.Error:
            _log.warning("a parse child's tree could not be killed")
        _settle(child, killed=True)
        try:
            child.proc.wait(timeout=KILL_WAIT_S)  # the reap: only after the group kill (U12-R3)
        except subprocess.TimeoutExpired:
            _log.warning("a killed parse child did not end")
        shutil.rmtree(child.work_dir, ignore_errors=True)


def _stop_reader(child: _Child, reader: threading.Thread) -> None:
    """Tell the reader to leave its pipe and wait for it, at most `KILL_WAIT_S`."""
    child.stop.set()
    try:
        reader.join(KILL_WAIT_S)
    except RuntimeError:
        pass  # it never started


def _close_pipes(child: _Child) -> None:
    for pipe in (child.proc.stdin, child.proc.stdout):
        if pipe is not None:
            try:
                pipe.close()
            except OSError:
                pass


class InlineParseRunner:
    """A `ParseRunner` that parses in this process, for unit tests of later tasks only: the
    production parse code, the same JSON round trip and the same error codes, no isolation."""

    def parse(self, format_id: str, path: Path, options: ParseOptions) -> ParseResult:
        try:
            data = Path(path).read_bytes()
            result = parse_child.run_request(format_id, data, options, {})
            return expand_units(from_json(json.loads(json.dumps(to_json(result)))))
        except Exception as exc:  # the child's answer for it, so the detail is the pool's
            raise _child_error(format_id, *parse_child.failure_of(exc)) from exc
