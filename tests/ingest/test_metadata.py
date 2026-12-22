"""Metadata of one document (spec 03 section 10; Task 25 of the M1 P2 plan).

Each test builds its `ParseResult` and `MetadataContext` itself: no file, no model call. The
language model that `py3langid` ships is read from the installed package.
"""

from __future__ import annotations

import dataclasses
import lzma
import re
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pytest

from retrellysrag.ingest import metadata
from retrellysrag.ingest.blocks import Block, ParseResult, RawDate
from retrellysrag.ingest.formats import IngestSettings
from retrellysrag.ingest.metadata import (
    DateCandidate,
    MetadataContext,
    extract_metadata,
)
from tests.support.spec_tables import SPECS, code_names, section_lines, table_rows

INGESTED = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)

ENGLISH = (
    "The committee reviewed the proposal for the new library building and agreed that the "
    "plans were sound. Members asked several questions about the budget, the timetable and the "
    "plan for moving the collection, and the architect answered each of them in turn before the "
    "meeting closed. The chair thanked everyone for their time."
)
GERMAN = (
    "Der Ausschuss prüfte den Vorschlag für das neue Bibliotheksgebäude und stellte fest, dass "
    "die Pläne solide sind. Die Mitglieder stellten mehrere Fragen zum Haushalt, zum Zeitplan "
    "und zum Umzug der Sammlung, und der Architekt beantwortete jede davon der Reihe nach, "
    "bevor die Sitzung geschlossen wurde. Die Vorsitzende dankte allen für ihre Zeit. "
)


def settings(**values: object) -> IngestSettings:
    return IngestSettings(values={k.replace("__", "."): v for k, v in values.items()})


def make_ctx(**kw: object) -> MetadataContext:
    base: dict[str, object] = {
        "rel_path": "docs/note.md",
        "format_id": "markdown",
        "settings": IngestSettings(),
        "ingested_at": INGESTED,
        "parser_name": "markdown",
        "parser_version": "1.0",
    }
    base.update(kw)
    return MetadataContext(**base)  # type: ignore[arg-type]


def parsed(**kw: object) -> ParseResult:
    return ParseResult(blocks=kw.pop("blocks", ()), **kw)  # type: ignore[arg-type]


def run(text: str = "", result: ParseResult | None = None, **ctx: object) -> metadata.Metadata:
    return extract_metadata(result or parsed(), text, make_ctx(**ctx))


def by_kind(m: metadata.Metadata, kind: str) -> list[DateCandidate]:
    return [c for c in m.date_candidates if c.kind == kind]


def ns(when: datetime) -> int:
    return int((when - datetime(1970, 1, 1, tzinfo=UTC)).total_seconds()) * 1_000_000_000


def dateparser_version() -> str:
    import dateparser

    return str(dateparser.__version__)


def shift_clock(patch: pytest.MonkeyPatch, delta: timedelta) -> None:
    """Move the clock `dateparser` reads by `delta`: every `dateparser` module's `datetime`
    becomes a subclass whose `now`, `today` and `utcnow` are shifted (a real `datetime` still
    passes its `isinstance` checks). Changed only through `patch`, so it is restored."""
    import sys

    real = datetime

    class _Meta(type):
        def __instancecheck__(cls, obj: object) -> bool:
            return isinstance(obj, real)

    class Shifted(real, metaclass=_Meta):  # type: ignore[misc]
        @classmethod
        def now(cls, tz: object = None) -> datetime:  # type: ignore[override]
            return real.now(tz) + delta  # type: ignore[arg-type]

        @classmethod
        def today(cls) -> datetime:  # type: ignore[override]
            return real.today() + delta

        @classmethod
        def utcnow(cls) -> datetime:  # type: ignore[override]
            return real.now(UTC).replace(tzinfo=None) + delta

    for name, module in list(sys.modules.items()):
        if name.split(".")[0] == "dateparser" and getattr(module, "datetime", None) is real:
            patch.setattr(module, "datetime", Shifted)


# --- ING-160, DAT-090 ----------------------------------------------------------------------------


def test_every_candidate_stored_with_fields_no_winner__ING_160__DAT_090() -> None:
    result = parsed(
        date_candidates=(
            RawDate("embedded_created", "D:20210311100000+01'00'", "Info.CreationDate"),
            RawDate("embedded_modified", "2021-03-12T08:30:00Z", "core.modified"),
            RawDate("frontmatter", "2021-03-12", "date"),
            RawDate("header_date", "Thu, 11 Mar 2021 10:00:00 -0500", "Date"),
        )
    )
    text = "Intro.\nLast updated: 12 March 2021\n"
    m = run(
        text,
        result,
        source_mtime_ns=ns(datetime(2022, 1, 2, 3, 4, 5, tzinfo=UTC)),
        birthtime=datetime(2020, 5, 6, 7, 8, 9, tzinfo=UTC),
    )
    got = {c.kind: c for c in m.date_candidates}
    assert set(got) == {
        "embedded_created",
        "embedded_modified",
        "frontmatter",
        "header_date",
        "fs_mtime",
        "fs_birth",
        "body_mention",
    }
    expected = {  # kind: value, precision, found_in, raw_text, confidence
        "embedded_created": ("2021-03-11T09:00:00Z", "datetime", "Info.CreationDate", 0.8),
        "embedded_modified": ("2021-03-12T08:30:00Z", "datetime", "core.modified", 0.8),
        "frontmatter": ("2021-03-12", "day", "date", 0.95),
        "header_date": ("2021-03-11T15:00:00Z", "datetime", "Date", 0.95),
        "fs_mtime": ("2022-01-02T03:04:05Z", "datetime", "filesystem", 0.4),
        "fs_birth": ("2020-05-06T07:08:09Z", "datetime", "filesystem", 0.3),
        "body_mention": ("2021-03-12", "day", "body", 0.7),
    }
    for kind, (value, precision, found_in, confidence) in expected.items():
        c = got[kind]
        assert (c.value, c.precision, c.found_in, c.confidence) == (
            value,
            precision,
            found_in,
            confidence,
        ), kind
        assert re.fullmatch(
            r"metadata@\d+|markdown@1\.0/metadata@\d+/dateparser@[\d.]+", c.extractor
        ), c.extractor
    # The raw text and the offsets: as found; offsets for the body mention only.
    assert got["embedded_created"].raw_text == "D:20210311100000+01'00'"
    assert got["fs_mtime"].raw_text is None
    for kind in set(expected) - {"body_mention"}:
        assert (got[kind].char_start, got[kind].char_end) == (None, None), kind
    body = got["body_mention"]
    assert body.raw_text == "12 March 2021"
    assert text[body.char_start : body.char_end] == "12 March 2021"
    # A date-only value carries no time zone; a date-time is UTC.
    assert all("T" not in c.value for c in m.date_candidates if c.precision == "day")
    assert all(c.value.endswith("Z") for c in m.date_candidates if c.precision == "datetime")
    # Every candidate is kept and none is marked as the winner (DAT-090).
    assert {f.name for f in dataclasses.fields(DateCandidate)} == {
        "kind",
        "value",
        "precision",
        "found_in",
        "raw_text",
        "char_start",
        "char_end",
        "confidence",
        "extractor",
    }
    assert not hasattr(m, "date") and not hasattr(m, "chosen_date")
    assert len(m.date_candidates) == 7


def test_pdf_date_forms_keep_their_precision__ING_160() -> None:
    raws = {
        "D:2021": ("2021", "year"),
        "D:202103": ("2021-03", "month"),
        "D:20210311": ("2021-03-11", "day"),
        "D:20210311100000Z": ("2021-03-11T10:00:00Z", "datetime"),
        "D:20210311100000-05'00'": ("2021-03-11T15:00:00Z", "datetime"),
        "D:20210311100000+01": ("2021-03-11T09:00:00Z", "datetime"),
        # `Z` followed by a zero offset, as some PDF writers put it (U15-F8).
        "D:20230101120000Z00'00'": ("2023-01-01T12:00:00Z", "datetime"),
        "D:20230101120000Z00'00": ("2023-01-01T12:00:00Z", "datetime"),
        "2021-03": ("2021-03", "month"),
        "2021": ("2021", "year"),
    }
    result = parsed(date_candidates=tuple(RawDate("embedded_created", r, "Info") for r in raws))
    m = run("", result)
    assert [(c.value, c.precision) for c in m.date_candidates] == list(raws.values())


def test_body_mentions_capped_highest_confidence_kept__ING_160() -> None:
    filler = "word " * 420  # 2,100 characters: past the first 2,000
    plain = "".join(f"Entry 2015-01-{d:02d} done. " for d in range(1, 13))
    text = filler + plain + "Revised: 2019-02-03. Effective date: 2018-05-06."
    m = run(text)
    mentions = by_kind(m, "body_mention")
    assert len(mentions) == 10
    labeled = [c for c in mentions if c.confidence == 0.7]
    assert sorted(c.raw_text for c in labeled) == ["2018-05-06", "2019-02-03"]
    others = [c for c in mentions if c.confidence == 0.2]
    # The eight kept are the first eight in the text: confidence ties go by position.
    assert [c.raw_text for c in others] == [f"2015-01-{d:02d}" for d in range(1, 9)]
    # The setting is read.
    two = run(text, settings=settings(ingest__dates__body_max_candidates=2))
    assert sorted(c.raw_text for c in by_kind(two, "body_mention")) == [
        "2018-05-06",
        "2019-02-03",
    ]
    assert (
        by_kind(run(text, settings=settings(ingest__dates__body_max_candidates=0)), "body_mention")
        == []
    )


def test_file_times_are_utc_and_out_of_range_ones_counted__ING_160() -> None:
    plus5 = timezone(timedelta(hours=5))
    m = run("", birthtime=datetime(2020, 5, 6, 7, 8, 9, 999999, tzinfo=plus5))
    (c,) = by_kind(m, "fs_birth")
    assert (c.value, c.precision) == ("2020-05-06T02:08:09Z", "datetime")
    naive = run("", birthtime=datetime(2020, 5, 6, 7, 8, 9))
    assert by_kind(naive, "fs_birth")[0].value == "2020-05-06T07:08:09Z"
    # A value no `datetime` holds gives no candidate and is counted; the other time is kept.
    far_future = 10**30
    edge = datetime(9999, 12, 31, 23, tzinfo=timezone(timedelta(hours=-5)))  # past 9999 in UTC
    m = run("", source_mtime_ns=far_future, birthtime=edge)
    assert m.date_candidates == () and dict(m.failures) == {"date_unparsed": 2}
    ok = run("", source_mtime_ns=far_future, birthtime=datetime(2020, 1, 1))
    assert [c.kind for c in ok.date_candidates] == ["fs_birth"]
    assert dict(ok.failures) == {"date_unparsed": 1}


def test_body_scan_stops_at_the_configured_length__ING_160() -> None:
    text = "2020-01-01" + " " * 50 + "2020-02-02"
    short = run(text, settings=settings(ingest__dates__body_scan_chars=30))
    assert [c.raw_text for c in by_kind(short, "body_mention")] == ["2020-01-01"]
    assert len(by_kind(run(text), "body_mention")) == 2
    none = run(text, settings=settings(ingest__dates__body_scan_chars=0))
    assert by_kind(none, "body_mention") == []
    # A date the limit cuts gives no candidate, never the date its first characters spell
    # (U15-F9): with 15 characters the scan holds `2021-03-1`.
    cut = "Date: 2021-03-12 is the day"
    for limit in (8, 10, 14, 15):
        got = run(cut, settings=settings(ingest__dates__body_scan_chars=limit))
        assert by_kind(got, "body_mention") == [], limit
    whole = run(cut, settings=settings(ingest__dates__body_scan_chars=16))
    assert [(c.raw_text, c.value) for c in by_kind(whole, "body_mention")] == [
        ("2021-03-12", "2021-03-12")
    ]
    # A time the limit cuts: the date-time is not read as a shorter one.
    timed = "Date: 2021-03-12 10:30 here"
    for limit in (17, 20):
        got = run(timed, settings=settings(ingest__dates__body_scan_chars=limit))
        assert by_kind(got, "body_mention") == [], limit


def test_body_confidence_scale__ING_160() -> None:
    """Spec 03 section 10.1: labeled 0.7, bare in the first 2,000 characters 0.4, other 0.2,
    ambiguous day-month order 0.2 less (never below the section's 0.2)."""
    filler = " ".join(["word"] * 500)  # 2,499 characters
    cases = {
        "Last updated: 2021-03-04": 0.7,
        "Effective 2021-03-04": 0.7,
        "As of 2021-03-04": 0.7,
        "revised on 2021-03-04": 0.7,
        "Date: 2021-03-04": 0.7,
        "Written 2021-03-04": 0.4,
        "Date: 03/04/2021": 0.5,  # labeled and ambiguous
        "Written 03/04/2021": 0.2,  # bare and ambiguous
        "Written 13/04/2021": 0.4,  # the day cannot be a month: not ambiguous
        "Written 05/05/2021": 0.4,  # the same either way
    }
    for text, confidence in cases.items():
        (c,) = by_kind(run(text), "body_mention")
        assert c.confidence == confidence, text
    late = {
        filler + " Written 2021-03-04": 0.2,
        filler + " Last updated 2021-03-04": 0.7,
        filler + " Written 03/04/2021": 0.2,  # ambiguous: the floor holds
    }
    for text, confidence in late.items():
        (c,) = by_kind(run(text), "body_mention")
        assert c.confidence == confidence, text[-30:]
    # The month word of another language is read through the detected language.
    (c,) = by_kind(run("Zuletzt aktualisiert: 12. März 2021 " + GERMAN), "body_mention")
    assert c.value == "2021-03-12"


def test_body_dates_are_explicit_and_independent_of_the_clock__ING_160() -> None:
    text = "We shipped today and may ship more tomorrow. 3 widgets in March. Call 555-1234."
    assert by_kind(run(text), "body_mention") == []
    for raw, value, precision in (
        ("March 2021", "2021-03", "month"),
        ("March 12, 2021", "2021-03-12", "day"),
        ("12 Mar. 2021", "2021-03-12", "day"),
        ("2021/03/12 10:30", "2021-03-12T10:30:00Z", "datetime"),
    ):
        (c,) = by_kind(run(f"Posted {raw}."), "body_mention")
        assert (c.value, c.precision, c.raw_text) == (value, precision, raw), raw
    # Text that is shaped like a date but is not one is dropped, not counted as a failure.
    m = run("Chapter 12 apples 2021 and Page 12 2021.")
    assert by_kind(m, "body_mention") == []
    assert dict(m.failures) == {}


def test_dates_are_read_relative_to_the_ingestion_time_never_the_clock__ING_160() -> None:
    """A parser's date text is read like a body date: a relative expression or a value with no
    year gives no candidate and is counted (U15-F3); the rest is read relative to
    `ctx.ingested_at` with `PREFER_DATES_FROM = 'past'`, so the real clock changes nothing."""
    relative = (
        "today",
        "yesterday",
        "2 days ago",
        "now",
        "in 2 days",
        "March 12",
        "12 March",
        "Mar 30",
        "Monday",
        # Four digits that are no year: the relative parser is off, not just the year check.
        "1000 days ago",
        "in 2000 hours",
    )
    result = parsed(
        date_candidates=(
            *(RawDate("frontmatter", raw, "date") for raw in relative),
            RawDate("frontmatter", "March 2021", "date"),
            RawDate("embedded_created", "12/03/21", "Info"),
        )
    )
    text = "Posted today. Written 12/03/21 and in March 2021."
    m = run(text, result)
    from_parser = [(c.raw_text, c.value) for c in m.date_candidates if c.found_in != "body"]
    # A two-digit year is read in the century before the ingestion time ('past').
    assert from_parser == [("March 2021", "2021-03"), ("12/03/21", "2021-12-03")]
    assert dict(m.failures) == {"date_unparsed": len(relative)}
    assert {c.raw_text: c.value for c in by_kind(m, "body_mention")} == {
        "12/03/21": "2021-12-03",
        "March 2021": "2021-03",
    }
    # The same under a clock moved forward or back: nothing reads it.
    from dateparser.date import DateDataParser

    for delta in (timedelta(days=400), timedelta(days=-4000)):
        with pytest.MonkeyPatch.context() as patch:
            shift_clock(patch, delta)
            # The shift reaches `dateparser`: its own default parser now reads "today" there.
            probe = DateDataParser(languages=["en"]).get_date_data("today").date_obj
            assert probe is not None
            assert abs(probe.replace(tzinfo=None) - (datetime.now() + delta)) < timedelta(days=2)
            assert run(text, result) == m, delta
    assert dateparser_clock_restored()
    # Another ingestion time in the same century changes none of these values.
    later = run(text, result, ingested_at=INGESTED + timedelta(days=400))
    assert later == m


def test_two_digit_year_is_the_latest_not_after_the_ingestion_year__ING_160() -> None:
    """A two-digit year is the latest year ending in those digits that is not later than the
    ingestion year: the year is compared, not the date (spec review F14 (1)). Ingested
    2026-12-16, `12/31/26` is 2026-12-31, not 1926-12-31; `01/01/27` is 1927. A date read so may
    still be after the ingestion time, and ING-161 gives it its low confidence."""
    raws = ("12/31/26", "12/17/26", "12/16/26", "31.12.26", "01/01/27", "12/31/25", "12/31/99")
    result = parsed(date_candidates=tuple(RawDate("frontmatter", r, "date") for r in raws))
    m = run("Written 12/31/26.", result)
    values = {c.raw_text: c.value for c in m.date_candidates if c.found_in != "body"}
    assert values == {
        "12/31/26": "2026-12-31",
        "12/17/26": "2026-12-17",
        "12/16/26": "2026-12-16",
        "31.12.26": "2026-12-31",
        "01/01/27": "1927-01-01",
        "12/31/25": "2025-12-31",
        "12/31/99": "1999-12-31",
    }
    assert [c.value for c in by_kind(m, "body_mention")] == ["2026-12-31"]
    confidence = {c.raw_text: c.confidence for c in m.date_candidates if c.found_in != "body"}
    assert confidence["12/31/26"] == 0.1  # more than one day after ingestion (ING-161)
    assert confidence["12/17/26"] == confidence["12/31/25"] > 0.1
    # At the first instant of the year the same holds: the year, not the date, decides.
    new_year = run("", result, ingested_at=datetime(2026, 1, 1, tzinfo=UTC))
    assert {c.raw_text: c.value for c in new_year.date_candidates}["12/31/26"] == "2026-12-31"
    # In the year after, `26` is still 2026 and `27` is 2027.
    next_year = run("", result, ingested_at=datetime(2027, 3, 1, tzinfo=UTC))
    later = {c.raw_text: c.value for c in next_year.date_candidates}
    assert later["12/31/26"] == "2026-12-31" and later["01/01/27"] == "2027-01-01"
    # 29 February moves with its year when that year is a leap year, and is no date when it is
    # not: `00` read in 2100 is 2100, which has no 29 February (counted, not raised).
    leap = parsed(date_candidates=(RawDate("frontmatter", "02/29/24", "date"),))
    in_2024 = run("", leap, ingested_at=datetime(2024, 1, 1, tzinfo=UTC))
    assert [c.value for c in in_2024.date_candidates] == ["2024-02-29"]
    century = parsed(date_candidates=(RawDate("frontmatter", "02/29/00", "date"),))
    in_2100 = run("", century, ingested_at=datetime(2100, 3, 1, tzinfo=UTC))
    assert in_2100.date_candidates == () and in_2100.failures["date_unparsed"] == 1


def test_dates_lacking_a_day_or_month_give_no_candidate__ING_160__DAT_003() -> None:
    """A parser's date that states its year but lacks its day or its month gives no candidate
    and is counted, as a yearless one is: a producer never guesses (DAT-003, U15-R2). The
    missing part would otherwise come from the ingestion time, so the same text would store
    another value at each reprocess. A month and year, or a year alone, states every part its
    precision shows and is kept; a weekday names no day of the month."""
    partial = (
        "Q3 2021",
        "2021 Q3",
        "December 2021 10:00",
        "2021 at 5pm",
        "noon 2021",
        "2021, 10:30",
        "Thursday 2021",
        "Sat 2021",
    )
    whole = (
        ("March 2021", "2021-03"),
        ("Thursday March 2021", "2021-03"),
        ("2021", "2021"),
        ("in 2021", "2021"),
        ("12 March 2021", "2021-03-12"),
        ("Friday, 12 March 2021", "2021-03-12"),
        ("2021-03-12T10:00:00Z", "2021-03-12T10:00:00Z"),
    )
    result = parsed(
        date_candidates=tuple(
            RawDate("frontmatter", raw, "date") for raw in (*partial, *(w for w, _ in whole))
        )
    )
    # Ingestion times whose day, month and weekday differ, a leap day among them.
    for at in (
        INGESTED,
        datetime(2024, 2, 29, 23, 0, tzinfo=UTC),
        datetime(2027, 1, 31, 6, 0, tzinfo=UTC),
        datetime(2026, 6, 1, 0, 0, tzinfo=UTC),
    ):
        m = run(ENGLISH, result, ingested_at=at)
        assert [(c.raw_text, c.value) for c in m.date_candidates] == list(whole), at
        assert dict(m.failures) == {"date_unparsed": len(partial)}, at


def dateparser_clock_restored() -> bool:
    import sys

    for name, module in list(sys.modules.items()):
        value = getattr(module, "datetime", None) if name.split(".")[0] == "dateparser" else None
        if isinstance(value, type) and issubclass(value, datetime) and value is not datetime:
            return False
    return True


def test_extractor_names_the_parser_and_its_version__ING_161__DAT_092() -> None:
    """Re-extraction under a new parser version adds candidates told apart by `extractor`
    (DAT-092): the parser's name and version lead the extractor of every candidate that comes
    from the parse; the file-time candidates, which no parser makes, keep theirs (U15-F4)."""
    result = parsed(
        date_candidates=(
            RawDate("embedded_created", "2021-03-12", "Info"),
            RawDate("embedded_modified", "D:20210311100000Z", "Info"),
        )
    )
    text = "Last updated: 2020-01-02"
    times = {"source_mtime_ns": ns(datetime(2022, 1, 2, tzinfo=UTC)), "birthtime": INGESTED}
    one = run(text, result, parser_name="pdf", parser_version="4.30.0", **times)
    two = run(text, result, parser_name="pdf", parser_version="4.31.0", **times)
    other = run(text, result, parser_name="pdf-layout", parser_version="4.30.0", **times)
    dp = dateparser_version()
    assert {c.kind: c.extractor for c in one.date_candidates} == {
        "embedded_created": f"pdf@4.30.0/metadata@1/dateparser@{dp}",
        "embedded_modified": f"pdf@4.30.0/metadata@1/dateparser@{dp}",
        "body_mention": f"pdf@4.30.0/metadata@1/dateparser@{dp}",
        "fs_mtime": "metadata@1",
        "fs_birth": "metadata@1",
    }
    for a, b, c in zip(
        one.date_candidates, two.date_candidates, other.date_candidates, strict=True
    ):
        assert dataclasses.replace(a, extractor="") == dataclasses.replace(b, extractor="")
        if a.kind in ("fs_mtime", "fs_birth"):
            assert a.extractor == b.extractor == c.extractor == "metadata@1"
        else:
            assert len({a.extractor, b.extractor, c.extractor}) == 3, a.kind


def test_body_attempts_are_bounded__ING_160() -> None:
    """At most `ATTEMPTS` strings are parsed, the most likely first: a labeled date at the end
    of a text full of date-like strings is still found."""
    plain = "Entry 2015-01-01 done. " * (metadata.ATTEMPTS * 3)
    parsed_strings: list[str] = []
    real = metadata._Dates.parse

    def spy(self: metadata._Dates, raw: str) -> object:
        parsed_strings.append(raw)
        return real(self, raw)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(metadata._Dates, "parse", spy)
        m = run(plain + "Revised: 2019-02-03.")
    assert len(parsed_strings) <= metadata.ATTEMPTS + 1  # + the language probe
    assert "2019-02-03" in {c.raw_text for c in by_kind(m, "body_mention")}


# --- ING-161 -------------------------------------------------------------------------------------


def test_implausible_dates_get_low_confidence__ING_161() -> None:
    day_after = (INGESTED + timedelta(days=2)).strftime("%Y-%m-%d")
    tomorrow = (INGESTED + timedelta(days=1)).strftime("%Y-%m-%d")
    low = ["1979-12-31", day_after, "1970-01-01", "1601-01-01", "1980-01-01", "1979"]
    fine = ["1980-01-02", tomorrow, "1980", "1980-01", "2000-01-01"]
    result = parsed(
        date_candidates=tuple(RawDate("frontmatter", raw, "date") for raw in [*low, *fine])
    )
    m = run("", result)
    got = {c.raw_text: c.confidence for c in m.date_candidates}
    assert {raw: got[raw] for raw in low} == dict.fromkeys(low, 0.1)
    assert {raw: got[raw] for raw in fine} == dict.fromkeys(fine, 0.95)
    # Every candidate is stored, the implausible ones too (DAT-090).
    assert len(m.date_candidates) == len(low) + len(fine)


def test_implausible_rule_applies_to_every_kind_and_precision__ING_161() -> None:
    # A date-time: the bound is one day after the ingestion time itself.
    def iso(when: datetime) -> str:
        return when.strftime("%Y-%m-%dT%H:%M:%SZ")

    result = parsed(
        date_candidates=(
            RawDate("embedded_created", iso(INGESTED + timedelta(hours=23)), "a"),
            RawDate("embedded_modified", iso(INGESTED + timedelta(hours=25)), "b"),
            # Exactly one day after ingestion is not later than it (U15-F15); a second more is.
            RawDate("embedded_created", iso(INGESTED + timedelta(days=1)), "edge"),
            RawDate("embedded_created", iso(INGESTED + timedelta(days=1, seconds=1)), "past"),
            RawDate("header_date", "1970-01-01T00:00:00Z", "d"),
            # The 1980-01-01 default at any time of that day in any zone, UTC-12 to UTC+14
            # (U15-F5): in UTC, up to 1980-01-02T12:00:00Z.
            RawDate("header_date", "1980-01-01T10:00:00Z", "c"),
            RawDate("embedded_created", "1980-01-01T00:00:00-05:00", "west"),
            RawDate("embedded_created", "D:19800101000000-12'00'", "far_west"),
            RawDate("embedded_created", "1980-01-02T11:59:59Z", "last"),
            RawDate("embedded_created", "1980-01-02T12:00:00Z", "after"),
            RawDate("embedded_created", "1980-01-02", "next_day"),
            RawDate("embedded_created", "1980-01-02T00:00:00+14:00", "east"),
        )
    )
    got = {c.found_in: c.confidence for c in run("", result).date_candidates}
    assert got == {
        "a": 0.8,
        "b": 0.1,
        "edge": 0.8,
        "past": 0.1,
        "d": 0.1,
        "c": 0.1,
        "west": 0.1,
        "far_west": 0.1,
        "last": 0.1,
        "after": 0.8,
        "next_day": 0.8,
        "east": 0.1,  # 1980-01-01T10:00:00Z
    }
    # The file times: a modification time of zero is the epoch default, and one of 1980-01-01
    # local time west of UTC is the 1980 default.
    m = run("", source_mtime_ns=0, birthtime=datetime(1601, 1, 1))
    assert {c.kind: c.confidence for c in m.date_candidates} == {"fs_mtime": 0.1, "fs_birth": 0.1}
    west = run(
        "",
        source_mtime_ns=ns(datetime(1980, 1, 1, 5, tzinfo=UTC)),
        birthtime=datetime(1980, 1, 2, 12, tzinfo=UTC),
    )
    assert {c.kind: c.confidence for c in west.date_candidates} == {
        "fs_mtime": 0.1,
        "fs_birth": 0.3,
    }
    # The body mentions.
    body = run("Last updated: 1979-12-31 and Revised: 2999-01-01 and Date: 2020-01-01")
    assert {c.raw_text: c.confidence for c in by_kind(body, "body_mention")} == {
        "1979-12-31": 0.1,
        "2999-01-01": 0.1,
        "2020-01-01": 0.7,
    }


# --- DAT-091 -------------------------------------------------------------------------------------


def spec_kinds() -> list[str]:
    rows = table_rows(section_lines(SPECS / "01-data-model-and-provenance.md", "## 3. "))
    (row,) = [r for r in rows if r[0] == "`kind`"]
    text = re.sub(r"\([^)]*\)", "", row[2])
    return code_names(text)


def test_kind_outside_table_refused__DAT_091() -> None:
    kinds = spec_kinds()
    assert len(kinds) == 10
    assert set(metadata.DATE_KINDS) == set(kinds)
    for kind in kinds:
        # Every kind of the table is accepted as a candidate.
        DateCandidate(kind, "2021", "year", "x", None, None, None, 0.5, "e@1")
    for bad in ("created", "body", "fs_ctime", "Frontmatter", ""):
        with pytest.raises(ValueError):
            DateCandidate(bad, "2021", "year", "x", None, None, None, 0.5, "e@1")
        with pytest.raises(ValueError):
            run("", parsed(date_candidates=(RawDate(bad, "2021-03-12", "x"),)))
        with pytest.raises(ValueError):  # also when its text is no date
            run("", parsed(date_candidates=(RawDate(bad, "soon", "x"),)))
    with pytest.raises(ValueError):
        DateCandidate("frontmatter", "2021", "decade", "x", None, None, None, 0.5, "e@1")
    # Every kind of the table has a confidence on the section 10.1 scale: a parser's date of
    # any kind is stored.
    for kind in kinds:
        m = run("", parsed(date_candidates=(RawDate(kind, "2021-03-12", "x"),)))
        assert 0 < m.date_candidates[0].confidence <= 1


# --- ING-170 -------------------------------------------------------------------------------------


def h1(text: str, level: int = 1) -> Block:
    return Block(kind="heading", text=text, level=level)


def title_of(
    text: str = "",
    *,
    title: str | None = None,
    blocks: tuple[Block, ...] = (),
    rel_path: str = "docs/x.md",
    format_id: str = "markdown",
) -> str:
    m = run(text, parsed(title=title, blocks=blocks), rel_path=rel_path, format_id=format_id)
    return m.title


def test_title_order_and_unusable_values__ING_170() -> None:
    first = "First line"
    blocks = (h1("Heading Two", 2), h1("Heading One"))
    # Each source in order wins over the later ones.
    assert title_of(first, title="Parser Title", blocks=blocks) == "Parser Title"
    assert title_of(first, title="  Spaced \n  Title\t") == "Spaced Title"
    assert title_of(first, blocks=blocks) == "Heading One"
    assert title_of("  The   first\tline  \nsecond line") == "The first line"
    assert title_of("", rel_path="docs/guide.final.md") == "guide.final"
    assert title_of("   \n\n  ", rel_path="a/b/notes.txt") == "notes"
    # Values that look like a file name or a tool string are not usable: the next source wins.
    unusable = (
        "Microsoft Word - x.docx",
        "microsoft excel - Book1",
        "x.pdf",
        "Quarterly Report v2.docx",
        "D:\\shared\\a\\report.doc",
        "slides.PPTX",
        "Untitled",
        "untitled document2",
        "",
        "   ",
        "---",
    )
    for value in unusable:
        assert title_of(first, title=value, blocks=blocks) == "Heading One", value
        assert title_of(first, title=value) == "First line", value
    # A value that merely contains such a word, or ends in a dot and a number, is usable.
    for value in (
        "Notes on Microsoft Word",
        "Version 1.5",
        "Untitled Goose Game",
        "Why x.pdf fails",
        # A code or configuration extension does not make a file name (U15-F7).
        "Learning Node.js",
        "Getting started with Next.js",
        "Intro to Vue.js",
        "Chart.js",
        "Why Go.rs",
        "Using config.yaml",
        "The settings.json file",
        "web.xml",
        "Build with main.py",
    ):
        assert title_of(first, title=value) == value, value
    # Every document-file extension still makes a value unusable, whatever its case.
    for value in ("notes.md", "a.TXT", "b.html", "c.epub", "d.csv", "scan.jpg", "old.xls"):
        assert title_of(first, title=value) == "First line", value
    # The first non-empty line counts up to 120 characters; a longer first line is skipped.
    assert title_of("a" * 120 + "\nnext") == "a" * 120
    assert title_of("a" * 121 + "\nnext", rel_path="docs/x.md") == "x"
    # A first line that is not usable (no letter or digit, or a file name) is skipped too.
    assert title_of("-----\ntext") == "x"
    assert title_of("report.docx\ntext") == "x"
    # Only a level-1 heading counts, and an empty one is passed over.
    assert title_of("", blocks=(h1("Two", 2),)) == "x"
    assert title_of("", blocks=(h1("  "), h1("Real"))) == "Real"
    # A front matter block is not the first line of the document.
    fm = "---\ntitle: Ignored\n---\n"
    block = Block(kind="paragraph", text=fm, native={"front_matter": True})
    assert title_of(fm + "Body first line\n", blocks=(block,)) == "Body first line"
    # Code and structured formats have no first-line title: the file name is.
    for fmt in ("code:python", "csv", "json", "yaml", "xml"):
        assert title_of("Some,header\n1,2\n", format_id=fmt, rel_path="d/data.csv") == "data", fmt
    # The title is never null.
    assert run("", rel_path="x").title == "x"
    assert run("", rel_path=".env").title == ".env"


def test_author_is_the_parsers_author_or_null__ING_170() -> None:
    assert run("", parsed(author="  Jane   Doe ")).author == "Jane Doe"
    assert run("", parsed(author="")).author is None
    assert run("", parsed(author="  ")).author is None
    assert run("", parsed(author=None)).author is None
    assert run("", parsed(author="Jane Doe", title="T")).title == "T"


# --- ING-172 -------------------------------------------------------------------------------------


def test_language_rule_thresholds__ING_172() -> None:
    assert len(ENGLISH) >= 300
    assert run(ENGLISH[:300], format_id="text").language == "en"
    assert run(ENGLISH[:200], format_id="text").language == "en"
    assert run(ENGLISH[:199], format_id="text").language is None
    assert run(ENGLISH[:150], format_id="text").language is None
    assert run(GERMAN, format_id="text").language == "de"
    # Characters of white space do not count toward the 200.
    assert run(ENGLISH[:150] + " " * 100, format_id="text").language is None
    # Code and structured data have no language, however much prose they hold.
    for fmt in ("code:python", "code:rust", "json", "yaml", "xml", "csv"):
        assert run(ENGLISH, format_id=fmt).language is None, fmt
    for fmt in ("markdown", "text", "html", "pdf", "docx", "eml", "ipynb"):
        assert run(ENGLISH, format_id=fmt).language == "en", fmt
    # Text with no language in it: a null language, whatever the model's best guess.
    assert run("1234 5678 " * 40, format_id="text").language is None
    # `ingest.language.detect` switches it off.
    off = run(ENGLISH, format_id="text", settings=settings(ingest__language__detect=False))
    assert off.language is None
    on = run(ENGLISH, format_id="text", settings=settings(ingest__language__detect=True))
    assert on.language == "en"


def test_language_reads_the_first_5000_characters_only__ING_172() -> None:
    german = (GERMAN * 40)[:5000]
    assert len(german) == 5000
    assert run(german + ENGLISH * 60, format_id="text").language == "de"
    assert run(ENGLISH[:300] + "x" * 10, format_id="text").language == "en"
    # The limit is exactly 5,000: text with no language in it fills the first 4,000 and the
    # German after it is read; with 5,000 neutral characters the German lies past the sample.
    neutral = "1234 5678 " * 600
    assert run(neutral[:4000] + GERMAN * 4, format_id="text").language == "de"
    assert run(neutral[:5000] + GERMAN * 4, format_id="text").language is None


def test_language_needs_probability_of_one_half__ING_172(monkeypatch: pytest.MonkeyPatch) -> None:
    class Fake:
        def __init__(self, probability: float, code: str = "fr") -> None:
            self.result = (code, probability)

        def classify(self, text: str) -> tuple[str, float]:
            return self.result

    original = metadata._IDENTIFIER
    with monkeypatch.context() as patch:
        for probability, code, expected in (
            (0.5, "fr", "fr"),
            (0.4999, "fr", None),
            (0.99, "zxx", None),  # not an ISO 639-1 code
            (0.99, "und", None),
        ):
            patch.setattr(metadata, "_identifier", lambda p=probability, c=code: Fake(p, c))
            assert run(ENGLISH, format_id="text").language == expected, (probability, code)
    assert metadata._IDENTIFIER is original


# --- ING-181, MST-202 ----------------------------------------------------------------------------

VERSION_RULE = {"regex": r"docs/v(?P<version>[0-9.]+)/", "key": "version", "value": r"\g<version>"}


def hints_of(m: metadata.Metadata) -> dict[str, tuple[str, str]]:
    return {k: (h.value, h.origin) for k, h in m.scope_hints.items()}


def test_scope_hint_sources_strongest_wins__ING_181__MST_202() -> None:
    rules = [
        VERSION_RULE,
        {"glob": "docs/*", "key": "project", "value": "FromPath"},
        {"regex": r"^docs/", "key": "product", "value": "P"},
    ]
    conf = settings(
        ingest__scope__path_rules=rules,
        ingest__scope__metadata_keys=["custom"],
        ingest__scope__use_git_tag=True,
    )
    props = {"version": "2.1", "project": "Atlas", "custom": 7, "items": [1], "owner": "x"}
    both = run("", parsed(properties=props), rel_path="docs/v3.0/guide.md", settings=conf)
    # A metadata key beats a path rule for the same key, and the origin says which.
    assert hints_of(both)["version"] == ("2.1", "metadata")
    assert hints_of(both)["project"] == ("Atlas", "metadata")
    assert hints_of(both)["custom"] == ("7", "metadata")  # named in `metadata_keys`
    assert hints_of(both)["product"] == ("P", "path")
    assert "items" not in both.scope_hints and "owner" not in both.scope_hints
    # Without the metadata key the path rule gives the value, with its capture.
    path = run("", parsed(properties={}), rel_path="docs/v3.0/guide.md", settings=conf)
    assert hints_of(path) == {
        "version": ("3.0", "path"),
        "project": ("FromPath", "path"),
        "product": ("P", "path"),
    }
    # The git source is M7's: no hint has the origin `vcs`, whatever `use_git_tag` says.
    for m in (both, path):
        assert {h.origin for h in m.scope_hints.values()} <= {"metadata", "path"}
    # The stored form of a hint is its value and origin.
    assert both.scope_hints["version"].as_json() == {"value": "2.1", "origin": "metadata"}
    # A regex rule is searched for in the path, not anchored to its start.
    inner = run("", rel_path="site/docs/v4.1/guide.md", settings=conf)
    assert hints_of(inner)["version"] == ("4.1", "path")
    # A path that no rule matches gives nothing.
    other = run("", parsed(properties={}), rel_path="notes/a.md", settings=conf)
    assert other.scope_hints == {}
    # Among path rules the first that gives the key wins; the glob is case-sensitive.
    first = settings(
        ingest__scope__path_rules=[
            {"glob": "DOCS/*", "key": "k", "value": "upper"},
            {"glob": "docs/*", "key": "k", "value": "first"},
            {"glob": "docs/*", "key": "k", "value": "second"},
        ]
    )
    assert hints_of(run("", rel_path="docs/a.md", settings=first)) == {"k": ("first", "path")}
    # A key named only by a scope key, with a blank or non-scalar value, gives no hint.
    blank = run("", parsed(properties={"version": "  ", "project": {"a": 1}, "product": True}))
    assert blank.scope_hints == {}
    # `conflicts.scope_keys` decides which property names count without `metadata_keys`.
    narrow = run("", parsed(properties={"version": "1", "project": "p"}), scope_keys=("project",))
    assert hints_of(narrow) == {"project": ("p", "metadata")}


def test_scope_rules_that_cannot_apply_are_counted_not_fatal__ING_181() -> None:
    rules = [
        {"regex": r"docs/v(?P<version>[0-9.]+)/", "key": "a", "value": r"\g<nope>"},  # IndexError
        {"regex": r"docs/", "key": "b", "value": "\\q"},  # re.error: bad escape
        {"regex": r"docs/", "key": "c"},  # no value
        {"regex": r"docs/", "value": "v"},  # no key
        {"regex": r"docs/", "key": "", "value": "v"},  # an empty key
        {"key": "d", "value": "v"},  # neither glob nor regex
        {"regex": 5, "key": "e", "value": "v"},
        "docs/**",
        {"regex": r"docs/v(?P<version>[0-9.]+)/", "key": "version", "value": r"\1"},
    ]
    m = run("", rel_path="docs/v1.2/a.md", settings=settings(ingest__scope__path_rules=rules))
    assert hints_of(m) == {"version": ("1.2", "path")}
    assert m.failures["scope_rule"] == 8


# --- the path-rule time budget (the owner's choice, 2026-12-19; U15-E1, U15-E2, U15-E5) ---------

# U15-E1's and U15-E2's probes: accepted by the registry's checks; 2.3 s and 5.7 s under `re`.
E1_RULE = r"(?:.*){1}(?:\w{62}|\w{61}|\w{60}|\w{59})!"
E2_RULE = "[^" + "".join(chr(0x10000 + 2 * i) for i in range(1000)) + "]*!"
# Accepted rules that are slow under the `regex` engine: about 1 s each over a run of `a`.
SLOW_RULES = (r"(.)*a{14}!", r"((.))*a{14}!", r"(.)+a{14}!", r"([^/])*a{14}!")
LONG_PATH = "docs/v1.2/" + "a" * 4086
_TIMEOUT_RE = re.compile(r"scope_rule_timeout=timed_out:(none|\d+(?:,\d+)*);not_run:(\d+)")


def timeout_warning(m: metadata.Metadata) -> tuple[list[int], int] | None:
    """The timed-out rule indexes and the not-run count of `m`'s budget warning, or None."""
    found = [w for w in m.warnings if w.startswith("scope_rule_timeout=")]
    if not found:
        return None
    assert len(found) == 1, m.warnings
    match = _TIMEOUT_RE.fullmatch(found[0])
    assert match, found[0]
    timed_out = [] if match[1] == "none" else [int(i) for i in match[1].split(",")]
    return timed_out, int(match[2])


@pytest.mark.parametrize(
    "budget_s",
    [0.5, pytest.param(None, marks=pytest.mark.slow, id="production-budget")],
)
def test_regex_path_rules_of_one_path_share_one_time_budget__ING_181__SEC_065(
    monkeypatch: pytest.MonkeyPatch, budget_s: float | None
) -> None:
    """All the regex path rules of one path share one time budget `[CAL]` (1 s): over a
    4,096-character path, U15-E1's and U15-E2's probes and 100 accepted slow rules (about 1 s
    each, 100 s together) finish within the budget plus a margin. The rule running when the
    budget runs out is stopped and counts as no match; the rules after it are not run. One
    warning names the
    timed-out rule by its index and counts the rules not run, and never holds the path text. A
    rule before the slow ones still gives its hint, and a glob rule after them still applies."""
    import time

    if budget_s is None:
        assert metadata.PATH_RULE_BUDGET_S == 1.0  # the production value, [CAL]
        budget_s = metadata.PATH_RULE_BUDGET_S
    else:
        monkeypatch.setattr(metadata, "PATH_RULE_BUDGET_S", budget_s)
    slow = [
        {"regex": SLOW_RULES[i % len(SLOW_RULES)], "key": "slow", "value": "x"} for i in range(100)
    ]
    rules = [
        VERSION_RULE,  # 0: honest, before the slow ones
        {"regex": E1_RULE, "key": "e1", "value": "x"},  # 1
        {"regex": E2_RULE, "key": "e2", "value": "x"},  # 2
        *slow,  # 3 to 102
        {"regex": r"^docs/", "key": "late", "value": "x"},  # 103: honest, after the budget
        {"glob": "docs/*", "key": "glob", "value": "g"},  # 104: a glob rule costs no budget
    ]
    conf = settings(ingest__scope__path_rules=rules)
    start = time.perf_counter()
    m = run("", rel_path=LONG_PATH, settings=conf)
    elapsed = time.perf_counter() - start
    # A generous margin for a loaded runner; without the budget the slow rules take 100 s.
    assert elapsed < budget_s + 2.0, elapsed
    assert hints_of(m) == {"version": ("1.2", "path"), "glob": ("g", "path")}
    warning = timeout_warning(m)
    assert warning is not None, m.warnings
    timed_out, not_run = warning
    # The budget runs out inside a slow rule (each takes about 1 s, rules 0 to 2 a few ms):
    # inside the first at 0.5 s; at 1 s inside the first or, when that one ends just in time,
    # the second. That rule is timed out and every regex rule after it is not run.
    assert len(timed_out) == 1 and 3 <= timed_out[0] <= 102, warning
    assert not_run == 103 - timed_out[0], warning
    assert m.failures["scope_rule_timeout"] == 1 + not_run
    assert "scope_rule" not in m.failures
    assert not any("docs" in w or "aaaa" in w for w in m.warnings), m.warnings


class _FakeEngine:
    """A clock and a regex engine whose time the test controls: compiling a pattern costs
    `compile_cost[pattern]` and searching costs `search_cost[pattern]` (default 0); a search
    whose cost is over its `timeout` advances the clock by the timeout and raises
    `TimeoutError`, as the `regex` library does. Every search's pattern and timeout is kept."""

    def __init__(self, compile_cost: dict[str, float], search_cost: dict[str, float]) -> None:
        self.now = 100.0
        self.compile_cost = compile_cost
        self.search_cost = search_cost
        self.searches: list[tuple[str, float | None]] = []

    def clock(self) -> float:
        return self.now

    def compiled(self, pattern: str) -> object:
        import regex

        self.now += self.compile_cost.get(pattern, 0.0)
        return regex.compile(pattern, regex.VERSION0)

    def search(self, compiled: object, rel_path: str, timeout: float | None) -> object:
        pattern = compiled.pattern  # type: ignore[attr-defined]
        self.searches.append((pattern, timeout))
        cost = self.search_cost.get(pattern, 0.0)
        if timeout is not None and cost > timeout:
            self.now += timeout
            raise TimeoutError("regex timed out")
        self.now += cost
        return compiled.search(rel_path)  # type: ignore[attr-defined]

    def install(self, patch: pytest.MonkeyPatch) -> None:
        patch.setattr(metadata, "_clock", self.clock)
        patch.setattr(metadata, "_compiled", self.compiled)
        patch.setattr(metadata, "_search", self.search)


def test_each_regex_rule_is_given_what_is_left_of_the_path_budget__ING_181__SEC_065(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Each regex rule's search is given what is left of the one budget of the path, after its
    compile: 1 s, then 0.75 s. A rule whose compile uses up the budget counts as timed out
    without a search; a rule reached with nothing left is not run, never searched with a
    timeout of 0 or less (the `regex` library reads a negative timeout as none). A rule that
    cannot apply, or whose glob does not match, uses no budget; a glob rule still applies."""
    engine = _FakeEngine(compile_cost={"x4": 0.5}, search_cost={"^docs/(?P<v>[a-z]+)": 0.25})
    engine.search_cost["x2"] = 0.25
    rules = [
        {"regex": "^docs/(?P<v>[a-z]+)", "key": "k0", "value": r"\g<v>"},  # 0: matches
        {"glob": "zzz/*", "regex": "never", "key": "k1", "value": "v"},  # 1: glob misses
        {"regex": "x2", "key": "k2", "value": "v"},  # 2: no match
        {"regex": "x3", "key": "k3"},  # 3: cannot apply (no value)
        {"regex": "x4", "key": "k4", "value": "v"},  # 4: its compile spends the rest
        {"regex": "docs", "key": "k5", "value": "v"},  # 5: not run
        {"glob": "docs/*", "key": "g", "value": "glob"},  # 6: applies
        {"regex": "docs", "key": "k7", "value": "v"},  # 7: not run
    ]
    with monkeypatch.context() as patch:
        patch.setattr(metadata, "PATH_RULE_BUDGET_S", 1.0)
        engine.install(patch)
        m = run("", rel_path="docs/note.md", settings=settings(ingest__scope__path_rules=rules))
    assert engine.searches == [("^docs/(?P<v>[a-z]+)", 1.0), ("x2", 0.75)]
    assert hints_of(m) == {"k0": ("note", "path"), "g": ("glob", "path")}
    assert m.warnings == ("scope_rule_timeout=timed_out:4;not_run:2",)
    assert m.failures == {"scope_rule": 1, "scope_rule_timeout": 3}
    # Restored: the real clock, compile and search again.
    assert metadata._clock is not engine.clock and metadata._search is not engine.search


def test_the_budget_is_per_path_and_a_timed_out_rule_is_no_match__ING_181__SEC_065(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The budget is per path, not per run: a second path gets the whole budget again after the
    first spent it. A search that runs out of time gives no hint, even for a rule that would
    match, and the warning names it; with nothing timed out and nothing skipped there is no
    warning and no count."""
    engine = _FakeEngine(compile_cost={}, search_cost={"docs": 5.0})
    rules = [
        {"glob": "docs/*", "regex": "docs", "key": "k0", "value": "v"},  # matches, too slowly
        {"regex": "note", "key": "k1", "value": "v"},
    ]
    conf = settings(ingest__scope__path_rules=rules)
    with monkeypatch.context() as patch:
        patch.setattr(metadata, "PATH_RULE_BUDGET_S", 1.0)
        engine.install(patch)
        first = run("", rel_path="docs/note.md", settings=conf)
        second = run("", rel_path="docs/other.md", settings=conf)
        quick = run("", rel_path="notes/note.md", settings=conf)  # the glob misses: no search
    assert engine.searches[:2] == [("docs", 1.0), ("docs", 1.0)]
    for m in (first, second):
        assert m.scope_hints == {}
        assert m.warnings == ("scope_rule_timeout=timed_out:0;not_run:1",)
        assert m.failures == {"scope_rule_timeout": 2}
    assert hints_of(quick) == {"k1": ("v", "path")}
    assert quick.warnings == () and quick.failures == {}


def _unique_rules(n: int) -> list[dict[str, str]]:
    """``n`` path rules of the same shape that no other test compiles (a comment makes each
    one unique) and that match every path of `_PATHS`, each giving its key the value `p`."""
    import uuid

    tag = uuid.uuid4().hex[:12]
    return [
        {"regex": f"^docs/(?P<v>[a-z]+)(?#{tag}{i:03d})", "key": f"k{i}", "value": r"\g<v>"}
        for i in range(n)
    ]


def _count_compiles(patch: pytest.MonkeyPatch) -> dict[str, int]:
    """Count the `regex` library's compiles by pattern, through ``patch``."""
    import regex

    counts: dict[str, int] = {}
    real = regex.compile

    def spy(pattern: str, *args: object, **kwargs: object) -> object:
        counts[pattern] = counts.get(pattern, 0) + 1
        return real(pattern, *args, **kwargs)  # type: ignore[arg-type]

    patch.setattr(metadata.regex, "compile", spy)
    return counts


_PATHS = [f"docs/p{i}/note.md" for i in range(50)]


def test_each_path_rule_regex_compiles_once_over_many_paths__ING_181__SEC_065(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A list of 33 regex rules, more than the 32 compiled regexes the step once kept, searched
    over 50 paths in list order, compiles each rule once (U15-G4): an LRU of 32 walked in the
    same order on every path evicted each rule just before it was needed, so every path
    recompiled every rule and spent its time budget compiling."""
    import regex

    rules = _unique_rules(33)
    conf = settings(ingest__scope__path_rules=rules)
    with monkeypatch.context() as patch:
        counts = _count_compiles(patch)
        results = [run("", rel_path=path, settings=conf) for path in _PATHS]
    assert {rule["regex"]: counts.get(rule["regex"], 0) for rule in rules} == {
        rule["regex"]: 1 for rule in rules
    }
    assert all(m.warnings == () and m.failures == {} for m in results)
    assert all(hints_of(m) == {r["key"]: ("p", "path") for r in rules} for m in results)
    assert metadata.regex.compile is regex.compile  # restored


def _kept_bytes() -> int:
    import sys

    return sum(sys.getsizeof(compiled) for compiled, _ in metadata._kept.entries.values())


def test_compiled_path_rules_kept_stay_within_their_byte_limit__ING_181__SEC_065(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The compiled regexes kept between paths hold at most `_KEPT_BYTES` (U15-G4, U15-G1): the
    rules of the current list that fit compile once over many paths, and the ones past the limit
    are compiled for each path, never by evicting a rule of the current list."""
    import sys

    import regex

    rules = _unique_rules(33)
    sizes = [sys.getsizeof(regex.compile(r["regex"], regex.VERSION0)) for r in rules]
    regex.purge()
    limit = sum(sizes[:10]) + min(sizes) // 2  # the first 10 fit, not 11
    conf = settings(ingest__scope__path_rules=rules)
    original = metadata._kept
    with monkeypatch.context() as patch:
        patch.setattr(metadata, "_KEPT_BYTES", limit)
        patch.setattr(metadata, "_kept", metadata._KeptRules())
        counts = _count_compiles(patch)
        results = [run("", rel_path=path, settings=conf) for path in _PATHS]
        kept = set(metadata._kept.entries)
        held = _kept_bytes()
    assert metadata._kept is original and metadata._KEPT_BYTES == 64 * 2**20  # restored
    assert held <= limit, (held, limit)
    assert kept == {rule["regex"] for rule in rules[:10]}
    assert [counts.get(rule["regex"], 0) for rule in rules] == [1] * 10 + [len(_PATHS)] * 23
    assert all(m.warnings == () and m.failures == {} for m in results)
    assert hints_of(results[0])["k32"] == ("p", "path")


def test_a_new_rule_list_replaces_the_compiled_rules_of_the_old__ING_181__SEC_065(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When the kept regexes fill their limit, the rules of a new list (another corpus's, or a
    changed setting) replace those of the old one, so the new list's rules compile once over
    many paths."""
    import sys

    import regex

    old, new = _unique_rules(5), _unique_rules(5)
    sizes = [sys.getsizeof(regex.compile(r["regex"], regex.VERSION0)) for r in old + new]
    regex.purge()
    limit = max(sum(sizes[:5]), sum(sizes[5:])) + min(sizes) // 2  # one list fits, not two
    original = metadata._kept
    with monkeypatch.context() as patch:
        patch.setattr(metadata, "_KEPT_BYTES", limit)
        patch.setattr(metadata, "_kept", metadata._KeptRules())
        counts = _count_compiles(patch)
        for path in _PATHS[:3]:
            run("", rel_path=path, settings=settings(ingest__scope__path_rules=old))
        assert set(metadata._kept.entries) == {rule["regex"] for rule in old}
        for path in _PATHS:
            run("", rel_path=path, settings=settings(ingest__scope__path_rules=new))
        kept = set(metadata._kept.entries)
        held = _kept_bytes()
    assert metadata._kept is original and metadata._KEPT_BYTES == 64 * 2**20  # restored
    assert kept == {rule["regex"] for rule in new}
    assert held <= limit
    assert [counts.get(rule["regex"], 0) for rule in old + new] == [1] * 10


def test_rule_lists_that_fit_together_are_both_kept__ING_181__SEC_065(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A regex of another list is dropped only to make room: two lists that fit together within
    `_KEPT_BYTES` both stay kept, so a worker that turns from one corpus to another and back
    compiles nothing again."""
    import sys

    import regex

    first, second = _unique_rules(5), _unique_rules(5)
    sizes = [sys.getsizeof(regex.compile(r["regex"], regex.VERSION0)) for r in first + second]
    regex.purge()
    original = metadata._kept
    with monkeypatch.context() as patch:
        patch.setattr(metadata, "_KEPT_BYTES", sum(sizes) + min(sizes) // 2)
        patch.setattr(metadata, "_kept", metadata._KeptRules())
        counts = _count_compiles(patch)
        for rules in (first, second, first, second):
            for path in _PATHS[:3]:
                run("", rel_path=path, settings=settings(ingest__scope__path_rules=rules))
        kept = set(metadata._kept.entries)
    assert metadata._kept is original and metadata._KEPT_BYTES == 64 * 2**20  # restored
    assert kept == {rule["regex"] for rule in first + second}
    assert [counts.get(rule["regex"], 0) for rule in first + second] == [1] * 10


def test_matching_leaves_the_regex_library_cache_alone__ING_181__SEC_065() -> None:
    """The metadata step compiles a path rule outside the `regex` library's own cache of 500
    compiled regexes, so that only the step's byte-limited store keeps one (U15-G2)."""
    import regex
    import regex._main as regex_main

    (rule,) = _unique_rules(1)
    m = run("", rel_path="docs/v/note.md", settings=settings(ingest__scope__path_rules=[rule]))
    assert hints_of(m) == {"k0": ("v", "path")}
    assert not any(rule["regex"] in key for key in list(regex_main._cache)), "in regex's cache"
    regex.compile(rule["regex"], regex.VERSION0)  # the probe sees a cached compile
    assert any(rule["regex"] in key for key in list(regex_main._cache))
    regex.purge()


# --- ING-183 -------------------------------------------------------------------------------------


def test_tags_normalized_capped_and_merged__ING_183() -> None:
    rules = [
        {"glob": "docs/*", "tags": ["Delta", "  ", "BETA"]},
        {"glob": "other/*", "tags": ["nope"]},
        {"glob": "docs/*.md", "tags": "single"},
    ]
    props = {"tags": ["Epsilon", "alpha", 5], "keywords": "zeta, ETA;theta"}
    m = run(
        "",
        parsed(properties=props),
        call_tags=("  Alpha ", "BETA"),
        root_tags=("beta", "Gamma"),
        settings=settings(ingest__tags__path_rules=rules),
    )
    # Call, root, path rules, front matter, in that order, each tag once.
    assert m.tags == (
        "alpha",
        "beta",
        "gamma",
        "delta",
        "single",
        "epsilon",
        "zeta",
        "eta",
        "theta",
    )
    # 64 characters at most, after trimming.
    long = run("", call_tags=("A" * 70, "b " * 40))
    assert long.tags[0] == "a" * 64
    assert all(len(t) <= 64 for t in long.tags)
    # 50 per document over the merged list, call and root first (U15-F6; a source is a
    # document, spec 01).
    many = tuple(f"t{n:02d}" for n in range(60))
    capped = run("", call_tags=many, root_tags=tuple(f"r{n:02d}" for n in range(60)))
    assert capped.tags == many[:50]
    thirty = tuple(f"t{n:02d}" for n in range(30))
    mixed = run(
        "",
        parsed(properties={"tags": [f"f{n:02d}" for n in range(60)]}),
        call_tags=thirty,
        settings=settings(ingest__tags__path_rules=[{"glob": "*", "tags": ["rule"]}]),
    )
    assert mixed.tags == (*thirty, "rule", *(f"f{n:02d}" for n in range(19)))
    fm = run("", parsed(properties={"tags": [f"f{n:02d}" for n in range(60)]}))
    assert len(fm.tags) == 50
    # Duplicates across sources count once toward the 50.
    dup = run("", call_tags=thirty, root_tags=thirty + tuple(f"r{n:02d}" for n in range(30)))
    assert dup.tags == thirty + tuple(f"r{n:02d}" for n in range(20))
    # Duplicates and empty values collapse; nothing gives no tags.
    assert run("").tags == ()
    assert run("", call_tags=("", "  ", "a", "A")).tags == ("a",)
    # A path rule with no glob or tags cannot apply and is counted.
    bad = run("", settings=settings(ingest__tags__path_rules=[{"tags": ["x"]}, {"glob": "d"}, 5]))
    assert bad.tags == () and bad.failures["tag_rule"] == 3


def test_manual_tags_kept_apart_from_recomputed_ones__ING_183() -> None:
    """Manual tags (the call's) persist across versions; rule and metadata tags are
    recomputed per version (ING-183). `Metadata.manual_tags` holds the manual ones as they
    stand in `tags`, so the step that stores them can keep them for the next version and pass
    them back as call tags, while the recomputed ones follow the new version (U15-F6). Root
    tags are read from the root each time and are not manual (spec review F15)."""
    rules = settings(ingest__tags__path_rules=[{"glob": "drafts/*", "tags": ["draft"]}])
    first = run(
        "",
        parsed(properties={"keywords": "budget"}),
        rel_path="drafts/plan.md",
        call_tags=("Q3", "budget"),
        root_tags=("team",),
        settings=rules,
    )
    assert first.tags == ("q3", "budget", "team", "draft")
    assert first.manual_tags == ("q3", "budget")
    # A later sync has no call tags: the source's manual tags are passed back, the file has
    # moved out of `drafts/` and lost its keyword, so the rule and metadata tags are gone.
    later = run(
        "",
        parsed(properties={"keywords": "final"}),
        rel_path="done/plan.md",
        call_tags=first.manual_tags,
        root_tags=("team",),
        settings=rules,
    )
    assert later.tags == ("q3", "budget", "team", "final")
    assert later.manual_tags == first.manual_tags
    # Manual tags are cut by the same 50 as the merged list: never more than `tags` holds.
    many = run("", call_tags=tuple(f"t{n:02d}" for n in range(60)))
    assert many.manual_tags == many.tags and len(many.tags) == 50
    # No manual tag: none kept, the recomputed ones still given.
    assert run("", parsed(properties={"tags": "x"})).manual_tags == ()


def test_root_tags_are_not_kept_as_manual_tags__ING_183() -> None:
    """Root tags are read from the root at each version and are not stored as manual tags, so
    a tag removed from the root's `tags` leaves the source at its next version; an `ingest`
    call's tags replace the stored manual tags (spec review F15, the coordinator's reading). A
    tag that is both the call's and the root's is the call's, and stays manual."""
    first = run("", call_tags=("Q3",), root_tags=("Team", "q3"))
    assert first.tags == ("q3", "team")
    assert first.manual_tags == ("q3",)
    # The root drops `team`: the next sync passes back the stored manual tags only.
    later = run("", call_tags=first.manual_tags, root_tags=())
    assert later.tags == ("q3",) and later.manual_tags == ("q3",)
    # A root tag never becomes manual, whatever the order of call and root.
    only_root = run("", root_tags=("team", "ops"))
    assert only_root.tags == ("team", "ops") and only_root.manual_tags == ()
    # A new `ingest` call with tags: they replace the stored manual tags (the caller passes
    # them as `call_tags` instead of the stored ones), and the root's still apply.
    recalled = run("", call_tags=("Q4",), root_tags=("team",))
    assert recalled.tags == ("q4", "team") and recalled.manual_tags == ("q4",)
    # Under the cap of 50, root tags fill the places after the call's but are not manual.
    capped = run(
        "",
        call_tags=tuple(f"c{n:02d}" for n in range(30)),
        root_tags=tuple(f"r{n:02d}" for n in range(30)),
    )
    assert len(capped.tags) == 50
    assert capped.manual_tags == tuple(f"c{n:02d}" for n in range(30))


# --- DAT-031: the third-party wrappers ----------------------------------------------------------


def test_dateparser_and_langid_errors_leave_null__DAT_031(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # dateparser: a date that leaves the range of `datetime` raises `OverflowError`.
    overflow = "0001-01-01T00:00:00+05:00"
    result = parsed(
        date_candidates=(
            RawDate("embedded_created", overflow, "a"),
            RawDate("frontmatter", "2021-03-12", "b"),
        )
    )
    m = run("Last updated: " + overflow + " and 2020-02-03", result)
    assert [c.found_in for c in m.date_candidates if c.kind != "body_mention"] == ["b"]
    assert m.failures["dateparser"] >= 2  # the parser's date and the body mention
    assert [c.raw_text for c in by_kind(m, "body_mention")] == ["2020-02-03"]
    # A language it does not know raises `ValueError`.
    unknown = metadata._Dates(["xx"], base=INGESTED)
    assert unknown.parse("2021-03-12") is None and unknown.failures == 1
    # `for_language` reads English when dateparser does not know the document's language.
    fallback = metadata._Dates.for_language("xx", base=INGESTED)
    assert fallback.parse("2021-03-12") is not None and fallback.failures == 0
    assert metadata._Dates.for_language("de", base=INGESTED).parse("12. März 2021") is not None
    # A parser's date text that is no date is not an error: no candidate, counted apart.
    junk = run("", parsed(date_candidates=(RawDate("frontmatter", "soon", "date"),)))
    assert junk.date_candidates == () and dict(junk.failures) == {"date_unparsed": 1}
    # An unlisted exception is not swallowed.
    from dateparser.date import DateDataParser

    def boom(self: object, raw: str) -> None:
        raise RuntimeError("defect")

    with monkeypatch.context() as patch:
        patch.setattr(DateDataParser, "get_date_data", boom)
        with pytest.raises(RuntimeError):
            run("", parsed(date_candidates=(RawDate("frontmatter", "2021-03-12", "d"),)))

    # py3langid: a model file that is missing, truncated or corrupt.
    from py3langid import langid

    good = (Path(langid.MODEL_DIR) / "data" / "model.npz.xz").read_bytes()
    bad = tmp_path / "bad"
    bad.mkdir()
    (bad / "garbage.xz").write_bytes(b"not an xz file")
    (bad / "truncated.xz").write_bytes(good[: len(good) // 2])
    (bad / "notzip.xz").write_bytes(lzma.compress(b"plain bytes, no archive"))
    (bad / "badzip.xz").write_bytes(lzma.compress(b"PK\x03\x04 not really an archive"))
    np.savez(bad / "partial.npz", ptc=np.zeros(3))
    (bad / "partial.xz").write_bytes(lzma.compress((bad / "partial.npz").read_bytes()))
    models = {
        "missing": bad / "absent.xz",
        "garbage": bad / "garbage.xz",
        "truncated": bad / "truncated.xz",
        "notzip": bad / "notzip.xz",
        "badzip": bad / "badzip.xz",
        "partial": bad / "partial.xz",
        "directory": bad,
    }
    original = metadata._IDENTIFIER
    for name, path in models.items():
        with monkeypatch.context() as patch:
            patch.setattr(metadata, "_IDENTIFIER", None)
            patch.setattr(langid, "MODEL_FILE", path)
            m = run(ENGLISH, format_id="text")
            assert m.language is None, name
            assert m.failures["langid"] == 1, name
            assert metadata._IDENTIFIER is None, name  # a failed load is not cached
    assert metadata._IDENTIFIER is original
    # A good model file gives the language; the cache it fills is restored at the end.
    with monkeypatch.context() as patch:
        patch.setattr(metadata, "_IDENTIFIER", original)
        assert run(ENGLISH, format_id="text").language == "en"

    # An unlisted exception is not swallowed.
    class Broken:
        def classify(self, text: str) -> tuple[str, float]:
            raise RuntimeError("defect")

    with monkeypatch.context() as patch:
        patch.setattr(metadata, "_identifier", lambda: Broken())
        with pytest.raises(RuntimeError):
            run(ENGLISH, format_id="text")
    assert metadata._IDENTIFIER is original


def test_scope_rule_errors_outside_the_listed_ones_propagate__ING_181(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A path rule's errors are counted only when they are the listed ones (`regex.error`,
    `IndexError` from the template, `RecursionError` from a deep compile, `TimeoutError` from
    the budget); any other error of the search propagates."""

    def boom(*args: object, **kwargs: object) -> None:
        raise RuntimeError("defect")

    conf = settings(ingest__scope__path_rules=[VERSION_RULE])
    search = metadata._search
    with monkeypatch.context() as patch:
        patch.setattr(metadata, "_search", boom)
        with pytest.raises(RuntimeError):
            run("", rel_path="docs/v1/a.md", settings=conf)
    assert metadata._search is search
    assert hints_of(run("", rel_path="docs/v1/a.md", settings=conf)) == {"version": ("1", "path")}


def test_a_rule_whose_compile_recurses_too_deep_is_counted__ING_181(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A regex path rule whose compile raises `RecursionError` (a nesting the registry would
    refuse, or a matching stack deeper than the validating one: U15-J2) counts as `scope_rule`
    like a regex the library refuses; the document goes on and the other rules apply."""
    import uuid

    real = metadata._compiled
    nested = f"(?#{uuid.uuid4().hex})x(y)"  # unique: never kept by an earlier test

    def deep(pattern: str) -> object:
        if pattern == nested:
            raise RecursionError("maximum recursion depth exceeded")
        return real(pattern)

    rules = [{"regex": nested, "key": "k", "value": "v"}, VERSION_RULE]
    with monkeypatch.context() as patch:
        patch.setattr(metadata, "_compiled", deep)
        m = run("", rel_path="docs/v1/a.md", settings=settings(ingest__scope__path_rules=rules))
    assert m.failures == {"scope_rule": 1}
    assert hints_of(m) == {"version": ("1", "path")}
    assert metadata._compiled is real  # restored


def test_metadata_is_a_pure_function_of_its_inputs__ING_181() -> None:
    result = parsed(
        title="T",
        properties={"version": "1", "tags": ["a"]},
        date_candidates=(RawDate("frontmatter", "2021-03-12", "date"),),
    )
    text = ENGLISH + " Last updated: 2020-01-02"
    a = run(text, result, format_id="text")
    b = run(text, result, format_id="text")
    assert a == b
    assert a.properties == {"version": "1", "tags": ["a"]}
    assert isinstance(a.scope_hints, Mapping)
