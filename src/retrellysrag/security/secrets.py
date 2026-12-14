"""Secret detection and masking (spec 15 section 5; MST-124, MST-125).

`scan` finds secrets in text by the rule set of `secret_rules.toml` (SEC-060 to SEC-065) and the
corpus's allow-list, disabled and extra rules (SEC-063); `mask` replaces each finding with `*`,
one per code point, keeping every `\\n` (SEC-070, ING-091); `mask_text` applies the bundled
rules to text that is not document content and cannot be switched off (SEC-080).
`RuleSet.fingerprint` is spec 03 section 4's `secret_rules_fingerprint` (SEC-064, D-114).

Choices within the spec, each stated where it acts:

- A finding is the value only (spec 15 section 5.1): a rule's `group` names the value. For a
  private-key block the value is the text between its `BEGIN` and `END` lines, so both lines
  stay readable and say what was there.
- "Without a keyword" (SEC-061) and the entropy rule's keyword (SEC-060) look at the finding's
  line outside the finding itself, so a keyword spelled by chance inside a random token does
  not count.
- Placeholders and the UUID and digest exclusions (SEC-061) apply to the findings of every
  rule. The encoded-data exclusions (a base64 line, a data URI) apply to `secret.entropy` and
  extra rules only: a bundled prefix rule's finding is a secret by its prefix, and a listed
  token alone on a line is itself 76 or more base64-like characters. A base64 line is standard
  base64 (`A-Z`, `a-z`, `0-9`, `+`, `/`, up to two `=`), as SEC-061 says. A placeholder is
  tested on the value with surrounding white space removed.
- A block rule (`end` in the rule file; the private key): each footer closes the run of
  headers since the previous footer. The run's last header pairs with the footer; each earlier
  header, whose footer is missing (a truncated paste), has a value up to the next header. So
  every body the single lazy regex `header[\\s\\S]*?footer` masked is still masked, header
  lines stay readable, and pairing is two linear searches and one pass (SEC-065).
- Work per finding is bounded by the finding: each line's keyword positions, marker and
  base64 test are computed once, so one long line with many findings scans in linear time
  (SEC-065).
- Regexes a user writes (extra rules, allow-list `regex`) are refused at `load_rules` when
  they hold a nested quantifier (`nested_quantifier`) or repeat an alternation
  (`repeated_alternation`), SEC-065; see `_compile` for what is left.
- An allow-list `path_glob` is matched with `fnmatch.fnmatchcase` against the path as given (a
  `*` also crosses `/`), and needs a path; `regex` is searched for in the value (`re.search`);
  `value_sha256` is compared without regard to case.
- The `retrellys:allow-secret` marker drops a finding when the line the finding starts on holds
  it; `mask_text` does not honour it, since SEC-080 says it cannot be switched off.

The scan reports the secrets it finds; the wording of a report is `SECRETS_FOUND_SENTENCE`.
"""

from __future__ import annotations

import bisect
import fnmatch
import hashlib
import importlib.resources
import math
import re
import tomllib
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import lru_cache
from re import _constants as _re_constants  # type: ignore[attr-defined]
from re import _parser as _re_parser  # type: ignore[attr-defined]

from retrellysrag.model.ids import canonical_json

SECRETS_FOUND_SENTENCE = "The scan reports secrets found; it never reports that none exist."

ALLOW_MARKER = "retrellys:allow-secret"
ENTROPY_RULE = "secret.entropy"

# Defaults of spec 15 section 20 (spec 12, `ingest.secrets.*`).
DEFAULT_MIN_LENGTH = 20
DEFAULT_BASE64_MIN = 4.0
DEFAULT_HEX_MIN = 3.0
DEFAULT_MAX_LINE_CHARS = 100_000

_KEY = "ingest.secrets."
_ALLOW_KEYS = ("rule", "path_glob", "value_sha256", "regex")
_EXTRA_KEYS = frozenset({"id", "regex", "group"})


@dataclass(frozen=True)
class ScanFinding:
    """A finding: code-point offsets into the scanned text, `end` exclusive."""

    start: int
    end: int
    rule_id: str


@dataclass(frozen=True)
class AllowEntry:
    """An entry of `ingest.secrets.allowlist` (SEC-063); unset keys are None."""

    reason: str
    rule: str | None
    path_glob: str | None
    value_sha256: str | None
    regex: str | None


@dataclass(frozen=True)
class ExtraRule:
    """A rule of `ingest.secrets.rules.extra` (SEC-063)."""

    id: str
    regex: str
    group: str | None


@dataclass(frozen=True)
class RuleSet:
    """The rule set in force for a corpus.

    `version`, `allowlist`, `disabled` and `extra` make the `secret_rules_fingerprint`. The
    entropy and line-length settings change findings too, but enter the processing
    fingerprint as `options` (spec 03 section 4), so they are not part of it here.
    """

    version: str
    allowlist: tuple[AllowEntry, ...]
    disabled: frozenset[str]
    extra: tuple[ExtraRule, ...]
    entropy_min_length: int = DEFAULT_MIN_LENGTH
    entropy_base64_min: float = DEFAULT_BASE64_MIN
    entropy_hex_min: float = DEFAULT_HEX_MIN
    max_line_chars: int = DEFAULT_MAX_LINE_CHARS

    def fingerprint(self) -> str:
        """Spec 03 section 4's `secret_rules_fingerprint` (D-114)."""
        data = canonical_json(secret_rules_array(self)).encode("utf-8")
        return hashlib.sha256(data).hexdigest()


def secret_rules_array(rules: RuleSet) -> list:
    """The JSON array `["secret_rules", rules_version, allowlist, disabled, extra]` of spec 03
    section 4: an entry's `reason` left out, `disabled` sorted by code point, absent keys null."""
    allowlist = [{key: getattr(entry, key) for key in _ALLOW_KEYS} for entry in rules.allowlist]
    extra = [{"group": rule.group, "id": rule.id, "regex": rule.regex} for rule in rules.extra]
    return ["secret_rules", rules.version, allowlist, sorted(rules.disabled), extra]


# --- the bundled rule file --------------------------------------------------------------------


@dataclass(frozen=True)
class _Rule:
    id: str
    pattern: re.Pattern[str]
    group: str | int | None
    keyword_line: re.Pattern[str] | None
    end: re.Pattern[str] | None = None  # a block rule's footer; `pattern` is its header
    encoded_exclusions: bool = False  # SEC-061's base64-line and data-URI exclusions apply


@dataclass(frozen=True)
class _Bundle:
    version: str
    rules: tuple[_Rule, ...]
    entropy_token: re.Pattern[str]
    keywords: tuple[str, ...]
    placeholder_words: frozenset[str]
    placeholder_prefixes: tuple[str, ...]
    example_sha256: frozenset[str]
    no_keyword_min_length: int
    no_keyword_min: float


@lru_cache(maxsize=1)
def _bundle() -> _Bundle:
    resource = importlib.resources.files(__package__) / "secret_rules.toml"
    data = tomllib.loads(resource.read_text(encoding="utf-8"))
    rules: list[_Rule] = []
    entropy_token: re.Pattern[str] | None = None
    for table in data["rules"]:
        pattern = re.compile(table["regex"])
        if table.get("entropy"):
            entropy_token = pattern
            continue
        keyword_line = table.get("keyword_line")
        end = table.get("end")
        rules.append(
            _Rule(
                table["id"],
                pattern,
                table.get("group"),
                re.compile(keyword_line) if keyword_line else None,
                re.compile(end) if end else None,
            )
        )
    if entropy_token is None:
        raise ValueError("secret_rules.toml has no entropy rule")
    return _Bundle(
        version=str(data["version"]),
        rules=tuple(rules),
        entropy_token=entropy_token,
        keywords=tuple(k.lower() for k in data["keywords"]),
        placeholder_words=frozenset(w.lower() for w in data["placeholder_words"]),
        placeholder_prefixes=tuple(p.lower() for p in data["placeholder_prefixes"]),
        example_sha256=frozenset(h.lower() for h in data["example_sha256"]),
        no_keyword_min_length=int(data["entropy"]["no_keyword_min_length"]),
        no_keyword_min=float(data["entropy"]["no_keyword_min"]),
    )


# --- settings ---------------------------------------------------------------------------------


def _text(value: object, what: str) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{what} must be a non-empty string")
    return value


def _group_of(pattern: re.Pattern[str], group: str | None, what: str) -> str | int | None:
    if group is None:
        return None
    if group.isdigit():
        if not 0 < int(group) <= pattern.groups:
            raise ValueError(f"{what}: the pattern has no group {group}")
        return int(group)
    if group not in pattern.groupindex:
        raise ValueError(f"{what}: the pattern has no group named {group!r}")
    return group


_REPEATS = frozenset(
    op
    for op in (
        getattr(_re_constants, "MAX_REPEAT", None),
        getattr(_re_constants, "MIN_REPEAT", None),
        getattr(_re_constants, "POSSESSIVE_REPEAT", None),
    )
    if op is not None
)


def _subpatterns(av: object) -> list[object]:
    """Every parsed sub-pattern held in an opcode's argument, at any depth of tuples."""
    found: list[object] = []
    if isinstance(av, _re_parser.SubPattern):
        found.append(av)
    elif isinstance(av, tuple | list):
        for item in av:
            found.extend(_subpatterns(item))
    return found


def _contains_repeat(sub: object) -> bool:
    """A repeat whose count varies anywhere in ``sub``. A fixed count (`{n}`) matches one way,
    so it is looked through, not counted."""
    for op, av in sub:  # type: ignore[attr-defined]
        if op in _REPEATS and av[0] != av[1]:
            return True
        if any(_contains_repeat(inner) for inner in _subpatterns(av)):
            return True
    return False


def _contains_branch(sub: object) -> bool:
    for op, av in sub:  # type: ignore[attr-defined]
        if op == _re_constants.BRANCH:
            return True
        if any(_contains_branch(inner) for inner in _subpatterns(av)):
            return True
    return False


def _find_nested(sub: object) -> str | None:
    for op, av in sub:  # type: ignore[attr-defined]
        if op in _REPEATS:
            low, high, body = av
            if high > 1 and _contains_repeat(body):
                top = "" if high == _re_constants.MAXREPEAT else high
                return f"a repeat {{{low},{top}}} holds a repeat"
            found = _find_nested(body)
        else:
            found = None
            for inner in _subpatterns(av):
                found = _find_nested(inner)
                if found:
                    break
        if found:
            return found
    return None


def nested_quantifier(pattern: str, flags: int = 0) -> str | None:
    """A description of the first repeat inside a repeat in ``pattern``, or None (SEC-065).

    The pattern is parsed with `re._parser` (present on Python 3.12 and 3.13). A repeat (`*`,
    `+`, `{m,n}`, lazy or possessive) that holds another repeat of varying count anywhere inside
    it, through groups, alternations, fixed-count repeats and lookarounds, is the shape that
    backtracks catastrophically, `(a+)+`. An outer repeat whose maximum is 1 (`?`, `{0,1}`) is
    not counted: `(?:a+)?` runs its inner repeat at most once. An inner repeat of fixed count
    (`{n}`) matches one way and is not counted: `(?:[0-9a-f]{4}-){3}` passes, `(?:(?:a+){2})+`
    does not. Raises `re.error` for a pattern that does not compile.

    Known limits (the check is a heuristic; each has a test in `tests/security/test_secrets.py`):
    - an alternation under one repeat whose branches overlap, `(?:a|a)*`, also backtracks
      exponentially and is not reported here (`test_known_limit_overlapping_alternation_passes`);
      `repeated_alternation` reports it, and `load_rules` applies both checks to user regexes;
    - two adjacent unbounded repeats over the same characters, `a*a*b`, cost time polynomial
      in the run (cubic for a search of `a*a*b` over a run of `a`) and are not reported
      (`test_known_limit_adjacent_repeats_pass`);
    - an unbounded lazy run before a literal that may never come, `BEGIN[\\s\\S]*?END`, costs
      the rest of the text from every start when the literal is missing, and is not reported
      (`test_known_limit_lazy_run_before_missing_literal_passes`). The bundled rules keep such
      runs bounded, behind a lookbehind, or split into a block rule's header and footer.
    """
    re.compile(pattern, flags)
    return _find_nested(_re_parser.parse(pattern, flags))


def _find_repeated_branch(sub: object) -> str | None:
    for op, av in sub:  # type: ignore[attr-defined]
        if op in _REPEATS:
            low, high, body = av
            if high > 1 and _contains_branch(body):
                top = "" if high == _re_constants.MAXREPEAT else high
                return f"a repeat {{{low},{top}}} holds an alternation"
            found = _find_repeated_branch(body)
        else:
            found = None
            for inner in _subpatterns(av):
                found = _find_repeated_branch(inner)
                if found:
                    break
        if found:
            return found
    return None


def repeated_alternation(pattern: str, flags: int = 0) -> str | None:
    """A description of the first alternation under a repeat in ``pattern``, or None (SEC-065).

    A repeat whose maximum is above 1, bounded or not, that holds an alternation anywhere
    inside it is reported: when two branches can match the same text, `(?:a|a)*b`,
    `(?:a|ab)*c` or `(?:a|a){30}b`, a failing match tries every way of splitting the text among
    them. Whether two branches can match the same text is not decided here (case folding,
    classes, nested groups and lookarounds make it hard), so every alternation the parser keeps
    is reported, `(?:ab|cd)+` too. An alternation of single characters, `(?:a|b)*`, is parsed
    as a character class and is not reported; nor is an alternation under no repeat or under
    `?`. Raises `re.error` for a pattern that does not compile."""
    re.compile(pattern, flags)
    return _find_repeated_branch(_re_parser.parse(pattern, flags))


_HINT = "spell the group out or use a character class"


def _compile(regex: str, what: str) -> re.Pattern[str]:
    """``regex`` compiled. A regex that does not compile, holds a nested quantifier
    (`nested_quantifier`) or repeats an alternation (`repeated_alternation`) is refused, with
    the hint to spell the group out or use a character class, so a user's rule cannot make a
    scan backtrack exponentially through those shapes (SEC-065).

    The check accepts rules that still take time polynomial in the length of one line, and
    `max_line_chars` bounds only the entropy pass, so such a rule runs over a long line in
    full. The slow forms it accepts:

    - an unbounded run before a literal that may never come, greedy or lazy: `\\w+_secretkey`
      and `.*password` are quadratic in a line without the literal, and `BEGIN[\\s\\S]*?END`
      is quadratic in the text;
    - adjacent repeats over the same characters: `a*a*b` is cubic in a run of `a`, and the
      degree grows with the number of repeats (`[a-z]*[a-z]*[a-z]*[a-z]*!` is about degree
      five).

    The remaining risk is a time budget per document in the ingestion job (Task 29, ING-094),
    not a stricter check here. The help of `ingest.secrets.rules.extra` and
    `ingest.secrets.allowlist` names the same forms."""
    try:
        compiled = re.compile(regex)
    except re.error as exc:
        raise ValueError(f"{what}: the regex does not compile ({exc.msg})") from None
    problem = nested_quantifier(regex)
    if problem is not None:
        raise ValueError(f"{what}: the regex has a nested quantifier ({problem}); SEC-065; {_HINT}")
    problem = repeated_alternation(regex)
    if problem is not None:
        raise ValueError(f"{what}: the regex repeats an alternation ({problem}); SEC-065; {_HINT}")
    return compiled


def _allow_entry(raw: object) -> AllowEntry:
    if not isinstance(raw, Mapping):
        raise ValueError("an allow-list entry must be a table")
    unknown = set(raw) - {"reason", *_ALLOW_KEYS}
    if unknown:
        raise ValueError(f"an allow-list entry has unknown keys: {sorted(unknown)}")
    reason = _text(raw.get("reason"), "an allow-list entry's reason")
    values = {key: raw.get(key) for key in _ALLOW_KEYS}
    if all(v is None for v in values.values()):
        # An entry with no key to match would drop every finding.
        raise ValueError("an allow-list entry needs rule, path_glob, value_sha256 or regex")
    for key, value in values.items():
        if value is not None:
            _text(value, f"allow-list {key}")
    if values["regex"] is not None:
        _compile(values["regex"], "allow-list regex")
    digest = values["value_sha256"]
    if digest is not None and not re.fullmatch(r"[0-9a-fA-F]{64}", digest):
        raise ValueError("allow-list value_sha256 must be 64 hex characters")
    return AllowEntry(reason, **values)


def _extra_rule(raw: object) -> ExtraRule:
    if not isinstance(raw, Mapping):
        raise ValueError("an extra rule must be a table")
    unknown = set(raw) - _EXTRA_KEYS
    if unknown:
        raise ValueError(f"an extra rule has unknown keys: {sorted(unknown)}")
    rule_id = _text(raw.get("id"), "an extra rule's id")
    regex = _text(raw.get("regex"), f"extra rule {rule_id}: regex")
    group = raw.get("group")
    if group is not None:
        group = _text(group, f"extra rule {rule_id}: group")
    _group_of(_compile(regex, f"extra rule {rule_id}"), group, f"extra rule {rule_id}")
    return ExtraRule(rule_id, regex, group)


def _list(settings: Mapping[str, object], key: str) -> list:
    value = settings.get(_KEY + key, [])
    if not isinstance(value, list | tuple):
        raise ValueError(f"{_KEY}{key} must be a list")
    return list(value)


def _number(settings: Mapping[str, object], key: str, default: float, kind: type) -> float:
    value = settings.get(_KEY + key, default)
    allowed = (int,) if kind is int else (int, float)
    if isinstance(value, bool) or not isinstance(value, allowed) or value < 0:
        raise ValueError(f"{_KEY}{key} must be a non-negative {kind.__name__}")  # CFG-102
    return kind(value)


def load_rules(settings: Mapping[str, object] | None = None) -> RuleSet:
    """The rule set from the bundled file and the `ingest.secrets.*` values in ``settings``,
    keyed by full key name; a missing key takes its default. Raises `ValueError` for a value
    that is not valid. `ingest.secrets.mode` is not read here: the caller applies it."""
    settings = settings or {}
    disabled = _list(settings, "rules.disabled")
    for rule_id in disabled:
        _text(rule_id, "a disabled rule id")
    return RuleSet(
        version=_bundle().version,
        allowlist=tuple(_allow_entry(raw) for raw in _list(settings, "allowlist")),
        disabled=frozenset(disabled),
        extra=tuple(_extra_rule(raw) for raw in _list(settings, "rules.extra")),
        entropy_min_length=int(_number(settings, "entropy.min_length", DEFAULT_MIN_LENGTH, int)),
        entropy_base64_min=_number(settings, "entropy.base64_min", DEFAULT_BASE64_MIN, float),
        entropy_hex_min=_number(settings, "entropy.hex_min", DEFAULT_HEX_MIN, float),
        max_line_chars=int(_number(settings, "max_line_chars", DEFAULT_MAX_LINE_CHARS, int)),
    )


# --- the scan ---------------------------------------------------------------------------------

_UUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
_HEX = re.compile(r"[0-9a-fA-F]+")
_BASE64_LINE = re.compile(r"[A-Za-z0-9+/]+={0,2}")  # standard base64 only, SEC-061
_DATA_URI_HEAD = re.compile(r"data:[A-Za-z0-9.+/;=-]{0,100},\Z")
_DATA_URI_LOOKBACK = 120  # characters before a finding searched for a data URI's head; 106 needed
_EXCLUDED_HEX_LENGTHS = frozenset({32, 40, 64})
_BASE64_LINE_MIN = 76  # [CAL], SEC-061


@lru_cache(maxsize=256)
def _extra_pattern(regex: str) -> re.Pattern[str]:
    return re.compile(regex)


def _active_rules(rules: RuleSet) -> list[_Rule]:
    active = [rule for rule in _bundle().rules if rule.id not in rules.disabled]
    for extra in rules.extra:
        if extra.id in rules.disabled:
            continue
        pattern = _extra_pattern(extra.regex)
        group = _group_of(pattern, extra.group, extra.id)
        active.append(_Rule(extra.id, pattern, group, None, encoded_exclusions=True))
    return active


def rules_in_force(rules: RuleSet) -> tuple[str, ...]:
    """The ids of the rules `scan` runs for ``rules``: each bundled and extra rule that is not
    disabled, and `secret.entropy` unless it is disabled (`retrellys secrets test --rules`)."""
    ids = [rule.id for rule in _active_rules(rules)]
    if ENTROPY_RULE not in rules.disabled:
        ids.append(ENTROPY_RULE)
    return tuple(ids)


@lru_cache(maxsize=4)
def _keyword_finder(keywords: tuple[str, ...]) -> re.Pattern[str]:
    """Every start of a keyword, overlaps included. No keyword of the list is a prefix of
    another (`test_keyword_list_is_the_spec_list_and_each_keyword_counts`), so at most one
    keyword matches at a start."""
    return re.compile("(?=(" + "|".join(re.escape(k) for k in keywords) + "))", re.IGNORECASE)


@dataclass(frozen=True)
class _LineInfo:
    """What the checks need of one line, computed once per line."""

    start: int
    end: int
    first_keyword_end: int  # end of the earliest-ending keyword; past `end` when none
    last_keyword_start: int  # start of the latest-starting keyword; -1 when none
    marker: bool
    base64: bool

    def keyword_outside(self, start: int, end: int) -> bool:
        """A keyword on this line wholly before ``start`` or wholly after ``end``."""
        return self.first_keyword_end <= start or self.last_keyword_start >= end


class _Lines:
    """Line lookup by offset, with each line's facts computed at most once."""

    def __init__(self, text: str, keywords: tuple[str, ...]) -> None:
        self.text = text
        self.starts = [0] + [m.end() for m in re.finditer("\n", text)]
        self.finder = _keyword_finder(keywords)
        self.infos: dict[int, _LineInfo] = {}
        self.keyword_lines: dict[tuple[str, int], bool] = {}

    def index(self, offset: int) -> int:
        return bisect.bisect_right(self.starts, offset) - 1

    def span(self, index: int) -> tuple[int, int]:
        start = self.starts[index]
        end = self.starts[index + 1] - 1 if index + 1 < len(self.starts) else len(self.text)
        return start, end

    def info(self, index: int) -> _LineInfo:
        found = self.infos.get(index)
        if found is None:
            start, end = self.span(index)
            first_end, last_start = end + 1, -1
            for match in self.finder.finditer(self.text, start, end):
                first_end = min(first_end, match.end(1))
                last_start = match.start(1)
            stripped = self.text[start:end].strip()
            found = _LineInfo(
                start,
                end,
                first_end,
                last_start,
                self.text.find(ALLOW_MARKER, start, end) >= 0,
                len(stripped) >= _BASE64_LINE_MIN and _BASE64_LINE.fullmatch(stripped) is not None,
            )
            self.infos[index] = found
        return found

    def keyword_line(self, rule: _Rule, index: int) -> bool:
        """``rule``'s line pattern is on line ``index``; searched once per rule and line."""
        key = (rule.id, index)
        found = self.keyword_lines.get(key)
        if found is None:
            start, end = self.span(index)
            assert rule.keyword_line is not None
            found = rule.keyword_line.search(self.text, start, end) is not None
            self.keyword_lines[key] = found
        return found


def _entropy(token: str) -> float:
    counts = Counter(token)
    n = len(token)
    return -sum(c / n * math.log2(c / n) for c in counts.values())


def _entropy_findings(text: str, rules: RuleSet, b: _Bundle, lines: _Lines) -> list[ScanFinding]:
    found: list[ScanFinding] = []
    for index in range(len(lines.starts)):
        line_start, line_end = lines.span(index)
        if line_end - line_start > rules.max_line_chars:
            continue  # SEC-065: no entropy analysis on very long lines
        for match in b.entropy_token.finditer(text, line_start, line_end):
            token = match.group().rstrip("=")
            if len(token) < rules.entropy_min_length:
                continue
            start, end = match.start(), match.start() + len(token)
            value = _entropy(token)
            if lines.info(index).keyword_outside(start, end):
                minimum = (
                    rules.entropy_hex_min if _HEX.fullmatch(token) else rules.entropy_base64_min
                )
                fires = value >= minimum
            else:
                fires = len(token) >= max(b.no_keyword_min_length, rules.entropy_min_length) and (
                    value >= b.no_keyword_min
                )
            if fires:
                found.append(ScanFinding(start, end, ENTROPY_RULE))
    return found


def _is_placeholder(value: str, b: _Bundle) -> bool:
    if hashlib.sha256(value.encode("utf-8")).hexdigest() in b.example_sha256:
        return True
    v = value.strip().lower()
    if not v or set(v) <= {"x", "*", "."}:
        return True
    if (v.startswith("<") and v.endswith(">")) or (v.startswith("${") and v.endswith("}")):
        return True
    if v.startswith("{{") and v.endswith("}}"):
        return True
    return v.startswith(b.placeholder_prefixes) or v in b.placeholder_words


def _is_excluded(text: str, value: str, start: int, line: _LineInfo, encoded: bool) -> bool:
    """SEC-061's values that are never findings without a keyword. ``encoded``: the base64-line
    and data-URI exclusions apply to this finding's rule."""
    if _UUID.fullmatch(value):
        return True
    if len(value) in _EXCLUDED_HEX_LENGTHS and _HEX.fullmatch(value):
        return True
    if not encoded:
        return False
    if line.base64:
        return True
    head = text[max(line.start, start - _DATA_URI_LOOKBACK) : start]
    return _DATA_URI_HEAD.search(head) is not None


def _allowed(entry: AllowEntry, finding: ScanFinding, value: str, path: str | None) -> bool:
    """True when every key the entry sets matches the finding (SEC-063)."""
    if entry.rule is not None and entry.rule != finding.rule_id:
        return False
    if entry.path_glob is not None and (
        path is None or not fnmatch.fnmatchcase(path, entry.path_glob)
    ):
        return False
    if entry.value_sha256 is not None and (
        hashlib.sha256(value.encode("utf-8")).hexdigest() != entry.value_sha256.lower()
    ):
        return False
    return entry.regex is None or _extra_pattern(entry.regex).search(value) is not None


def _block_spans(rule: _Rule, text: str) -> list[tuple[int, int]]:
    """A block rule's values. Each footer closes the run of headers that end before it and
    after the previous footer: the run's last header pairs with the footer (the value runs from
    the header's end to the footer's start), and each earlier header of the run, whose own
    footer is missing, has a value from its end to the next header's start. A footer with no
    header in its run gives nothing, and so do headers after the last footer. This masks every
    body the single lazy regex `header[\\s\\S]*?footer` masked, leaving header lines readable,
    and takes one pass over the two patterns' matches, so headers without footers cost no more
    than any other text (SEC-065)."""
    assert rule.end is not None
    heads = list(rule.pattern.finditer(text))
    spans: list[tuple[int, int]] = []
    i = 0
    for foot in rule.end.finditer(text):
        run_start = i
        while i < len(heads) and heads[i].end() <= foot.start():
            i += 1
        for k in range(run_start, i):
            stop = heads[k + 1].start() if k + 1 < i else foot.start()
            spans.append((heads[k].end(), stop))
    return spans


def _rule_spans(rule: _Rule, text: str) -> list[tuple[int, int]]:
    if rule.end is not None:
        return _block_spans(rule, text)
    return [match.span(rule.group or 0) for match in rule.pattern.finditer(text)]


def _scan(text: str, rules: RuleSet, path: str | None, honour_marker: bool) -> list[ScanFinding]:
    b = _bundle()
    lines = _Lines(text, b.keywords)
    raw: list[tuple[ScanFinding, bool]] = []
    for rule in _active_rules(rules):
        for start, end in _rule_spans(rule, text):
            if start < 0 or start == end:
                continue
            if rule.keyword_line is not None and not lines.keyword_line(rule, lines.index(start)):
                continue
            raw.append((ScanFinding(start, end, rule.id), rule.encoded_exclusions))
    if ENTROPY_RULE not in rules.disabled:
        raw.extend((f, True) for f in _entropy_findings(text, rules, b, lines))

    kept: set[ScanFinding] = set()
    for finding, encoded in raw:
        value = text[finding.start : finding.end]
        line = lines.info(lines.index(finding.start))
        if honour_marker and line.marker:
            continue
        if _is_placeholder(value, b):
            continue
        if not line.keyword_outside(finding.start, finding.end) and _is_excluded(
            text, value, finding.start, line, encoded
        ):
            continue
        if any(_allowed(entry, finding, value, path) for entry in rules.allowlist):
            continue
        kept.add(finding)
    return sorted(kept, key=lambda f: (f.start, f.end, f.rule_id))


def scan(text: str, rules: RuleSet, *, path: str | None = None) -> list[ScanFinding]:
    """The findings of ``rules`` in ``text`` (spec 15 section 5.1), sorted by offset.

    ``path`` is the source's path, matched by allow-list `path_glob` entries. Pass it relative
    to the corpus root with `/` separators on every system (`docs/notes/a.md`), the form the
    allow-list is written in; a Windows path with `\\` never matches a glob such as `docs/*`.
    """
    return _scan(text, rules, path, honour_marker=True)


def mask(text: str, findings: Sequence[ScanFinding]) -> str:
    """``text`` with each finding replaced by `*`, one per code point, every `\\n` kept in
    place; overlapping and adjacent findings are merged first (SEC-070, ING-091)."""
    spans = sorted((f.start, f.end) for f in findings if f.end > f.start)
    merged: list[list[int]] = []
    for start, end in spans:
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    parts: list[str] = []
    last = 0
    for start, end in merged:
        parts.append(text[last:start])
        parts.append(re.sub(r"[^\n]", "*", text[start:end]))
        last = end
    parts.append(text[last:])
    return "".join(parts)


@lru_cache(maxsize=1)
def _bundled_rules() -> RuleSet:
    return load_rules()


def mask_text(text: str) -> str:
    """``text`` masked by the bundled rules (SEC-080): no setting and no line marker turns it
    off. For text that is not document content: query text, notes, configuration values."""
    return mask(text, _scan(text, _bundled_rules(), None, honour_marker=False))
