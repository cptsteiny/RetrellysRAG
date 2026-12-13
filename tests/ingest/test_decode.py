"""Decoding a text file's bytes (M1 P2 Task 15; spec 03 ING-104): the byte-order mark, then
UTF-8, then `charset-normalizer`; undecodable bytes become U+FFFD and are counted; a BOM is
dropped."""

from __future__ import annotations

import codecs

import pytest

from retrellysrag.ingest import decode as decode_module
from retrellysrag.ingest.decode import decode

GERMAN = (
    "Grüße aus München! Die Straße führt über die Brücke zum Schloß. "
    "Schöne Äpfel und süße Birnen wachsen hinter dem Haus.\n"
) * 4


@pytest.mark.parametrize(
    ("bom", "codec"),
    [
        (codecs.BOM_UTF8, "utf-8"),
        (codecs.BOM_UTF16_LE, "utf-16-le"),
        (codecs.BOM_UTF16_BE, "utf-16-be"),
        (codecs.BOM_UTF32_LE, "utf-32-le"),
        (codecs.BOM_UTF32_BE, "utf-32-be"),
    ],
)
def test_bom_chooses_the_codec_and_is_dropped__ING_104(bom: bytes, codec: str) -> None:
    text = "héllo \U0001f600\nline two\n"
    assert decode(bom + text.encode(codec)) == (text, 0)


def test_decoding_bom_utf8_then_charset_normalizer__ING_104(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A UTF-8 BOM is dropped; a second U+FEFF inside the text is text and is kept.
    assert decode(codecs.BOM_UTF8 + "a\ufeffb".encode()) == ("a\ufeffb", 0)
    # UTF-16 with a BOM: the BOM, not a guess, decides (these bytes are not UTF-8).
    data = codecs.BOM_UTF16_LE + "Straße".encode("utf-16-le")
    assert decode(data) == ("Straße", 0)
    # Valid UTF-8 without a BOM is UTF-8, before any guess: no detector is consulted.
    calls: list[bytes] = []
    real = decode_module._guess_encoding

    def spy(data: bytes) -> str | None:
        calls.append(data)
        return real(data)

    monkeypatch.setattr(decode_module, "_guess_encoding", spy)
    assert decode("Grüße \U0001f600".encode()) == ("Grüße \U0001f600", 0)
    assert calls == []
    # Latin-1 text is not UTF-8: charset-normalizer reads it.
    assert decode(GERMAN.encode("latin-1")) == (GERMAN, 0)
    assert len(calls) == 1
    # The empty file is the empty text.
    assert decode(b"") == ("", 0)


def test_undecodable_bytes_become_replacement_and_are_counted__ING_104() -> None:
    # With a UTF-8 BOM, each undecodable sequence becomes one U+FFFD and is counted.
    text, replaced = decode(codecs.BOM_UTF8 + b"ok \xff\xfe then \xc3( end")
    assert text == "ok \ufffd\ufffd then \ufffd( end"
    assert replaced == 3
    # A UTF-16 text with a dangling last byte.
    text, replaced = decode(codecs.BOM_UTF16_LE + "ab".encode("utf-16-le") + b"\x00\xd8")
    assert text.startswith("ab") and text.endswith("\ufffd")
    assert replaced == text.count("\ufffd") == 1
    # A U+FFFD that the file itself holds is text, not a replacement.
    assert decode("keep \ufffd".encode()) == ("keep \ufffd", 0)
    assert decode(codecs.BOM_UTF8 + "keep \ufffd".encode()) == ("keep \ufffd", 0)


def test_bytes_no_detector_reads_fall_back_to_counted_utf8__ING_104() -> None:
    data = bytes([0x80, 0x81, 0xFF, 0xFE, 0x00, 0x01, 0x02, 0x9D]) * 4
    assert decode_module._guess_encoding(data) is None  # the detector gives up on these
    text, replaced = decode(data)
    assert replaced > 0
    assert replaced == text.count("\ufffd")
    assert text == data.decode("utf-8", errors="replace")


def test_counting_handler_does_not_leak_between_calls__ING_104() -> None:
    bad = codecs.BOM_UTF8 + b"\xff"
    assert decode(bad) == ("\ufffd", 1)
    assert decode(bad) == ("\ufffd", 1)  # not 2: each call counts its own replacements
    assert decode(b"plain") == ("plain", 0)


def _spy_guess(
    monkeypatch: pytest.MonkeyPatch, answer: str | None | object = "real"
) -> list[bytes]:
    """Record each call of the `charset-normalizer` wrapper; answer with its real guess, or
    with `answer` (None: the detector gives no answer)."""
    calls: list[bytes] = []
    real = decode_module._guess_encoding

    def spy(data: bytes) -> str | None:
        calls.append(data)
        return real(data) if answer == "real" else answer  # type: ignore[return-value]

    monkeypatch.setattr(decode_module, "_guess_encoding", spy)
    return calls


def test_utf8_with_a_stray_byte_stays_utf8_and_counts_it__ING_104(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Bytes not wholly valid UTF-8 whose non-ASCII code points outnumber their U+FFFD are
    UTF-8 with replacement; the detector is not asked and the U+FFFD are counted (CH-085)."""
    calls = _spy_guess(monkeypatch)
    assert decode("Grüße".encode() + b"\xff") == ("Grüße\ufffd", 1)
    # The review's probe: a German text with one corrupt byte in the middle.
    g = "Grüße aus München! Die Straße führt über die Brücke."
    assert decode(g.encode() + b"\xff" + g.encode()) == (g + "\ufffd" + g, 1)
    # One U+FFFD per maximal invalid subpart: a truncated three-byte sequence is one.
    assert decode("Grüße ".encode() + b"\xe2\x82" + " Brücke".encode()) == (
        "Grüße \ufffd Brücke",
        1,
    )
    # A U+FFFD the file holds is text: not a replacement, and not a non-ASCII code point; it
    # is weighed with the result's U+FFFD (three against two here).
    assert decode("Grüße für \ufffd".encode() + b"\xff") == ("Grüße für \ufffd\ufffd", 1)
    assert calls == []


def test_tie_or_fewer_valid_code_points_go_to_charset_normalizer__ING_104(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When the non-ASCII code points (U+FFFD not counted) do not outnumber the U+FFFD, a tie
    included, `charset-normalizer` chooses the codec."""
    calls = _spy_guess(monkeypatch, "cp1252")
    tie = "café".encode() + b" \xff"  # one valid non-ASCII code point, one stray byte
    assert decode(tie) == (tie.decode("cp1252"), 0)
    none_valid = b"caf\xe9 au lait"  # no valid non-ASCII code point, one invalid byte
    assert decode(none_valid) == ("café au lait", 0)
    # A U+FFFD the file holds does not count as a non-ASCII code point: two of them and one
    # stray byte are 0 against 1.
    held = "\ufffd\ufffd".encode() + b"\xff"
    assert decode(held) == (held.decode("cp1252"), 0)
    # Two non-ASCII code points against a held U+FFFD and a replaced byte: a tie.
    held_tie = "Grüße \ufffd".encode() + b"\xff"
    assert decode(held_tie) == (held_tie.decode("cp1252"), 0)
    assert calls == [tie, none_valid, held, held_tie]


def test_cp1252_text_is_read_by_charset_normalizer__ING_104(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A cp1252 text with several accented letters has no valid multi-byte UTF-8 sequence, so
    `charset-normalizer` reads it. (Its guess is its own: for some French or Portuguese
    cp1252 texts it answers cp1250, which ING-104 leaves to it.)"""
    calls = _spy_guess(monkeypatch)
    text = (
        "El niño comió piña en la mañana. ¿Dónde está el señor? "
        "¡Qué día más bonito! Canción, corazón, pingüino.\n"
    ) * 4
    data = text.encode("cp1252")
    assert decode(data) == (text, 0)
    assert calls == [data]


def test_no_detector_answer_keeps_the_utf8_result__ING_104(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When `charset-normalizer` gives no answer, the UTF-8 result with its counted U+FFFD is
    kept."""
    calls = _spy_guess(monkeypatch, None)
    data = "é".encode() + b"\xff\xfe x \x80"
    assert decode(data) == ("é\ufffd\ufffd x \ufffd", 3)
    assert calls == [data]
