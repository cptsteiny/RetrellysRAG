"""The `ingest.*` keys that phase P2 of milestone M1 reads (spec 12 section 5.3, CFG-060,
CFG-061, CFG-102, CFG-103, CFG-116).

Spec 12 section 13 puts every `ingest.*` key in M1 except the M7 keys: layout, the OCR keys other
than `ingest.ocr.min_chars_per_page`, watch and schedule. `ingest.history.*` is registered by
`keys_m1` (P1). `ingest.parsers.<format_id>` pins a parser per format (ING-102); its placeholder
matches a format id of spec 03 (CFG-043), and its default is unset (no pin).

Defaults are `[CAL]` as the rows mark them. Ranges follow CFG-102 (counts, sizes and durations at
least 0; the two fractions 0 to 1); the owner states no other bound, so none is registered, except
spec 03's: `ingest.chunk.target_tokens` and `ingest.tables.wide_columns` at least 1, and two
cross-key rules (CFG-103), `ingest.chunk.overlap_tokens` at most 10 % of `target_tokens`, and
`min_tokens` <= `target_tokens` <= `max_tokens` (CH-097). Chunking refuses settings that break
them (`ingest.drafts.ChunkSettings`), so the configuration refuses them first, naming the key.

The security keys (class S: `ingest.secrets.*`, `ingest.injection.*`,
`ingest.limits.max_archive_*`, `ingest.url.allow_private`) are restrictive (CFG-116). Their held
values are the strict direction where one exists (mode `skip`, no private hosts) and the key's
default for a number; a list holds nothing (no allow-list entry, rule or exempt path). A held
value is therefore not the strictest value of every key: a number or a list another layer sets
can be stricter. The refusal of ingestion, sync and URL fetching while one of these keys is held
(spec 12 section 6.1, CFG-117), and the per-key stricter order that replaces the resolver's
equal-or-held rule, arrive in P3 (CH-084); until then nothing in P2 checks `held`.

The shape and validity of the pattern lists is the scan's: `ingest.secrets.allowlist` and
`.rules.extra` are checked by `security.secrets.load_rules`, the code that reads them, so a value
the registry accepts is a value the scan loads. A message never carries the value (CFG-123).
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from typing import Any

import regex

from retrellysrag import __version__
from retrellysrag.config.keys import KeyType
from retrellysrag.config.registry import (
    CrossKeyRule,
    Derived,
    EffectiveView,
    KeyClass,
    KeySpec,
    Layer,
)

_USER: frozenset[Layer] = frozenset({"default", "user"})
_USER_CORPUS: frozenset[Layer] = frozenset({"default", "user", "corpus"})
_CORPUS: frozenset[Layer] = frozenset({"default", "corpus"})
_SPEC_03 = "spec 03 section 20; spec 12 section 5.3"
_SPEC_01 = "spec 01 section 14; spec 12 section 5.3"
_SPEC_15 = "spec 15 section 20; spec 12 section 5.3"
_SPEC_03_15 = "spec 03 section 20; spec 15 section 20; spec 12 section 5.3"

KB = 1024

# Spec 03 section 20: "at most 10 % `[CAL]` of target" (CFG-103).
OVERLAP_MAX_PERCENT = 10
OVERLAP_KEY = "ingest.chunk.overlap_tokens"
TARGET_KEY = "ingest.chunk.target_tokens"
MAX_KEY = "ingest.chunk.max_tokens"
MIN_KEY = "ingest.chunk.min_tokens"

# ING-017, in the spec's order.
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


def _is_count(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _overlap_within_target(view: EffectiveView) -> bool:
    overlap, target = view.get(OVERLAP_KEY), view.get(TARGET_KEY)
    if not (_is_count(overlap) and _is_count(target)):
        return True  # a value that is not a count is refused by its own key's check
    return overlap * 100 <= target * OVERLAP_MAX_PERCENT  # type: ignore[operator]


OVERLAP_RULE = CrossKeyRule(
    keys=(OVERLAP_KEY, TARGET_KEY),
    holds=_overlap_within_target,
    expected=(
        f"{OVERLAP_KEY} at most {OVERLAP_MAX_PERCENT} % of {TARGET_KEY} (spec 03 section 20)"
    ),
    owner="spec 03 section 20",
)


def _sizes_ordered(view: EffectiveView) -> bool:
    low, target, high = view.get(MIN_KEY), view.get(TARGET_KEY), view.get(MAX_KEY)
    if not (_is_count(low) and _is_count(target) and _is_count(high)):
        return True  # a value that is not a count is refused by its own key's check
    return low <= target <= high  # type: ignore[operator]


CHUNK_SIZE_RULE = CrossKeyRule(
    keys=(MIN_KEY, TARGET_KEY, MAX_KEY),
    holds=_sizes_ordered,
    expected=f"{MIN_KEY} <= {TARGET_KEY} <= {MAX_KEY} (spec 03 section 20)",
    owner="spec 03 section 20",
)


def _scan_rules_problem(key: str, expected: str) -> Callable[[object, EffectiveView], str | None]:
    """A validator that loads ``key`` through the scan's own loader (`load_rules`)."""

    def check(value: object, view: EffectiveView) -> str | None:
        from retrellysrag.security.secrets import load_rules

        try:
            load_rules({key: value})
        # ValueError: the scan's own refusal. RecursionError and OverflowError: `re.compile` on a
        # pattern nested or counted beyond what the parser holds (the scan does not catch them).
        # Anything else is a defect and propagates.
        except (ValueError, RecursionError, OverflowError):
            return expected
        return None

    return check


# The expectation a refusal carries is the key's help. A regex is refused when a repeat of
# varying count sits inside a repeat that can run more than once, or an alternation of more than
# single characters under such a repeat (SEC-065). The accepted rules that are still slow are
# named so that a user can avoid them (CH-078).
_REGEX_HELP = (
    "a regex that compiles, with no repeat of varying count inside a repeat and no alternation "
    "under a repeat (spell the group out or use a character class). A regex the check accepts "
    "can still be slow on a long line: an unbounded run before a literal that may be missing "
    "(\\w+_secretkey, .*password) takes time quadratic in the line, and adjacent repeats over "
    "the same characters take a degree that grows with their number"
)
_ALLOWLIST_EXPECTED = (
    "list of tables, each with reason and at least one of rule, path_glob, value_sha256 "
    f"(64 hex characters) or regex ({_REGEX_HELP})"
)
_EXTRA_EXPECTED = (
    f"list of tables, each with id, regex ({_REGEX_HELP}) and optional group (a group the "
    "regex has)"
)


_SCOPE_RULE_FIELDS = frozenset({"glob", "regex", "key", "value"})
_SCOPE_FIELDS_EXPECTED = (
    "list of tables whose only fields are glob, regex, key and value, each text"
)
_SCOPE_REGEX_EXPECTED = (
    "list of tables whose regex has no repeat of varying count inside a repeat and no "
    "alternation under a repeat; spell the group out or use a character class"
)
_SCOPE_COUNT_EXPECTED = (
    "list of tables whose regex has at most one repeat whose count can vary (*, +, ?, {n,} or "
    "{n,m}; a fixed count {n} is not counted); use a glob rule instead, or match a path segment "
    "with one [^/]+"
)
# The ways the alternation groups of a path-rule regex allow together: the product of their
# branch counts (U15-R4). [CAL] At 4, one `.*` with groups of short branches that match the
# same text searched a 4,096-character path in about 0.26 s on the development machine (macOS,
# Python 3.13); at 8 it took 0.56 s and at 16 1.1 s, over the 1 s bound of the timing test.
# Wider branches take longer at 4 ways: the work limit below bounds them.
_ALTERNATION_LIMIT = 4
_SCOPE_BRANCH_EXPECTED = (
    f"list of tables whose regex's alternation groups (a|b) allow at most {_ALTERNATION_LIMIT} "
    "ways together (the product of their branch counts); use a glob rule or separate rules "
    "instead"
)
_TAG_RULE_FIELDS = frozenset({"glob", "tags"})
_TAG_FIELDS_EXPECTED = (
    "list of tables whose only fields are glob (text) and tags (a list of text or one text)"
)
# At most this many repeats whose count can vary in a path-rule regex (U15-R1, the owner's limit).
_VARYING_LIMIT = 1
# The parse nodes a path-rule regex may hold (the owner's allow-list, 2026-12-18; the spec
# review's F8), by `re._constants` name: literal characters (`LITERAL`, `NOT_LITERAL` for `[^x]`),
# `.` (`ANY`), character classes and their escapes (`IN`: `[a-z]`, `\d`, `\w`, `\s`), anchors
# (`AT`: `^`, `$`, `\A`, `\Z`, `\b`, `\B`), groups of every kind (`SUBPATTERN`: capturing,
# non-capturing, named, and scoped flags such as `(?i:...)`), alternation (`BRANCH`) and
# greedy or lazy repeats (`MAX_REPEAT`, `MIN_REPEAT`). Inline flags (`(?i)`, `(?x)`) are no node
# and are kept: they change which characters match, not how a search backtracks. Anything else
# is refused, named by `_PATH_REGEX_FEATURES` when it is known: a backreference costs time cubic
# in the path under the other limits (`(.+)\1x`: 1.6 s on 4,096 characters); a lookaround runs a
# search inside the search; a conditional, an atomic group and a possessive repeat are refused
# so that the list holds plain syntax only (Python 3.11 and later parse the last two).
_PATH_REGEX_OPS = frozenset(
    {
        "LITERAL",
        "NOT_LITERAL",
        "ANY",
        "IN",
        "AT",
        "SUBPATTERN",
        "BRANCH",
        "MAX_REPEAT",
        "MIN_REPEAT",
    }
)
_LOOKAROUND = "lookahead or lookbehind ((?=, (?!, (?<= or (?<!)"
_PATH_REGEX_FEATURES = {
    "GROUPREF": "backreference (\\1 or (?P=name))",
    "GROUPREF_EXISTS": "conditional ((?(1)yes|no))",
    "ASSERT": _LOOKAROUND,
    "ASSERT_NOT": _LOOKAROUND,
    "FAILURE": _LOOKAROUND,  # `(?!)`, an empty negative lookahead
    "ATOMIC_GROUP": "atomic group ((?>...))",
    "POSSESSIVE_REPEAT": "possessive repeat (*+, ++, ?+ or {m,n}+)",
}


def _feature_expected(feature: str) -> str:
    return (
        f"list of tables whose regex has no {feature}: a path-rule regex holds only literal "
        "characters, character classes, anchors, groups, alternation and repeats; use a glob "
        "rule instead"
    )


def _refused_feature(pattern: str) -> str | None:
    """The first feature of ``pattern`` outside `_PATH_REGEX_OPS`, named, or None. A node the
    set does not hold and `_PATH_REGEX_FEATURES` does not name is refused too, as a feature
    outside the list: the check names what it accepts. Then a capturing group whose body is
    empty (`_EMPTY_GROUP`), and the text forms `re` and the `regex` library read differently
    (`_engine_feature`). ``pattern`` compiles."""
    from re import _constants as constants  # type: ignore[attr-defined]

    nodes = _nodes(pattern)
    for op, _ in nodes:
        name = str(op)
        if name not in _PATH_REGEX_OPS:
            return _PATH_REGEX_FEATURES.get(name, "feature outside that list")
    for op, av in nodes:
        if op == constants.SUBPATTERN and av[0] is not None and _empty_body(av[3]):
            return _EMPTY_GROUP
    return _engine_feature(pattern)


# A capturing group whose body is empty: `regex` compiles a run of them in time quadratic in its
# length (`(){1000}`: 3.7 ms, `(){8189}`, at the size cap: 0.3 s; `(?P<n>){4000}`: 71 ms), where a
# body with an item compiles in linear time (`(\b){4094}`: 0.6 ms) and so does an empty
# non-capturing group (`(?:){4094}`: 0.1 ms; FB-U15h). No path rule needs one.
_EMPTY_GROUP = "empty capturing group (a capturing group, named or not, with nothing inside)"


def _empty_body(items: Any) -> bool:
    """Whether a parsed body holds no item: nothing but groups, repeats and alternations whose
    bodies hold none. `re`'s parse has already dropped comments, white space under (?x) and
    flags, and reads a plain non-capturing group as its contents."""
    from re import _constants as constants  # type: ignore[attr-defined]

    for op, av in items:
        if op == constants.SUBPATTERN:
            inner = [av[3]]
        elif op in (constants.MAX_REPEAT, constants.MIN_REPEAT):
            inner = [av[2]]
        elif op == constants.BRANCH:
            inner = list(av[1])
        else:
            return False
        if not all(_empty_body(sub) for sub in inner):
            return False
    return True


# Text the matching engine, the `regex` library under VERSION0, reads otherwise than `re`, whose
# parse the limits read (FB-U15f): after an item, a brace that is not a count is a fuzzy-matching
# constraint in `regex` (`(?:docs){e<=1}`) and literal text in `re`; inside a character class, a
# `[` opens a POSIX class (`[[:alpha:]]`) or a nested set in `regex`.
_BRACE = "brace that is not a count {n}, {n,}, {,m} or {n,m} (write a literal brace as \\{)"
_CLASS_BRACKET = "[ inside a character class (write it as \\[)"
_COUNT_RE = re.compile(r"\{(?:\d+|\d*,\d*)\}")
_CHAR_NAME_RE = re.compile(r"\{[A-Za-z0-9 -]*\}")


def _engine_feature(pattern: str) -> str | None:
    """`_BRACE` when ``pattern`` holds an unescaped `{` that does not start a count, or any
    unescaped `{` inside a character class; `_CLASS_BRACKET` when it holds an unescaped `[`
    inside a class; else None. The scan reads escapes (`\\N{name}` with a name of letters,
    digits, spaces and hyphens only) and classes as both engines do, and reads a comment
    (`(?#...)`, or `#` under `(?x)`) as regex text, so a brace or bracket in a comment is refused
    too: a comment can then never hide a `{` from the scan (known limit, tested)."""
    i, n, in_class = 0, len(pattern), False
    while i < n:
        char = pattern[i]
        if char == "\\":
            if pattern.startswith("N{", i + 1):
                name = _CHAR_NAME_RE.match(pattern, i + 2)
                if name is None:
                    return _BRACE
                i = name.end()
            else:
                i += 2
        elif in_class:
            if char == "[":
                return _CLASS_BRACKET
            if char == "{":
                return _BRACE
            in_class = char != "]"
            i += 1
        elif char == "[":
            in_class = True
            i += 1
            if pattern.startswith("^", i):
                i += 1
            if pattern.startswith("]", i):  # a `]` first in a class is a member
                i += 1
        elif char == "{":
            count = _COUNT_RE.match(pattern, i)
            if count is None:
                return _BRACE
            i = count.end()
        else:
            i += 1
    return None


# [CAL] The `regex` library writes a counted repeat out in full when it compiles it, where `re`
# keeps a count: `a{1000000}` took 280 MB and `a{100000000}` 26 GB on the development machine. So
# a path-rule regex's text, each character counted once for every copy the repeats around it make
# (`_text_scan`), is at most this, checked before `regex` compiles it (FB-U15f). The size is
# read from the text, never from a parser's view: `re`'s parse merges duplicate class members and
# folds single-character alternatives into a class, and `regex` writes both out (U15-H1: a
# `[<\w 2,040 times>]{16000}` of size 16,000 by `re`'s parse took 4.3 GB). Each counted
# character cost `regex` at most about 130 bytes in FB-U15h's probes, so a rule at the cap
# compiles in at most about 2 MB and, with empty capturing groups refused (`_EMPTY_GROUP`), in at
# most about 8 ms in those probes. Every accepted form of the timing tests fits.
_SIZE_CAP = 16384
_SCOPE_SIZE_EXPECTED = (
    f"list of tables whose regex's counts expand to at most {_SIZE_CAP} characters of its text: "
    "each character counted once for every copy the repeats around it make (a count's minimum, "
    "one more when it can vary, at least one); use a glob rule instead"
)
# [CAL] The longest path-rule regex, in characters, checked before either engine compiles it
# (U15-G1). An honest rule is under 200 characters (the longest accepted form in the tests is
# under 200); 4,096 is twenty times that. With the span cap and the nesting cap below it bounds
# what the size cap does not model: the time of the parse, of `re.compile` and of the checks'
# scans, which read the text a few times.
_LENGTH_CAP = 4096
_SCOPE_LENGTH_EXPECTED = (
    f"list of tables whose regex is at most {_LENGTH_CAP} characters long; use a glob rule instead"
)
# [CAL] How deep the groups of a path-rule regex nest, read from the text before either engine
# parses it (U15-J2). Both parsers recurse for each level (`regex`'s about three Python frames,
# `re`'s about two, and the checks' own walks one or two), so without a cap a rule nested a few
# hundred deep compiles or not by the depth of the caller's stack: accepted at write, it raised
# `RecursionError` where the worker matched it. At 32, a validation and a match each need about
# 150 frames of the default limit of 1,000 (FB-U15i's report), so every caller has hundreds to
# spare; no path rule needs more than a few levels.
_DEPTH_CAP = 32
_SCOPE_DEPTH_EXPECTED = (
    f"list of tables whose regex nests groups at most {_DEPTH_CAP} deep; use a glob rule instead"
)
# [CAL] How many code points the character class ranges of a path-rule regex cover together, read
# from `re`'s parse before `re.compile` (U15-J1). `re.compile` walks every code point a range
# covers up to U+FFFF (`re._compiler._optimize_charset`, about 22 ns each, 31 under (?i)); the
# part above U+FFFF costs one step, so it counts one. 1,364 distinct ranges up to U+FFFF fit in
# 4,094 characters and took 1.8 s, 2.6 s under (?i). At 262,144, four times the BMP, the slowest
# accepted `re.compile` measured is about 16 ms (uncased ranges under (?i), which `re` walks
# twice); an honest class covers a script or a few (`[\u4e00-\u9fff]`: 20,992). What the length
# cap still allows: about 1,000 small classes under (?i) cost `re.compile` up to about 40 ms, a
# fixed cost per class (FB-U15i's report). The parse removes only exact duplicates, and this
# counts what the parse hands `re.compile`, so no merge can hide a range from it.
_SPAN_CAP = 262144
_SCOPE_SPAN_EXPECTED = (
    f"list of tables whose regex's character class ranges cover at most {_SPAN_CAP} characters "
    "together (a range counting each character it covers up to U+FFFF and one for all it covers "
    "above); use a glob rule or narrower ranges instead"
)
# The scan of `_text_scan`: white space that (?x) skips, a count's text (`{}`, a literal in
# both engines, scans as a count of one, the same size), and the flag groups. A lazy `?` after a
# count scans as a count of one too, the same size again.
_VERBOSE_SPACE = " \t\n\r\v\f"
_COUNT_PARTS_RE = re.compile(r"\{(\d*)(,?)(\d*)\}")
_FLAG_GROUP_RE = re.compile(r"\(\?([aiLmsux]*)(?:-([aiLmsux]*))?([:)])")
_ESCAPE_DIGITS = {"x": (2, "0123456789abcdefABCDEF"), "u": (4, "0123456789abcdefABCDEF")}
_ESCAPE_DIGITS["U"] = (8, _ESCAPE_DIGITS["x"][1])


def _text_scan(pattern: str) -> tuple[int, int]:
    """The size of ``pattern`` that `_SIZE_CAP` bounds and the depth its groups nest to
    (`_DEPTH_CAP`), both read from its text before either engine parses it (U15-H1, U15-J2).

    The size: each
    character counts once for every copy the repeats around it make, a repeat making its
    minimum count of copies, one more when its count can vary, at least one; the counts of
    nested repeats multiply. A count's own text counts as text outside its body. So `a{3}` is 6
    and `(?:ab){2}` 15. The result is at most `_SIZE_CAP` + 1, since only the comparison with the
    cap matters.

    The scan delimits what a count covers as both engines read it: an escape is all its
    characters (`\\x41`, `\\N{...}`, `\\0` and up to two more digits), a class ends at its first
    unescaped `]` that is not its first member, a group at its matching `)`, a comment `(?#...)`
    at its first unescaped `)`, and under (?x) a count reaches back over white space and `#`
    comments to the item before them. Comments and that white space count once, outside the
    body. Since a global (?x) may be read either way, the text is scanned with and without it
    and the larger size and depth are kept; scoped (?x:...) and (?-x:...) are followed. The
    depth counts groups only: a comment, a class or an escaped parenthesis opens none. The scan
    reads any text: ``pattern`` is at most `_LENGTH_CAP` characters, so a count's digits always
    convert, and an unbalanced parenthesis only ends the scan's groups early or late."""
    plain, verbose = _scan_size(pattern, False), _scan_size(pattern, True)
    return max(plain[0], verbose[0]), max(plain[1], verbose[1])


class _Frame:
    """One group being scanned: ``done`` holds the size of its finished items, ``last`` that of
    the item a count would cover (None when none can), ``gap`` the comments and skipped white
    space since that item, ``opener`` the length of the group's opening text."""

    __slots__ = ("done", "gap", "last", "opener", "verbose")

    def __init__(self, verbose: bool, opener: int) -> None:
        self.done, self.last, self.gap = 0, None, 0
        self.verbose, self.opener = verbose, opener

    def item(self, size: int, cap: int) -> None:
        self.done = min(cap, self.done + (self.last or 0) + self.gap)
        self.last, self.gap = min(cap, size), 0

    def loose(self, size: int, cap: int) -> None:
        if self.last is None:
            self.done = min(cap, self.done + size)
        else:
            self.gap += size

    def total(self, cap: int) -> int:
        return min(cap, self.done + (self.last or 0) + self.gap)


def _scan_size(pattern: str, verbose: bool) -> tuple[int, int]:
    """`_text_scan` with (?x) on or off at the start of ``pattern``."""
    cap = _SIZE_CAP + 1
    n = len(pattern)
    stack = [_Frame(verbose, 0)]
    i = depth = 0
    while i < n:
        frame, char = stack[-1], pattern[i]
        count = _COUNT_PARTS_RE.match(pattern, i) if char == "{" else None
        if frame.verbose and char in _VERBOSE_SPACE:
            frame.loose(1, cap)
            i += 1
        elif frame.verbose and char == "#":
            end = pattern.find("\n", i)
            end = n if end < 0 else end + 1
            frame.loose(end - i, cap)
            i = end
        elif char == "\\":
            end = _escape_end(pattern, i)
            frame.item(end - i, cap)
            i = end
        elif char == "[":
            end = _class_end(pattern, i)
            frame.item(end - i, cap)
            i = end
        elif char in "*+?" or count is not None:
            if count is not None:
                low = int(count[1] or 0)
                high = low if not count[2] else (int(count[3]) if count[3] else None)
                end = count.end()
            else:
                low, high = {"*": (0, None), "+": (1, None), "?": (0, 1)}[char]
                end = i + 1
            if frame.last is None:
                frame.loose(end - i, cap)
            else:
                copies = max(low + (high != low), 1)
                frame.last = min(cap, frame.last * copies + frame.gap + end - i)
                frame.gap = 0
            i = end
        elif char == "|":
            frame.item(1, cap)
            frame.done, frame.last = frame.total(cap), None
            i += 1
        elif char == "(":
            i = _open_group(pattern, i, stack, cap)
            depth = max(depth, len(stack) - 1)
        elif char == ")" and len(stack) > 1:
            group = stack.pop()
            stack[-1].item(group.opener + group.total(cap) + 1, cap)
            i += 1
        else:
            frame.item(1, cap)
            i += 1
    while len(stack) > 1:  # unclosed: `re` refuses it, so this only keeps the scan total
        group = stack.pop()
        stack[-1].item(group.opener + group.total(cap), cap)
    return stack[0].total(cap), depth


def _class_span(pattern: str) -> int:
    """How many code points the character class ranges of ``pattern`` cover together, as
    `_SPAN_CAP` counts them: each range its code points up to U+FFFF, and one for all it covers
    above. Read from `re`'s parse, the input of `re.compile`, which walks those code points; a
    single character or a category such as `\\w` costs `re.compile` one step and is not counted.
    ``pattern`` nests no deeper than `_DEPTH_CAP`."""
    from re import _constants as constants  # type: ignore[attr-defined]

    span = 0
    for op, av in _nodes(pattern):
        if op != constants.IN:
            continue
        for member, value in av:
            if member == constants.RANGE:
                low, high = value
                span += max(0, min(high, 0xFFFF) - low + 1) + (high > 0xFFFF)
    return span


def _open_group(pattern: str, i: int, stack: list[_Frame], cap: int) -> int:
    """Read the `(` at ``i``: a comment or a global flag group counts as loose text, a
    backreference `(?P=name)` as an item, anything else opens a group on ``stack``. Returns
    where the scan goes on."""
    frame, n = stack[-1], len(pattern)
    if pattern.startswith("(?#", i):
        end = _comment_end(pattern, i)
        frame.loose(end - i, cap)
        return end
    if pattern.startswith("(?P=", i):
        close = pattern.find(")", i)
        end = n if close < 0 else close + 1
        frame.item(end - i, cap)
        return end
    verbose = frame.verbose
    flags = _FLAG_GROUP_RE.match(pattern, i)
    if flags is not None:
        if flags[3] == ")":  # a global flag: (?x) is read both ways by `_text_scan`
            frame.loose(flags.end() - i, cap)
            return flags.end()
        verbose = (verbose or "x" in flags[1]) and "x" not in (flags[2] or "")
        end = flags.end()
    elif pattern.startswith(("(?P<", "(?("), i):
        close = pattern.find(">" if pattern[i + 2] == "P" else ")", i)
        end = n if close < 0 else close + 1
    elif pattern.startswith(("(?<=", "(?<!"), i):
        end = i + 4
    elif pattern.startswith("(?", i):
        end = min(n, i + 3)
    else:
        end = i + 1
    stack.append(_Frame(verbose, end - i))
    return end


def _escape_end(pattern: str, i: int) -> int:
    """Where the escape at ``i`` ends: `\\x` and two hex digits, `\\u` four, `\\U` eight,
    `\\N{name}`, a digit and up to two more, else the backslash and one character."""
    n = len(pattern)
    end = i + 2
    if end > n:
        return n
    kind = pattern[i + 1]
    if kind == "N" and pattern.startswith("{", end):
        close = pattern.find("}", end)
        return n if close < 0 else close + 1
    width, digits = _ESCAPE_DIGITS.get(kind, (2 if kind.isdigit() else 0, "0123456789"))
    stop = min(n, end + width)
    while end < stop and pattern[end] in digits:
        end += 1
    return end


def _class_end(pattern: str, i: int) -> int:
    """Where the class opened at ``i`` ends: after its first unescaped `]` that is not its first
    member (after an optional `^`), reading escapes whole."""
    n = len(pattern)
    j = i + 1
    if pattern.startswith("^", j):
        j += 1
    if pattern.startswith("]", j):
        j += 1
    while j < n:
        if pattern[j] == "\\":
            j = _escape_end(pattern, j)
        elif pattern[j] == "]":
            return j + 1
        else:
            j += 1
    return n


def _comment_end(pattern: str, i: int) -> int:
    """Where the comment `(?#...)` at ``i`` ends: after its first `)` not escaped by a
    backslash, as both engines read it."""
    n = len(pattern)
    j = i + 3
    while j < n:
        if pattern[j] == "\\":
            j += 2
        elif pattern[j] == ")":
            return j + 1
        else:
            j += 1
    return n


# The work limit (the owner's choice A, 2026-12-18; FB-U15d's open invariant). A search tries
# what follows the one varying repeat at every start and every place the repeat can stop, so a
# repeat that can run the whole path costs time quadratic in the path times the work of one try
# of that tail. Work: the characters each way of the alternation groups tests after the repeat,
# added up (never more than the ways times the widest match), times the ways of the groups
# before it. [CAL] At 16, the slowest regex FB-U15e could build, `(.)*(?:a{2}|a)(?:a{2}|a)!`,
# searched a 4,096-character path in 0.35 s under `re` on the development machine (macOS, 3.13);
# the forms FB-U15d measured at 0.4 to 2.5 s have work 30 to 4,004. A branch inside a fixed count
# of one adds the tail once, not once per way (U15-E4): `(.)*(?:a{3}|a{2}|a|b){1}!`, work 14,
# took 0.47 s, the slowest accepted form found; kept, since the time budget is the bound.
_WORK_LIMIT = 16
# [CAL] A character class, `\b` or `\B`, or a cased letter under `(?i)`, counts this many
# characters: per character tested, `\w` and `\B` took about 8 times a literal in a counted
# repeat, a case-folded class about 20 times (`(?i:[a-z]){8}`: 0.31 s after `.*`). At 2, a
# class tail at work 15 took 0.39 s; at 4 the slowest tail is the branch form above. A counted
# repeat `{n}` is one step more, and a counted group `(?:ab){n}` this many more each pass: `re`
# runs a longer body a pass at a time (`.*(?:a{2}){16}!`: 1.2 s, about 0.07 s a pass).
_CLASS_WEIGHT = 4
# [CAL] A varying repeat that can run at most this many characters has no work limit: the
# search then tries the tail at most this many times plus one per start, and a tail with no
# repeat before it costs at most 0.075 s (4 ways of 2,048 case-folded class characters). At 3
# the slowest such regex took 0.30 s; at 16 1.2 s and at 64 3.3 s, over the 1 s bound
# (FB-U15e's report).
_WORK_SPAN = 3
_SCOPE_WORK_EXPECTED = (
    f"list of tables whose regex has at most {_WORK_LIMIT} work after a repeat that can run past "
    f"{_WORK_SPAN} characters: the characters each way of its alternation groups tests after "
    f"that repeat, added up, a character class, \\b, \\B or a letter under (?i) counting "
    f"{_CLASS_WEIGHT}, a counted repeat {{n}} one more and each pass of a counted group "
    f"{_CLASS_WEIGHT} more; use a glob rule instead, start the regex with ^ outside any group "
    "and without (?m) (it is then tried at one start only), or drop a leading .* (a search "
    "tries every start)"
)


def _work_after_repeat(pattern: str) -> int:
    """The work after the varying repeats of ``pattern`` that can run past `_WORK_SPAN`
    characters, the largest if there are several, or 0 when there is none. A repeat's tail is
    what follows it at its own depth and at every enclosing one; the work of one try of the tail
    adds up the characters each way tests (`_tail_work`), and the alternation groups before the
    repeat multiply it. ``pattern`` compiles and holds no repeat inside a repeat with a count
    above 1 (SEC-065), so every tail is of fixed width."""
    from re import _parser as parser  # type: ignore[attr-defined]

    parsed = parser.parse(pattern)
    found: list[int] = []
    _visit(list(parsed), 1, 0, parsed.state.flags, found)
    return max(found, default=0)


def _start_anchored(pattern: str) -> bool:
    """Whether a search tries ``pattern`` at one start only, so that it needs no work limit
    (the owner's choice, 2026-12-19): its first node is `^` or `\\A`, outside any group or
    alternation, and no multiline flag is set, globally (`(?m)`) or in a scoped group
    (`(?m:...)`) anywhere, since `^` then matches after every newline. The other limits still
    apply. ``pattern`` compiles."""
    from re import _constants as constants  # type: ignore[attr-defined]
    from re import _parser as parser  # type: ignore[attr-defined]

    parsed = parser.parse(pattern)
    if parsed.state.flags & re.MULTILINE:
        return False
    if any(op == constants.SUBPATTERN and av[1] & re.MULTILINE for op, av in _nodes(pattern)):
        return False
    items = list(parsed)
    starts = {constants.AT_BEGINNING, constants.AT_BEGINNING_STRING}
    return bool(items) and items[0][0] == constants.AT and items[0][1] in starts


def _visit(items: list[Any], before: int, after: int, flags: int, found: list[int]) -> None:
    """Record in ``found`` the work after each long varying repeat in ``items``: ``before`` is
    the ways of the groups before ``items``, ``after`` the work of what follows them."""
    from re import _constants as constants  # type: ignore[attr-defined]

    tails = [0] * len(items)
    work = after
    for i in reversed(range(len(items))):
        tails[i] = work
        if not _holds_varying(*items[i]):
            work = _tail_work(items[i], work, flags)
    ways = before
    for i, (op, av) in enumerate(items):
        if _is_varying(op, av):
            if _span(av) > _WORK_SPAN:
                found.append(ways * tails[i])
        elif _holds_varying(op, av):
            if op == constants.SUBPATTERN:
                _visit(list(av[3]), ways, tails[i], (flags | av[1]) & ~av[2], found)
            elif op == constants.BRANCH:
                for branch in av[1]:
                    _visit(list(branch), ways, tails[i], flags, found)
        else:
            ways *= _branch_ways(op, av)


def _tail_work(node: tuple[Any, Any], after: int, flags: int) -> int:
    """The work of one try of ``node`` followed by what has work ``after``, every way: a
    character or an anchor adds its weight, an alternation adds up each branch followed by
    ``after``, a fixed count `{n}` adds n times its body (branch-free under SEC-065's check)
    and one step for a one-character body, or `_CLASS_WEIGHT` a pass for a longer one."""
    from re import _constants as constants  # type: ignore[attr-defined]

    op, av = node
    if op == constants.SUBPATTERN:
        flags = (flags | av[1]) & ~av[2]
        return _sequence_work(av[3], after, flags)
    if op == constants.BRANCH:
        return sum(_sequence_work(branch, after, flags) for branch in av[1])
    if op in (constants.MAX_REPEAT, constants.MIN_REPEAT):
        body = _sequence_work(av[2], 0, flags)
        if _one_character(av[2]):
            return av[1] * body + 1 + after
        return av[1] * (body + _CLASS_WEIGHT) + after
    if op == constants.IN:
        return _CLASS_WEIGHT + after
    if op in (constants.LITERAL, constants.NOT_LITERAL):
        char = chr(av)
        cased = flags & re.IGNORECASE and char.lower() != char.upper()
        return (_CLASS_WEIGHT if cased else 1) + after
    if op == constants.AT and av in (constants.AT_BOUNDARY, constants.AT_NON_BOUNDARY):
        return _CLASS_WEIGHT + after
    # `.` and the other anchors. A node outside the allow-list is refused before this counts.
    return 1 + after


def _one_character(body: Any) -> bool:
    """Whether a repeat's body is one character, through non-capturing groups: `re` then runs
    the repeat as one loop, where a longer body costs a step per pass (`re._compiler._simple`)."""
    from re import _constants as constants  # type: ignore[attr-defined]

    items = list(body)
    if len(items) != 1:
        return False
    op, av = items[0]
    if op == constants.SUBPATTERN:
        return av[0] is None and _one_character(av[3])
    return op in (constants.LITERAL, constants.NOT_LITERAL, constants.ANY, constants.IN)


def _sequence_work(items: Any, after: int, flags: int) -> int:
    work = after
    for node in reversed(list(items)):
        work = _tail_work(node, work, flags)
    return work


def _is_varying(op: object, av: Any) -> bool:
    from re import _constants as constants  # type: ignore[attr-defined]

    return op in (constants.MAX_REPEAT, constants.MIN_REPEAT) and av[0] != av[1]


def _holds_varying(op: object, av: Any) -> bool:
    if _is_varying(op, av):
        return True
    return any(_holds_varying(o, a) for sub in _subpatterns(av) for o, a in sub)


def _branch_ways(op: object, av: Any) -> int:
    """The product of the branch counts of the alternation groups in one node, at any depth."""
    from re import _constants as constants  # type: ignore[attr-defined]

    ways = len(av[1]) if op == constants.BRANCH else 1
    for sub in _subpatterns(av):
        for o, a in sub:
            ways *= _branch_ways(o, a)
    return ways


def _span(av: Any) -> int:
    """The most characters a repeat `(low, high, body)` can match: its count times the body's
    widest match, `MAXREPEAT` when either is unbounded."""
    from re import _constants as constants  # type: ignore[attr-defined]

    high, body = av[1], av[2]
    width = body.getwidth()[1]
    if high >= constants.MAXREPEAT or width >= constants.MAXREPEAT:
        return int(constants.MAXREPEAT)
    return int(high * width)


def _subpatterns(av: object) -> list[Any]:
    from re import _parser as parser  # type: ignore[attr-defined]

    if isinstance(av, parser.SubPattern):
        return [av]
    if isinstance(av, tuple | list):
        return [sub for item in av for sub in _subpatterns(item)]
    return []


def _varying_repeats(pattern: str) -> int:
    """The number of repeats in ``pattern`` whose count can vary (`*`, `+`, `?`, `{n,}`, `{n,m}`
    with m > n; greedy, lazy or possessive), wherever they sit: groups, alternations,
    lookarounds, conditionals, atomic groups. A fixed count `{n}` or `{n,n}` is not counted.
    ``pattern`` compiles."""
    from re import _constants as constants  # type: ignore[attr-defined]

    repeats = {
        getattr(constants, name)
        for name in ("MAX_REPEAT", "MIN_REPEAT", "POSSESSIVE_REPEAT")
        if hasattr(constants, name)
    }
    return sum(1 for op, av in _nodes(pattern) if op in repeats and av[0] != av[1])


def _alternation_ways(pattern: str) -> int:
    """The product of the branch counts of every alternation group in ``pattern``, wherever it
    sits (U15-R4). An alternation the parser turns into a character class (single characters,
    or what follows a shared first character) is no group; a conditional `(?(1)a|b)` chooses
    by its group and is not counted. ``pattern`` compiles."""
    from re import _constants as constants  # type: ignore[attr-defined]

    ways = 1
    for op, av in _nodes(pattern):
        if op == constants.BRANCH:
            ways *= len(av[1])
    return ways


def _nodes(pattern: str) -> list[tuple[object, Any]]:
    """Every `(op, av)` node of ``pattern``'s parse, at every depth: groups, alternations,
    lookarounds, conditionals, atomic groups, repeat bodies."""
    from re import _parser as parser  # type: ignore[attr-defined]

    def subpatterns(av: object) -> list[object]:
        if isinstance(av, parser.SubPattern):
            return [av]
        if isinstance(av, tuple | list):
            return [sub for item in av for sub in subpatterns(item)]
        return []

    found: list[tuple[object, Any]] = []

    def walk(sub: object) -> None:
        for op, av in sub:  # type: ignore[attr-defined]
            found.append((op, av))
            for inner in subpatterns(av):
                walk(inner)

    walk(parser.parse(pattern))
    return found


def _scope_rules_problem(value: object, view: EffectiveView) -> str | None:
    """`ingest.scope.path_rules` (ING-181): each entry is a table of `glob` or `regex`, `key`
    and `value` and no other field, each text; a `regex` is at most `_LENGTH_CAP` characters,
    nests its groups at most `_DEPTH_CAP` deep (read from its text), its class ranges cover at
    most `_SPAN_CAP` code points (`_class_span`, read from `re`'s parse), it compiles with `re`,
    its counts expand to at most `_SIZE_CAP` (`_text_scan`, read from
    its text), passes SEC-065's check (no nested quantifier, no alternation under a
    repeat), the one `ingest.secrets.*` regexes pass, holds at most one repeat whose count can
    vary (U15-R1), its alternation groups allow at most `_ALTERNATION_LIMIT` ways together
    (U15-R4), it holds only the plain features of `_PATH_REGEX_OPS` and no text the two engines
    read differently (`_engine_feature`; the owner's allow-list), and after a repeat that can run
    past `_WORK_SPAN` characters it has at most `_WORK_LIMIT` work (`_work_after_repeat`, the
    owner's work limit) unless it is anchored at its start (`_start_anchored`), and last it
    compiles with the `regex` library under VERSION0, the engine that matches the rules. The
    limits are checked in that order and the first broken one is named. Each refusal says what
    is wrong. The length, nesting and span caps come before either compile (U15-J1, U15-J2), and
    every other check before `regex`'s (U15-H1), so that validating a rule costs bounded time
    and memory and a refused rule is never compiled by `regex`.

    These limits are a first line, read from `re`'s parse and calibrated on `re`'s engine: the
    accepted forms of the timing tests of `tests/config/test_keys_ingest.py` search a
    4,096-character path within 1 s under `re` (the slowest, `(.)*(?:a{3}|a{2}|a|b){1}!`, 0.47 s;
    U15-E4), but U15-E1 and U15-E2 built accepted forms that take longer, and the `regex`
    library has slow forms of its own (`(.)*a{14}!`: about 1 s). The bound is
    the metadata step's time budget, shared by all the regex rules of one path
    (`ingest/metadata.py`, `PATH_RULE_BUDGET_S`; the owner's choice, 2026-12-19)."""
    from retrellysrag.security.secrets import nested_quantifier, repeated_alternation

    assert isinstance(value, list)
    for entry in value:
        if not isinstance(entry, Mapping):
            return "list of tables"
        if not set(entry) <= _SCOPE_RULE_FIELDS:
            return _SCOPE_FIELDS_EXPECTED
        for field in _SCOPE_RULE_FIELDS:
            if field in entry and not isinstance(entry[field], str):
                return f"list of tables whose {field} is text"
        pattern = entry.get("regex")
        if pattern is not None:
            if len(pattern) > _LENGTH_CAP:
                return _SCOPE_LENGTH_EXPECTED
            size, depth = _text_scan(pattern)
            if depth > _DEPTH_CAP:
                return _SCOPE_DEPTH_EXPECTED
            try:
                span = _class_span(pattern)
                if span <= _SPAN_CAP:
                    re.compile(pattern)
            # RecursionError and OverflowError: a pattern nested or counted beyond what the
            # parser holds. Anything else is a defect and propagates.
            except (re.error, RecursionError, OverflowError):
                return "list of tables whose regex compiles"
            if span > _SPAN_CAP:
                return _SCOPE_SPAN_EXPECTED
            if size > _SIZE_CAP:
                return _SCOPE_SIZE_EXPECTED
            try:
                refused = nested_quantifier(pattern) or repeated_alternation(pattern)
                varying = _varying_repeats(pattern)
                ways = _alternation_ways(pattern)
                feature = _refused_feature(pattern)
                work = 0 if _start_anchored(pattern) else _work_after_repeat(pattern)
            except (re.error, RecursionError, OverflowError):
                return "list of tables whose regex compiles"
            if refused is not None:
                return _SCOPE_REGEX_EXPECTED
            if varying > _VARYING_LIMIT:
                return _SCOPE_COUNT_EXPECTED
            if ways > _ALTERNATION_LIMIT:
                return _SCOPE_BRANCH_EXPECTED
            if feature is not None:
                return _feature_expected(feature)
            if work > _WORK_LIMIT:
                return _SCOPE_WORK_EXPECTED
            try:
                # Last, so that a rule refused above never reaches it (U15-H1): the engine that
                # matches the rules (`ingest/metadata.py`), so that a rule accepted here
                # compiles there; outside the library's own cache of 500, so that a process
                # that validates keeps no compiled rule (U15-G2).
                regex.compile(pattern, regex.VERSION0, cache_pattern=False)
            except (regex.error, RecursionError, OverflowError):
                return "list of tables whose regex compiles"
    return None


def _tag_rules_problem(value: object, view: EffectiveView) -> str | None:
    """`ingest.tags.path_rules` (ING-183): each entry is a table whose only fields are `glob`,
    text, and `tags`, a list of text or one text (U15-F1). A missing field is not refused
    here: the rule is skipped and counted at extraction. A TOML date or time is not text."""
    assert isinstance(value, list)
    for entry in value:
        if not isinstance(entry, Mapping):
            return "list of tables"
        if not set(entry) <= _TAG_RULE_FIELDS:
            return _TAG_FIELDS_EXPECTED
        if "glob" in entry and not isinstance(entry["glob"], str):
            return "list of tables whose glob is text"
        tags = entry.get("tags", "")
        if not isinstance(tags, str) and not (
            isinstance(tags, list) and all(isinstance(tag, str) for tag in tags)
        ):
            return "list of tables whose tags is a list of text or one text"
    return None


def _key(
    key: str,
    type_: KeyType,
    default: object,
    *,
    owner: str = _SPEC_03,
    layers: frozenset[Layer] = _USER_CORPUS,
    klass: KeyClass = "B",
    **kw: object,
) -> KeySpec:
    numeric = isinstance(default, int | float) and not isinstance(default, bool)
    return KeySpec(
        key=key,
        type=type_,
        default=default,
        basis="CAL" if numeric else "none",
        layers=layers,
        klass=klass,
        aq=False,
        takes_effect="job",  # CFG-007: `ingest.*` takes effect at the next job
        owner=owner,
        **kw,  # type: ignore[arg-type]
    )


def _count(key: str, default: int, **kw: object) -> KeySpec:
    # CFG-102: counts, sizes and durations are at least 0.
    return _key(key, "int", default, minimum=0, **kw)


def _fraction(key: str, default: float, **kw: object) -> KeySpec:
    # CFG-102: a share or fraction the owner writes as a 0-to-1 number is 0 to 1.
    return _key(key, "number", default, minimum=0, maximum=1, **kw)


def _secure(
    key: str, type_: KeyType, default: object, held: object, *, owner: str = _SPEC_15, **kw: object
) -> KeySpec:
    return _key(
        key, type_, default, owner=owner, klass="S", restrictive=True, held_value=held, **kw
    )


def _secure_count(key: str, default: int, *, owner: str = _SPEC_15) -> KeySpec:
    return _secure(key, "int", default, default, owner=owner, minimum=0)


INGEST_SPECS: tuple[KeySpec, ...] = (
    # --- sources and originals (spec 03 section 3; spec 01 section 14) -----------------------
    _key("ingest.sources", "list", [], layers=_CORPUS, item_type="table"),
    _key("ingest.originals.store", "bool", True, owner=_SPEC_01),
    _count("ingest.originals.warn_bytes", 10 * KB**3, owner=_SPEC_01, layers=_USER, klass="A"),
    _key("ingest.origin.read_os_metadata", "bool", True, owner=_SPEC_01, layers=_USER, klass="A"),
    _key("ingest.origin.redact_query", "bool", False, owner=_SPEC_01, layers=_USER, klass="A"),
    _count("ingest.locator.affix_chars", 32, owner=_SPEC_01, layers=_USER, klass="A"),
    _key("ingest.ignore.default_excludes", "list", list(DEFAULT_EXCLUDES), item_type="text"),
    _key("ingest.unknown_text_as_plaintext", "bool", True),
    _key("ingest.language.detect", "bool", True),
    # --- limits, workers, retries ------------------------------------------------------------
    _count("ingest.limits.max_file_bytes", 100 * KB**2),
    _count("ingest.limits.parse_timeout_s", 300),
    _count("ingest.parse_workers", 0),  # 0 = automatic (ING-103)
    _count("ingest.retries", 2),
    # --- sync (ING-041) ----------------------------------------------------------------------
    _key("ingest.sync.on_removed", "enum", "remove", enum=("remove", "report")),
    _fraction("ingest.sync.max_removed_fraction", 0.5),
    _count("ingest.sync.min_removed_for_guard", 20),
    # --- URL and git (ING-071, ING-076, ING-085) ---------------------------------------------
    _count("ingest.url.max_bytes", 50 * KB**2),
    _count("ingest.url.max_redirects", 5),
    _count("ingest.url.min_refetch_minutes", 60),
    _secure(
        "ingest.url.allow_private",
        "bool",
        False,
        False,
        owner=_SPEC_03_15,
        layers=_USER,
    ),
    _key(
        "ingest.url.user_agent",
        "text",
        Derived("RetrellysRAG/<version>", lambda ctx: f"RetrellysRAG/{__version__}"),
    ),
    _count("ingest.git.max_history_commits", 20000),
    # --- special objects and parsers (section 9) ---------------------------------------------
    _key("ingest.special.tables", "bool", True),
    _key("ingest.special.figures_extract", "bool", False),
    _key("ingest.special.figures_describe", "bool", False),
    _key("ingest.special.ocr", "enum", "auto", enum=("auto", "off", "force")),
    _key("ingest.special.formulas", "enum", "auto", enum=("auto", "on", "off")),
    _count("ingest.ocr.min_chars_per_page", 20),  # M1: the base PDF parser reads it (CH-047)
    _key("ingest.tables.wide_columns", "int", 12, minimum=1),  # at least 1 (CH-097)
    _count("ingest.tables.summary_rows", 3),
    _key("ingest.pdf.strip_running_headers", "bool", True),
    _key("ingest.pdf.heading_size_ratio", "number", 1.15, minimum=0),
    _key("ingest.notebook.include_outputs", "bool", False),
    _key("ingest.parsers.<format_id>", "text", Derived("unset", lambda ctx: None)),
    # --- metadata (sections 10) --------------------------------------------------------------
    _count("ingest.dates.body_scan_chars", 20000),
    _count("ingest.dates.body_max_candidates", 10),
    _key(
        "ingest.scope.path_rules",
        "list",
        [],
        item_type="table",
        validator=_scope_rules_problem,
    ),
    _key("ingest.scope.metadata_keys", "list", [], item_type="text"),
    _key("ingest.scope.use_git_tag", "bool", True),
    _key(
        "ingest.tags.path_rules",
        "list",
        [],
        item_type="table",
        validator=_tag_rules_problem,
    ),
    # --- chunking (section 11) ---------------------------------------------------------------
    # Fixed at creation (CFG-037, CFG-122); the derived default is the `chars4` counter that
    # MOD-075 gives a corpus whose tokenizer file is not on disk, until spec 09's profile (P3)
    # supplies the embedder's.
    _key(
        "ingest.chunk.tokenizer",
        "text",
        Derived("embedder's at creation", lambda ctx: "chars4"),
        layers=_CORPUS,
        klass="F",
    ),
    _key(TARGET_KEY, "int", 350, minimum=1, rules=(OVERLAP_RULE, CHUNK_SIZE_RULE)),  # CH-097
    _count(OVERLAP_KEY, 0, rules=(OVERLAP_RULE,)),
    _count(MAX_KEY, 512, rules=(CHUNK_SIZE_RULE,)),
    _count(MIN_KEY, 60, rules=(CHUNK_SIZE_RULE,)),
    _key("ingest.chunk.sentence_splitter", "enum", "builtin", enum=("builtin", "pysbd")),
    _fraction("ingest.code.max_error_fraction", 0.3),
    _count("ingest.refresh.startup_check_budget_ms", 1500),
    # --- security keys (spec 15 section 20; CFG-116) -----------------------------------------
    _secure(
        "ingest.secrets.mode",
        "enum",
        "mask",
        "skip",
        owner=_SPEC_03_15,
        enum=("off", "report", "mask", "skip"),
    ),
    _secure(
        "ingest.secrets.allowlist",
        "list",
        [],
        [],
        item_type="table",
        validator=_scan_rules_problem("ingest.secrets.allowlist", _ALLOWLIST_EXPECTED),
    ),
    _secure("ingest.secrets.rules.disabled", "list", [], [], item_type="text"),
    _secure(
        "ingest.secrets.rules.extra",
        "list",
        [],
        [],
        item_type="table",
        validator=_scan_rules_problem("ingest.secrets.rules.extra", _EXTRA_EXPECTED),
    ),
    _secure_count("ingest.secrets.entropy.min_length", 20),
    _secure("ingest.secrets.entropy.base64_min", "number", 4.0, 4.0, minimum=0),
    _secure("ingest.secrets.entropy.hex_min", "number", 3.0, 3.0, minimum=0),
    _secure_count("ingest.secrets.max_line_chars", 100000),
    _secure("ingest.injection.mode", "enum", "flag", "flag", enum=("flag", "off")),
    _secure("ingest.injection.allow_paths", "list", [], [], item_type="text"),
    _secure_count("ingest.limits.max_archive_bytes", KB**3),
    _secure_count("ingest.limits.max_archive_ratio", 100),
)
