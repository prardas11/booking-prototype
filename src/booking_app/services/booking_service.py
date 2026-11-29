"""Booking create/update/cancel/delete with permission, validation and audit rules."""

from contextlib import contextmanager
from datetime import date, datetime
from typing import Iterator

from booking_app import auth, repositories, validation
from booking_app.models import (
    ACTIVE_STATUSES,
    Booking,
    BookingInput,
    BookingUpdate,
    SessionSlot,
    User,
)
from booking_app.validation import ValidationError


class BookingError(Exception):
    """A booking request that breaks a business rule (conflict, closed resource, ...)."""


# Messages for the database trigger names raised by schema.sql.
_TRIGGER_MESSAGES = {
    "booking_conflict": (
        "That resource is already booked at an overlapping time. "
        "Choose another time or resource."
    ),
    "resource_closed": (
        "The resource is not open then (outside its opening hours, closed that "
        "day, or out of service). Choose another time, date or resource."
    ),
    "invalid_status_transition": (
        "That status change is not allowed. Cancelled, Attended and No-show bookings "
        "are final, and attendance can only be recorded on or after the booking date."
    ),
    "delete_requires_cancelled": "Only Cancelled bookings can be deleted. Cancel it first.",
    "slot_full": (
        "That session is full. Choose another session; a place may free up "
        "if someone cancels."
    ),
    "slot_mismatch": "Session bookings must keep the session's resource, date and times.",
    "slot_duplicate_attendee": "That person already has a place in this session.",
    "booked_for_requires_staff": "Only Staff can make a booking for someone else.",
    "course_booking_requires_staff": "Only Staff can make course bookings.",
}


def _friendly(error: repositories.RepositoryIntegrityError) -> BookingError:
    for code, message in _TRIGGER_MESSAGES.items():
        if code in str(error):
            return BookingError(message)
    return BookingError(f"The booking could not be saved: {error}")


@contextmanager
def _write(connection: repositories.Connection) -> Iterator[None]:
    """Translate repository integrity failures into booking errors."""
    try:
        with repositories.write_transaction(connection):
            yield
    except repositories.RepositoryIntegrityError as error:
        raise _friendly(error) from error


def _conflict_message(conflicts: list[Booking]) -> str:
    times = ", ".join(f"{c.start_time}–{c.end_time}" for c in conflicts[:3])
    return (
        f"{conflicts[0].resource_name} is already booked on {conflicts[0].booking_date} "
        f"at {times}. Choose a time that does not overlap, or another resource."
    )


def _resource_errors(
    connection: repositories.Connection, resource_id: int, booking_date: date
) -> list[str]:
    resource = next(
        (r for r in repositories.fetch_resources(connection) if r.resource_id == resource_id),
        None,
    )
    if resource is None:
        return ["Choose a resource from the list."]
    if not resource.is_active:
        return [f"{resource.name} is out of service. Choose another resource."]
    weekend = booking_date.weekday() >= 5
    if (weekend and not resource.weekend_open) or (not weekend and not resource.weekday_open):
        day_kind = "weekends" if weekend else "weekdays"
        return [f"{resource.name} is not open on {day_kind}. Choose another date."]
    return []


def _slot_for_booking(
    connection: repositories.Connection, data: BookingInput
) -> SessionSlot:
    """The requested slot. Its resource, date and times cannot be overridden (BR-32)."""
    slot = repositories.fetch_session_slot(connection, data.slot_id)
    if slot is None:
        raise ValidationError(["Choose a session from the list."])
    requested = (data.resource_id, data.booking_date.isoformat(), data.start_time, data.end_time)
    timetabled = (slot.resource_id, slot.session_date, slot.start_time, slot.end_time)
    if requested != timetabled:
        raise BookingError(_TRIGGER_MESSAGES["slot_mismatch"])
    return slot


def _slot_time_errors(slot: SessionSlot, today: date, now: datetime) -> list[str]:
    """A place can only be taken in a session that has not started yet."""
    session_day = date.fromisoformat(slot.session_date)
    if session_day < today or validation.past_time_errors(session_day, slot.start_time, now):
        return ["This session has already started. Choose an upcoming session."]
    return validation.date_errors(session_day, today)


def _check_seat(
    connection: repositories.Connection,
    user: User,
    slot: SessionSlot,
    attendee_user_id: int,
) -> None:
    """Capacity and duplicate-attendee rules, with messages for the user (BR-31, BR-33, BR-35).

    The database triggers enforce the same rules if another booking lands first.
    """
    # Checked first: "you already have a place" is more useful than "full".
    if repositories.has_active_slot_place(connection, slot.slot_id, attendee_user_id):
        if attendee_user_id == user.user_id:
            raise BookingError("You already have a place in this session.")
        attendee = repositories.fetch_user(connection, attendee_user_id)
        raise BookingError(f"{attendee.display_name} already has a place in this session.")
    if slot.course_booked:
        raise BookingError(
            "That session has been booked for a whole course, so it has no free places. "
            "Choose another session."
        )
    if slot.is_full:
        raise BookingError(_TRIGGER_MESSAGES["slot_full"])


def _get_for_change(
    connection: repositories.Connection, user: User, booking_id: int
) -> Booking:
    booking = repositories.fetch_booking(connection, booking_id)
    if booking is None or not auth.can_read(user, booking):
        raise BookingError(f"Booking {booking_id} was not found.")
    return booking


def busy_intervals(
    connection: repositories.Connection,
    resource_id: int,
    booking_date: date,
    *,
    exclude_booking_id: int | None = None,
) -> list[tuple[str, str]]:
    """Merged times when the resource is taken by active bookings. No personal details."""
    taken = repositories.find_conflicts(
        connection, resource_id, booking_date.isoformat(), "00:00", "23:59",
        exclude_booking_id=exclude_booking_id,
    )
    return validation.merge_intervals([(b.start_time, b.end_time) for b in taken])


def create_booking(
    connection: repositories.Connection,
    user: User,
    data: BookingInput,
    *,
    today: date | None = None,
    now: datetime | None = None,
) -> Booking:
    now = now or datetime.now()
    today = today or now.date()
    auth.require(auth.can_create(user), "Your role cannot create bookings.")

    booked_for = data.booked_for_user_id
    if booked_for == user.user_id:
        booked_for = None
    if booked_for is not None:
        auth.require(
            auth.can_book_for_others(user), "Only Staff can make a booking for someone else."
        )
        if repositories.fetch_user(connection, booked_for) is None:
            raise ValidationError(["Choose the person the booking is for from the list."])

    slot = _slot_for_booking(connection, data) if data.slot_id is not None else None

    if slot is None:
        timing_errors = (
            validation.date_errors(data.booking_date, today)
            + validation.time_errors(data.start_time, data.end_time)
            + validation.past_time_errors(data.booking_date, data.start_time, now)
        )
    else:
        # The timetable sets a session's times, so only its date needs checking.
        timing_errors = _slot_time_errors(slot, today, now)
    errors = (
        timing_errors
        + validation.reason_errors(data.reason)
        + _resource_errors(connection, data.resource_id, data.booking_date)
    )
    if errors:
        raise ValidationError(errors)

    if slot is not None:
        _check_seat(connection, user, slot, booked_for or user.user_id)

    # Places in the same slot never conflict with each other, but a session place
    # still conflicts with an individual booking of the same resource (BR-34).
    conflicts = repositories.find_conflicts(
        connection,
        data.resource_id,
        data.booking_date.isoformat(),
        data.start_time,
        data.end_time,
        slot_id=data.slot_id,
    )
    if conflicts:
        raise BookingError(_conflict_message(conflicts))

    when = f"{data.booking_date} {data.start_time}-{data.end_time}"
    summary = f"Created {when}"
    if slot is not None:
        summary = f"Created session place {when} (slot {slot.slot_id})"

    # One transaction: the booking, its resource row and its audit row are saved
    # together, or none of them is (BR-25).
    with _write(connection):
        booking_id = repositories.insert_booking(
            connection,
            user_id=user.user_id,
            resource_id=data.resource_id,
            booking_date=data.booking_date.isoformat(),
            start_time=data.start_time,
            end_time=data.end_time,
            reason=validation.clean_reason(data.reason),
            booked_for_user_id=booked_for,
            slot_id=data.slot_id,
        )
        repositories.insert_audit(connection, user.user_id, "CREATE", booking_id, summary)
    return repositories.fetch_booking(connection, booking_id)


def update_booking(
    connection: repositories.Connection,
    user: User,
    booking_id: int,
    changes: BookingUpdate,
    *,
    today: date | None = None,
    now: datetime | None = None,
) -> Booking:
    now = now or datetime.now()
    today = today or now.date()
    booking = _get_for_change(connection, user, booking_id)
    auth.require(auth.can_update(user, booking), "You can only change your own bookings.")

    new_date = changes.booking_date.isoformat() if changes.booking_date else booking.booking_date
    new_start = changes.start_time or booking.start_time
    new_end = changes.end_time or booking.end_time
    new_resource = changes.resource_id or booking.resource_id
    new_status = changes.status or booking.status

    date_changed = new_date != booking.booking_date
    time_changed = (new_start, new_end) != (booking.start_time, booking.end_time)
    resource_changed = new_resource != booking.resource_id
    status_changed = new_status != booking.status
    reason_changed = (
        changes.reason is not None
        and validation.clean_reason(changes.reason) != (booking.reason or "")
    )
    schedule_changed = date_changed or time_changed or resource_changed

    errors: list[str] = []
    if schedule_changed and booking.status != "Booked":
        errors.append(f"A {booking.status} booking cannot be rescheduled.")
    if schedule_changed and booking.slot_id is not None:
        errors.append(
            "This booking is a place in a timetabled session; its time and resource "
            "follow the session. Cancel it and book another session instead."
        )
    if status_changed:
        if new_status == "Cancelled":
            errors.append("Use Cancel to cancel a booking.")
        elif new_status in ("Attended", "No-show"):
            auth.require(
                auth.can_record_attendance(user), "Only Staff can record attendance."
            )
            if booking.status != "Booked":
                errors.append(f"A {booking.status} booking's status is final.")
            elif date.fromisoformat(new_date) > today:
                errors.append("Attendance can only be recorded on or after the booking date.")
        else:
            errors.append(f"A booking cannot be changed back to {new_status}.")
    if date_changed:
        errors += validation.date_errors(date.fromisoformat(new_date), today)  # BR-09
    if date_changed or time_changed:
        errors += validation.time_errors(new_start, new_end)
        errors += validation.past_time_errors(date.fromisoformat(new_date), new_start, now)
    if date_changed or resource_changed:
        errors += _resource_errors(connection, new_resource, date.fromisoformat(new_date))
    if changes.reason is not None:
        errors += validation.reason_errors(changes.reason)
    if errors:
        raise ValidationError(errors)

    if not (schedule_changed or status_changed or reason_changed):
        return booking

    if schedule_changed and new_status in ACTIVE_STATUSES:
        conflicts = repositories.find_conflicts(
            connection,
            new_resource,
            new_date,
            new_start,
            new_end,
            exclude_booking_id=booking_id,
            slot_id=booking.slot_id,
        )
        if conflicts:
            raise BookingError(_conflict_message(conflicts))

    summary = []
    if date_changed:
        summary.append(f"date {booking.booking_date} -> {new_date}")
    if time_changed:
        summary.append(
            f"time {booking.start_time}-{booking.end_time} -> {new_start}-{new_end}"
        )
    if resource_changed:
        summary.append(f"resource {booking.resource_id} -> {new_resource}")
    if status_changed:
        summary.append(f"status {booking.status} -> {new_status}")
    if reason_changed:
        summary.append("reason updated")

    with _write(connection):
        try:
            repositories.apply_booking_schedule(
                connection,
                booking_id,
                new_resource if resource_changed else None,
                booking_date=new_date if date_changed else None,
                start_time=new_start if time_changed else None,
                end_time=new_end if time_changed else None,
                reason=validation.clean_reason(changes.reason) if reason_changed else None,
                status=new_status if status_changed else None,
            )
        except repositories.BookingMoveConflict as error:
            raise BookingError(
                "This booking can't be moved to the new resource and time in one "
                "step, because other bookings sit in between. Cancel it and create "
                "a new booking instead."
            ) from error
        repositories.insert_audit(
            connection, user.user_id, "UPDATE", booking_id, "; ".join(summary)
        )
    return repositories.fetch_booking(connection, booking_id)


def cancel_booking(
    connection: repositories.Connection, user: User, booking_id: int
) -> Booking:
    booking = _get_for_change(connection, user, booking_id)
    auth.require(auth.can_cancel(user, booking), "You can only cancel your own bookings.")
    if booking.status != "Booked":
        raise BookingError(f"Only Booked bookings can be cancelled; this one is {booking.status}.")
    with _write(connection):
        repositories.update_booking_fields(connection, booking_id, status="Cancelled")
        repositories.insert_audit(connection, user.user_id, "CANCEL", booking_id, "Cancelled")
    return repositories.fetch_booking(connection, booking_id)


def delete_booking(
    connection: repositories.Connection, user: User, booking_id: int
) -> None:
    booking = _get_for_change(connection, user, booking_id)
    auth.require(user.role == "Staff", "Only Staff can delete bookings.")
    if booking.status != "Cancelled":
        raise BookingError("Only Cancelled bookings can be deleted. Cancel it first.")
    with _write(connection):
        # The audit row keeps the booking ID in its summary; its FK becomes NULL on delete.
        repositories.insert_audit(
            connection,
            user.user_id,
            "DELETE",
            booking_id,
            f"Deleted booking {booking_id} ({booking.booking_date} "
            f"{booking.start_time}-{booking.end_time}, {booking.resource_name})",
        )
        repositories.delete_booking(connection, booking_id)
