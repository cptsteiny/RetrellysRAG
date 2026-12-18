"""Test-only parsers for the parse pool (M1 P2 Task 16, ING-103; plan choice 4).

A `ParsePool` given this file first in `_test_parser_files` starts each child as
`python -I <this file> <child arguments>` instead of `python -I -m retrellysrag.ingest.parse_child`.
Run so, the file puts its own tree's `src` first on `sys.path` (so the child of a scratch worktree
runs that tree's code; `-I` ignores `PYTHONPATH`), loads any further files named after `--` (each
defines `FAKES`), and hands its parsers to the production loop, `parse_child.serve`. Production
code never loads a parser from a path (SEC-305): only this test file does, and the production
parent never passes the argument.

Each fake answers a format id that exists only in tests (`test:<name>`). The options a fake reads
are `ParseOptions.settings` keys under `test.`. A fake that must report its process writes a
marker file under `test.marker_dir`, named `<name>-<pid>.json`.

`test:regex` and `test:gil` hold the GIL inside one C call that never ends in a test's life (a
backtracking regular expression, a builtin sum), so no Python thread of the child runs meanwhile
(U12-F1). `test:escape` leaves a process outside the child's tree and process group that holds
the answer pipe open (U12-F3), then answers, so a test sets it up under a generous timeout and
times out a later request (U12-R5). `test:linger` leaves a process of the child's own group
running after it answers (U12-R3).
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

if __name__ == "__main__":  # the child's script: this tree's code first (see the docstring)
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from retrellysrag.ingest import parse_child  # noqa: E402
from retrellysrag.ingest.blocks import Block, ParseResult  # noqa: E402
from retrellysrag.ingest.formats import ParseOptions  # noqa: E402
from retrellysrag.model.errors import make_error  # noqa: E402

THIS_FILE = Path(__file__).resolve()
SLEEP_S = 3600  # a hang: far beyond any test


def _result(**properties: object) -> ParseResult:
    return ParseResult(
        blocks=(Block(kind="paragraph", text="ok", char_start=0, char_end=2),),
        text="ok",
        properties=properties,
    )


def _marker(options: ParseOptions, name: str, payload: dict[str, object]) -> None:
    folder = options.get("test.marker_dir")
    if not isinstance(folder, str):
        return
    path = Path(folder) / f"{name}-{os.getpid()}.json"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload), encoding="utf-8")
    os.replace(tmp, path)  # a reader never sees half a marker


def _forge(body: bytes) -> None:
    """Write one answer frame of our own on the protocol channel."""
    channel = parse_child._channel
    assert channel is not None
    parse_child.write_frame(channel, body)


class _Fake:
    name = "fake"
    version = "1"

    def __init__(self, run):  # type: ignore[no-untyped-def]
        self._run = run

    def parse(self, data: bytes, options: ParseOptions) -> ParseResult:
        return self._run(data, options)  # type: ignore[no-any-return]


def _env(data: bytes, options: ParseOptions) -> ParseResult:
    return _result(env=dict(os.environ))


def _probe(data: bytes, options: ParseOptions) -> ParseResult:
    import json as json_module

    rlimit_as: int | None = None  # the address-space limit; None when unlimited or no `resource`
    try:
        import resource
    except ImportError:  # Windows
        pass
    else:
        soft = resource.getrlimit(resource.RLIMIT_AS)[0]
        rlimit_as = None if soft == resource.RLIM_INFINITY else soft
    return _result(
        rlimit_as=rlimit_as,
        pid=os.getpid(),
        cwd=os.getcwd(),
        cwd_entries=sorted(os.listdir(".")),
        isolated=sys.flags.isolated,
        ignore_environment=sys.flags.ignore_environment,
        no_user_site=sys.flags.no_user_site,
        safe_path=sys.flags.safe_path,
        json_file=json_module.__file__,
    )


def _sleep(data: bytes, options: ParseOptions) -> ParseResult:
    """Hang. With `test.grandchild`, first start a process of its own (a sleeping Python), so
    a kill of only the child would leave it running; the marker lists the pids of this
    process's whole tree once the grandchild's interpreter runs, and on POSIX the process group
    of each (`groups`). With `test.own_session` too, that process leads a session of its own
    (POSIX): in the child's tree, not in its group."""
    import psutil

    if options.get("test.grandchild"):
        ready = Path(str(options.get("test.marker_dir"))) / f"grandchild-{os.getpid()}.ready"
        script = (
            "import pathlib, sys, time\n"
            "pathlib.Path(sys.argv[1]).write_text('up')\n"
            f"time.sleep({SLEEP_S})\n"
        )
        subprocess.Popen(
            [sys.executable, "-I", "-S", "-c", script, str(ready)],  # -S: a fast start
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=os.name == "posix" and bool(options.get("test.own_session")),
        )
        deadline = time.monotonic() + 60
        while not ready.exists():
            if time.monotonic() > deadline:
                raise TimeoutError("the grandchild did not start")
            time.sleep(0.05)
    me = psutil.Process()
    tree = [os.getpid(), *(p.pid for p in me.children(recursive=True))]
    groups = [os.getpgid(pid) for pid in tree] if os.name == "posix" else []
    marker = {"pid": os.getpid(), "ppid": os.getppid(), "tree": tree, "groups": groups}
    _marker(options, "sleep", marker)
    time.sleep(SLEEP_S)
    return _result()


def _regex(data: bytes, options: ParseOptions) -> ParseResult:
    """Catastrophic backtracking: `re` keeps the GIL for the whole match (about 2**60 steps)."""
    _marker(options, "regex", {"pid": os.getpid()})
    pattern = re.compile(r"(a+)+$")
    pattern.match("a" * 60 + "b")
    return _result()


def _gil(data: bytes, options: ParseOptions) -> ParseResult:
    """A builtin loop over 10**14 integers: one C call that keeps the GIL for days."""
    _marker(options, "gil", {"pid": os.getpid()})
    sum(range(10**14))
    return _result()


_ESCAPEE = (
    "import os, pathlib, sys, time\n"
    "pathlib.Path(sys.argv[1]).write_text(str(os.getpid()))\n"
    f"time.sleep({SLEEP_S})\n"
)
# Starts the escapee with every inheritable descriptor (the answer pipe among them), in a session
# of its own on POSIX unless argv[3] is "group", writes its pid and the escapee's to argv[1], and
# exits, so the escapee is left with no parent in the child's tree.
_INTERMEDIATE = (
    "import json, os, pathlib, subprocess, sys, time\n"
    "ready = pathlib.Path(sys.argv[1] + '.up')\n"
    "proc = subprocess.Popen([sys.executable, '-I', '-S', '-c', sys.argv[2], str(ready)],\n"
    "    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,\n"
    "    close_fds=False, start_new_session=os.name == 'posix' and sys.argv[3] != 'group')\n"
    "deadline = time.monotonic() + 60\n"
    "while not ready.exists() and time.monotonic() < deadline:\n"
    "    time.sleep(0.05)\n"
    "real = int(ready.read_text())\n"
    "pathlib.Path(sys.argv[1]).write_text(json.dumps(sorted({proc.pid, real})))\n"
)


def _escape(data: bytes, options: ParseOptions) -> ParseResult:
    """Leave a process that holds the answer pipe's write end but is neither in this child's
    tree nor in its process group (a daemonizing helper, or a compromised child on purpose),
    write the marker `escape-<pid>.json` with its pids, then answer. The setup starts two
    interpreters, so a test runs it under a generous timeout and lets a later request hang
    (U12-R5). With `test.same_group` the process stays in the child's process group (on POSIX),
    out of its tree only."""
    channel = parse_child._channel
    assert channel is not None
    os.set_inheritable(channel.fileno(), True)
    folder = Path(str(options.get("test.marker_dir")))
    pids_file = folder / f"escapee-{os.getpid()}.pids"
    subprocess.run(
        [
            sys.executable,
            "-I",
            "-S",
            "-c",
            _INTERMEDIATE,
            str(pids_file),
            _ESCAPEE,
            "group" if options.get("test.same_group") else "session",
        ],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=False,
        timeout=120,
    )
    os.set_inheritable(channel.fileno(), False)
    _marker(options, "escape", {"pid": os.getpid(), "escapee": json.loads(pids_file.read_text())})
    return _result()


def _linger(data: bytes, options: ParseOptions) -> ParseResult:
    """Start a sleeping Python in this child's process group and answer with its pid, leaving it
    running, as a parser's background helper might (U12-R3)."""
    member = subprocess.Popen(
        [sys.executable, "-I", "-S", "-c", f"import time; time.sleep({SLEEP_S})"],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return _result(member=member.pid)


def _overflow(data: bytes, options: ParseOptions) -> ParseResult:
    """A well-formed answer whose float field holds an integer past the float range: decoding
    it raises `OverflowError`, not `ValueError` (U12-F6)."""
    from retrellysrag.ingest.blocks import to_json

    answer = {"ok": True, "result": to_json(_result())}
    answer["result"]["blocks"][0]["ocr_confidence"] = "BIG"  # type: ignore[index]
    body = json.dumps(answer).replace('"BIG"', "1" + "0" * 400)
    _forge(body.encode())
    return _result(stale=True)


def _exit(data: bytes, options: ParseOptions) -> ParseResult:
    os._exit(3)


def _memory_error(data: bytes, options: ParseOptions) -> ParseResult:
    raise MemoryError


def _not_json(data: bytes, options: ParseOptions) -> ParseResult:
    # A garbage frame, then the loop's own answer: a pool that kept this child would read the
    # second frame as the answer to its next request.
    _forge(b"not json {")
    return _result(stale=True)


def _wrong_shape(data: bytes, options: ParseOptions) -> ParseResult:
    _forge(json.dumps({"ok": True, "result": {"blocks": "not a list"}}).encode())
    return _result(stale=True)


def _foreign_code(data: bytes, options: ParseOptions) -> ParseResult:
    # A well-formed error answer whose code a parse child may not send.
    answer = {"ok": False, "code": "STO_DB_CORRUPT", "exception": "X", "cause": "exception"}
    _forge(json.dumps(answer).encode())
    return _result(stale=True)


def _bad_name(data: bytes, options: ParseOptions) -> ParseResult:
    # An allowed code with an exception "name" that is free text.
    answer = {
        "ok": False,
        "code": "ING_PARSE_FAILED",
        "exception": "free text: a/b c",
        "cause": "exception",
    }
    _forge(json.dumps(answer).encode())
    return _result(stale=True)


def _foreign_cause(data: bytes, options: ParseOptions) -> ParseResult:
    # An allowed code and name with a cause that is not on the list: free text.
    answer = {
        "ok": False,
        "code": "ING_PARSE_FAILED",
        "exception": "RagError",
        "cause": "free text: the words of a document",
    }
    _forge(json.dumps(answer).encode())
    return _result(stale=True)


def _rag_cause(data: bytes, options: ParseOptions) -> ParseResult:
    # A parser's own `RagError` with the cause `test.cause` names (U16-F9).
    raise make_error("ING_PARSE_FAILED", detail={"cause": options.get("test.cause")})


def _system_exit(data: bytes, options: ParseOptions) -> ParseResult:
    raise SystemExit(4)


def _noisy(data: bytes, options: ParseOptions) -> ParseResult:
    """A parser that prints to stdout, writes to file descriptor 1 and reads stdin, as a
    careless library might: none of it may touch the protocol."""
    print("printed by a parser")
    sys.stdout.flush()
    os.write(1, b"written to fd 1 by a parser\n")
    read = sys.stdin.read()
    return _result(read=read)


def _deep(data: bytes, options: ParseOptions) -> ParseResult:
    # Valid JSON nested far past the decoder's recursion limit.
    depth = 200_000
    _forge(b'{"ok": true, "result": ' + b"[" * depth + b"]" * depth + b"}")
    return _result(stale=True)


def _claim(data: bytes, options: ParseOptions) -> ParseResult:
    """A frame header claiming `test.claim_bytes`; with `test.claim_body` that many bytes of
    garbage follow, otherwise the child hangs, so a parent that read past the header would
    wait for its timeout."""
    size = int(str(options.get("test.claim_bytes")))
    channel = parse_child._channel
    assert channel is not None
    channel.write(parse_child.FRAME_HEADER.pack(size))
    channel.flush()
    if options.get("test.claim_body"):
        chunk = b"x" * (1024 * 1024)
        left = size
        while left:
            part = chunk[: min(left, len(chunk))]
            channel.write(part)
            left -= len(part)
        channel.flush()
    time.sleep(SLEEP_S)
    return _result()


def _big(data: bytes, options: ParseOptions) -> ParseResult:
    size = int(str(options.get("test.size")))
    return ParseResult(blocks=(), text="x" * size)


def _alloc(data: bytes, options: ParseOptions) -> ParseResult:
    size = int(str(options.get("test.alloc_bytes")))
    block = bytearray(size)
    return _result(allocated=len(block))


def _rendezvous(data: bytes, options: ParseOptions) -> ParseResult:
    """Wait until `test.count` children have arrived: only children running at once can all
    arrive before the deadline."""
    folder = Path(str(options.get("test.marker_dir")))
    count = int(str(options.get("test.count")))
    (folder / f"arrived-{os.getpid()}").write_text("here", encoding="utf-8")
    deadline = time.monotonic() + 30
    while len(list(folder.glob("arrived-*"))) < count:
        if time.monotonic() > deadline:
            raise TimeoutError("the other children never arrived")
        time.sleep(0.05)
    return _result(pid=os.getpid())


FAKES = {
    "test:env": _Fake(_env),
    "test:probe": _Fake(_probe),
    "test:sleep": _Fake(_sleep),
    "test:exit": _Fake(_exit),
    "test:memory_error": _Fake(_memory_error),
    "test:not_json": _Fake(_not_json),
    "test:wrong_shape": _Fake(_wrong_shape),
    "test:foreign_code": _Fake(_foreign_code),
    "test:deep": _Fake(_deep),
    "test:bad_name": _Fake(_bad_name),
    "test:foreign_cause": _Fake(_foreign_cause),
    "test:rag_cause": _Fake(_rag_cause),
    "test:system_exit": _Fake(_system_exit),
    "test:noisy": _Fake(_noisy),
    "test:claim": _Fake(_claim),
    "test:big": _Fake(_big),
    "test:alloc": _Fake(_alloc),
    "test:rendezvous": _Fake(_rendezvous),
    "test:regex": _Fake(_regex),
    "test:gil": _Fake(_gil),
    "test:escape": _Fake(_escape),
    "test:linger": _Fake(_linger),
    "test:overflow": _Fake(_overflow),
}


def _load_more(paths: list[str]) -> dict[str, object]:
    """The `FAKES` of further test files (test code; SEC-305 binds `src/` only)."""
    import importlib.util

    found: dict[str, object] = {}
    for index, path in enumerate(paths):
        spec = importlib.util.spec_from_file_location(f"_parse_fakes_{index}", path)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        found.update(module.FAKES)
    return found


def main(argv: list[str]) -> None:
    if "--" in argv:
        cut = argv.index("--")
        argv, more = argv[:cut], argv[cut + 1 :]
    else:
        more = []
    parse_child.serve(argv, extra_parsers={**FAKES, **_load_more(more)})


if __name__ == "__main__":
    main(sys.argv[1:])
