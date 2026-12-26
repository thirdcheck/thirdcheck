"""Shared temporal, business-day, and interval helpers."""

from __future__ import annotations

from bisect import bisect_right
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


class EvidenceIssue(ValueError):
    """A record cannot support a reliable analytical disposition."""


def text_field(row: dict, key: str) -> str:
    value = row.get(key)
    if not isinstance(value, str) or not value.strip():
        raise EvidenceIssue(f"Missing or invalid {key}")
    return value


def instant(value: object) -> datetime:
    if not isinstance(value, str):
        raise EvidenceIssue("Timestamp must be an ISO 8601 string with a UTC offset")
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise EvidenceIssue("Invalid ISO 8601 timestamp") from exc
    if result.tzinfo is None or result.utcoffset() is None:
        raise EvidenceIssue("Naive timestamp: UTC offset required")
    return result.astimezone(timezone.utc)


def local_day(value: object, timezone_name: object = None) -> date:
    """The calendar date where the event happened, for deciding if it is in the audit period.

    Uses the recipient's timezone when the record has a valid one, and otherwise the
    UTC offset written in the timestamp. Only a timestamp given in UTC uses the UTC date.
    """
    moment = instant(value)
    try:
        return moment.astimezone(zone(timezone_name)).date()
    except EvidenceIssue:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).date()


def iso_date(value: object, field_name: str = "date") -> date:
    if not isinstance(value, str) or len(value.strip()) != 10:
        raise EvidenceIssue(f"Invalid {field_name}: expected YYYY-MM-DD")
    try:
        return date.fromisoformat(value.strip())
    except ValueError as exc:
        raise EvidenceIssue(f"Invalid {field_name}: expected YYYY-MM-DD") from exc


def zone(value: object) -> ZoneInfo:
    if not isinstance(value, str) or not value.strip():
        raise EvidenceIssue("Missing or invalid IANA timezone")
    try:
        return ZoneInfo(value.strip())
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise EvidenceIssue("Unknown IANA timezone") from exc


def interval(row: dict) -> tuple[datetime, datetime | None]:
    start = instant(row.get("valid_from"))
    end = instant(row["valid_to"]) if row.get("valid_to") is not None else None
    if end is not None and end <= start:
        raise EvidenceIssue("Invalid interval: valid_to must follow valid_from")
    return start, end


def business_days_between(
    start_dt: datetime,
    end_dt: datetime,
    tz_name: str,
    calendar_rows: list[dict],
) -> int:
    """Count business days strictly after receipt date up to and including applied date."""
    if end_dt < start_dt:
        raise EvidenceIssue("Applied timestamp precedes receipt timestamp")
    tz = zone(tz_name)
    start_day = start_dt.astimezone(tz).date()
    end_day = end_dt.astimezone(tz).date()
    if end_day <= start_day:
        return 0
    by_day: dict[date, bool] = {}
    for row in calendar_rows:
        day = iso_date(row.get("date"), "calendar date")
        flag = row.get("is_business_day")
        if type(flag) is not bool:
            raise EvidenceIssue("Calendar is_business_day must be a JSON boolean")
        text_field(row, "evidence_ref")
        by_day[day] = flag
    count = 0
    cursor = start_day + timedelta(days=1)
    while cursor <= end_day:
        if cursor not in by_day:
            raise EvidenceIssue(f"Calendar gap on {cursor.isoformat()}")
        if by_day[cursor]:
            count += 1
        cursor += timedelta(days=1)
    return count


def index_intervals(
    records: list[dict],
) -> tuple[list[datetime], list[tuple[datetime, datetime | None, dict]]]:
    """Pre-sort intervals by valid_from for bisect-based lookup."""
    parsed = []
    for row in records:
        start, end = interval(row)
        parsed.append((start, end, row))
    parsed.sort(key=lambda item: item[0])
    starts = [item[0] for item in parsed]
    return starts, parsed


def intervals_starting_before_or_at(
    starts: list[datetime],
    parsed: list[tuple[datetime, datetime | None, dict]],
    at: datetime,
) -> list[dict]:
    """Return records whose valid_from <= at and (valid_to is None or at < valid_to)."""
    cutoff = bisect_right(starts, at)
    return [
        row
        for start, end, row in parsed[:cutoff]
        if start <= at and (end is None or at < end)
    ]
