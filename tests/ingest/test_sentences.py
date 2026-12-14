"""The built-in sentence splitter (spec 03 section 11, step 6; ING-243's fallback packs with it).

`split_sentences` returns `(start, end)` code-point spans that cover the text exactly: the first
starts at 0, each starts where the one before ended, the last ends at the text's length, and
none is empty. A sentence's span keeps the whitespace after it.
"""

from __future__ import annotations

import pytest

from retrellysrag.ingest.sentences import split_sentences


def _pieces(text: str, language: str | None = None) -> list[str]:
    spans = split_sentences(text, language=language)
    _assert_cover(text, spans)
    return [text[s:e] for s, e in spans]


def _assert_cover(text: str, spans: list[tuple[int, int]]) -> None:
    if not text:
        assert spans == []
        return
    assert spans[0][0] == 0
    assert spans[-1][1] == len(text)
    for (_, end), (start, _) in zip(spans, spans[1:], strict=False):
        assert end == start
    assert all(s < e for s, e in spans)


CASES = [
    # Abbreviations from the list, a dotted abbreviation and an initial do not split.
    ("Dr. Smith arrived. He sat down.", ["Dr. Smith arrived. ", "He sat down."]),
    (
        "Use tools, e.g. Hammers and saws. Then stop.",
        ["Use tools, e.g. Hammers and saws. ", "Then stop."],
    ),
    ("It was i.e. Done by noon. Next.", ["It was i.e. Done by noon. ", "Next."]),
    ("The U.S. Army left. Then.", ["The U.S. Army left. ", "Then."]),
    ("J. R. Tolkien wrote it. Yes.", ["J. R. Tolkien wrote it. ", "Yes."]),
    ("See Fig. 3 for this. Ok.", ["See Fig. 3 for this. ", "Ok."]),
    ("Ask (Dr. Smith) now. Ok.", ["Ask (Dr. Smith) now. ", "Ok."]),
    # Decimals do not split.
    ("Pi is 3.14 today. Yes.", ["Pi is 3.14 today. ", "Yes."]),
    ("Version 2. 5 was out. Ok.", ["Version 2. ", "5 was out. ", "Ok."]),
    # Ellipses do not split, as three dots or as one character.
    ("He waited... Then he left. Done.", ["He waited... Then he left. ", "Done."]),
    ("He waited… Then he left. Done.", ["He waited… Then he left. ", "Done."]),
    # A lower-case word after a full stop continues the sentence.
    ("Call ext. and wait. Ok.", ["Call ext. and wait. ", "Ok."]),
    # `!` and `?` split; closing quotes and brackets stay with their sentence.
    ("Is it? Yes! Ok.", ["Is it? ", "Yes! ", "Ok."]),
    ('He said "Stop." Then he left.', ['He said "Stop." ', "Then he left."]),
    ("(It ended.) Next one.", ["(It ended.) ", "Next one."]),
    # CJK full stops split with no space after them.
    ("これは文です。次の文！最後？", ["これは文です。", "次の文！", "最後？"]),
    ("你好。「是的。」好吧", ["你好。", "「是的。」", "好吧"]),
    # A blank line ends a sentence; a single line break does not.
    ("Title line\n\nBody text here", ["Title line\n\n", "Body text here"]),
    ("one line\nnext line", ["one line\nnext line"]),
    # Whitespace before the first sentence stays with it; trailing text without a stop is one.
    ("  Lead. Tail", ["  Lead. ", "Tail"]),
    ("no stop at all", ["no stop at all"]),
]


@pytest.mark.parametrize(("text", "expected"), CASES, ids=[c[0][:24] for c in CASES])
def test_sentence_splitter_abbreviations_and_cjk__ING_243(text: str, expected: list[str]) -> None:
    assert _pieces(text) == expected


def test_sentence_splitter_language_abbreviations_and_empty__ING_243() -> None:
    # `z.B.` is a dotted abbreviation in any language; `Nr.` and `bzw.` are German ones, and
    # with no language the stop before a capital splits.
    assert _pieces("Siehe Nr. Fünf dort. Gut.", "de") == ["Siehe Nr. Fünf dort. ", "Gut."]
    assert _pieces("Siehe Nr. Fünf dort. Gut.", "de-AT") == ["Siehe Nr. Fünf dort. ", "Gut."]
    assert _pieces("Siehe Nr. Fünf dort. Gut.", None) == ["Siehe Nr. ", "Fünf dort. ", "Gut."]
    assert _pieces("Das ist z.B. Gold. Ja.", None) == ["Das ist z.B. Gold. ", "Ja."]
    assert _pieces("", None) == []
    assert _pieces("   ", None) == ["   "]
    assert _pieces(" \n\n ", None) == [" \n\n "]


def test_sentence_offsets_cover_text_exactly__ING_243() -> None:
    texts = [
        "A. B. C. D.",
        "Mr. X... and Y?! Z。」 Q\n\n\nR",
        "..." * 5 + " Done. ",
        "?" * 4 + " " + "!" * 3,
        "。。。",
        "End.\n\n",
    ]
    for text in texts:
        _assert_cover(text, split_sentences(text, language=None))
