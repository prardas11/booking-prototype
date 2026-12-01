"""Value objects describing booking input, updates and search filters."""

from dataclasses import dataclass
from datetime import date

from models.session_slot import SessionSlot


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
