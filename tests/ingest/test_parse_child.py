"""The parse child's answer bound (spec 03 ING-103; M1 P2 plan choice 4; U17-R1).

The child encodes its answer a piece at a time and counts the UTF-8 bytes as it goes: an answer
past `ANSWER_LIMIT_BYTES` is answered `ING_PARSE_FAILED`, cause `answer_too_large`, before the whole
string exists, so a small page whose blocks repeat a long heading cannot make the child build
hundreds of megabytes (macOS sets the child no memory limit). These tests call the child's own
answer function in this process; no child is started.
"""

from __future__ import annotations

import json
import tracemalloc
from pathlib import Path

import pytest

from retrellysrag.ingest import parse_child, parse_pool
from retrellysrag.ingest.blocks import Block, ParseResult
from retrellysrag.ingest.formats import ParseOptions

MIB = 1024 * 1024
TOO_LARGE = {
    "ok": False,
    "code": "ING_PARSE_FAILED",
    "exception": "RagError",
    "cause": "answer_too_large",
}


def _heading_page(tmp_path: Path) -> Path:
    """The re-review's probe (U17-R1): a 100,000-character `<h1>` and 4,000 tiny paragraphs,
    132 KB, whose answer repeats the heading in every block's path (about 402 MB of JSON)."""
    page = "<html><body><h1>" + "H" * 100_000 + "</h1>" + "<p>x</p>" * 4000 + "</body></html>"
    path = tmp_path / "page.html"
    path.write_text(page, encoding="utf-8")
    assert path.stat().st_size < 140_000
    return path


def _answer(format_id: str, path: Path, extra: dict[str, object] | None = None) -> bytes:
    body = parse_pool._encode_request(format_id, path, ParseOptions())
    return parse_child._answer(body, extra or {})  # type: ignore[arg-type]


def _traced_answer(format_id: str, path: Path) -> tuple[bytes, int]:
    tracemalloc.start()
    try:
        answer = _answer(format_id, path)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    return answer, peak


def test_child_answer_past_the_limit_fails_before_it_is_built__ING_103(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With the bound lowered to 4 MiB, the probe page (an answer of about 402 MB) is answered
    `answer_too_large` and the child's traced peak stays far below the full answer; the parent
    reads that answer as the parse failure it names."""
    path = _heading_page(tmp_path)
    monkeypatch.setattr(parse_child, "ANSWER_LIMIT_BYTES", 4 * MIB)
    answer, peak = _traced_answer("html", path)
    assert json.loads(answer) == TOO_LARGE
    assert peak < 32 * MIB, f"{peak / MIB:.0f} MiB traced to refuse a 4 MiB answer"
    assert parse_pool._decode_answer(answer) == ("ING_PARSE_FAILED", "RagError", "answer_too_large")


def test_child_answer_bound_is_the_pools_and_holds_memory_at_it__ING_103(tmp_path: Path) -> None:
    """At the real bound (64 MiB, the pool's `ANSWER_LIMIT_BYTES`) the probe page fails
    `answer_too_large` with a traced peak near the bound, not near the 402 MB answer."""
    assert parse_child.ANSWER_LIMIT_BYTES == parse_pool.ANSWER_LIMIT_BYTES == 64 * MIB
    assert "answer_too_large" in parse_child.CHILD_CAUSES
    answer, peak = _traced_answer("html", _heading_page(tmp_path))
    assert json.loads(answer) == TOO_LARGE
    assert peak < 128 * MIB, f"{peak / MIB:.0f} MiB traced to refuse a 64 MiB answer"


class _Fixed:
    """A test parser that returns one result with text outside ASCII (bytes differ from
    characters)."""

    name = "fixed"
    version = "1"

    def parse(self, data: bytes, options: ParseOptions) -> ParseResult:
        blocks = tuple(
            Block(kind="paragraph", text=f"é😀 {n}", heading_path=("Überschrift",))
            for n in range(50)
        )
        return ParseResult(blocks=blocks, warnings=("w=1",))


def test_child_answer_at_the_limit_is_sent_and_one_byte_over_fails__ING_103(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The bound counts UTF-8 bytes of the frame body: an answer of exactly the bound is sent
    unchanged (the same bytes as a one-shot encoding), one byte over is `answer_too_large`."""
    path = tmp_path / "any.bin"
    path.write_bytes(b"x")
    extra: dict[str, object] = {"test:fixed": _Fixed()}
    whole = _answer("test:fixed", path, extra)
    payload = json.loads(whole)
    assert payload["ok"] is True
    assert whole == json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
    assert len(whole) > len(whole.decode("utf-8")) + 100  # many characters of several bytes
    monkeypatch.setattr(parse_child, "ANSWER_LIMIT_BYTES", len(whole))
    assert _answer("test:fixed", path, extra) == whole
    monkeypatch.setattr(parse_child, "ANSWER_LIMIT_BYTES", len(whole) - 1)
    assert json.loads(_answer("test:fixed", path, extra)) == TOO_LARGE
