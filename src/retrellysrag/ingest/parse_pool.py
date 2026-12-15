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
size), refused at its header when larger, read into one buffer, then decoded as JSON and
shape-checked by `blocks.from_json`, one answer at a time in the process (decoding takes about
25 times the answer's size, so four at once could take the 16 GB baseline; plan choice 4,
CH-101). JSON, not pickle: a compromised child cannot run code in the parent.

What a request can end in (plan, "Error boundaries"):

- No answer within `timeout_s` (`ingest.limits.parse_timeout_s`), measured from the request:
  `ING_PARSE_TIMEOUT`, cause `timeout`. Fail the document, not retried.
- The child exits or its pipe breaks before answering: `ING_PARSE_FAILED`, cause
  `child_exited`. Fail, not retried.
- The child reports an exception (`MemoryError` at the memory limit included):
  `ING_PARSE_FAILED`, or the child's `ING_UNSUPPORTED_FORMAT`, cause `exception`. Fail, not
  retried.
- An answer that is not JSON, of the wrong shape, nested past the decoder's limit, with a number
  past the float range, or with an error code a child may not send (`CHILD_CODES`); any failure
  to decode or shape-check the child's bytes: `ING_PARSE_FAILED`, cause `malformed_answer`.
  Fail, not retried.
- An answer over the bound: `ING_PARSE_FAILED`, cause `answer_too_large`. Fail, not retried.
- A child that cannot be started (`OSError` at spawn or job assignment), or that ends or stays
  silent before it reports ready within `START_TIMEOUT_S`: `ING_PARSE_FAILED`, cause
  `spawn_failed`. **Retry** the document; the job counts spawn failures in a row (Task 29).

After any outcome but a good answer the child is killed and its private directory removed; the
next request starts a new child. A kill stops the child's process group (POSIX), kills its whole
tree (`security.subproc.kill_tree`), then kills what is left of the group: the processes whose
parent died, which the tree no longer shows. A child found dead before a request (killed while
idle) is replaced first, since that is not the document's fault. Each error's `detail` holds
`format_id`, `cause` and, for a child's exception, its type name; never a path or any document
text.

`ParsePool` is thread-safe: `workers` children (the `ingest.parse_workers` value, `resolve_workers`)
serve as many callers at once; children start when work arrives. `close` (and leaving a `with`
block) kills every child's tree, a busy one included, removes the private directories and closes
the job object; a parse after `close` raises `RuntimeError`.

The pool lock guards only the slots and the closed flag: no kill, close or wait happens under it.
A process that leaves the child's tree and group while holding the answer pipe (U12-F3) must not
hold the pool, so a child's stdout is never read through a blocking call: its reader thread polls
the raw pipe (`poll` on POSIX, `PeekNamedPipe` on Windows) every `READ_POLL_S` and reads only
what is there, and leaves when its child is killed (the child's `stop` flag). The pipes are
closed by whoever is last done with the child, the killer or the parse that held it, and only
once its reader has left, so no reader ever holds a closed descriptor.

Its reader threads are not daemon threads (MST-020): each ends when its child answers, its pipe
ends, or its child is killed, and every wait on one is bounded.

`InlineParseRunner` parses in the calling process through the same request code and JSON round
trip; it is for unit tests of later tasks only and has no isolation.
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
from retrellysrag.ingest.formats import ParseOptions
from retrellysrag.model.errors import RagError, make_error
from retrellysrag.security.files import private_dir
from retrellysrag.security.subproc import kill_tree, scrubbed_env

__all__ = [
    "ANSWER_LIMIT_BYTES",
    "CHILD_CODES",
    "DEFAULT_MEMORY_LIMIT_BYTES",
    "MAX_AUTO_WORKERS",
    "START_TIMEOUT_S",
    "InlineParseRunner",
    "ParsePool",
    "ParseRunner",
    "resolve_workers",
]

_log = logging.getLogger(__name__)

DEFAULT_MEMORY_LIMIT_BYTES = 2 * 1024**3  # [CAL] plan choice 4
ANSWER_LIMIT_BYTES = 64 * 1024**2  # [CAL] plan choice 4 (CH-101)
MAX_AUTO_WORKERS = 4  # [CAL] ING-103
START_TIMEOUT_S = 60.0  # [CAL] a child's start-up, before it reports ready
KILL_WAIT_S = 10.0  # [CAL] how long a killed child, and its reader, are waited on
READ_POLL_S = 0.05  # [CAL] how often a reader of a silent pipe checks its stop flag
READ_CHUNK_BYTES = 1024 * 1024  # the most one read takes: a body is held once, plus this
# The codes a child may answer with; any other is a malformed answer.
CHILD_CODES = frozenset({"ING_PARSE_FAILED", "ING_UNSUPPORTED_FORMAT"})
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


def _decode_answer(body: bytes | bytearray) -> ParseResult | tuple[str, str]:
    """A child's answer: the result, or its error's (code, exception type name). Raises
    `ValueError` for anything else: every failure to decode or shape-check the child's bytes
    (nesting past the decoder's limit, a number past the float range, ...) is the child's."""
    with _DECODE_LOCK:
        try:
            return _decode(body)
        except ValueError:
            raise
        except Exception as exc:  # `RecursionError`, `OverflowError`, ... (U12-F6)
            raise ValueError(f"an answer that cannot be decoded ({type(exc).__name__})") from exc


def _decode(body: bytes | bytearray) -> ParseResult | tuple[str, str]:
    answer = json.loads(body)
    if not isinstance(answer, dict) or not isinstance(answer.get("ok"), bool):
        raise ValueError("an answer is an object with a boolean `ok`")
    if answer["ok"]:
        if set(answer) != {"ok", "result"}:
            raise ValueError("a result answer holds `ok` and `result` only")
        return from_json(answer["result"])
    code, name = answer.get("code"), answer.get("exception")
    if set(answer) != {"ok", "code", "exception"} or code not in CHILD_CODES:
        raise ValueError("an error answer with fields or a code a child may not send")
    if not isinstance(name, str) or not _TYPE_NAME.fullmatch(name):
        raise ValueError("an exception type name that is not a name")
    return code, name


def _failed(format_id: str, cause: str, **more: object) -> RagError:
    return make_error("ING_PARSE_FAILED", detail={"format_id": format_id, "cause": cause, **more})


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


# --- the pool -----------------------------------------------------------------------------------


@dataclass
class _Child:
    proc: subprocess.Popen[bytes]
    work_dir: Path
    stop: threading.Event = field(default_factory=threading.Event)  # set by a kill
    guard: threading.Lock = field(default_factory=threading.Lock)  # for the two flags below
    busy: bool = True  # a parse (or the start handshake) holds the child
    killed: bool = False


@dataclass
class _Slot:
    child: _Child | None = None


def _signal_group(pgid: int, signum: int) -> None:
    try:
        os.killpg(pgid, signum)
    except OSError:
        pass  # the group is gone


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
        slot = self._idle.get()
        try:
            child = self._ready_child(slot, format_id)
            reader_left = True
            try:
                result, reader_left = self._request(slot, child, format_id, request)
                return result
            except _RequestFailed as failed:
                reader_left = failed.reader_left
                raise failed.error from None
            finally:
                self._release(child, reader_left=reader_left)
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

    def _request(
        self, slot: _Slot, child: _Child, format_id: str, request: bytes
    ) -> tuple[ParseResult, bool]:
        """One request to a ready child: the result and whether its reader has left the pipe;
        raises `_RequestFailed`."""
        stdin, stdout = child.proc.stdin, child.proc.stdout
        assert stdin is not None and stdout is not None
        box = _Box()
        reader = threading.Thread(
            target=_read_answer,
            args=(_PipeReader(stdout.fileno(), child.stop), ANSWER_LIMIT_BYTES, box),
            name="parse-answer",
        )
        deadline = time.monotonic() + self._timeout_s
        reader.start()
        try:
            parse_child.write_frame(stdin, request)  # type: ignore[arg-type]
        except OSError:
            pass  # the child is gone: the reader sees the end of its stdout
        reader.join(max(0.0, deadline - time.monotonic()))
        if reader.is_alive():
            self._retire(slot, child)
            reader.join(KILL_WAIT_S)
            error = make_error(
                "ING_PARSE_TIMEOUT",
                detail={"format_id": format_id, "cause": "timeout", "timeout_s": self._timeout_s},
            )
            raise _RequestFailed(error, reader_left=not reader.is_alive())
        kind, value = box.found or ("eof", None)  # a reader that died found nothing
        if kind != "answer":
            self._retire(slot, child)
            cause = "answer_too_large" if kind == "too_large" else "child_exited"
            raise _RequestFailed(_failed(format_id, cause))
        try:
            answer = _decode_answer(value)  # type: ignore[arg-type]
        except ValueError:
            self._retire(slot, child)
            raise _RequestFailed(_failed(format_id, "malformed_answer")) from None
        if isinstance(answer, ParseResult):
            return answer, True
        self._retire(slot, child)
        code, name = answer
        error = make_error(
            code, detail={"format_id": format_id, "cause": "exception", "exception": name}
        )
        raise _RequestFailed(error)

    # -- children -------------------------------------------------------------------------------

    def _ready_child(self, slot: _Slot, format_id: str) -> _Child:
        """The slot's child, started (and replaced when found dead) and ready, marked busy."""
        dead: _Child | None = None
        with self._lock:
            if self._closed:
                raise RuntimeError("the parse pool is closed")
            child = slot.child
            if child is not None and child.proc.poll() is not None:
                _log.debug("parse child found dead before a request; replaced")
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
            self._kill(dead)
        if spawn_error is not None:
            raise _failed(
                format_id, "spawn_failed", exception=type(spawn_error).__name__
            ) from spawn_error
        assert child is not None
        ready, reader_left = self._await_ready(child)
        if not ready:
            self._retire(slot, child)
            self._release(child, reader_left=reader_left)
            raise _failed(format_id, "spawn_failed")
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

    def _await_ready(self, child: _Child) -> tuple[bool, bool]:
        """Whether the child reported ready within `START_TIMEOUT_S`, and whether the reader has
        left its pipe."""
        stdout = child.proc.stdout
        assert stdout is not None
        box = _Box()
        reader = threading.Thread(
            target=_read_answer,
            args=(
                _PipeReader(stdout.fileno(), child.stop),
                parse_child.REQUEST_LIMIT_BYTES,
                box,
            ),
            name="parse-ready",
        )
        reader.start()
        reader.join(START_TIMEOUT_S)
        if reader.is_alive():
            child.stop.set()
            reader.join(KILL_WAIT_S)
            return False, not reader.is_alive()
        if box.found is None or box.found[0] != "answer":
            return False, True
        try:
            hello = json.loads(box.found[1])  # type: ignore[arg-type]
        except ValueError:
            return False, True
        return isinstance(hello, dict) and hello.get("ready") is True, True

    def _retire(self, slot: _Slot, child: _Child) -> None:
        """Kill `child` unless `close` has taken it (and kills it itself)."""
        with self._lock:
            mine = slot.child is child
            if mine:
                slot.child = None
        if mine:
            self._kill(child)

    @staticmethod
    def _release(child: _Child, *, reader_left: bool) -> None:
        """The parse that held `child` is done with it; it closes the pipes of a killed child.
        A reader still in the pipe (never seen) keeps the child held, so no one closes them."""
        if not reader_left:
            _log.warning("a parse child's reader did not leave its pipe; its pipes stay open")
            return
        with child.guard:
            child.busy = False
            close_now = child.killed
        if close_now:
            _close_pipes(child)

    @staticmethod
    def _kill(child: _Child) -> None:
        """Kill the child's group and tree (outside the pool lock), close its pipes unless a
        parse still holds it, wait for it and remove its directory."""
        child.stop.set()
        pid = child.proc.pid
        group = not _WINDOWS and child.proc.returncode is None  # unreaped: its pid is its group's
        if group:
            _signal_group(pid, signal.SIGSTOP)  # nothing in the group starts a process meanwhile
        try:
            kill_tree(pid)
        except psutil.Error:
            _log.warning("a parse child's tree could not be killed")
        if group:
            _signal_group(pid, signal.SIGKILL)  # members whose parent died: not in the tree
        with child.guard:
            child.killed = True
            close_now = not child.busy
        if close_now:
            _close_pipes(child)
        try:
            child.proc.wait(timeout=KILL_WAIT_S)
        except subprocess.TimeoutExpired:
            _log.warning("a killed parse child did not end")
        shutil.rmtree(child.work_dir, ignore_errors=True)


class _RequestFailed(Exception):
    """A request's error, and whether its reader has left the pipe."""

    def __init__(self, error: RagError, *, reader_left: bool = True) -> None:
        super().__init__(error.code)
        self.error = error
        self.reader_left = reader_left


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
            return from_json(json.loads(json.dumps(to_json(result))))
        except RagError as exc:
            if exc.code in CHILD_CODES:
                raise
            raise _failed(format_id, "exception", exception="RagError") from exc
        except Exception as exc:
            raise _failed(format_id, "exception", exception=type(exc).__name__) from exc
