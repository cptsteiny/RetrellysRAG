"""Metadata of one document: date candidates, title, author, language, scope hints and tags
(spec 03 section 10; ING-160, ING-161, ING-170, ING-172, ING-181, ING-183; DAT-090, DAT-091;
MST-202).

`extract_metadata(parsed, text, ctx)` is a pure function of its arguments (CFL-019): no model
call, no file read, and no clock read but the path-rule time budget's (below; the ingestion time
is `ctx.ingested_at`), so the result depends on time only when a rule runs out of it. It returns
drafts: a
`DateCandidate` has no identifiers (Task 27 adds `candidate_id` and `source_version_id` when it
builds the records) and the scope hints are `ScopeHint` values (`as_json` gives the stored form).

What each field reads:

- date candidates: the parser's `RawDate` values (kinds `embedded_*`, `frontmatter`,
  `header_date`), the file's `mtime_ns` and birth time (`fs_mtime`, `fs_birth`) and the body
  text (`body_mention`);
- title: the parser's title (a parser puts the first usable of ING-170's sources 1 to 5 there),
  then the first level-1 heading, then the first non-empty line of up to 120 characters, then
  the file name;
- author: the parser's author;
- language: `py3langid` over the first 5,000 characters;
- scope hints: `parsed.properties` (source 1), then `ingest.scope.path_rules` (source 2);
  source 3, the git tag, is M7's. A rule's `regex` is compiled and searched with the `regex`
  library under VERSION0, the engine the registry compiles it with at write; all the regex rules
  of one path share one time budget, `PATH_RULE_BUDGET_S` (the owner's choice, 2026-12-19):
  each search is given what is left of it, a rule whose search or compile runs out of it counts
  as no match, and the regex rules after the budget is spent are not run. Then one warning,
  `scope_rule_timeout=timed_out:<indexes, or none>;not_run:<count>`, names the timed-out rule by
  its index in the list (from 0), never the path, and `scope_rule_timeout` counts those rules. A
  glob-only rule, or a rule whose glob does not match, uses none of the budget;
- tags: the call's, the root's, `ingest.tags.path_rules` and the `tags` and `keywords`
  properties, merged in that order, at most 50 per document; `manual_tags` are the call's among
  them, which the caller keeps for the source's next version and passes back as `call_tags`
  unless an `ingest` call gives tags, which replace them; root tags are read from the root at
  each version and are not kept (ING-183; spec review F15).

Dates are read relative to `ctx.ingested_at`, never the clock (`_Dates`), and never take a part
from it: a relative expression ("today", "2 days ago"), a text that does not state its year
("March 12") or one that lacks its day or month ("Q3 2021", "December 2021 10:00") gives no
candidate, and a parser's such text is counted as `date_unparsed`. The `extractor` of a candidate
found in the parse (a parser's date, a body mention) is
`<parser>@<version>/metadata@1/dateparser@<version>` from `ctx.parser_name` and
`ctx.parser_version`; the file-time candidates' is `metadata@1` (DAT-092). ING-161's defaults are
dates: a date-time is the default when its date in any zone from UTC-12 to UTC+14 is one.

Body dates. `dateparser.search.search_dates` is not used: it reads relative words ("today", "may")
as dates and answers relative to the clock, which a pure function cannot. A pattern finds the
text that is shaped like an explicit date (ISO, numeric, day-month-year and month-day-year with a
month word of any language, month and year), and `dateparser` parses each of those with the
document's language and English; a string it does not read as a date is dropped. A date the
`ingest.dates.body_scan_chars` limit cuts is not read. Spec 03 section 10.1's confidence scale
applies: labeled 0.7, bare in the first 2,000 characters 0.4, other 0.2, and 0.2 less when the day
and month order is ambiguous, never below 0.2 (the section's range is 0.2 to 0.7). At most
`ATTEMPTS` candidates are parsed per document, the most likely first, so a text full of
date-like strings costs a bounded time.

Error classes (the third-party wrappers; `.claude/rules/python.md`). Each wrapper lists the
exceptions it takes and counts them in `Metadata.failures`; the field is null (no candidate, no
language) and the document goes on (DAT-031's rule). Any other exception propagates.

- `dateparser` (counted as `dateparser`): `OverflowError`, a date that leaves the range of
  `datetime` (`0001-01-01T00:00:00+05:00`), and `ValueError`, a language it does not know.
- `py3langid` (counted as `langid`): `OSError`, `EOFError`, `lzma.LZMAError`,
  `zipfile.BadZipFile` and `ValueError`, from a model file that is missing, truncated or
  corrupt.

- `regex` (path rules, counted as `scope_rule`): `regex.error`, a regex or a template escape it
  refuses, `IndexError`, a template naming a group the regex lacks, and `RecursionError`, a regex
  nested deeper than the stack lets the library parse; `TimeoutError`, the budget spent, counted
  as `scope_rule_timeout`.

Other counts: `date_unparsed` (a parser's date text, or a time stamp, that is not a date),
`scope_rule` and `tag_rule` (an entry of `ingest.scope.path_rules` or `ingest.tags.path_rules`
that cannot apply: a missing field, a template naming a group the regex lacks),
`scope_rule_timeout` (a regex path rule timed out or not run).

Known limits, each with a test: the language is read from the first 5,000 characters of the
extracted text, code blocks of a prose document included; a parser's author is taken as given; a
title from the parser is not shortened; at most `ATTEMPTS` body candidates are parsed.
"""

from __future__ import annotations

import calendar
import fnmatch
import lzma
import re
import sys
import time
import typing
import zipfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import PurePosixPath

import regex

from retrellysrag.ingest.blocks import ParseResult, RawDate
from retrellysrag.ingest.formats import FORMATS, IngestSettings
from retrellysrag.model.data import DateKind, DatePrecision

__all__ = [
    "ATTEMPTS",
    "DATE_KINDS",
    "DEFAULT_SCOPE_KEYS",
    "METADATA_VERSION",
    "PATH_RULE_BUDGET_S",
    "DateCandidate",
    "Metadata",
    "MetadataContext",
    "ScopeHint",
    "extract_metadata",
]

METADATA_VERSION = "1"
DATE_KINDS: frozenset[str] = frozenset(typing.get_args(DateKind))
_PRECISIONS: frozenset[str] = frozenset(typing.get_args(DatePrecision))
# Spec 08's default of `conflicts.scope_keys`.
DEFAULT_SCOPE_KEYS = (
    "project",
    "product",
    "version",
    "as_of",
    "environment",
    "platform",
    "jurisdiction",
)

# Spec 03 section 10.1, by kind. Every value is `[CAL]`.
_KIND_CONFIDENCE: Mapping[str, float] = {
    "frontmatter": 0.95,
    "header_date": 0.95,
    "embedded_created": 0.8,
    "embedded_modified": 0.8,
    "git_first": 0.7,
    "git_last": 0.7,
    "http_last_modified": 0.6,
    "fs_mtime": 0.4,
    "fs_birth": 0.3,
}
_LABELED, _BARE, _OTHER, _AMBIGUOUS_PENALTY, _BODY_FLOOR = 0.7, 0.4, 0.2, 0.2, 0.2
_BARE_CHARS = 2000
_IMPLAUSIBLE = 0.1  # ING-161
_FIRST_PLAUSIBLE_YEAR = 1980
_KNOWN_DEFAULTS = (date(1970, 1, 1), date(1601, 1, 1), date(1980, 1, 1))
# A default written in local time west of UTC falls up to 12 hours into the next UTC day (zones
# run to UTC-12; U15-F5). East of UTC (to UTC+14) it falls on the UTC day before, which for
# every default is before 1980 and caught by that rule.
_ZONE_WEST = timedelta(hours=12)
ATTEMPTS = 200  # body candidates parsed per document
_LANGUAGE_CHARS, _LANGUAGE_MIN_CHARS, _LANGUAGE_MIN_PROB = 5000, 200, 0.5
_TITLE_LINE_MAX = 120
_TAG_MAX_CHARS, _TAGS_PER_DOCUMENT = 64, 50
_STRUCTURED_FORMATS = frozenset({"json", "yaml", "xml", "csv"})
_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
# [CAL] The time all the regex path rules of one path share (the owner's choice, 2026-12-19;
# U15-E1, U15-E2, U15-E5): the registry's static limits are a first line, this is the bound.
PATH_RULE_BUDGET_S = 1.0
_clock = time.monotonic  # the budget's clock; tests replace it through monkeypatch
# [CAL] The bytes (`sys.getsizeof`, which counts what the `regex` library allocates) of the
# compiled path-rule regexes kept between paths (U15-G4). A rule at the registry's size cap is at
# most about 3 MB (`(.){8191}`; `a{16384}` 1.8 MB), so 64 MiB keeps a list of 20 to 35 of them
# and thousands of honest rules (a few KB each). The rules of the list being matched are never
# evicted for each other: a rule past the limit is compiled for each path, its compile counted
# in the path's budget, instead of every rule being recompiled in turn.
_KEPT_BYTES = 64 * 2**20


# --- the types -------------------------------------------------------------------------------


@dataclass(frozen=True)
class DateCandidate:
    """A date found for a version (spec 01 section 3), without its identifiers. No field marks a
    winner (DAT-090)."""

    kind: str
    value: str
    precision: str
    found_in: str
    raw_text: str | None
    char_start: int | None
    char_end: int | None
    confidence: float
    extractor: str

    def __post_init__(self) -> None:
        if self.kind not in DATE_KINDS:
            raise ValueError(f"a date candidate's kind is not in spec 01 section 3: {self.kind!r}")
        if self.precision not in _PRECISIONS:
            raise ValueError(f"a date candidate's precision is not one of {sorted(_PRECISIONS)}")


@dataclass(frozen=True)
class ScopeHint:
    """One scope hint: the value and where it came from (`metadata`, `path`, `vcs`; ING-181)."""

    value: str
    origin: str

    def as_json(self) -> dict[str, str]:
        return {"value": self.value, "origin": self.origin}


@dataclass(frozen=True)
class MetadataContext:
    """What the metadata step knows beyond the parse: the file, the settings and the clock."""

    rel_path: str  # the path under the root, with `/` separators
    format_id: str
    settings: IngestSettings
    ingested_at: datetime  # aware; the bound of ING-161 is one day after it
    parser_name: str  # the parser that made `parsed` (`Parser.name`), for `extractor`
    parser_version: str  # its `Parser.version` (DAT-092)
    call_tags: tuple[str, ...] = ()  # the `ingest` call's tags, else the source's manual tags
    root_tags: tuple[str, ...] = ()  # the root's tags
    scope_keys: tuple[str, ...] = DEFAULT_SCOPE_KEYS  # `conflicts.scope_keys`
    source_mtime_ns: int | None = None  # for the `fs_mtime` candidate
    birthtime: datetime | None = None  # for the `fs_birth` candidate; naive means UTC


@dataclass(frozen=True)
class Metadata:
    title: str
    author: str | None
    language: str | None
    date_candidates: tuple[DateCandidate, ...]
    scope_hints: Mapping[str, ScopeHint]
    tags: tuple[str, ...]  # every tag of the version, manual first, at most 50
    manual_tags: tuple[str, ...]  # the call's tags as they stand in `tags`; not the root's
    properties: Mapping[str, object]
    failures: Mapping[str, int] = field(default_factory=dict)  # see the module docstring
    warnings: tuple[str, ...] = ()  # `scope_rule_timeout=...`, see the module docstring


# --- dates ---------------------------------------------------------------------------------------

_MONTH_WORD = r"[^\W\d_]{3,12}\.?"
_TIME = (
    r"(?:[ T]\d{1,2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:\s?[ap]\.?m\.?)?"
    r"(?:\s?(?:Z|[+-]\d{2}:?\d{2}))?)?"
)
_DATE_RE = re.compile(
    r"(?<![\w/.:-])(?:"
    rf"\d{{4}}[-/.]\d{{1,2}}[-/.]\d{{1,2}}{_TIME}"  # 2021-03-12, 2021/03/12 10:00
    r"|\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}"  # 12/03/2021
    rf"|\d{{1,2}}(?:st|nd|rd|th)?\.?[ \t]{{1,3}}{_MONTH_WORD},?[ \t]{{1,3}}\d{{4}}{_TIME}"
    rf"|{_MONTH_WORD}[ \t]{{1,3}}\d{{1,2}}(?:st|nd|rd|th)?,?[ \t]{{1,3}}\d{{4}}{_TIME}"
    rf"|{_MONTH_WORD}[ \t]{{1,3}}\d{{4}}"  # March 2021
    r")(?!\w|[-/.:]\d)"
)
_LABEL_RE = re.compile(
    r"(?<!\w)(?:last\s+updated|effective(?:\s+date)?|revised|as\s+of|date)(?:\s+on)?"
    r"\s*[:：\-–—]?\s*$",
    re.IGNORECASE,
)
_LABEL_WINDOW = 48
_NUMERIC_RE = re.compile(r"(\d{1,2})[-/.](\d{1,2})[-/.]\d{2,4}")
_HAS_TIME_RE = re.compile(r"\d{1,2}:\d{2}|\d\s?[ap]\.?m\b", re.IGNORECASE)
# `Z` may be followed by a zero offset, `Z00'00'`, as some PDF writers put it (U15-F8).
_PDF_DATE_RE = re.compile(
    r"D:(\d{4})(\d{2})?(\d{2})?(\d{2})?(\d{2})?(\d{2})?"
    r"(?:(Z)(?:00'?(?:00'?)?|')?|([+-])(\d{2})(?:'?(\d{2})'?)?)?",
    re.IGNORECASE,
)
# A text `dateparser` reads must state its year: four digits standing alone, or a numeric
# day-month-year with a two-digit year (U15-F3). "March 12" or "Mar 30" would otherwise be read
# with the number as the year, and a text with no year at all from the clock.
_TWO_DIGIT_YEAR = r"\A\s*\d{1,2}[-/.]\d{1,2}[-/.]\d{2}\s*\Z"
_STATED_YEAR_RE = re.compile(rf"(?<!\d)\d{{4}}(?!\d)|{_TWO_DIGIT_YEAR}")
_TWO_DIGIT_YEAR_RE = re.compile(_TWO_DIGIT_YEAR)
# The longest text `_DATE_RE` matches is well under this; the body scan reads this much past
# its limit so that a date the limit cuts is seen whole and dropped (U15-F9).
_DATE_SPAN_MAX = 100


@dataclass(frozen=True)
class _Moment:
    when: datetime  # aware, UTC
    precision: str


def _format(moment: _Moment) -> str:
    w = moment.when
    if moment.precision == "year":
        return f"{w.year:04d}"
    if moment.precision == "month":
        return f"{w.year:04d}-{w.month:02d}"
    if moment.precision == "day":
        return f"{w.year:04d}-{w.month:02d}-{w.day:02d}"
    return f"{w.year:04d}-{w.month:02d}-{w.day:02d}T{w.hour:02d}:{w.minute:02d}:{w.second:02d}Z"


def _pdf_moment(raw: str) -> _Moment | None:
    """A PDF date, `D:YYYYMMDDHHmmSSOHH'mm'` with every part after the year optional."""
    m = _PDF_DATE_RE.fullmatch(raw.strip())
    if m is None:
        return None
    year, month, day, hour, minute, second = (int(g) if g else None for g in m.groups()[:6])
    given = sum(g is not None for g in (month, day, hour, minute, second))
    offset = timedelta(0)
    if m.group(8):
        offset = timedelta(hours=int(m.group(9)), minutes=int(m.group(10) or 0))
        offset = -offset if m.group(8) == "+" else offset  # local to UTC
    try:
        when = datetime(
            year or 1, month or 1, day or 1, hour or 0, minute or 0, second or 0, tzinfo=UTC
        )
    except ValueError:
        return None
    precision = ("year", "month", "day")[given] if given < 3 else "datetime"
    return _Moment((when + offset) if precision == "datetime" else when, precision)


class _Dates:
    """The `dateparser` wrapper: one parser per document, the listed errors counted.

    Nothing reads the clock (U15-F3): relative expressions ("today", "2 days ago") are not
    parsed at all (`relative-time` is left out of `PARSERS`), and what `dateparser` takes from
    the present it takes from `base`, the ingestion time (`RELATIVE_BASE`). A two-digit year is
    the latest year ending in those digits that is not later than `base`'s year: the year is
    compared, not the date (spec review F14). `dateparser`'s `PREFER_DATES_FROM = 'past'`
    compares the date, so a date later in `base`'s own year comes back a century early and is
    moved forward here.

    A date never takes a part from `base` (DAT-003: a producer never guesses; U15-R2). The text
    gives a date only when it states every part its precision shows, by `dateparser`'s
    `parts`: year, month and day (precision `day`, or `datetime` with a time); year and month
    and nothing else (`month`); or the year alone, with nothing else in the text that
    `dateparser` reads as a day or a time (`year`). So a text without its year ("March 12"), a
    quarter ("Q3 2021"), a month and a time without a day ("December 2021 10:00"), a year and a
    time ("2021 at 5pm") or a year and a weekday ("Thursday 2021") gives no date."""

    def __init__(self, languages: Sequence[str], *, base: datetime) -> None:
        from dateparser.date import DateDataParser

        self.failures = 0
        self._year = base.astimezone(UTC).year
        self._parser = DateDataParser(
            languages=list(languages),
            settings={
                "PARSERS": ["timestamp", "custom-formats", "absolute-time", "no-spaces-time"],
                "PREFER_DATES_FROM": "past",
                "RELATIVE_BASE": base.astimezone(UTC).replace(tzinfo=None),
                "RETURN_AS_TIMEZONE_AWARE": True,
                "TIMEZONE": "UTC",
                "TO_TIMEZONE": "UTC",
            },
        )

    @classmethod
    def for_language(cls, language: str | None, *, base: datetime) -> _Dates:
        """The document's language and English; English alone when `dateparser` does not know
        the language (it raises `ValueError` at the first parse, which is probed here)."""
        if language and language != "en":
            candidate = cls([language, "en"], base=base)
            if candidate.parse("2000-01-01") is not None:
                return cls([language, "en"], base=base)
        return cls(["en"], base=base)

    def parse(self, raw: str) -> _Moment | None:
        """The date `raw` states, or None when it is not a date, lacks its year, or its day or
        month (U15-R2), or `dateparser` fails on it."""
        pdf = _pdf_moment(raw) if raw.lstrip().startswith(("D:", "d:")) else None
        if pdf is not None:
            return pdf
        if not _STATED_YEAR_RE.search(raw):
            return None
        try:
            data = self._parser.get_date_data(raw)
            if data.date_obj is None:
                return None
            precision = self._precision(raw, set(data.parts), data.period)
        except (OverflowError, ValueError):
            self.failures += 1
            return None
        if precision is None:
            return None  # a part the text lacks would come from `base` (U15-R2)
        when = data.date_obj
        if _TWO_DIGIT_YEAR_RE.match(raw) and when.year + 100 <= self._year:
            # A two-digit year on a date after `base` in `base`'s year: `dateparser` read it in
            # the century before; that year, 100 on, is not later than `base`'s. 29 February
            # of a leap year whose year 100 on is not one (2000, then 2100) is no date there.
            if (when.month, when.day) == (2, 29) and not calendar.isleap(when.year + 100):
                return None
            when = when.replace(year=when.year + 100)
        return _Moment(when.astimezone(UTC) if when.tzinfo else when.replace(tzinfo=UTC), precision)

    def _precision(self, raw: str, parts: set[str], period: str | None) -> str | None:
        """The precision whose every part `raw` states (`dateparser`'s `parts`), or None. A
        quarter ("Q3 2021") states only its year in `parts`, but its `period` is `quarter`."""
        if {"year", "month", "day"} <= parts:
            return "datetime" if _HAS_TIME_RE.search(raw) else "day"
        if parts == {"year", "month"}:
            return "month"
        if parts == {"year"} and period == "year":
            # Nothing else in the text is a day or a time to `dateparser` (a weekday, "noon");
            # "in 2021" or "(2021)" leaves nothing it reads.
            rest = _STATED_YEAR_RE.sub(" ", raw).strip()
            if not rest or self._parser.get_date_data(rest).date_obj is None:
                return "year"
        return None


def _extractor_with_dateparser(parser_name: str, parser_version: str) -> str:
    """The extractor of a candidate found in the parse: the parser, this step and `dateparser`,
    each with its version, so a re-extraction under a new parser version adds rows told apart
    by `extractor` (DAT-092, U15-F4)."""
    import dateparser

    return (
        f"{parser_name}@{parser_version}/metadata@{METADATA_VERSION}"
        f"/dateparser@{dateparser.__version__}"
    )


def _plausible(moment: _Moment, ingested_at: datetime) -> bool:
    """ING-161: not before 1980, not later than a day after ingestion, not a known default."""
    w = moment.when
    if w.year < _FIRST_PLAUSIBLE_YEAR:
        return False
    start = datetime(
        w.year,
        w.month if moment.precision != "year" else 1,
        w.day if moment.precision in ("day", "datetime") else 1,
        tzinfo=UTC,
    )
    if moment.precision == "datetime":
        start = w
    if start > ingested_at + timedelta(days=1):
        return False
    if moment.precision == "day":
        return w.date() not in _KNOWN_DEFAULTS
    if moment.precision == "datetime":
        # The default at any time of its day in any zone from UTC-12 to UTC+14 (U15-F5).
        return w.date() not in _KNOWN_DEFAULTS and (w - _ZONE_WEST).date() not in _KNOWN_DEFAULTS
    return True


def _candidate(
    kind: str,
    moment: _Moment,
    *,
    found_in: str,
    raw_text: str | None,
    offsets: tuple[int, int] | None,
    confidence: float,
    extractor: str,
    ingested_at: datetime,
) -> DateCandidate:
    if not _plausible(moment, ingested_at):
        confidence = _IMPLAUSIBLE
    return DateCandidate(
        kind=kind,
        value=_format(moment),
        precision=moment.precision,
        found_in=found_in,
        raw_text=raw_text,
        char_start=None if offsets is None else offsets[0],
        char_end=None if offsets is None else offsets[1],
        confidence=confidence,
        extractor=extractor,
    )


def _body_dates(
    text: str, dates: _Dates, settings: IngestSettings, extractor: str, ingested_at: datetime
) -> list[DateCandidate]:
    limit = _int(settings.get("ingest.dates.body_scan_chars"), 20000)
    keep = _int(settings.get("ingest.dates.body_max_candidates"), 10)
    if limit <= 0 or keep <= 0:
        return []
    found: list[tuple[float, int, int, str]] = []
    for m in _DATE_RE.finditer(text, 0, limit + _DATE_SPAN_MAX):
        if m.end() > limit:  # cut by the limit (or past it): not read (U15-F9)
            continue
        base = (
            _LABELED
            if _LABEL_RE.search(text[max(0, m.start() - _LABEL_WINDOW) : m.start()])
            else (_BARE if m.start() < _BARE_CHARS else _OTHER)
        )
        numeric = _NUMERIC_RE.fullmatch(m.group())
        if numeric and int(numeric[1]) <= 12 and int(numeric[2]) <= 12 and numeric[1] != numeric[2]:
            base = round(max(base - _AMBIGUOUS_PENALTY, _BODY_FLOOR), 2)
        found.append((base, m.start(), m.end(), m.group()))
    found.sort(key=lambda f: (-f[0], f[1]))
    out: list[DateCandidate] = []
    for confidence, start, end, raw in found[:ATTEMPTS]:
        moment = dates.parse(raw)
        if moment is not None:
            out.append(
                _candidate(
                    "body_mention",
                    moment,
                    found_in="body",
                    raw_text=raw,
                    offsets=(start, end),
                    confidence=confidence,
                    extractor=extractor,
                    ingested_at=ingested_at,
                )
            )
    out.sort(key=lambda c: (-c.confidence, c.char_start or 0))
    return out[:keep]


def _int(value: object, default: int) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else default


def _fs_moment(when: datetime | int) -> _Moment:
    """A time stamp as a date-time: a datetime (naive means UTC) or nanoseconds since the
    epoch. `OverflowError` and `ValueError` mean the value is out of range."""
    if isinstance(when, int):
        when = _EPOCH + timedelta(microseconds=when // 1000)
    when = when.astimezone(UTC) if when.tzinfo else when.replace(tzinfo=UTC)
    return _Moment(when.replace(microsecond=0), "datetime")


# --- title, author, language ---------------------------------------------------------------------

_TOOL_TITLE_RE = re.compile(
    r"microsoft\s+(?:word|excel|powerpoint|publisher|visio|outlook)\s*-"
    r"|(?:untitled(?:\s+document)?\s*\d*)\Z",
    re.IGNORECASE,
)
_EXTRA_EXTENSIONS = frozenset(
    {".doc", ".dot", ".ppt", ".xls", ".odt", ".ods", ".odp", ".pages", ".key", ".numbers", ".tmp"}
)
# Document-file extensions only: those of code and of configuration or structured data
# (`json`, `yaml`, `xml`) also end common titles, "Learning Node.js", "Using config.yaml"
# (U15-F7).
_NOT_DOCUMENT_FORMATS = frozenset({"json", "yaml", "xml"})
_FILE_EXTENSIONS: frozenset[str] = _EXTRA_EXTENSIONS | {
    ext
    for format_id, entry in FORMATS.items()
    if not format_id.startswith("code:") and format_id not in _NOT_DOCUMENT_FORMATS
    for ext in entry.extensions
}


def _usable_title(value: str) -> bool:
    """ING-170: not empty, not a file name and not a tool string ("Microsoft Word - x.docx")."""
    if not value or not any(c.isalnum() for c in value):
        return False
    if _TOOL_TITLE_RE.match(value):
        return False
    return PurePosixPath(value.replace("\\", "/")).suffix.lower() not in _FILE_EXTENSIONS


def _is_prose(format_id: str) -> bool:
    return not format_id.startswith("code:") and format_id not in _STRUCTURED_FORMATS


def _title(parsed: ParseResult, text: str, ctx: MetadataContext) -> str:
    candidates: list[str] = []
    if parsed.title is not None:
        candidates.append(" ".join(parsed.title.split()))
    for block in parsed.blocks:
        if block.kind == "heading" and block.level == 1:
            candidates.append(" ".join(block.text.split()))
    for value in candidates:
        if _usable_title(value):
            return value
    if _is_prose(ctx.format_id):
        line = _first_line(parsed, text)
        if line is not None and len(line) <= _TITLE_LINE_MAX and _usable_title(line):
            return line
    name = PurePosixPath(ctx.rel_path)
    return name.stem or name.name


def _first_line(parsed: ParseResult, text: str) -> str | None:
    """The first non-empty line of the text after any front matter block."""
    start = 0
    for block in parsed.blocks:
        if block.native.get("front_matter") and text.startswith(block.text):
            start = len(block.text)
            break
    for line in text[start:].splitlines():
        if line.strip():
            return " ".join(line.split())
    return None


def _author(parsed: ParseResult) -> str | None:
    return " ".join((parsed.author or "").split()) or None


_IDENTIFIER: object | None = None
_LANGID_ERRORS = (OSError, EOFError, lzma.LZMAError, zipfile.BadZipFile, ValueError)


def _identifier() -> typing.Any:
    global _IDENTIFIER
    if _IDENTIFIER is None:
        from py3langid import langid

        _IDENTIFIER = langid.LanguageIdentifier.from_model_file(langid.MODEL_FILE, norm_probs=True)
    return _IDENTIFIER


def _language(text: str, ctx: MetadataContext, failures: dict[str, int]) -> str | None:
    """ING-172: ISO 639-1 when the first 5,000 characters of prose hold at least 200 characters
    and the normalized probability is at least 0.5."""
    if ctx.settings.get("ingest.language.detect", True) is False or not _is_prose(ctx.format_id):
        return None
    sample = text[:_LANGUAGE_CHARS]
    if len(sample.strip()) < _LANGUAGE_MIN_CHARS:
        return None
    try:
        code, probability = _identifier().classify(sample)
    except _LANGID_ERRORS:
        failures["langid"] = failures.get("langid", 0) + 1
        return None
    if probability < _LANGUAGE_MIN_PROB or len(code) != 2 or not code.isalpha():
        return None
    return str(code)


# --- scope hints and tags ------------------------------------------------------------------------


def _scalar(value: object) -> str | None:
    if isinstance(value, str):
        return value.strip() or None
    if isinstance(value, int | float) and not isinstance(value, bool):
        return str(value)
    return None


def _scope_hints(
    parsed: ParseResult, ctx: MetadataContext, failures: dict[str, int], warnings: list[str]
) -> dict[str, ScopeHint]:
    hints: dict[str, ScopeHint] = {}
    named = ctx.settings.get("ingest.scope.metadata_keys", [])
    keys = [k for k in (named if isinstance(named, list) else []) if isinstance(k, str)]
    for key in dict.fromkeys([*keys, *ctx.scope_keys]):
        value = _scalar(parsed.properties.get(key))
        if value is not None:
            hints[key] = ScopeHint(value, "metadata")
    rules = ctx.settings.get("ingest.scope.path_rules", [])
    rules = rules if isinstance(rules, list) else []
    budget = _Budget(_clock() + PATH_RULE_BUDGET_S)  # one per path
    budget.current = frozenset(
        rule["regex"]
        for rule in rules
        if isinstance(rule, Mapping) and isinstance(rule.get("regex"), str)
    )
    for index, rule in enumerate(rules):
        key, value = _path_rule(rule, index, ctx.rel_path, failures, budget)
        if key is not None and value and key not in hints:
            hints[key] = ScopeHint(value, "path")
    if budget.timed_out or budget.not_run:
        timed_out = ",".join(str(i) for i in budget.timed_out) or "none"
        warnings.append(f"scope_rule_timeout=timed_out:{timed_out};not_run:{budget.not_run}")
        failures["scope_rule_timeout"] = len(budget.timed_out) + budget.not_run
    return hints


@dataclass
class _Budget:
    """The path-rule time budget of one path: its deadline on `_clock`, the indexes of the
    rules that ran out of it, the number of rules not run, and the regexes of the rule list
    (which `_kept` does not drop for each other)."""

    deadline: float
    timed_out: list[int] = field(default_factory=list)
    not_run: int = 0
    current: frozenset[str] = frozenset()


def _compiled(pattern: str) -> regex.Pattern[str]:
    """``pattern`` compiled as the registry compiles it at write (VERSION0), outside the
    library's own cache of 500 (U15-G2), so that only `_kept` keeps a compiled rule."""
    return regex.compile(pattern, regex.VERSION0, cache_pattern=False)


class _KeptRules:
    """The compiled path-rule regexes kept between paths, at most `_KEPT_BYTES` in all, oldest
    first (U15-G4). A regex not kept is compiled and kept when it fits; to make room, the oldest
    regexes that the rule list being matched does not hold are dropped, never one it holds, so
    that each rule of the list compiles once over many paths, and a rule that still does not
    fit is compiled again for each path. Each step is one dictionary operation, so a thread
    that interleaves at most compiles a regex twice or keeps one past the limit until the next
    insert; the list's total is read again at each insert."""

    def __init__(self) -> None:
        self.entries: dict[str, tuple[regex.Pattern[str], int]] = {}

    def get(self, pattern: str, current: frozenset[str]) -> regex.Pattern[str]:
        kept = self.entries.get(pattern)
        if kept is not None:
            return kept[0]
        compiled = _compiled(pattern)
        size = sys.getsizeof(compiled)
        held = sum(bytes_ for _, bytes_ in list(self.entries.values()))
        for old in list(self.entries):
            if held + size <= _KEPT_BYTES:
                break
            if old not in current:
                dropped = self.entries.pop(old, None)
                held -= dropped[1] if dropped is not None else 0
        if held + size <= _KEPT_BYTES:
            self.entries[pattern] = (compiled, size)
        return compiled


_kept = _KeptRules()


def _search(compiled: regex.Pattern[str], rel_path: str, timeout: float) -> regex.Match[str] | None:
    """One search, stopped with `TimeoutError` after ``timeout`` seconds (more than 0)."""
    return compiled.search(rel_path, timeout=timeout)


def _path_rule(
    rule: object, index: int, rel_path: str, failures: dict[str, int], budget: _Budget
) -> tuple[str | None, str | None]:
    """The key and value a path rule gives for `rel_path`, or None when it does not match,
    cannot apply (counted as `scope_rule`), runs out of the path's budget (its index noted) or
    is reached with the budget spent (not run, counted)."""
    if not isinstance(rule, Mapping):
        return _skip(failures, "scope_rule")
    key, template = rule.get("key"), rule.get("value")
    glob, pattern = rule.get("glob"), rule.get("regex")
    if (
        not isinstance(key, str)
        or not key
        or not isinstance(template, str)
        or not isinstance(glob, str | None)
        or not isinstance(pattern, str | None)
        or (glob is None and pattern is None)
    ):
        return _skip(failures, "scope_rule")
    if glob is not None and not fnmatch.fnmatchcase(rel_path, glob):
        return None, None
    if pattern is None:
        return key, template
    # Never a timeout of 0 or less: the library reads a negative one as none.
    if budget.deadline - _clock() <= 0:
        budget.not_run += 1
        return None, None
    try:
        compiled = _kept.get(pattern, budget.current)
        left = budget.deadline - _clock()
        if left <= 0:  # the compile spent the rest
            budget.timed_out.append(index)
            return None, None
        match = _search(compiled, rel_path, left)
        return (key, match.expand(template)) if match else (None, None)
    except TimeoutError:
        budget.timed_out.append(index)
        return None, None
    # RecursionError: a regex nested deeper than this stack lets the library parse (the
    # registry caps nesting, so only a stack far deeper than the validating one; U15-J2).
    except (regex.error, IndexError, RecursionError):
        return _skip(failures, "scope_rule")


def _skip(failures: dict[str, int], name: str) -> tuple[None, None]:
    failures[name] = failures.get(name, 0) + 1
    return None, None


def _tag_list(value: object) -> list[str]:
    if isinstance(value, str):
        return re.split(r"[,;]", value)
    if isinstance(value, list | tuple):
        return [v for v in value if isinstance(v, str)]
    return []


def _normalized(tag: str) -> str:
    """Lowercased, trimmed, at most 64 characters (ING-183)."""
    return tag.strip().lower()[:_TAG_MAX_CHARS].strip()


def _tags(
    parsed: ParseResult, ctx: MetadataContext, failures: dict[str, int]
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Every tag of the version and the manual ones among them. The merged list is call, root,
    path rules, then the `tags` and `keywords` properties, each tag once, and holds at most 50
    per document, the first 50 in that order (U15-F6: a source is a document). The manual tags
    are the call's alone: root tags are read from the root at each version and are not kept
    (spec review F15)."""
    rule_tags: list[str] = []
    rules = ctx.settings.get("ingest.tags.path_rules", [])
    for rule in rules if isinstance(rules, list) else []:
        glob = rule.get("glob") if isinstance(rule, Mapping) else None
        tags = rule.get("tags") if isinstance(rule, Mapping) else None
        if not isinstance(glob, str) or not isinstance(tags, str | list):
            failures["tag_rule"] = failures.get("tag_rule", 0) + 1
        elif fnmatch.fnmatchcase(ctx.rel_path, glob):
            rule_tags.extend(_tag_list(tags))
    props = parsed.properties
    front = [*_tag_list(props.get("tags")), *_tag_list(props.get("keywords"))]
    merged: dict[str, bool] = {}  # tag: manual
    for position, raw in enumerate([*ctx.call_tags, *ctx.root_tags, *rule_tags, *front]):
        tag = _normalized(raw)
        if tag and tag not in merged:
            if len(merged) == _TAGS_PER_DOCUMENT:
                break
            merged[tag] = position < len(ctx.call_tags)
    return tuple(merged), tuple(tag for tag, is_manual in merged.items() if is_manual)


# --- the entry point -----------------------------------------------------------------------------


def extract_metadata(parsed: ParseResult, text: str, ctx: MetadataContext) -> Metadata:
    """Everything the metadata step stores for one version (see the module docstring)."""
    failures: dict[str, int] = {}
    language = _language(text, ctx, failures)
    dates = _Dates.for_language(language, base=ctx.ingested_at)
    extractor = _extractor_with_dateparser(ctx.parser_name, ctx.parser_version)
    fs_extractor = f"metadata@{METADATA_VERSION}"
    candidates: list[DateCandidate] = []
    unparsed = 0
    for raw in parsed.date_candidates:
        if not isinstance(raw, RawDate) or raw.kind not in DATE_KINDS:
            raise ValueError(
                f"a date's kind is not in spec 01 section 3: {getattr(raw, 'kind', raw)!r}"
            )
        moment = dates.parse(raw.raw_text)
        if moment is None:
            unparsed += 1
            continue
        candidates.append(
            _candidate(
                raw.kind,
                moment,
                found_in=raw.found_in,
                raw_text=raw.raw_text,
                offsets=None,
                confidence=_KIND_CONFIDENCE.get(raw.kind, _OTHER),
                extractor=extractor,
                ingested_at=ctx.ingested_at,
            )
        )
    for kind, when in (("fs_mtime", ctx.source_mtime_ns), ("fs_birth", ctx.birthtime)):
        if when is None:
            continue
        try:
            moment = _fs_moment(when)
        except (OverflowError, ValueError):
            unparsed += 1
            continue
        candidates.append(
            _candidate(
                kind,
                moment,
                found_in="filesystem",
                raw_text=None,
                offsets=None,
                confidence=_KIND_CONFIDENCE[kind],
                extractor=fs_extractor,
                ingested_at=ctx.ingested_at,
            )
        )
    candidates.extend(_body_dates(text, dates, ctx.settings, extractor, ctx.ingested_at))
    if dates.failures:
        failures["dateparser"] = dates.failures
    if unparsed:
        failures["date_unparsed"] = unparsed
    tags, manual_tags = _tags(parsed, ctx, failures)
    warnings: list[str] = []
    scope_hints = _scope_hints(parsed, ctx, failures, warnings)
    return Metadata(
        title=_title(parsed, text, ctx),
        author=_author(parsed),
        language=language,
        date_candidates=tuple(candidates),
        scope_hints=scope_hints,
        tags=tags,
        manual_tags=manual_tags,
        properties=dict(parsed.properties),
        failures=failures,
        warnings=tuple(warnings),
    )
