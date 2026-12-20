"""Test-only parsers that use memory, for the parse process's memory limit (spec 03 ING-103;
U17-T2). A pool loads this file after `parse_fakes.py` (`_test_parser_files=[parse_fakes.THIS_FILE,
THIS_FILE]`), so each fake runs in a real parse child under the production loop.

- `test:grow` grows by `test.grow_bytes` in 1 MiB pieces, each written so its pages are
  resident, then holds them `test.hold_s` seconds and answers `grown`. With `test.marker`, it
  writes the number of pieces made to that file after each piece, and sleeps
  `test.piece_sleep_s` between pieces.
- `test:hold` keeps `test.hold_bytes` (written) in a module list after it answers: memory a
  child holds between requests.
"""

from __future__ import annotations

import os
import time
from pathlib import Path

from retrellysrag.ingest.blocks import Block, ParseResult
from retrellysrag.ingest.formats import ParseOptions

THIS_FILE = Path(__file__).resolve()
PIECE = 1024 * 1024
_held: list[bytearray] = []


def _result(**properties: object) -> ParseResult:
    return ParseResult(
        blocks=(Block(kind="paragraph", text="ok", char_start=0, char_end=2),),
        text="ok",
        properties={"pid": os.getpid(), **properties},
    )


def _pieces(size: int, marker: str | None = None, pause_s: float = 0.0) -> list[bytearray]:
    out = []
    for _ in range(size // PIECE):
        piece = bytearray(PIECE)
        piece[::4096] = b"\x01" * len(piece[::4096])  # every page written: resident
        out.append(piece)
        if marker is not None:
            tmp = marker + ".tmp"
            Path(tmp).write_text(str(len(out)), encoding="utf-8")
            os.replace(tmp, marker)  # a reader never sees half a count
        if pause_s:
            time.sleep(pause_s)
    return out


class _Fake:
    name = "fake"
    version = "1"

    def __init__(self, run):  # type: ignore[no-untyped-def]
        self._run = run

    def parse(self, data: bytes, options: ParseOptions) -> ParseResult:
        return self._run(data, options)  # type: ignore[no-any-return]


def _grow(data: bytes, options: ParseOptions) -> ParseResult:
    marker = options.get("test.marker")
    grown = _pieces(
        int(str(options.get("test.grow_bytes"))),
        None if marker is None else str(marker),
        float(str(options.get("test.piece_sleep_s", "0"))),
    )
    time.sleep(float(str(options.get("test.hold_s", "0"))))
    return _result(grown=len(grown) * PIECE, input=len(data))


def _hold(data: bytes, options: ParseOptions) -> ParseResult:
    _held.extend(_pieces(int(str(options.get("test.hold_bytes")))))
    return _result(held=len(_held) * PIECE)


FAKES = {"test:grow": _Fake(_grow), "test:hold": _Fake(_hold)}
