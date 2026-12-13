"""Gitignore-style matching (spec 03 ING-016 to ING-019; D-077).

In-house, because `pathspec` is MPL-2.0 (ING-018). Supports comments, blank lines, `!`,
leading and trailing `/`, `*`, `?`, `[...]` (ranges, `!`/`^` negation, POSIX classes), `\\`
escapes and `**` (leading `**/`, middle `/**/`, trailing `/**`), as the gitignore
documentation's PATTERN FORMAT section states them. As in git, a run of three or more stars
that fills a segment is `**` (`***/b` is `**/b`), and a pattern with an empty segment other
than a leading or trailing `/` (`x//`, `a//b`) matches nothing.

Two layers:

- `IgnoreRules.match` answers for exactly one path: the last rule of one rule file that
  matches it, `True` (ignore), `False` (a `!` rule re-includes) or `None` (no rule decided).
  It does not look at the path's parents.
- `IgnoreStack.ignored` is what a walk uses: rule files from the root down, a deeper file
  overriding a shallower one, and a path is ignored when any parent directory is ignored, so
  a file inside an excluded directory is never re-included (ING-018).

Patterns are matched against the NFC form of the raw relative path, not the identifier
(ING-018, ING-019). Under case rule `fold` the match ignores case by per-character simple case
folding (`re.IGNORECASE`: the file system's own rule, so `ss` does not match the sharp s), and
a rule file's folder is compared with the same folding as its patterns (CH-069); under `exact`
names compare as written. A pattern with an unclosed `[` matches nothing, as in git.

Each pattern is compiled once, at parse, into a list of segment items: a regex for one path
segment, or `**` (zero or more whole segments; one or more when it ends the pattern). A path
is matched segment by segment with a table of reachable positions, so a rule costs at most
its items times the path's segments regex calls, however many `**` it holds (a file in a
hostile repository chooses its patterns); `IgnoreStack.ignored` repeats that for each
ancestor. The regex of a segment has no nested quantifier: a run of `*` becomes one `[^/]*`,
and a `*` followed by a fixed piece is an atomic group (`(?>[^/]*?piece)`, the construction of
`fnmatch.translate`), so one costs at most the segment's length times its pieces. Atomic
groups need Python 3.11, below the 3.12 floor.

Known limits: a pattern is split into segments at each `/` before its classes are read, so a
class that contains `/` is read as two segments, and its first half, an unclosed `[`, makes
the pattern match nothing where git reads one class; a class range that runs backwards
matches nothing; a line that is only `!` or `/` is dropped. As in git, an escaped `/` between
two segments separates them as `/` does (after `**`, one or more directories), and one at the
start or end of a pattern, or next to another `/`, makes the pattern match nothing. A line git
would reject (a trailing backslash) is dropped and listed in `IgnoreRules.invalid`.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Literal

CaseRule = Literal["fold", "exact"]

DEFAULT_EXCLUDES: tuple[str, ...] = (
    ".git/",
    "node_modules/",
    ".venv/",
    "venv/",
    "__pycache__/",
    ".DS_Store",
    "Thumbs.db",
    "~$*",
    ".env",
    ".env.*",
    "*.pem",
    "*.key",
    "*.p12",
    "id_rsa*",
)

_POSIX_CLASSES: dict[str, str] = {
    "alnum": "a-zA-Z0-9",
    "alpha": "a-zA-Z",
    "blank": " \\t",
    "cntrl": "\\x00-\\x1f\\x7f",
    "digit": "0-9",
    "graph": "\\x21-\\x7e",
    "lower": "a-z",
    "print": "\\x20-\\x7e",
    "punct": "!-/:-@\\[-`{-~",
    "space": " \\t\\n\\r\\f\\v",
    "upper": "A-Z",
    "xdigit": "0-9A-Fa-f",
}

# one token of a segment: ("star",), or ("one", regex) for a piece that consumes a fixed
# number of characters
_STAR = ("star", "")
_ANY = "**"  # zero or more whole segments
_SOME = "**$"  # one or more whole segments: a `**` that ends the pattern, or `**\\/` (git)
_DSTAR_QUOTED = "\x00**"  # a `**` segment that a quoted `/` ends (no line holds a NUL)
_STAR_RUN = re.compile(r"\*{2,}")


def _is_dstar(seg: str) -> bool:
    """A segment of only stars, two or more: git's wildmatch reads any such run as `**`."""
    return _STAR_RUN.fullmatch(seg) is not None


def _nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def _class_char(c: str) -> str:
    return "\\" + c if c in "\\]^-[" else c


def _read_class(seg: str, start: int) -> tuple[str, int] | None:
    """Translate the bracket expression that opens at `seg[start]`; None if unterminated."""
    n = len(seg)
    j = start + 1
    negate = False
    if j < n and seg[j] in "!^":
        negate = True
        j += 1
    body: list[str] = []
    first = True
    while True:
        if j >= n:
            return None
        c = seg[j]
        if c == "]" and not first:
            j += 1
            break
        first = False
        if c == "[" and j + 1 < n and seg[j + 1] == ":":
            end = seg.find(":]", j + 2)
            if end != -1:
                name = seg[j + 2 : end]
                if name in _POSIX_CLASSES:
                    body.append(_POSIX_CLASSES[name])
                    j = end + 2
                    continue
        if c == "\\":
            j += 1
            if j >= n:
                return None
            c = seg[j]
        j += 1
        # a range `c-d`
        if j + 1 < n and seg[j] == "-" and seg[j + 1] != "]":
            hi = seg[j + 1]
            k = j + 2
            if hi == "\\":
                if k >= n:
                    return None
                hi = seg[k]
                k += 1
            j = k
            if c <= hi:
                body.append(f"{_class_char(c)}-{_class_char(hi)}")
            continue
        body.append(_class_char(c))
    chars = "".join(body)
    if negate:
        return f"[^{chars}/]", j
    if not chars:
        return "(?!)", j
    return f"(?!/)[{chars}]", j


class _Unclosed(Exception):
    """A `[` with no closing `]` in its segment: the pattern matches nothing (ING-018)."""


def _tokens(seg: str) -> list[tuple[str, str]] | None:
    """The tokens of one segment, or None when the segment is invalid (a trailing backslash).
    Raises `_Unclosed` for a `[` that no `]` closes."""
    out: list[tuple[str, str]] = []
    i = 0
    n = len(seg)
    while i < n:
        c = seg[i]
        if c == "\\":
            if i + 1 >= n:
                return None
            out.append(("one", re.escape(seg[i + 1])))
            i += 2
        elif c == "*":
            while i < n and seg[i] == "*":
                i += 1
            out.append(_STAR)
        elif c == "?":
            out.append(("one", "[^/]"))
            i += 1
        elif c == "[":
            got = _read_class(seg, i)
            if got is None:
                raise _Unclosed
            out.append(("one", got[0]))
            i = got[1]
        else:
            out.append(("one", re.escape(c)))
            i += 1
    return out


def _segment_regex(tokens: list[tuple[str, str]]) -> str:
    groups: list[list[str]] = [[]]
    for kind, rx in tokens:
        if kind == "star":
            groups.append([])
        else:
            groups[-1].append(rx)
    if len(groups) == 1:
        return "".join(groups[0])
    parts = ["".join(groups[0])]
    for mid in groups[1:-1]:
        parts.append("(?>[^/]*?" + "".join(mid) + ")")
    parts.append("[^/]*" + "".join(groups[-1]))
    return "".join(parts)


def _split_segments(pattern: str) -> list[str]:
    """Split at each `/`, and at each quoted `/` that stands between two non-empty segments
    (it still matches only a separator). A quoted `/` elsewhere stays in its segment, where it
    can match nothing: git would need a path holding `//` or starting or ending with `/`.
    A `**` before a quoted `/` becomes `_DSTAR_QUOTED`, which git reads as one or more
    directories, not zero or more. Other quoted characters stay escaped."""
    segs: list[str] = [""]
    i = 0
    while i < len(pattern):
        c = pattern[i]
        if c == "\\" and pattern.startswith("/", i + 1):
            rest = pattern[i + 2 :]
            if segs[-1] and rest and not rest.startswith(("/", "\\/")):
                if _is_dstar(segs[-1]):
                    segs[-1] = _DSTAR_QUOTED
                segs.append("")
            else:
                segs[-1] += "\\/"
            i += 2
        elif c == "\\" and i + 1 < len(pattern):
            segs[-1] += pattern[i : i + 2]
            i += 2
        elif c == "/":
            segs.append("")
            i += 1
        else:
            segs[-1] += c
            i += 1
    return segs


def _strip_trailing_spaces(line: str) -> str:
    while line.endswith(" "):
        slashes = 0
        k = len(line) - 2
        while k >= 0 and line[k] == "\\":
            slashes += 1
            k -= 1
        if slashes % 2 == 1:
            break
        line = line[:-1]
    return line


@dataclass(frozen=True)
class _Rule:
    items: tuple[re.Pattern[str] | str, ...]
    anchored: bool
    negated: bool
    dir_only: bool

    def matches(self, segs: list[str]) -> bool:
        """True when the items cover exactly ``segs``. Each step keeps the set of path
        positions the items so far can end at, so the cost is items times segments."""
        n = len(segs)
        reach = [True] * (n + 1) if not self.anchored else [True] + [False] * n
        for item in self.items:
            if isinstance(item, str):
                first = reach.index(True) + (1 if item == _SOME else 0)
                reach = [i >= first for i in range(n + 1)]
            else:
                reach = [False] + [
                    reach[i] and item.fullmatch(segs[i]) is not None for i in range(n)
                ]
            if not any(reach):
                return False
        return reach[n]


def _compile_rule(line: str, flags: int) -> _Rule | None | Literal["invalid"]:
    negated = False
    if line.startswith("!"):
        negated = True
        line = line[1:]
    dir_only = line.endswith("/")
    segments = _split_segments(line)
    # one leading `/` anchors and one trailing `/` marks a directory; any other empty segment
    # (`x//`, `a//b`) is a pattern no path can match, as in git (U3-F9)
    if segments and not segments[0]:
        segments.pop(0)
    if segments and not segments[-1]:
        segments.pop()
    if not segments or "" in segments:
        return None
    anchored = "/" in line.rstrip("/")
    # collapse runs of `**` segments: they are one "any directories" piece
    collapsed: list[str] = []
    for seg in segments:
        if _is_dstar(seg):
            seg = "**"
            if collapsed and collapsed[-1] == "**":
                continue
        collapsed.append(seg)
    items: list[re.Pattern[str] | str] = []
    last = len(collapsed) - 1
    for k, seg in enumerate(collapsed):
        if seg == "**":
            items.append(_SOME if k == last else _ANY)
            continue
        if seg == _DSTAR_QUOTED:
            items.append(_SOME)
            continue
        try:
            toks = _tokens(seg)
        except _Unclosed:
            return None  # matches nothing, as in git (ING-018, CH-069)
        if toks is None:
            return "invalid"
        items.append(re.compile(_segment_regex(toks), flags | re.DOTALL))
    return _Rule(tuple(items), anchored, negated, dir_only)


@dataclass(frozen=True)
class IgnoreRules:
    """The rules of one ignore file (or one exclude list), compiled once."""

    _rules: tuple[_Rule, ...]
    _base: tuple[re.Pattern[str], ...]
    invalid: tuple[str, ...] = ()
    """Lines dropped because git rejects them (a trailing backslash), in file order."""

    @classmethod
    def parse(cls, text: str, *, base: str = "", case_rule: CaseRule = "exact") -> IgnoreRules:
        """Compile `text`. `base` is the posix folder of the rule file, relative to the root:
        the rules govern paths below it and are relative to it. `case_rule` is the root's
        (ING-019)."""
        if case_rule not in ("fold", "exact"):
            raise ValueError(f"case_rule must be 'fold' or 'exact', not {case_rule!r}")
        fold = case_rule == "fold"
        flags = re.IGNORECASE if fold else 0
        rules: list[_Rule] = []
        invalid: list[str] = []
        text = text.removeprefix("\ufeff")
        for raw in text.split("\n"):
            line = raw.removesuffix("\r")
            if not line or line.startswith("#"):
                continue
            line = _strip_trailing_spaces(line)
            if not line:
                continue
            line = _nfc(line)
            compiled = _compile_rule(line, flags)
            if compiled == "invalid":
                invalid.append(line)
            elif compiled is not None:
                rules.append(compiled)
        # the folder compares with the patterns' own equivalence (CH-069)
        base_segs = tuple(re.compile(re.escape(s), flags) for s in _nfc(base).split("/") if s)
        return cls(tuple(rules), base_segs, tuple(invalid))

    def match(self, rel_path: str, *, is_dir: bool) -> bool | None:
        """What these rules decide for exactly `rel_path` (posix, relative to the root):
        True to ignore, False when a `!` rule re-includes it, None when no rule decided or
        the path is not below this rule file's folder. Parents are not consulted."""
        return self._match(_nfc(rel_path), is_dir)

    def _match(self, path: str, is_dir: bool) -> bool | None:
        rel = self._relative(path.split("/")) if path else []
        if not rel:
            return None
        for rule in reversed(self._rules):
            if rule.dir_only and not is_dir:
                continue
            if rule.matches(rel):
                return not rule.negated
        return None

    def _relative(self, segs: list[str]) -> list[str]:
        """The segments of a path below this rule file's folder, or [] when it is not below."""
        n = len(self._base)
        if len(segs) <= n:
            return []
        for folder, seg in zip(self._base, segs, strict=False):
            if folder.fullmatch(seg) is None:
                return []
        return segs[n:]


@dataclass(frozen=True)
class IgnoreStack:
    """Rule files from the root down: a deeper file overrides a shallower one, the last
    matching rule of a file wins, and a path under an ignored directory is ignored."""

    _layers: tuple[IgnoreRules, ...] = ()

    def push(self, rules: IgnoreRules) -> IgnoreStack:
        return IgnoreStack(self._layers + (rules,))

    def ignored(self, rel_path: str, *, is_dir: bool) -> bool:
        path = _nfc(rel_path)
        segs = path.split("/")
        for k in range(1, len(segs)):
            if self._decide("/".join(segs[:k]), True) is True:
                return True
        return self._decide(path, is_dir) is True

    def _decide(self, path: str, is_dir: bool) -> bool | None:
        for layer in reversed(self._layers):
            got = layer._match(path, is_dir)
            if got is not None:
                return got
        return None
