"""The parser process pool (spec 03 ING-103; spec 15 SEC-090; M1 P2 plan choice 4).

Parsers run in `subprocess` children (`ingest.parse_child`), never in the worker's process and
never through `multiprocessing` (whose children inherit the parent's environment). Each child is
started as `python -I -m retrellysrag.ingest.parse_child` (isolated mode: no working directory
and no `PYTHON*` variable on its import path) with `security.subproc.scrubbed_env()` (SEC-090),
its working directory a private empty directory (SEC-220) under the pool's `work_dir` (the
corpus's temporary directory), its stderr the null device. On Windows it starts suspended with
`CREATE_NO_WINDOW`, joins the pool's job object (kill-on-close, a per-process memory limit) and
only then runs, so the interpreter the venv launcher starts is in the job too.

A request goes as one frame (`parse_child`'s protocol) naming the acquired temporary copy's path;
the answer is a frame of at most `answer_limit(input size)` = `max(64 MiB, 4 × input size)`
`[CAL]` bytes, refused at its header when larger, then decoded as JSON and shape-checked by
`blocks.from_json`. JSON, not pickle: a compromised child cannot run code in the parent.

What a request can end in (plan, "Error boundaries"):

- No answer within `timeout_s` (`ingest.limits.parse_timeout_s`), measured from the request:
  `ING_PARSE_TIMEOUT`, cause `timeout`. Fail the document, not retried.
- The child exits or its pipe breaks before answering: `ING_PARSE_FAILED`, cause
  `child_exited`. Fail, not retried.
- The child reports an exception (`MemoryError` at the memory limit included):
  `ING_PARSE_FAILED`, or the child's `ING_UNSUPPORTED_FORMAT`, cause `exception`. Fail, not
  retried.
- An answer that is not JSON, of the wrong shape, nested past the decoder's limit, or with an
  error code a child may not send (`CHILD_CODES`): `ING_PARSE_FAILED`, cause
  `malformed_answer`. Fail, not retried.
- An answer over the bound: `ING_PARSE_FAILED`, cause `answer_too_large`. Fail, not retried.
- A child that cannot be started (`OSError` at spawn or job assignment), or that ends or stays
  silent before it reports ready within `START_TIMEOUT_S`: `ING_PARSE_FAILED`, cause
  `spawn_failed`. **Retry** the document; the job counts spawn failures in a row (Task 29).

After any outcome but a good answer the child's whole tree is killed (`security.subproc.
kill_tree`) and its private directory removed; the next request starts a new child. A child found
dead before a request (killed while idle) is replaced first, since that is not the document's
fault. Each error's `detail` holds `format_id`, `cause` and, for a child's exception, its type
name; never a path or any document text.

`ParsePool` is thread-safe: `workers` children (the `ingest.parse_workers` value, `resolve_workers`)
serve as many callers at once; children start when work arrives. `close` (and leaving a `with`
block) kills every child's tree, a busy one included, removes the private directories and closes
the job object; a parse after `close` raises `RuntimeError`.

Its reader threads are not daemon threads (MST-020): each ends when its child answers or is
killed, and a killed child's tree is gone before `kill_tree` returns.

`InlineParseRunner` parses in the calling process through the same request code and JSON round
trip; it is for unit tests of later tasks only and has no isolation.
"""

from __future__ import annotations

import json
import logging
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import IO, Protocol

import psutil

from retrellysrag.ingest import parse_child
from retrellysrag.ingest.blocks import ParseResult, from_json, to_json
from retrellysrag.ingest.formats import ParseOptions
from retrellysrag.model.errors import RagError, make_error
from retrellysrag.security.files import private_dir
from retrellysrag.security.subproc import kill_tree, scrubbed_env

__all__ = [
    "ANSWER_FLOOR_BYTES",
    "ANSWER_INPUT_FACTOR",
    "CHILD_CODES",
    "DEFAULT_MEMORY_LIMIT_BYTES",
    "MAX_AUTO_WORKERS",
    "START_TIMEOUT_S",
    "InlineParseRunner",
    "ParsePool",
    "ParseRunner",
    "answer_limit",
    "resolve_workers",
]

_log = logging.getLogger(__name__)

DEFAULT_MEMORY_LIMIT_BYTES = 2 * 1024**3  # [CAL] plan choice 4
ANSWER_FLOOR_BYTES = 64 * 1024**2  # [CAL]
ANSWER_INPUT_FACTOR = 4  # [CAL]
MAX_AUTO_WORKERS = 4  # [CAL] ING-103
START_TIMEOUT_S = 60.0  # [CAL] a child's start-up, before it reports ready
KILL_WAIT_S = 10.0  # [CAL] how long a killed child's pipes are waited on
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


def answer_limit(input_size: int) -> int:
    """The largest answer accepted for an input of `input_size` bytes."""
    return max(ANSWER_FLOOR_BYTES, ANSWER_INPUT_FACTOR * input_size)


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


def _decode_answer(body: bytes) -> ParseResult | tuple[str, str]:
    """A child's answer: the result, or its error's (code, exception type name). Raises
    `ValueError` for anything else."""
    try:
        answer = json.loads(body)
        if not isinstance(answer, dict) or not isinstance(answer.get("ok"), bool):
            raise ValueError("an answer is an object with a boolean `ok`")
        if answer["ok"]:
            if set(answer) != {"ok", "result"}:
                raise ValueError("a result answer holds `ok` and `result` only")
            return from_json(answer["result"])
    except RecursionError as exc:  # nesting past the decoder's limit
        raise ValueError("an answer nested too deeply") from exc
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


# --- the pool -----------------------------------------------------------------------------------


@dataclass
class _Child:
    proc: subprocess.Popen[bytes]
    work_dir: Path


@dataclass
class _Slot:
    child: _Child | None = None


@dataclass
class _Box:
    """What a reader thread found: ("answer", body), ("too_large", size) or ("eof", None)."""

    found: list[tuple[str, object]] = field(default_factory=list)


def _read_answer(stream: IO[bytes], limit: int, box: _Box) -> None:
    try:
        head = parse_child.read_exact(stream, parse_child.FRAME_HEADER.size)  # type: ignore[arg-type]
        if head is None:
            box.found.append(("eof", None))
            return
        (size,) = parse_child.FRAME_HEADER.unpack(head)
        if size > limit:  # refused at the header: the body is never read or decoded
            box.found.append(("too_large", size))
            return
        body = parse_child.read_exact(stream, size)  # type: ignore[arg-type]
        box.found.append(("eof", None) if body is None else ("answer", body))
    except (OSError, ValueError):  # the pipe broke, or was closed by a kill
        box.found.append(("eof", None))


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
            size = os.stat(path).st_size
        except OSError:
            size = 0  # the child reports the missing file
        slot = self._idle.get()
        try:
            return self._parse_in(slot, format_id, request, answer_limit(size))
        finally:
            self._idle.put(slot)

    def close(self) -> None:
        """Kill every child's tree, a busy one too, remove their directories, close the job."""
        with self._lock:
            self._closed = True
            for slot in self._slots:
                self._discard(slot)
            if self._job is not None:
                self._job.close()
                self._job = None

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

    def _parse_in(self, slot: _Slot, format_id: str, request: bytes, limit: int) -> ParseResult:
        child = self._ready_child(slot, format_id)
        stdin, stdout = child.proc.stdin, child.proc.stdout
        assert stdin is not None and stdout is not None
        box = _Box()
        reader = threading.Thread(
            target=_read_answer, args=(stdout, limit, box), name="parse-answer"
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
            raise make_error(
                "ING_PARSE_TIMEOUT",
                detail={"format_id": format_id, "cause": "timeout", "timeout_s": self._timeout_s},
            )
        kind, value = box.found[0]
        if kind != "answer":
            self._retire(slot, child)
            raise _failed(format_id, "child_exited" if kind == "eof" else "answer_too_large")
        try:
            answer = _decode_answer(value)  # type: ignore[arg-type]
        except ValueError:
            self._retire(slot, child)
            raise _failed(format_id, "malformed_answer") from None
        if isinstance(answer, ParseResult):
            return answer
        self._retire(slot, child)
        code, name = answer
        raise make_error(
            code, detail={"format_id": format_id, "cause": "exception", "exception": name}
        )

    # -- children -------------------------------------------------------------------------------

    def _ready_child(self, slot: _Slot, format_id: str) -> _Child:
        """The slot's child, started (and replaced when found dead) and ready."""
        with self._lock:
            if self._closed:
                raise RuntimeError("the parse pool is closed")
            child = slot.child
            if child is not None and child.proc.poll() is not None:
                _log.debug("parse child found dead before a request; replaced")
                self._discard(slot)
                child = None
            if child is not None:
                return child
            try:
                child = self._spawn()
            except OSError as exc:
                raise _failed(format_id, "spawn_failed", exception=type(exc).__name__) from exc
            slot.child = child
        if not self._await_ready(child):
            self._retire(slot, child)
            raise _failed(format_id, "spawn_failed")
        return child

    def _spawn(self) -> _Child:
        """Start one child (the caller holds the lock). Raises `OSError`."""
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
                self._kill(child)
                raise OSError(f"the parse child could not join its job object: {exc}") from exc
        return child

    def _await_ready(self, child: _Child) -> bool:
        stdout = child.proc.stdout
        assert stdout is not None
        box = _Box()
        reader = threading.Thread(
            target=_read_answer,
            args=(stdout, parse_child.REQUEST_LIMIT_BYTES, box),
            name="parse-ready",
        )
        reader.start()
        reader.join(START_TIMEOUT_S)
        if reader.is_alive() or not box.found or box.found[0][0] != "answer":
            return False
        try:
            hello = json.loads(box.found[0][1])  # type: ignore[arg-type]
        except ValueError:
            return False
        return isinstance(hello, dict) and hello.get("ready") is True

    def _retire(self, slot: _Slot, child: _Child) -> None:
        """Kill `child` unless `close` (or another path) already has."""
        with self._lock:
            if slot.child is child:
                self._discard(slot)

    def _discard(self, slot: _Slot) -> None:
        """Kill the slot's child (the caller holds the lock)."""
        child, slot.child = slot.child, None
        if child is not None:
            self._kill(child)

    @staticmethod
    def _kill(child: _Child) -> None:
        try:
            kill_tree(child.proc.pid)
        except psutil.Error:
            _log.warning("a parse child's tree could not be killed")
        for pipe in (child.proc.stdin, child.proc.stdout):
            if pipe is not None:
                try:
                    pipe.close()
                except OSError:
                    pass
        try:
            child.proc.wait(timeout=KILL_WAIT_S)
        except subprocess.TimeoutExpired:
            _log.warning("a killed parse child did not end")
        shutil.rmtree(child.work_dir, ignore_errors=True)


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
