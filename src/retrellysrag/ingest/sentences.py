"""The built-in sentence splitter (spec 03 section 11, step 6; `ingest.chunk.sentence_splitter =
builtin`).

`split_sentences(text)` returns `(start, end)` spans, in code points, that cover the text
exactly: the first starts at 0, each starts where the one before ended, the last ends at the
text's length, and none is empty (the empty text has none). A sentence keeps the whitespace
that follows it, so the spans join back into the text; a caller that wants the sentence alone
strips the span's edges.

One rule set serves every language (ING-172, CH-097): the splitter takes no language, so an edit
that changes a document's detected language moves no boundary in a section nobody edited
(ING-201). The rule, deterministic and without a model:

* `。`, `！` and `？` (with `．`, `!`, `?` in their full-width forms) end a sentence where they
  stand, with no space needed after them; closing quotes and brackets that follow stay with the
  sentence.
* `.`, `!` and `?` end a sentence when whitespace follows them (after any closing quotes and
  brackets), so a decimal such as `3.14` never splits. Two or more dots in a row, and `…`, are an
  ellipsis and never end a sentence.
* A single `.` does not end a sentence after an abbreviation: a word in the abbreviation list
  (one list, the English, German and French entries together), a dotted abbreviation of letters
  such as `e.g`, `i.e`, `U.S` or `z.B` (a dotted number such as `3.5` or `4.2.1` is not one), or
  a single letter (an initial, as in `J. Smith`) unless the next word is a common sentence
  opener (`The`, `Then`, `It`, `Der`, `Il` ...: `vitamin C. Then` and `I. Then` end there); nor
  when the next word starts with a lower-case letter.
* A blank line (two line breaks, with only spaces between) ends a sentence; one line break
  does not.

What the single-letter rule does not cover: a letter that ends a sentence before a word not in
the opener list stays an initial (`Take vitamin C. Rest now.` is one sentence), and an initial
before an opener word splits (`J. The Smith` would).

Every pattern here runs in time linear in the text: a stop run is tried once, from its first
character (U14-F1).

The `pysbd` splitter of the `[sentences]` extra is not in this module: the extra wraps it in one
place of its own (MST-041).
"""

from __future__ import annotations

import re
from typing import Final

__all__ = ["ABBREVIATIONS", "SENTENCE_OPENERS", "split_sentences"]

# Lower case, without the final dot.
ABBREVIATIONS: Final[frozenset[str]] = frozenset(
    {
        # English
        "mr", "mrs", "ms", "dr", "prof", "sr", "jr", "st", "mt", "rev", "gen", "col", "lt",
        "sgt", "capt", "gov", "sen", "rep", "hon", "vs", "etc", "cf", "viz", "al", "ca",
        "approx", "fig", "figs", "eq", "eqs", "no", "nos", "vol", "vols", "ch", "sec", "p",
        "pp", "ed", "eds", "inc", "ltd", "co", "corp", "dept", "est", "ave", "jan", "feb",
        "mar", "apr", "jun", "jul", "aug", "sep", "sept", "oct", "nov", "dec", "resp",
        # German
        "nr", "bzw", "usw", "vgl", "ggf", "inkl", "evtl", "str", "abs", "bd", "hr", "fr",
        # French
        "m", "mme", "mlle", "env", "chap", "av",
    }
)  # fmt: skip
# Words that open a sentence, after which a single letter and its `.` end the one before.
# Single letters (`A`, `I`) are left out, since they are initials too (`J. A. Smith`).
SENTENCE_OPENERS: Final[frozenset[str]] = frozenset(
    {
        "The", "Then", "This", "That", "These", "Those", "There", "It", "He", "She", "We",
        "They", "You", "But", "And", "So", "In", "On", "At", "If", "When", "After", "Its",
        "His", "Her", "Our", "Their", "Der", "Die", "Das", "Dann", "Es", "Er", "Wir", "Ich",
        "Le", "La", "Les", "Puis", "Il", "Elle", "Nous", "Je",
    }
)  # fmt: skip

_CJK_STOPS: Final = "。！？．"
_CLOSERS: Final = "\"')]}”’»」』）】〕〉》"
# A CJK stop and its closers: a boundary right after them, with any whitespace that follows.
_CJK_END = re.compile(rf"[{_CJK_STOPS}]+[{re.escape(_CLOSERS)}]*\s*")
# A Western stop run, its closers, then the whitespace that must follow. The lookbehind starts
# a run only at its first stop: without it, a long run with no whitespace after it is tried
# from every position, each try backtracking over the rest of the run (quadratic, U14-F1).
_END = re.compile(rf"(?<![.!?])([.!?]+)[{re.escape(_CLOSERS)}]*(\s+)")
_BLANK_LINE = re.compile(r"\n[ \t]*\n\s*")
_DOTTED = re.compile(r"(?:[^\W\d_]\.)+[^\W\d_]")  # letters only: `3.5` is a number
_NEXT_WORD = re.compile(r"[^\s.,;:!?]+")
_OPENERS: Final = "\"'([{“‘«「『（【〔〈《"


def _word_before(text: str, at: int) -> str:
    """The word that ends at `at` (exclusive): back to the last whitespace, without openers."""
    start = at
    while start > 0 and not text[start - 1].isspace():
        start -= 1
    return text[start:at].lstrip(_OPENERS)


def _ends_sentence(text: str, match: re.Match[str]) -> bool:
    stops = match.group(1)
    if stops == ".":
        word = _word_before(text, match.start(1))
        if word.lower() in ABBREVIATIONS or _DOTTED.fullmatch(word):
            return False
        after = match.end()
        if len(word) == 1 and word.isalpha():  # an initial, unless a sentence opener follows
            following = _NEXT_WORD.match(text, after)
            return following is not None and following.group() in SENTENCE_OPENERS
        if after < len(text) and text[after].islower():
            return False
        return True
    # Two dots or more, with no `!` or `?`, are an ellipsis.
    return not (len(stops) > 1 and set(stops) == {"."})


def split_sentences(text: str) -> list[tuple[int, int]]:
    """The sentence spans of `text`, covering it exactly (see the module docstring)."""
    if not text:
        return []
    cuts: set[int] = set()
    for m in _CJK_END.finditer(text):
        cuts.add(m.end())
    for m in _BLANK_LINE.finditer(text):
        cuts.add(m.end())
    for m in _END.finditer(text):
        if _ends_sentence(text, m):
            cuts.add(m.end())
    spans: list[tuple[int, int]] = []
    start = 0
    for cut in sorted(cuts):
        if cut < len(text):
            spans.append((start, cut))
            start = cut
    spans.append((start, len(text)))
    return spans
