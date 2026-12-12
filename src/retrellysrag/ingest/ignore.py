"""Gitignore-style matching (spec 03 ING-016 to ING-019; D-077).

In-house, because `pathspec` is MPL-2.0 (ING-018). Supports comments, blank lines, `!`,
leading and trailing `/`, `*`, `?`, `[...]` (ranges, `!`/`^` negation, POSIX classes), `\\`
escapes and `**` (leading `**/`, middle `/**/`, trailing `/**`), as the gitignore
documentation's PATTERN FORMAT section states them.

Two layers:

- `IgnoreRules.match` answers for exactly one path: the last rule of one rule file that
  matches it, `True` (ignore), `False` (a `!` rule re-includes) or `None` (no rule decided).
  It does not look at the path's parents.
- `IgnoreStack.ignored` is what a walk uses: rule files from the root down, a deeper file
  overriding a shallower one, and a path is ignored when any parent directory is ignored, so
  a file inside an excluded directory is never re-included (ING-018).

Names are compared in Unicode NFC (ING-019). Under case rule `fold` the match ignores case
(`re.IGNORECASE`, Unicode simple case folding: the file system's own rule, so `ss` does not
match the sharp s); under `exact` it does not.

Each pattern is compiled once, at parse. The regex of a segment has no nested quantifier:
a run of `*` becomes one `[^/]*`, a `*` followed by a fixed piece is an atomic group
(`(?>[^/]*?piece)`, the construction of `fnmatch.translate`), and `**/` is
`(?:[^/]+/)*`, whose items are separated by a literal slash. A match costs at most the path
length times the number of pieces, whatever the pattern (a file in a hostile repository
chooses its patterns). Atomic groups need Python 3.11, below the 3.12 floor.

Known limits: a pattern is split into segments at each unescaped `/` before its classes are
read, so a class that contains `/` is read as two segments; a class range that runs
backwards matches nothing; a line that is only `!` or `/` is dropped. A line git would
reject (a trailing backslash) is dropped and listed in `IgnoreRules.invalid`.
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


def _tokens(seg: str) -> list[tuple[str, str]] | None:
    """The tokens of one segment, or None when the segment is invalid (a trailing backslash)."""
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
                out.append(("one", re.escape("[")))
                i += 1
            else:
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
    """Split at each `/` that a backslash does not quote; quoted characters stay escaped."""
    segs: list[str] = [""]
    i = 0
    while i < len(pattern):
        c = pattern[i]
        if c == "\\" and i + 1 < len(pattern):
            segs[-1] += pattern[i : i + 2]
            i += 2
        elif c == "/":
            segs.append("")
            i += 1
        else:
            segs[-1] += c
            i += 1
    return [s for s in segs if s]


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
    regex: re.Pattern[str]
    negated: bool
    dir_only: bool


def _compile_rule(line: str, flags: int) -> _Rule | None | Literal["invalid"]:
    negated = False
    if line.startswith("!"):
        negated = True
        line = line[1:]
    dir_only = line.endswith("/")
    segments = _split_segments(line)
    if not segments:
        return None
    anchored = "/" in line.rstrip("/") if not line.startswith("\\/") else True
    # collapse runs of `**` segments: they are one "any directories" piece
    collapsed: list[str] = []
    for seg in segments:
        if seg == "**" and collapsed and collapsed[-1] == "**":
            continue
        collapsed.append(seg)
    pieces: list[str] = []
    last = len(collapsed) - 1
    for k, seg in enumerate(collapsed):
        if seg == "**":
            pieces.append(".+" if k == last else "(?:[^/]+/)*")
            continue
        toks = _tokens(seg)
        if toks is None:
            return "invalid"
        pieces.append(_segment_regex(toks) + ("" if k == last else "/"))
    body = "".join(pieces)
    prefix = "" if anchored else "(?:[^/]+/)*"
    return _Rule(re.compile(prefix + body, flags | re.DOTALL), negated, dir_only)


@dataclass(frozen=True)
class IgnoreRules:
    """The rules of one ignore file (or one exclude list), compiled once."""

    _rules: tuple[_Rule, ...]
    _base: tuple[str, ...]
    _fold: bool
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
        base_segs = tuple(s for s in _nfc(base).split("/") if s)
        if fold:
            base_segs = tuple(s.lower() for s in base_segs)
        return cls(tuple(rules), base_segs, fold, tuple(invalid))

    def match(self, rel_path: str, *, is_dir: bool) -> bool | None:
        """What these rules decide for exactly `rel_path` (posix, relative to the root):
        True to ignore, False when a `!` rule re-includes it, None when no rule decided or
        the path is not below this rule file's folder. Parents are not consulted."""
        return self._match(_nfc(rel_path), is_dir)

    def _match(self, path: str, is_dir: bool) -> bool | None:
        rel = self._relative(path)
        if not rel:
            return None
        for rule in reversed(self._rules):
            if rule.dir_only and not is_dir:
                continue
            if rule.regex.fullmatch(rel):
                return not rule.negated
        return None

    def _relative(self, path: str) -> str:
        if not self._base:
            return path
        segs = path.split("/")
        n = len(self._base)
        if len(segs) <= n:
            return ""
        head = segs[:n]
        if self._fold:
            head = [s.lower() for s in head]
        if tuple(head) != self._base:
            return ""
        return "/".join(segs[n:])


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
