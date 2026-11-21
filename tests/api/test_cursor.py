"""Cursor codec (M0 plan Task 22; spec 10 API-070)."""

from __future__ import annotations

import base64
from pathlib import Path

import pytest

from retrellysrag.mcp.cursor import decode_cursor, encode_cursor
from retrellysrag.model.errors import RagError
from tests.support.engine_fixtures import cli_ctx, make_engine


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _invalid(cursor: str, tool: str, params: dict) -> None:
    with pytest.raises(RagError) as exc:
        decode_cursor(cursor, tool, params)
    assert exc.value.code == "API_CURSOR_INVALID"
    assert exc.value.retryable is False


def test_cursor_bytes_and_round_trip__API_070() -> None:
    params = {"limit": 10, "mode": "a"}
    cursor = encode_cursor("t_page", params, 7)
    assert "=" not in cursor and len(cursor) <= 512
    raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4))
    head, hash16, position = raw.split(b"\x00", 2)
    assert head == b"\x01t_page"
    assert len(hash16) == 16 and all(c in b"0123456789abcdef" for c in hash16)
    assert position == b"7"
    assert decode_cursor(cursor, "t_page", params) == 7
    # The cursor parameter itself and the key order do not change the hash.
    assert decode_cursor(cursor, "t_page", {"mode": "a", "limit": 10, "cursor": cursor}) == 7
    assert decode_cursor(encode_cursor("t_page", params, {"k": ["a", 1]}), "t_page", params) == {
        "k": ["a", 1]
    }


def test_cursor_mismatch_is_invalid__API_070() -> None:
    params = {"limit": 10}
    cursor = encode_cursor("t_page", params, 3)
    _invalid(cursor, "t_other", params)
    _invalid(cursor, "t_page", {"limit": 11})
    _invalid(cursor, "t_page", {"limit": 10, "mode": "b"})
    # A flipped character inside the tool name and hash region.
    flipped = cursor[:14] + ("A" if cursor[14] != "A" else "B") + cursor[15:]
    _invalid(flipped, "t_page", params)
    # A wrong version byte.
    raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4))
    _invalid(_b64(b"\x02" + raw[1:]), "t_page", params)
    # Too long, not base64, empty, missing parts, bad position.
    _invalid("A" * 513, "t_page", params)
    _invalid("!!!!", "t_page", params)
    _invalid("", "t_page", params)
    _invalid(_b64(b"\x01t_page"), "t_page", params)
    _invalid(_b64(raw[: raw.index(b"\x00", 8) + 1] + b"{not json"), "t_page", params)
    _invalid(_b64(b"\x01t_page\x00" + b"\xff" * 16 + b"\x007"), "t_page", params)


def test_cursor_over_512_characters_is_refused_on_encode__API_070() -> None:
    with pytest.raises(ValueError):
        encode_cursor("t_page", {}, "x" * 600)


def test_paging_returns_every_row_once__API_070(data_home: Path) -> None:
    engine = make_engine(data_home)
    ctx = cli_ctx()
    seen: list[int] = []
    params: dict = {"limit": 10}
    pages = 0
    while True:
        out = engine.call("t_page", params, ctx)
        assert out.ok and out.result is not None
        seen.extend(row["n"] for row in out.result["rows"])
        pages += 1
        cursor = out.result["next_cursor"]
        if cursor is None:
            break
        params = {"limit": 10, "cursor": cursor}
    assert seen == list(range(25)) and pages == 3
    # Another limit with the same cursor is another set of parameters.
    first = engine.call("t_page", {"limit": 10}, ctx).result
    assert first is not None
    bad = engine.call("t_page", {"limit": 5, "cursor": first["next_cursor"]}, ctx)
    assert not bad.ok and bad.error is not None and bad.error.code == "API_CURSOR_INVALID"
