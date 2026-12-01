"""Presentation-facing orchestration for booking workflows."""

from contextlib import contextmanager
from datetime import date
from pathlib import Path
from typing import Any, Iterator

from booking_app import config
from booking_app.db import get_connection
from booking_app.models import (
    Booking,
    BookingFilters,
    BookingInput,
    BookingUpdate,
    Resource,
    User,
)
from booking_app.services import (
    booking_service,
    reference_service,
    search_service,
)
from booking_app.validation import (
    free_end_times as _free_end_times,
    free_start_times as _free_start_times,
    format_minutes as _format_minutes,
    latest_bookable_date as _latest_bookable_date,
    slot_times as _slot_times,
    to_minutes as _to_minutes,
)
from booking_app.viewmodels import auth_view_model


def search_bookings(
    connection: Any, user: User, filters: BookingFilters | None = None
) -> list[Booking]:
    return search_service.search_bookings(connection, user, filters)


def get_booking(
    connection: Any, user: User, booking_id: int
) -> Booking | None:
    return search_service.get_booking(connection, user, booking_id)


def home_bookings(
    connection: Any, user: User, today: date
) -> list[Booking]:
    """Get today's and future bookings relevant to the signed-in user's home view."""
    bookings = search_bookings(
        connection,
        user,
        BookingFilters(start_date=today, status="Booked"),
    )
    if user.role == "Staff":
        return [
            booking
            for booking in bookings
            if auth_view_model.owns_booking(user, booking)
        ]
    return bookings


def create_booking(connection: Any, user: User, data: BookingInput) -> Booking:
    return booking_service.create_booking(connection, user, data)


def update_booking(
    connection: Any, user: User, booking_id: int, changes: BookingUpdate
) -> Booking:
    return booking_service.update_booking(connection, user, booking_id, changes)


def cancel_booking(connection: Any, user: User, booking_id: int) -> Booking:
    return booking_service.cancel_booking(connection, user, booking_id)


def delete_booking(connection: Any, user: User, booking_id: int) -> None:
    booking_service.delete_booking(connection, user, booking_id)


def record_attendance(
    connection: Any, user: User, booking_id: int, outcome: str
) -> Booking:
    return update_booking(
        connection,
        user,
        booking_id,
        BookingUpdate(status=outcome),
    )


def busy_intervals(
    connection: Any,
    resource_id: int,
    booking_date: date,
    *,
    exclude_booking_id: int | None = None,
) -> list[tuple[str, str]]:
    return booking_service.busy_intervals(
        connection,
        resource_id,
        booking_date,
        exclude_booking_id=exclude_booking_id,
    )


def resources(
    connection: Any, *, active_only: bool = False
) -> list[Resource]:
    return reference_service.list_resources(connection, active_only=active_only)


def students(connection: Any) -> list[User]:
    return reference_service.list_students(connection)


def departments(connection: Any) -> list[str]:
    return reference_service.list_departments(connection)


def courses(connection: Any) -> list[str]:
    return reference_service.list_courses(connection)


def available_start_times(
    busy: list[tuple[str, str]], earliest: str | None = None
) -> list[str]:
    return _free_start_times(busy, earliest)


def available_end_times(start: str, busy: list[tuple[str, str]]) -> list[str]:
    return _free_end_times(start, busy)


def latest_bookable_date(today: date) -> date:
    return _latest_bookable_date(today)


def booking_times() -> list[str]:
    return _slot_times()


def round_up_to_slot(minute: int) -> str:
    return _format_minutes(-(-minute // config.SLOT_MINUTES) * config.SLOT_MINUTES)


def minutes_from_time(value: str) -> int:
    return _to_minutes(value)


def time_from_minutes(value: int) -> str:
    return _format_minutes(value)


@contextmanager
def dialog_connection() -> Iterator[Any]:
    """Open a fresh unit-of-work connection for Streamlit modal reruns."""
    connection = get_connection(Path(config.DB_PATH))
    try:
        yield connection
    finally:
        connection.close()
