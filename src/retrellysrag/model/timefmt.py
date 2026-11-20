"""UTC timestamp text form: ``YYYY-MM-DDTHH:MM:SS.sssZ`` (DAT-004, spec 10 section 3.2)."""

from __future__ import annotations

import re
from datetime import UTC, datetime

__all__ = ["parse_utc_text", "to_utc_text", "utc_now"]

_FORM = re.compile(r"(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d):(\d\d)\.(\d{3})Z")


def to_utc_text(dt: datetime) -> str:
    """Format an aware datetime as UTC text, truncated to milliseconds."""
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError("a timezone-aware datetime is required")
    u = dt.astimezone(UTC)
    return (
        f"{u.year:04d}-{u.month:02d}-{u.day:02d}T"
        f"{u.hour:02d}:{u.minute:02d}:{u.second:02d}.{u.microsecond // 1000:03d}Z"
    )


def parse_utc_text(text: str) -> datetime:
    """Parse the exact text form into an aware UTC datetime; raise ValueError otherwise."""
    m = _FORM.fullmatch(text)
    if m is None:
        raise ValueError("not a UTC timestamp of the form YYYY-MM-DDTHH:MM:SS.sssZ")
    year, month, day, hour, minute, second, milli = (int(g) for g in m.groups())
    return datetime(year, month, day, hour, minute, second, milli * 1000, tzinfo=UTC)


def utc_now() -> str:
    """The current time as UTC text."""
    return to_utc_text(datetime.now(UTC))
