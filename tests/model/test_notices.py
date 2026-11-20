"""Tests for notices and the once-per-session log (Task 5)."""

from __future__ import annotations

import pytest

from retrellysrag.model.notices import Notice, NoticeLog, make_notice


def test_notice_wire_form__MST_201() -> None:
    assert Notice("STO_NO_WORKER", "m", "c1").to_wire() == {
        "code": "STO_NO_WORKER",
        "message": "m",
        "corpus": "c1",
    }
    wire = Notice("STO_NO_WORKER", "m", None, key_extra="ruling-1").to_wire()
    assert wire == {"code": "STO_NO_WORKER", "message": "m"}
    assert "key_extra" not in Notice("X_Y", "m", "c1", key_extra="k").to_wire()


def test_make_notice_uses_catalog_message__MST_201() -> None:
    n = make_notice("STO_NO_WORKER", corpus="c1")
    assert n.code == "STO_NO_WORKER"
    assert n.corpus == "c1"
    assert 0 < len(n.message) <= 300


def test_make_notice_formats_and_never_holds_a_value__MST_201() -> None:
    n = make_notice("CFG_KEY_IGNORED", key="query.limit", layer="user", reason="unknown")
    assert "query.limit" in n.message
    assert len(n.message) <= 300


def test_make_notice_refuses_an_error_code__MST_201() -> None:
    with pytest.raises(ValueError):
        make_notice("STO_DB_BUSY")
    with pytest.raises(LookupError):
        make_notice("STO_NOT_A_CODE")


def test_make_notice_accepts_dual_use_code__MST_201() -> None:
    # CFG_FILE_INVALID is a notice (CFG-112) and an error (CFG-113, CFG-260).
    assert make_notice("CFG_FILE_INVALID").code == "CFG_FILE_INVALID"


def test_notice_key__MST_083() -> None:
    assert Notice("A_B", "m", "c1").key() == ("A_B", "c1", None)
    assert Notice("A_B", "m", "c1", key_extra="r1").key() == ("A_B", "c1", "r1")


def test_notice_once_per_session__MST_083() -> None:
    log = NoticeLog()
    first = make_notice("STO_NO_WORKER", corpus="c1")
    assert log.admit([first]) == [first]
    assert log.admit([make_notice("STO_NO_WORKER", corpus="c1")]) == []
    other = make_notice("STO_NO_WORKER", corpus="c2")
    assert log.admit([other]) == [other]
    assert NoticeLog().admit([first]) == [first]


def test_notice_key_extra_makes_separate_keys__MST_083() -> None:
    log = NoticeLog()
    a = Notice("CFL_RULING_LAPSED", "m", "c1", key_extra="r1")
    b = Notice("CFL_RULING_LAPSED", "m", "c1", key_extra="r2")
    assert log.admit([a, b]) == [a, b]
    assert log.admit([a, b]) == []


def test_notice_repeat_within_one_call_is_dropped__MST_083() -> None:
    n = Notice("A_B", "m")
    assert NoticeLog().admit([n, Notice("A_B", "m")]) == [n]
