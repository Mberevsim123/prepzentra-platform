"""How money and time are shown to people, in one place: naira with the ₦ sign and two decimals, and Nigeria time
(West Africa Time, UTC+1, no daylight saving) on a 12-hour clock. Storage and APIs stay in UTC and integer kobo."""

from __future__ import annotations

import secrets
from datetime import UTC, datetime, timedelta, timezone

WAT = timezone(timedelta(hours=1), "WAT")  # Africa/Lagos has had no DST since 1919: a fixed offset is exact


def naira(kobo: int) -> str:
    """₦17,000.00"""
    sign = "-" if kobo < 0 else ""
    return f"{sign}₦{abs(kobo) / 100:,.2f}"


def to_wat(value: datetime | str) -> datetime:
    dt = datetime.fromisoformat(value) if isinstance(value, str) else value
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)  # stored values are UTC
    return dt.astimezone(WAT)


def wat_datetime(value: datetime | str) -> str:
    """10 Dec 2026, 5:29 PM WAT"""
    dt = to_wat(value)
    return f"{dt.day} {dt:%b %Y}, {dt.hour % 12 or 12}:{dt:%M} {'AM' if dt.hour < 12 else 'PM'} WAT"


def wat_date(value: datetime | str) -> str:
    """10 Dec 2026"""
    dt = to_wat(value)
    return f"{dt.day} {dt:%b %Y}"


def digits(n: int) -> str:
    """n random digits, never starting with 0 (so the number keeps its length wherever it is copied)."""
    return str(secrets.randbelow(9) + 1) + "".join(str(secrets.randbelow(10)) for _ in range(n - 1))
