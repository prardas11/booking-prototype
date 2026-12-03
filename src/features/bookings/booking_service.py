"""Booking create/update/cancel/delete with permission, validation and audit rules."""

import secrets
from contextlib import contextmanager
from datetime import date, datetime
from typing import Iterator

from features.auth.permission_policy import PermissionPolicy
from features.bookings.booking_validator import BookingValidator
from models.booking import ACTIVE_STATUSES, Booking
from models.booking_requests import BookingInput, BookingUpdate
from models.errors import (
    BookingError,
    BookingMoveConflict,
    PermissionDenied,
    RepositoryIntegrityError,
    ValidationError,
)
from models.session_slot import SessionSlot
from models.user import User
from repositories.booking_repository import BookingRepository
from repositories.database import Connection, Database
from repositories.resource_repository import ResourceRepository
from repositories.session_slot_repository import SessionSlotRepository
from repositories.user_repository import UserRepository

# Messages for the database trigger names raised by schema.sql.
_TRIGGER_MESSAGES = {
    "booking_conflict": (
        "That resource is already booked at an overlapping time. Choose another time or resource."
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
        "That session is full. Choose another session; a place may free up if someone cancels."
    ),
    "slot_mismatch": "Session bookings must keep the session's resource, date and times.",
    "slot_duplicate_attendee": "That person already has a place in this session.",
    "booked_for_requires_staff": "Only Staff can make a booking for someone else.",
    "course_booking_requires_staff": "Only Staff can make course bookings.",
    "special_resource_access_required": (
        "Students must be listed for this department to book its resources."
    ),
}


class BookingService:
    def __init__(self, connection: Connection) -> None:
        self.connection = connection
        self.bookings = BookingRepository(connection)
        self.resources = ResourceRepository(connection)
        self.users = UserRepository(connection)
        self.slots = SessionSlotRepository(connection)

    @staticmethod
    def _friendly(error: RepositoryIntegrityError) -> BookingError:
        for code, message in _TRIGGER_MESSAGES.items():
            if code in str(error):
                return BookingError(message)
        return BookingError(f"The booking could not be saved: {error}")

    @contextmanager
    def _write(self) -> Iterator[None]:
        """Translate repository integrity failures into booking errors."""
        try:
            with Database.write_transaction(self.connection):
                yield
        except RepositoryIntegrityError as error:
            if "special_resource_access_required" in str(error):
                raise PermissionDenied(
                    "Students must be listed for this department to book its resources."
                ) from error
            raise self._friendly(error) from error

    def _require_special_resource_access(self, user: User, resource_id: int) -> None:
        is_special = self.resources.is_special_resource(resource_id)
        student_has_access = (
            self.resources.student_has_access(user.user_id, resource_id)
            if user.role == "Student"
            else False
        )
        PermissionPolicy.require(
            PermissionPolicy.can_access_special_resource(
                user,
                is_special=is_special,
                student_has_access=student_has_access,
            ),
            "Students must be listed for this department to book its resources.",
        )

    @staticmethod
    def _conflict_message(conflicts: list[Booking]) -> str:
        times = ", ".join(f"{c.start_time}–{c.end_time}" for c in conflicts[:3])
        return (
            f"{conflicts[0].resource_name} is already booked on {conflicts[0].booking_date} "
            f"at {times}. Choose a time that does not overlap, or another resource."
        )

    def _resource_errors(self, resource_id: int, booking_date: date) -> list[str]:
        resource = next(
            (r for r in self.resources.fetch_resources() if r.resource_id == resource_id),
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
    def _slot_for_booking(self, data: BookingInput) -> SessionSlot:
        """The requested slot. Its resource, date and times cannot be overridden (BR-32)."""
        slot = self.slots.fetch_session_slot(data.slot_id)
        if slot is None:
            raise ValidationError(["Choose a session from the list."])
        requested = (data.resource_id, data.booking_date.isoformat(), data.start_time, data.end_time)
        timetabled = (slot.resource_id, slot.session_date, slot.start_time, slot.end_time)
        if requested != timetabled:
            raise BookingError(_TRIGGER_MESSAGES["slot_mismatch"])
        return slot

    @staticmethod
    def _slot_time_errors(slot: SessionSlot, today: date, now: datetime) -> list[str]:
        """A place can only be taken in a session that has not started yet."""
        session_day = date.fromisoformat(slot.session_date)
        if session_day < today or BookingValidator.past_time_errors(
            session_day, slot.start_time, now
        ):
            return ["This session has already started. Choose an upcoming session."]
        return BookingValidator.date_errors(session_day, today)

    def _check_seat(self, user: User, slot: SessionSlot, attendee_user_id: int) -> None:
        """Capacity and duplicate-attendee rules, with messages for the user (BR-31, BR-33, BR-35).

        The database triggers enforce the same rules if another booking lands first.
        """
        # Checked first: "you already have a place" is more useful than "full".
        if self.slots.has_active_slot_place(slot.slot_id, attendee_user_id):
            if attendee_user_id == user.user_id:
                raise BookingError("You already have a place in this session.")
            attendee = self.users.fetch_user(attendee_user_id)
            raise BookingError(f"{attendee.display_name} already has a place in this session.")
        if slot.course_booked:
            raise BookingError(
                "That session has been booked for a whole course, so it has no free places. "
                "Choose another session."
            )
        if slot.is_full:
            raise BookingError(_TRIGGER_MESSAGES["slot_full"])

    def _get_for_change(self, user: User, booking_id: int) -> Booking:
        booking = self.bookings.fetch_booking(booking_id)
        if booking is None or not PermissionPolicy.can_read(user, booking):
            raise BookingError(f"Booking {booking_id} was not found.")
        return booking

    def create_booking(
        self,
        user: User,
        data: BookingInput,
        *,
        today: date | None = None,
        now: datetime | None = None,
    ) -> Booking:
        now = now or datetime.now()
        today = today or now.date()
        PermissionPolicy.require(
            PermissionPolicy.can_create(user), "Your role cannot create bookings."
        )
        self._require_special_resource_access(user, data.resource_id)

        booked_for = data.booked_for_user_id
        if booked_for == user.user_id:
            booked_for = None
        if booked_for is not None:
            PermissionPolicy.require(
                PermissionPolicy.can_book_for_others(user),
                "Only Staff can make a booking for someone else.",
            )
            if self.users.fetch_user(booked_for) is None:
                raise ValidationError(["Choose the person the booking is for from the list."])

        slot = self._slot_for_booking(data) if data.slot_id is not None else None

        if slot is None:
            timing_errors = (
                BookingValidator.date_errors(data.booking_date, today)
                + BookingValidator.time_errors(data.start_time, data.end_time)
                + BookingValidator.past_time_errors(data.booking_date, data.start_time, now)
            )
        else:
            # The timetable sets a session's times, so only its date needs checking.
            timing_errors = self._slot_time_errors(slot, today, now)
        errors = (
            timing_errors
            + BookingValidator.reason_errors(data.reason)
            + self._resource_errors(data.resource_id, data.booking_date)
        )
        if errors:
            raise ValidationError(errors)

        if slot is not None:
            self._check_seat(user, slot, booked_for or user.user_id)

        # Places in the same slot never conflict with each other, but a session place
        # still conflicts with an individual booking of the same resource (BR-34).
        conflicts = self.bookings.find_conflicts(
            data.resource_id,
            data.booking_date.isoformat(),
            data.start_time,
            data.end_time,
            slot_id=data.slot_id,
        )
        if conflicts:
            raise BookingError(self._conflict_message(conflicts))

        when = f"{data.booking_date} {data.start_time}-{data.end_time}"
        summary = f"Created {when}"
        if slot is not None:
            summary = f"Created session place {when} (slot {slot.slot_id})"

        # One transaction: the booking, its resource row and its audit row are saved
        # together, or none of them is (BR-25).
        with self._write():
            # Inside the write transaction (BEGIN IMMEDIATE), so no other writer
            # can claim the same code between the check and the insert.
            booking_code = self._new_booking_code()
            booking_id = self.bookings.insert_booking(
                user_id=user.user_id,
                resource_id=data.resource_id,
                booking_date=data.booking_date.isoformat(),
                start_time=data.start_time,
                end_time=data.end_time,
                reason=BookingValidator.clean_reason(data.reason),
                booked_for_user_id=booked_for,
                slot_id=data.slot_id,
                booking_code=booking_code,
            )
            self.bookings.insert_audit(user.user_id, "CREATE", booking_id, summary)
        return self.bookings.fetch_booking(booking_id)

    def _new_booking_code(self) -> str:
        """A random six-digit code, e.g. '048213', not used by any other booking."""
        while True:
            code = f"{secrets.randbelow(1_000_000):06d}"
            if not self.bookings.booking_code_exists(code):
                return code

    def update_booking(
        self,
        user: User,
        booking_id: int,
        changes: BookingUpdate,
        *,
        today: date | None = None,
        now: datetime | None = None,
    ) -> Booking:
        now = now or datetime.now()
        today = today or now.date()
        booking = self._get_for_change(user, booking_id)
        PermissionPolicy.require(
            PermissionPolicy.can_update(user, booking), "You can only change your own bookings."
        )

        new_date = (
            changes.booking_date.isoformat() if changes.booking_date else booking.booking_date
        )
        new_start = changes.start_time or booking.start_time
        new_end = changes.end_time or booking.end_time
        new_resource = changes.resource_id or booking.resource_id
        new_status = changes.status or booking.status

        date_changed = new_date != booking.booking_date
        time_changed = (new_start, new_end) != (booking.start_time, booking.end_time)
        resource_changed = new_resource != booking.resource_id
        status_changed = new_status != booking.status
        self._require_special_resource_access(user, new_resource)
        reason_changed = changes.reason is not None and BookingValidator.clean_reason(
            changes.reason
        ) != (booking.reason or "")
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
                PermissionPolicy.require(
                    PermissionPolicy.can_record_attendance(user),
                    "Only Staff can record attendance.",
                )
                if booking.status != "Booked":
                    errors.append(f"A {booking.status} booking's status is final.")
                elif date.fromisoformat(new_date) > today:
                    errors.append("Attendance can only be recorded on or after the booking date.")
            else:
                errors.append(f"A booking cannot be changed back to {new_status}.")
        if date_changed:
            errors += BookingValidator.date_errors(date.fromisoformat(new_date), today)  # BR-09
        if date_changed or time_changed:
            errors += BookingValidator.time_errors(new_start, new_end)
            errors += BookingValidator.past_time_errors(
                date.fromisoformat(new_date), new_start, now
            )
        if date_changed or resource_changed:
            errors += self._resource_errors(new_resource, date.fromisoformat(new_date))
        if changes.reason is not None:
            errors += BookingValidator.reason_errors(changes.reason)
        if errors:
            raise ValidationError(errors)

        if not (schedule_changed or status_changed or reason_changed):
            return booking

        if schedule_changed and new_status in ACTIVE_STATUSES:
            conflicts = self.bookings.find_conflicts(
                new_resource,
                new_date,
                new_start,
                new_end,
                exclude_booking_id=booking_id,
                slot_id=booking.slot_id,
            )
            if conflicts:
                raise BookingError(self._conflict_message(conflicts))

        summary = []
        if date_changed:
            summary.append(f"date {booking.booking_date} -> {new_date}")
        if time_changed:
            summary.append(f"time {booking.start_time}-{booking.end_time} -> {new_start}-{new_end}")
        if resource_changed:
            summary.append(f"resource {booking.resource_id} -> {new_resource}")
        if status_changed:
            summary.append(f"status {booking.status} -> {new_status}")
        if reason_changed:
            summary.append("reason updated")

        with self._write():
            try:
                self.bookings.apply_booking_schedule(
                    booking_id,
                    new_resource if resource_changed else None,
                    booking_date=new_date if date_changed else None,
                    start_time=new_start if time_changed else None,
                    end_time=new_end if time_changed else None,
                    reason=BookingValidator.clean_reason(changes.reason)
                    if reason_changed
                    else None,
                    status=new_status if status_changed else None,
                )
            except BookingMoveConflict as error:
                raise BookingError(
                    "This booking can't be moved to the new resource and time in one "
                    "step, because other bookings sit in between. Cancel it and create "
                    "a new booking instead."
                ) from error
            self.bookings.insert_audit(user.user_id, "UPDATE", booking_id, "; ".join(summary))
        return self.bookings.fetch_booking(booking_id)

    def cancel_booking(self, user: User, booking_id: int) -> Booking:
        booking = self._get_for_change(user, booking_id)
        PermissionPolicy.require(
            PermissionPolicy.can_cancel(user, booking), "You can only cancel your own bookings."
        )
        if booking.status != "Booked":
            raise BookingError(
                f"Only Booked bookings can be cancelled; this one is {booking.status}."
            )
        with self._write():
            self.bookings.update_booking_fields(booking_id, status="Cancelled")
            self.bookings.insert_audit(user.user_id, "CANCEL", booking_id, "Cancelled")
        return self.bookings.fetch_booking(booking_id)

    def delete_booking(self, user: User, booking_id: int) -> None:
        booking = self._get_for_change(user, booking_id)
        PermissionPolicy.require(user.role == "Staff", "Only Staff can delete bookings.")
        if booking.status != "Cancelled":
            raise BookingError("Only Cancelled bookings can be deleted. Cancel it first.")
        with self._write():
            # The audit row keeps the booking ID in its summary; its FK becomes NULL on delete.
            self.bookings.insert_audit(
                user.user_id,
                "DELETE",
                booking_id,
                f"Deleted booking {booking_id} ({booking.booking_date} "
                f"{booking.start_time}-{booking.end_time}, {booking.resource_name})",
            )
            self.bookings.delete_booking(booking_id)
