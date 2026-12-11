"""RFC 5545 recurrence support.

A series master stores an RRULE and is expanded in its own IANA time zone, so a
"09:00 every Monday" meeting stays at 09:00 local time across DST changes.
All-day series are expanded as floating UTC-midnight dates.

Occurrences are identified by their original start instant (UTC), encoded as a
compact key like ``20270115T090000Z`` (the iCalendar RECURRENCE-ID form).
"""
from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from dateutil.rrule import rrule, rrulestr
from fastapi import status

from app.core.errors import AppError

ALLOWED_PARTS = {"FREQ", "INTERVAL", "COUNT", "UNTIL", "BYDAY", "BYMONTHDAY", "BYMONTH", "BYSETPOS", "WKST"}
ALLOWED_FREQ = {"DAILY", "WEEKLY", "MONTHLY", "YEARLY"}
MAX_COUNT = 1000
MAX_INTERVAL = 1000
# Upper bound on occurrences produced/scanned for one series in one operation.
SCAN_CAP = 5000

_WEEKDAY = r"(?:[+-]?\d{1,2})?(?:MO|TU|WE|TH|FR|SA|SU)"
_PATTERNS = {
    "INTERVAL": re.compile(r"^\d{1,4}$"),
    "COUNT": re.compile(r"^\d{1,4}$"),
    "BYDAY": re.compile(rf"^{_WEEKDAY}(?:,{_WEEKDAY})*$"),
    "BYMONTHDAY": re.compile(r"^-?\d{1,2}(?:,-?\d{1,2})*$"),
    "BYMONTH": re.compile(r"^\d{1,2}(?:,\d{1,2})*$"),
    "BYSETPOS": re.compile(r"^-?\d{1,3}(?:,-?\d{1,3})*$"),
    "WKST": re.compile(r"^(MO|TU|WE|TH|FR|SA|SU)$"),
    "UNTIL": re.compile(r"^\d{8}(T\d{6}Z?)?$"),
}


class RecurrenceError(AppError):
    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    code = "invalid_recurrence"


# ---------------------------------------------------------------------------
# Occurrence keys
# ---------------------------------------------------------------------------
def occurrence_key(start: datetime) -> str:
    return start.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")


def parse_occurrence_key(key: str) -> datetime:
    try:
        return datetime.strptime(key, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
    except ValueError:
        raise RecurrenceError("Invalid occurrence id", code="invalid_occurrence") from None


def occurrence_id(series_id, start: datetime) -> str:
    return f"{series_id}:{occurrence_key(start)}"


# ---------------------------------------------------------------------------
# Parsing / validation
# ---------------------------------------------------------------------------
def _parse_parts(raw: str) -> dict[str, str]:
    text = raw.strip()
    if text.upper().startswith("RRULE:"):
        text = text[6:]
    parts: dict[str, str] = {}
    for chunk in filter(None, text.upper().split(";")):
        if "=" not in chunk:
            raise RecurrenceError(f"Malformed recurrence part: {chunk}")
        key, value = chunk.split("=", 1)
        if key not in ALLOWED_PARTS:
            raise RecurrenceError(f"Unsupported recurrence part: {key}")
        if key in parts:
            raise RecurrenceError(f"Duplicate recurrence part: {key}")
        if key != "FREQ" and not _PATTERNS[key].match(value):
            raise RecurrenceError(f"Invalid value for {key}: {value}")
        parts[key] = value
    return parts


def _until_to_utc(value: str, tz_name: str, all_day: bool) -> datetime:
    """UNTIL may be a date, floating local time or UTC; normalize to a UTC instant."""
    if len(value) == 8:  # date only: inclusive through the end of that day
        d = datetime.strptime(value, "%Y%m%d").date()
        local = datetime.combine(d, time(23, 59, 59))
        tz = UTC if all_day else ZoneInfo(tz_name)
        return local.replace(tzinfo=tz).astimezone(UTC)
    if value.endswith("Z"):
        return datetime.strptime(value, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
    local = datetime.strptime(value, "%Y%m%dT%H%M%S")
    return local.replace(tzinfo=UTC if all_day else ZoneInfo(tz_name)).astimezone(UTC)


def normalize_rrule(raw: str, tz_name: str, all_day: bool) -> str:
    """Validate an RRULE and return it in canonical form (UNTIL always in UTC)."""
    parts = _parse_parts(raw)
    freq = parts.get("FREQ")
    if freq not in ALLOWED_FREQ:
        raise RecurrenceError("FREQ must be one of DAILY, WEEKLY, MONTHLY or YEARLY")
    if "COUNT" in parts and "UNTIL" in parts:
        raise RecurrenceError("Use either COUNT or UNTIL, not both")
    if "COUNT" in parts and not 1 <= int(parts["COUNT"]) <= MAX_COUNT:
        raise RecurrenceError(f"COUNT must be between 1 and {MAX_COUNT}")
    if "INTERVAL" in parts and not 1 <= int(parts["INTERVAL"]) <= MAX_INTERVAL:
        raise RecurrenceError(f"INTERVAL must be between 1 and {MAX_INTERVAL}")
    if "UNTIL" in parts:
        parts["UNTIL"] = _until_to_utc(parts["UNTIL"], tz_name, all_day).strftime("%Y%m%dT%H%M%SZ")
    order = ["FREQ", "INTERVAL", "BYDAY", "BYMONTHDAY", "BYMONTH", "BYSETPOS", "WKST", "COUNT", "UNTIL"]
    if parts.get("INTERVAL") == "1":
        del parts["INTERVAL"]
    return ";".join(f"{k}={parts[k]}" for k in order if k in parts)


def rrule_parts(rule_text: str) -> dict[str, str]:
    return _parse_parts(rule_text)


def with_parts(rule_text: str, **changes: str | None) -> str:
    parts = _parse_parts(rule_text)
    for k, v in changes.items():
        if v is None:
            parts.pop(k, None)
        else:
            parts[k] = v
    order = ["FREQ", "INTERVAL", "BYDAY", "BYMONTHDAY", "BYMONTH", "BYSETPOS", "WKST", "COUNT", "UNTIL"]
    return ";".join(f"{k}={parts[k]}" for k in order if k in parts)


# ---------------------------------------------------------------------------
# Expansion
# ---------------------------------------------------------------------------
class SeriesLike:
    """Duck type: anything with these attributes (an Event row or a candidate)."""

    rrule: str | None
    start_at: datetime
    end_at: datetime
    all_day: bool
    timezone: str
    exdates: list[datetime]


def _dtstart(series: SeriesLike) -> datetime:
    if series.all_day:
        return series.start_at.astimezone(UTC)
    return series.start_at.astimezone(ZoneInfo(series.timezone))


def build_rule(series: SeriesLike) -> rrule:
    try:
        rule = rrulestr(series.rrule, dtstart=_dtstart(series))
    except (ValueError, TypeError) as e:
        raise RecurrenceError(f"Invalid recurrence rule: {e}") from None
    return rule  # type: ignore[return-value]


def iter_starts(series: SeriesLike, after: datetime | None = None, inc: bool = True) -> Iterator[datetime]:
    """Occurrence start instants (UTC) in order, optionally from `after`. Ignores EXDATEs."""
    rule = build_rule(series)
    source: Iterable[datetime] = rule if after is None else rule.xafter(after, inc=inc)
    for n, start in enumerate(source):
        if n >= SCAN_CAP:
            return
        yield start.astimezone(UTC)


def _exdate_set(series: SeriesLike) -> set[datetime]:
    return {d.astimezone(UTC) for d in (series.exdates or [])}


def occurrences_between(
    series: SeriesLike,
    range_start: datetime,
    range_end: datetime,
    *,
    skip: set[datetime] | None = None,
    limit: int = 2000,
) -> list[datetime]:
    """Starts (UTC) of occurrences intersecting [range_start, range_end)."""
    duration = series.end_at - series.start_at
    excluded = _exdate_set(series) | (skip or set())
    out: list[datetime] = []
    for start in iter_starts(series, after=range_start - duration - timedelta(seconds=1), inc=True):
        if start >= range_end or len(out) >= limit:
            break
        end = start + duration
        overlaps = end > range_start if duration else start >= range_start
        if overlaps and start not in excluded:
            out.append(start)
    return out


def first_start(series: SeriesLike) -> datetime | None:
    excluded = _exdate_set(series)
    for start in iter_starts(series):
        if start not in excluded:
            return start
    return None


def is_occurrence(series: SeriesLike, start: datetime) -> bool:
    """True if `start` is generated by the rule (EXDATEs are not considered)."""
    start = start.astimezone(UTC)
    for s in iter_starts(series, after=start - timedelta(seconds=1), inc=True):
        return s == start
    return False


def count_before(series: SeriesLike, start: datetime) -> int:
    """Number of rule instances strictly before `start` (as counted by COUNT)."""
    n = 0
    for s in iter_starts(series):
        if s >= start:
            break
        n += 1
    return n


def series_until(series: SeriesLike) -> datetime | None:
    """End of the final occurrence, or None if the series is unbounded (or too long to bound)."""
    parts = _parse_parts(series.rrule or "")
    if "COUNT" not in parts and "UNTIL" not in parts:
        return None
    last = None
    for n, s in enumerate(iter_starts(series)):
        last = s
        if n + 1 >= SCAN_CAP:
            return None
    if last is None:
        return series.start_at
    return last + (series.end_at - series.start_at)


def effective_instant(series: SeriesLike, occurrence_start: datetime) -> datetime:
    """Real instant an occurrence starts (all-day occurrences begin at local midnight)."""
    if series.all_day:
        d: date = occurrence_start.astimezone(UTC).date()
        return datetime.combine(d, time.min, tzinfo=ZoneInfo(series.timezone)).astimezone(UTC)
    return occurrence_start


def next_occurrence(series: SeriesLike, after: datetime, skip: set[datetime] | None = None) -> datetime | None:
    """First occurrence (by its floating/stored start) whose real start is strictly after `after`."""
    excluded = _exdate_set(series) | (skip or set())
    # Floating all-day starts can be up to a day earlier than their real start.
    for start in iter_starts(series, after=after - timedelta(days=1, hours=14), inc=True):
        if start in excluded:
            continue
        if effective_instant(series, start) > after:
            return start
    return None


def until_before(start: datetime) -> str:
    """UNTIL value that ends a series just before `start`."""
    return (start.astimezone(UTC) - timedelta(seconds=1)).strftime("%Y%m%dT%H%M%SZ")
