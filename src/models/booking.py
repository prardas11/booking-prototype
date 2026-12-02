"""Booking record and status constants."""

from dataclasses import dataclass

BOOKING_STATUSES = ("Booked", "Cancelled", "Attended", "No-show")
ACTIVE_STATUSES = ("Booked", "Attended", "No-show")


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
    booking_code: str

    def __post_init__(self) -> None:
        if not self.booking_code:
            raise ValueError(f"Booking {self.booking_id} has no booking code")

    @property
    def is_active(self) -> bool:
        return self.status in ACTIVE_STATUSES

    @property
    def attendee_user_id(self) -> int:
        return self.booked_for_user_id or self.user_id
