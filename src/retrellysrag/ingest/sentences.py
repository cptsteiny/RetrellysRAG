"""The built-in sentence splitter (spec 03 section 11, step 6; `ingest.chunk.sentence_splitter =
builtin`).

`split_sentences(text, language=...)` returns `(start, end)` spans, in code points, that cover
the text exactly: the first starts at 0, each starts where the one before ended, the last ends
at the text's length, and none is empty (the empty text has none). A sentence keeps the
whitespace that follows it, so the spans join back into the text; a caller that wants the
sentence alone strips the span's edges.

The rule, deterministic and without a model:

* `。`, `！` and `？` (with `．`, `!`, `?` in their full-width forms) end a sentence where they
  stand, with no space needed after them; closing quotes and brackets that follow stay with the
  sentence.
* `.`, `!` and `?` end a sentence when whitespace follows them (after any closing quotes and
  brackets), so a decimal such as `3.14` never splits. Two or more dots in a row, and `…`, are an
  ellipsis and never end a sentence.
* A single `.` does not end a sentence after an abbreviation: a word in the abbreviation list
  (English, plus the list for `language` where one exists: `de` and `fr`), a dotted
  abbreviation such as `e.g`, `i.e`, `U.S` or `z.B`, or a single letter (an initial, as in
  `J. Smith`); nor when the next word starts with a lower-case letter.
* A blank line (two line breaks, with only spaces between) ends a sentence; one line break
  does not.

The `pysbd` splitter of the `[sentences]` extra is not in this module: the extra wraps it in one
place of its own (MST-041).
"""

from __future__ import annotations

import re
from typing import Final

__all__ = ["ABBREVIATIONS", "split_sentences"]

# Lower case, without the final dot.
ABBREVIATIONS: Final[frozenset[str]] = frozenset(
    {
        "mr", "mrs", "ms", "dr", "prof", "sr", "jr", "st", "mt", "rev", "gen", "col", "lt",
        "sgt", "capt", "gov", "sen", "rep", "hon", "vs", "etc", "cf", "viz", "al", "ca",
        "approx", "fig", "figs", "eq", "eqs", "no", "nos", "vol", "vols", "ch", "sec", "p",
        "pp", "ed", "eds", "inc", "ltd", "co", "corp", "dept", "est", "ave", "jan", "feb",
        "mar", "apr", "jun", "jul", "aug", "sep", "sept", "oct", "nov", "dec", "resp",
    }
)  # fmt: skip
_BY_LANGUAGE: Final[dict[str, frozenset[str]]] = {
    "de": frozenset(
        {"nr", "bzw", "usw", "vgl", "ggf", "inkl", "evtl", "str", "abs", "bd", "hr", "fr"}
    ),
    "fr": frozenset({"m", "mme", "mlle", "env", "chap", "av", "bd"}),
}

_CJK_STOPS: Final = "。！？．"
_CLOSERS: Final = "\"')]}”’»」』）】〕〉》"
# A CJK stop and its closers: a boundary right after them, with any whitespace that follows.
_CJK_END = re.compile(rf"[{_CJK_STOPS}]+[{re.escape(_CLOSERS)}]*\s*")
# A Western stop run, its closers, then the whitespace that must follow.
_END = re.compile(rf"([.!?]+)[{re.escape(_CLOSERS)}]*(\s+)")
_BLANK_LINE = re.compile(r"\n[ \t]*\n\s*")
_DOTTED = re.compile(r"(?:\w\.)+\w")
_OPENERS: Final = "\"'([{“‘«「『（【〔〈《"


def _abbreviations(language: str | None) -> frozenset[str]:
    if not language:
        return ABBREVIATIONS
    primary = language.split("-")[0].split("_")[0].lower()
    return ABBREVIATIONS | _BY_LANGUAGE.get(primary, frozenset())


def _word_before(text: str, at: int) -> str:
    """The word that ends at `at` (exclusive): back to the last whitespace, without openers."""
    start = at
    while start > 0 and not text[start - 1].isspace():
        start -= 1
    return text[start:at].lstrip(_OPENERS)


def _ends_sentence(text: str, match: re.Match[str], abbreviations: frozenset[str]) -> bool:
    stops = match.group(1)
    if stops == ".":
        word = _word_before(text, match.start(1))
        if word.lower() in abbreviations or _DOTTED.fullmatch(word):
            return False
        if len(word) == 1 and word.isalpha():  # an initial
            return False
        after = match.end()
        if after < len(text) and text[after].islower():
            return False
        return True
    # Two dots or more, with no `!` or `?`, are an ellipsis.
    return not (len(stops) > 1 and set(stops) == {"."})


def split_sentences(text: str, *, language: str | None) -> list[tuple[int, int]]:
    """The sentence spans of `text`, covering it exactly (see the module docstring)."""
    if not text:
        return []
    abbreviations = _abbreviations(language)
    cuts: set[int] = set()
    for m in _CJK_END.finditer(text):
        cuts.add(m.end())
    for m in _BLANK_LINE.finditer(text):
        cuts.add(m.end())
    for m in _END.finditer(text):
        if _ends_sentence(text, m, abbreviations):
            cuts.add(m.end())
    spans: list[tuple[int, int]] = []
    start = 0
    for cut in sorted(cuts):
        if cut < len(text):
            spans.append((start, cut))
            start = cut
    spans.append((start, len(text)))
    return spans
