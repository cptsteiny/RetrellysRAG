"""Tests for the error model and the code catalog (Task 5)."""

from __future__ import annotations

import re
import string
from pathlib import Path

import pytest

from retrellysrag.model import errors
from retrellysrag.model.errors import (
    PREFIXES,
    ErrorDef,
    RagError,
    catalog,
    make_error,
    raise_error,
)

REPO = Path(__file__).resolve().parents[2]
SPEC_02 = REPO / "docs" / "specs" / "02-storage.md"

M0_CODES = [
    "CFG_FILE_INVALID",
    "CFG_KEY_IGNORED",
    "CFG_ENV_INVALID",
    "CFG_KEY_UNKNOWN",
    "CFG_VALUE_INVALID",
    "CFG_KEY_NOT_WRITABLE",
    "CFG_WRITE_BUSY",
    "CFG_WRITE_FAILED",
    "API_INVALID_PARAMETER",
    "API_UNKNOWN_PARAMETER",
    "API_TOOL_NOT_ENABLED",
    "API_INTERNAL_ERROR",
    "API_CURSOR_INVALID",
    "PLG_USAGE",
    "OPS_APPROVAL_NEEDS_TERMINAL",
    "OPS_CONSENT_DECLINED",
    "COR_CORPUS_NOT_FOUND",
    "COR_ID_INVALID",
    "COR_ID_EXISTS",
    "COR_CORPUS_READ_ONLY",
]


def _spec_storage_table() -> dict[str, tuple[str, bool, str]]:
    """Parse the code table of spec 02 section 16: code -> (kind, retryable, hint)."""
    text = SPEC_02.read_text(encoding="utf-8")
    start = text.index("| Code | Kind | Retryable | Hint |")
    rows: dict[str, tuple[str, bool, str]] = {}
    for line in text[start:].splitlines()[2:]:
        if not line.startswith("|"):
            break
        cells = [c.strip() for c in line.strip().strip("|").split(" | ")]
        assert len(cells) == 4, line
        code = cells[0].strip("`")
        retryable = cells[2]
        assert retryable in ("yes", "no"), line
        rows[code] = (cells[1], retryable == "yes", cells[3])
    return rows


def _sample_message(d: ErrorDef) -> str:
    fields = {f for _, f, _, _ in string.Formatter().parse(d.message) if f}
    return d.message.format(**{f: "sample" for f in fields})


def test_errors_have_four_fields__MST_100() -> None:
    checked = 0
    for code, d in catalog().items():
        if d.kind != "error":
            continue
        wire = make_error(code).to_wire()
        assert set(wire) == {"code", "message", "retryable", "hint"}
        assert wire["code"] == code
        assert isinstance(wire["message"], str) and wire["message"]
        assert isinstance(wire["hint"], str) and wire["hint"]
        assert isinstance(wire["retryable"], bool)
        checked += 1
    assert checked > 0


def test_error_detail_in_wire_only_when_present__MST_100() -> None:
    err = make_error("API_INVALID_PARAMETER", detail={"parameter": "limit"}, parameter="limit")
    assert err.to_wire()["detail"] == {"parameter": "limit"}
    assert "detail" not in make_error("API_INTERNAL_ERROR").to_wire()


def test_raise_error_raises_rag_error__MST_100() -> None:
    with pytest.raises(RagError) as info:
        raise_error("STO_DB_BUSY")
    assert info.value.code == "STO_DB_BUSY"
    assert info.value.retryable is True
    assert info.value.detail == {}


def test_unknown_code_is_refused__MST_101() -> None:
    with pytest.raises(LookupError):
        make_error("STO_NOT_A_CODE")


def test_codes_namespaced_by_prefix__MST_101() -> None:
    assert PREFIXES == frozenset(
        "MST DAT STO ING TIR QRY ESC COR CFL MOD API PLG CFG OPS EVL SEC RDM".split()
    )
    pattern = re.compile(r"^(" + "|".join(sorted(PREFIXES)) + r")_[A-Z0-9_]+$")
    for code in catalog():
        assert pattern.match(code), code


def test_m0_codes_present__MST_101() -> None:
    missing = [c for c in M0_CODES if c not in catalog()]
    assert missing == []


def test_duplicate_code_is_an_import_error__MST_101() -> None:
    a = ErrorDef("STO_X", "error", False, "h", "m")
    with pytest.raises(ImportError):
        errors._merge([(a,), (a,)])


def test_code_with_unknown_prefix_is_an_import_error__MST_101() -> None:
    bad = ErrorDef("ZZZ_X", "error", False, "h", "m")
    with pytest.raises(ImportError):
        errors._merge([(bad,)])


def test_storage_codes_match_spec_table__STO_287() -> None:
    table = _spec_storage_table()
    assert len(table) == 22
    sto = {c: d for c, d in catalog().items() if c.startswith("STO_")}
    assert set(sto) == set(table)
    for code, (kind, retryable, hint) in table.items():
        d = sto[code]
        assert d.kind == kind, code
        assert d.retryable is retryable, code
        assert d.hint == hint, code


def test_catalog_messages_short_and_pathless__API_034() -> None:
    drive = re.compile(r"\b[A-Za-z]:")
    for code, d in catalog().items():
        msg = _sample_message(d)
        assert 0 < len(msg) <= 300, code
        assert not re.search(r"[/\\~]", msg), code
        assert not drive.search(msg), code


def test_message_is_cut_to_300_characters__API_034() -> None:
    err = make_error("API_INVALID_PARAMETER", parameter="x" * 1000)
    assert len(err.message) <= 300


def test_missing_format_value_does_not_crash__API_034() -> None:
    assert make_error("API_INVALID_PARAMETER").message


def test_hints_name_the_next_step__API_034() -> None:
    assert "retrellys doctor" in catalog()["API_INTERNAL_ERROR"].hint
    assert "admin" in catalog()["API_TOOL_NOT_ENABLED"].hint
    assert "RETRELLYSRAG_HOME" in catalog()["CFG_FILE_INVALID"].hint
    for code, d in catalog().items():
        assert d.hint.strip(), code


def test_api_and_cfg_retryable_flags__API_033() -> None:
    assert catalog()["CFG_WRITE_BUSY"].retryable is True
    for code in (
        "API_INVALID_PARAMETER",
        "API_UNKNOWN_PARAMETER",
        "API_TOOL_NOT_ENABLED",
        "API_INTERNAL_ERROR",
        "API_CURSOR_INVALID",
        "CFG_WRITE_FAILED",
        "CFG_KEY_UNKNOWN",
        "CFG_VALUE_INVALID",
        "CFG_KEY_NOT_WRITABLE",
        "PLG_USAGE",
    ):
        assert catalog()[code].retryable is False, code


def test_notice_codes_are_marked_notice__MST_201() -> None:
    for code in ("CFG_KEY_IGNORED", "CFG_ENV_INVALID", "STO_NO_WORKER"):
        assert catalog()[code].kind == "notice"
    with pytest.raises(ValueError):
        make_error("STO_NO_WORKER")
