"""The ingestion error and notice codes (M1 P2 Task 9; spec 03 ING-352, spec 04 TIR-061, spec 13
OPS-080).

The code list, its `retryable` flags and the notices are read from the spec rows, so a code
added to a spec row without a catalogue entry fails here.
"""

from __future__ import annotations

import re
import string

import pytest

from retrellysrag.ingest.codes import CODES
from retrellysrag.model.errors import ErrorDef, RagError, catalog, make_error
from retrellysrag.model.notices import make_notice
from tests.support.spec_tables import SPECS

INGEST_SPEC = SPECS / "03-ingestion.md"

# The codes of ING-352 that are not errors: ING-019's warning, ING-041's per-root report
# ("reported per root and is not fatal"), ING-015's git fallback and ING-246's missing grammar.
INGEST_NOTICES = {
    "ING_CASE_COLLISION",
    "ING_GIT_FALLBACK",
    "ING_GRAMMAR_MISSING",
    "ING_MASS_REMOVAL_BLOCKED",
    "ING_NAME_UNDECODABLE",
}


def _spec_row() -> str:
    rows = [
        ln
        for ln in INGEST_SPEC.read_text(encoding="utf-8").splitlines()
        if ln.startswith("| ING-352 |")
    ]
    assert len(rows) == 1
    return rows[0]


def spec_codes() -> dict[str, bool]:
    """Every `ING_` code named in ING-352 with whether the row marks it `(retryable`."""
    row = _spec_row()
    found: dict[str, bool] = {}
    for match in re.finditer(r"`(ING_[A-Z_]+)`( \(retryable)?", row):
        found.setdefault(match[1], False)
        if match[2]:
            found[match[1]] = True
    return found


def _sample(d: ErrorDef) -> str:
    fields = {f for _, f, _, _ in string.Formatter().parse(d.message) if f}
    return d.message.format(**{f: "sample" for f in fields})


def test_spec_parse_is_not_vacuous__ING_352() -> None:
    codes = spec_codes()
    assert len(codes) == 26
    assert "ING_GRAMMAR_MISSING" in codes and not codes["ING_GRAMMAR_MISSING"]  # ING-246
    assert codes["ING_FILE_UNSTABLE"] and codes["ING_URL_FETCH_FAILED"]
    assert codes["ING_FILE_UNREADABLE"]
    assert not codes["ING_DOCUMENT_FAILED"] and not codes["ING_PARSE_FAILED"]
    assert not codes["ING_FILE_ENCRYPTED"]  # a skip, not retried (CH-116)


def test_every_ingest_code_has_message_retryable_hint__ING_352() -> None:
    expected = spec_codes()
    assert {d.code for d in CODES} == set(expected)  # no code missing, none added
    live = catalog()
    for code, retryable in expected.items():
        d = live[code]  # registered in the catalogue (a missing one is a KeyError)
        assert d.message.strip() and d.hint.strip(), code
        assert d.retryable is retryable, code
        assert d.kind == ("notice" if code in INGEST_NOTICES else "error"), code
        assert 0 < len(_sample(d)) <= 300, code
    # Exactly three are retryable (ING-352: ING_FILE_UNSTABLE, ING_URL_FETCH_FAILED and
    # ING_FILE_UNREADABLE); "others are not retryable".
    assert {c for c, d in live.items() if c.startswith("ING_") and d.retryable} == {
        "ING_FILE_UNSTABLE",
        "ING_URL_FETCH_FAILED",
        "ING_FILE_UNREADABLE",
    }


def test_errors_and_notices_build_through_the_catalogue__ING_352() -> None:
    err = make_error("ING_FILE_UNREADABLE")
    assert isinstance(err, RagError) and err.retryable is True
    assert set(err.to_wire()) == {"code", "message", "retryable", "hint"}
    for code in INGEST_NOTICES:
        with pytest.raises(ValueError):
            make_error(code)  # a notice is not raised as an error
        assert make_notice(code).code == code
    with pytest.raises(ValueError):
        make_notice("ING_SCAN_FAILED")  # an error is not a notice


def test_document_failed_hint_names_retry_failed__ING_352() -> None:
    # After 25 consecutive failures the job ends `failed` with this code and a hint that names
    # `retry_failed` (ING-352, CH-054).
    assert "retry_failed" in catalog()["ING_DOCUMENT_FAILED"].hint
    assert "retry_failed" in make_error("ING_DOCUMENT_FAILED").hint


def test_write_step_notices_registered__TIR_061() -> None:
    live = catalog()
    queued = live["TIR_EMBED_QUEUED"]
    assert queued.kind == "notice" and queued.retryable is False
    # The hint names `job_cancel` with `pause` (TIR-061, OPS-035); the message carries the
    # estimate and its basis.
    assert "`job_cancel`" in queued.hint and "pause" in queued.hint
    message = make_notice("TIR_EMBED_QUEUED", estimate="6 minutes", basis="stored timing").message
    assert "6 minutes" in message and "stored timing" in message
    pending = live["OPS_APPROVAL_PENDING"]
    assert pending.kind == "notice" and pending.retryable is False
    assert "retrellys approve" in pending.hint  # OPS-080
    # The message is true whether or not a paused job row was written (OPS-080: a gated tool
    # does nothing; OPS-017, ING-290: a consent job waits `paused`), and a gated tool has no
    # estimate, so the message names none (U4-F5).
    template = pending.message
    assert "{approval_id}" in template and "{estimate}" not in template
    text = make_notice("OPS_APPROVAL_PENDING", approval_id="ap_x").message
    assert "ap_x" in text
    assert "approval" in text.lower() and "user" in text.lower()
    assert "nothing was done" not in text.lower()
    assert "{" not in text and "(unspecified)" not in text


def test_embed_queued_lives_in_tiers_codes__TIR_061() -> None:
    from retrellysrag.tiers.codes import CODES as TIER_CODES

    assert [d.code for d in TIER_CODES] == ["TIR_EMBED_QUEUED"]  # P4 adds the others


def test_ingest_messages_are_short_and_pathless__API_034() -> None:
    drive = re.compile(r"\b[A-Za-z]:")
    for d in CODES:
        assert not re.search(r"[/\\~]", _sample(d)), d.code
        assert not drive.search(_sample(d)), d.code
