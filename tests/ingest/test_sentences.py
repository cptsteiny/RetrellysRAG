"""The built-in sentence splitter (spec 03 section 11, step 6; ING-243's fallback packs with it).

`split_sentences` returns `(start, end)` code-point spans that cover the text exactly: the first
starts at 0, each starts where the one before ended, the last ends at the text's length, and
none is empty. A sentence's span keeps the whitespace after it.
"""

from __future__ import annotations

import inspect
import time

import pytest

from retrellysrag.ingest.sentences import split_sentences


def _pieces(text: str) -> list[str]:
    spans = split_sentences(text)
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


def test_one_abbreviation_list_for_every_language__ING_172__ING_201() -> None:
    # One rule set serves every language (ING-172, CH-097): the splitter takes no language, so
    # a change of a document's detected language cannot move a boundary (ING-201).
    assert list(inspect.signature(split_sentences).parameters) == ["text"]
    # The English, German and French entries all hold in the same call.
    assert _pieces("Siehe Nr. Fünf dort. Gut.") == ["Siehe Nr. Fünf dort. ", "Gut."]
    assert _pieces("Siehe Nr. Fünf bzw. Sechs. Gut.") == ["Siehe Nr. Fünf bzw. Sechs. ", "Gut."]
    assert _pieces("Voir Mme. Dupont ici. Bien.") == ["Voir Mme. Dupont ici. ", "Bien."]
    assert _pieces("Ask Mr. Smith now. Ok.") == ["Ask Mr. Smith now. ", "Ok."]
    # `z.B.` is a dotted abbreviation.
    assert _pieces("Das ist z.B. Gold. Ja.") == ["Das ist z.B. Gold. ", "Ja."]
    assert _pieces("") == []
    assert _pieces("   ") == ["   "]
    assert _pieces(" \n\n ") == [" \n\n "]


# U14-F9: numbers and single letters that end a sentence.
STOPS_AFTER = [
    ("The value is 3.5. Then we stop.", ["The value is 3.5. ", "Then we stop."]),
    ("See section 4.2.1. Then go.", ["See section 4.2.1. ", "Then go."]),
    ("Take vitamin C. Then rest.", ["Take vitamin C. ", "Then rest."]),
    ("So do I. Then we left.", ["So do I. ", "Then we left."]),
    # An initial before a name, and a dotted abbreviation, still do not end a sentence.
    ("Written by J. Smith today. Ok.", ["Written by J. Smith today. ", "Ok."]),
    ("By J. A. Smith today. Ok.", ["By J. A. Smith today. ", "Ok."]),
    ("Use e.g. This one. Ok.", ["Use e.g. This one. ", "Ok."]),
]


@pytest.mark.parametrize(("text", "expected"), STOPS_AFTER, ids=[c[0][:24] for c in STOPS_AFTER])
def test_numbers_and_letters_end_sentences__ING_200(text: str, expected: list[str]) -> None:
    assert _pieces(text) == expected


# U14-F1: shapes that made the stop pattern backtrack over a whole run. The bound is about
# 1,000 times the linear time on a laptop; the quadratic pattern took 8.6 s on the first one.
PATHOLOGICAL = [
    "." * 40_000 + "x",
    "!" * 40_000 + "x",
    "?" * 40_000 + "x",
    ".!?" * 13_333 + "x",
    ".)" * 20_000 + "x",
    "\n" + " " * 40_000 + "x",
    "x" * 40_000 + ". Y",
    "a." * 20_000 + " Y",
]


@pytest.mark.parametrize("text", PATHOLOGICAL, ids=[repr(t[:6]) for t in PATHOLOGICAL])
def test_long_stop_runs_split_in_linear_time__ING_200(text: str) -> None:
    began = time.perf_counter()
    spans = split_sentences(text)
    elapsed = time.perf_counter() - began
    _assert_cover(text, spans)
    assert elapsed < 2.0, elapsed


def test_stop_runs_keep_their_spans__ING_200() -> None:
    # The linear pattern finds the same boundaries on ordinary text with stop runs.
    text = "Wait!!! What?! Ok... Yes. Stop?? Go!? (Done.) Fine.\n\nNext..."
    assert _pieces(text) == [
        "Wait!!! ",
        "What?! ",
        "Ok... Yes. ",
        "Stop?? ",
        "Go!? ",
        "(Done.) ",
        "Fine.\n\n",
        "Next...",
    ]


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
        _assert_cover(text, split_sentences(text))
