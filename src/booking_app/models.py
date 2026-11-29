"""Typed records passed between the layers."""

from dataclasses import dataclass
from datetime import date
from typing import Literal

Role = Literal["Student", "Staff", "Manager"]

BOOKING_STATUSES = ("Booked", "Cancelled", "Attended", "No-show")
ACTIVE_STATUSES = ("Booked", "Attended", "No-show")
RESOURCE_TYPES = (
    "Study Room",
    "Computer Lab",
    "Specialist Equipment",
    "Academic Support Session",
    "Group-work Space",
)


@dataclass(frozen=True)
class User:
    user_id: int
    institutional_id: str
    display_name: str
    role: Role
    department: str
    course: str | None = None


@dataclass(frozen=True)
class Resource:
    resource_id: int
    name: str
    resource_type: str
    department: str
    capacity: int
    open_time: str
    close_time: str
    weekday_open: bool
    weekend_open: bool
    is_active: bool


@dataclass(frozen=True)
class Booking:
    booking_id: int
    booking_date: str
    start_time: str
    end_time: str
    status: str
    reason: str | None
    resource_id: int
    resource_name: str
    resource_type: str
    user_id: int
    booked_by_id: str
    booked_by_name: str
    booked_for_user_id: int | None
    attendee_id: str
    attendee_name: str
    department: str
    course: str | None
    slot_id: int | None
    course_booking: bool
    created_at: str
    updated_at: str

    @property
    def is_active(self) -> bool:
        return self.status in ACTIVE_STATUSES

    @property
    def attendee_user_id(self) -> int:
        return self.booked_for_user_id or self.user_id


@dataclass(frozen=True)
class SessionSlot:
    """A timetabled session: fixed resource, date and times, with a seat limit.

    ``seats_taken`` counts active places only (Booked, Attended, No-show), so
    cancelled places free their seat (BR-31). A course booking takes the whole
    slot (BR-35). No attendee names or IDs are held here.
    """

    slot_id: int
    resource_id: int
    resource_name: str
    session_date: str
    start_time: str
    end_time: str
    max_attendees: int
    seats_taken: int
    course_booked: bool = False

    @property
    def seats_left(self) -> int:
        if self.course_booked:
            return 0
        return max(self.max_attendees - self.seats_taken, 0)

    @property
    def is_full(self) -> bool:
        return self.seats_left == 0


@dataclass(frozen=True)
class BookingInput:
    resource_id: int
    booking_date: date
    start_time: str
    end_time: str
    reason: str
    booked_for_user_id: int | None = None
    slot_id: int | None = None

    @classmethod
    def for_slot(
        cls,
        slot: SessionSlot,
        reason: str,
        booked_for_user_id: int | None = None,
    ) -> "BookingInput":
        """A place in the session, with its resource, date and times taken from the slot."""
        return cls(
            resource_id=slot.resource_id,
            booking_date=date.fromisoformat(slot.session_date),
            start_time=slot.start_time,
            end_time=slot.end_time,
            reason=reason,
            booked_for_user_id=booked_for_user_id,
            slot_id=slot.slot_id,
        )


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
    slot_id: int | None = None
    limit: int | None = None


@dataclass(frozen=True)
class DateRange:
    start: date
    end: date

    def __post_init__(self) -> None:
        if self.end < self.start:
            raise ValueError("The period's end date must be on or after its start date.")

    @property
    def days(self) -> int:
        return (self.end - self.start).days + 1
