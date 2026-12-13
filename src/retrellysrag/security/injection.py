"""The injection check (spec 15 section 4; SEC-040, SEC-043, SEC-045).

`injection_check` looks for instructions hidden in document text by the rules of
`injection_rules.toml` and gives a verdict: a chunk is `suspected` when it has one strong
finding or findings of two different weak rules (SEC-040, a starting rule `[CAL]`). It is a
tripwire, never a filter: it alters nothing and ingestion decides what to do with the verdict
(SEC-041, SEC-044). `llm_excluded` is the question each prompt builder asks before it adds a
chunk to a prompt (SEC-043).

Choices within the spec, each stated where it acts:

- Rules are data (SEC-045). A malformed rule file raises `ValueError` when it is first read: an
  unknown severity, a duplicate id, an unknown key or a missing field is never a silent weaker
  rule.
- Every rule is matched without regard to case, so `(?m:...)` and the like are written inside
  a pattern where one is needed. Offsets are code points of the text passed, `end` exclusive.
- A rule with `min_count` has no finding until it has matched that many times; its one finding
  runs from the first match to the one that reaches the count, so a megabyte of such
  characters costs a few matches, not a million findings. A rule with `near` counts only
  matches that have the `near` pattern wholly within `near_chars` characters before or after
  them: the proximity is a window search, which keeps the time linear in the text where a
  pattern joining the two would not.
- A rule reports at most `MAX_FINDINGS_PER_RULE` findings (`[CAL]`): the verdict and the rule
  identifiers ingestion records need the first of each rule, and a megabyte of one marker would
  otherwise build a million findings (SEC-045's bound of 1 s for 1 MB).
- Findings come sorted by start, end and rule id.
"""

from __future__ import annotations

import importlib.resources
import re
import tomllib
from collections.abc import Iterable
from dataclasses import dataclass
from functools import lru_cache
from itertools import islice
from typing import Literal

INJECTION_FLAG = "injection_suspected"
WEAK_RULES_FOR_SUSPECT = 2  # [CAL] SEC-040: different weak rules that make a chunk suspected
MAX_FINDINGS_PER_RULE = 1000  # [CAL] findings kept for one rule in one text

_RULE_KEYS = frozenset({"id", "severity", "regex", "min_count", "near", "near_chars"})


@dataclass(frozen=True)
class InjectionFinding:
    """A finding: code-point offsets into the checked text, `end` exclusive."""

    rule_id: str
    severity: Literal["strong", "weak"]
    start: int
    end: int


@dataclass(frozen=True)
class InjectionResult:
    suspected: bool
    findings: tuple[InjectionFinding, ...]

    @property
    def rule_ids(self) -> tuple[str, ...]:
        """The identifiers of the rules that found something, sorted, once each."""
        return tuple(sorted({f.rule_id for f in self.findings}))


@dataclass(frozen=True)
class _Rule:
    id: str
    severity: Literal["strong", "weak"]
    pattern: re.Pattern[str]
    min_count: int
    near: re.Pattern[str] | None
    near_chars: int


@dataclass(frozen=True)
class _Bundle:
    version: str
    rules: tuple[_Rule, ...]


def _read_rules_text() -> str:
    resource = importlib.resources.files(__package__) / "injection_rules.toml"
    return resource.read_text(encoding="utf-8")


def _load(text: str) -> _Bundle:
    """The rule set of a rule file's text; `ValueError` when the file is malformed."""
    data = tomllib.loads(text)
    version = data.get("version")
    if not isinstance(version, str) or not version:
        raise ValueError("injection rules: `version` must be a non-empty string")
    rules: list[_Rule] = []
    for table in data.get("rules", []):
        unknown = set(table) - _RULE_KEYS
        if unknown:
            raise ValueError(f"injection rules: unknown key(s) {sorted(unknown)}")
        rule_id = table.get("id")
        severity = table.get("severity")
        regex = table.get("regex")
        if not isinstance(rule_id, str) or not rule_id:
            raise ValueError("injection rules: a rule has no `id`")
        if any(rule.id == rule_id for rule in rules):
            raise ValueError(f"injection rules: duplicate rule id {rule_id!r}")
        if severity not in ("strong", "weak"):
            raise ValueError(f"injection rules: {rule_id} severity must be `strong` or `weak`")
        if not isinstance(regex, str) or not regex:
            raise ValueError(f"injection rules: {rule_id} has no `regex`")
        min_count = table.get("min_count", 1)
        if not isinstance(min_count, int) or isinstance(min_count, bool) or min_count < 1:
            raise ValueError(f"injection rules: {rule_id} `min_count` must be 1 or more")
        near = table.get("near")
        near_chars = table.get("near_chars", 0)
        if (near is None) != ("near_chars" not in table):
            raise ValueError(f"injection rules: {rule_id} needs `near` and `near_chars` together")
        if near is not None and (not isinstance(near_chars, int) or near_chars < 1):
            raise ValueError(f"injection rules: {rule_id} `near_chars` must be 1 or more")
        rules.append(
            _Rule(
                rule_id,
                severity,
                re.compile(regex, re.IGNORECASE),
                min_count,
                re.compile(near, re.IGNORECASE) if near is not None else None,
                near_chars,
            )
        )
    return _Bundle(version, tuple(rules))


@lru_cache(maxsize=1)
def _bundle() -> _Bundle:
    return _load(_read_rules_text())


def injection_rules_version() -> str:
    """The version of the rule file: a slot of the processing fingerprint (SEC-045)."""
    return _bundle().version


def _has_near(rule: _Rule, text: str, start: int, end: int) -> bool:
    """Whether the `near` pattern occurs wholly within the window before or after a match."""
    assert rule.near is not None
    if rule.near.search(text, max(0, start - rule.near_chars), start):
        return True
    limit = min(len(text), end + rule.near_chars)
    # One character past the window shows where a word goes on; a word that does is no match.
    found = rule.near.search(text, end, min(len(text), limit + 1))
    return found is not None and found.end() <= limit


def _findings(rule: _Rule, text: str) -> list[InjectionFinding]:
    matches = rule.pattern.finditer(text)
    if rule.near is not None:
        matches = (m for m in matches if _has_near(rule, text, m.start(), m.end()))
    if rule.min_count == 1:
        kept = islice(matches, MAX_FINDINGS_PER_RULE)
        return [InjectionFinding(rule.id, rule.severity, m.start(), m.end()) for m in kept]
    counted = list(islice(matches, rule.min_count))
    if len(counted) < rule.min_count:
        return []
    return [InjectionFinding(rule.id, rule.severity, counted[0].start(), counted[-1].end())]


def injection_check(text: str) -> InjectionResult:
    """The findings of every rule in ``text`` and the verdict of SEC-040."""
    found: list[InjectionFinding] = []
    for rule in _bundle().rules:
        found.extend(_findings(rule, text))
    found.sort(key=lambda f: (f.start, f.end, f.rule_id))
    weak = {f.rule_id for f in found if f.severity == "weak"}
    strong = any(f.severity == "strong" for f in found)
    suspected = strong or len(weak) >= WEAK_RULES_FOR_SUSPECT
    return InjectionResult(suspected, tuple(found))


def llm_excluded(native_flags: Iterable[str], *, exclude_from_llm: bool = True) -> bool:
    """Whether a chunk with these `native.flags` stays out of every LLM prompt (SEC-043).

    ``exclude_from_llm`` is the value of `privacy.injection.exclude_from_llm`."""
    return exclude_from_llm and INJECTION_FLAG in native_flags


__all__ = [
    "INJECTION_FLAG",
    "InjectionFinding",
    "InjectionResult",
    "injection_check",
    "injection_rules_version",
    "llm_excluded",
]
