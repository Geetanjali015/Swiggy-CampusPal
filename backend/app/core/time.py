"""All timestamps are stored as naive UTC datetimes (portable across SQLite/Postgres)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated

from pydantic import BeforeValidator, PlainSerializer


def utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def to_naive_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is not None:
        return value.astimezone(UTC).replace(tzinfo=None)
    return value


def _serialize(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    return dt.replace(tzinfo=None).isoformat(timespec="seconds") + "Z"


UTCDateTime = Annotated[
    datetime,
    BeforeValidator(lambda v: to_naive_utc(v) if isinstance(v, datetime) else v),
    PlainSerializer(_serialize, return_type=str | None),
]
