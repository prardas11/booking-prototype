"""Value objects describing booking input, updates and search filters."""

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class BookingInput:
    resource_id: int
    booking_date: date
    start_time: str
    end_time: str
    reason: str
    booked_for_user_id: int | None = None


@dataclass(frozen=True)
class BookingUpdate:
    """Fields left as None are unchanged."""

    resource_id: int | None = None
    booking_date: date | None = None
    start_time: str | None = None
    end_time: str | None = None
    reason: str | None = None
    status: str | None = None


@dataclass(frozen=True)
class BookingFilters:
    start_date: date | None = None
    end_date: date | None = None
    resource_id: int | None = None
    status: str | None = None
    department: str | None = None
    course: str | None = None
    booking_id: int | None = None
    limit: int | None = None
