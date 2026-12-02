"""Alerts for advance bookings whose resource became unavailable, with suggestions (T2-05)."""

from dataclasses import dataclass

from models.booking import Booking


@dataclass(frozen=True)
class ResourceSuggestion:
    """A free alternative for an affected booking. For a session place, another session."""

    resource_id: int
    resource_name: str
    resource_type: str
    capacity: int
    booking_date: str
    start_time: str
    end_time: str
    match: str
    slot_id: int | None = None
    seats_left: int | None = None


@dataclass(frozen=True)
class BookingAlert:
    booking: Booking
    reason: str  # "closed_date" or "resource_inactive"
    message: str
    suggestions: tuple[ResourceSuggestion, ...]


@dataclass(frozen=True)
class UnavailableResource:
    """A closure on one date, or a resource that is out of service."""

    resource_id: int | None
    resource_name: str
    kind: str  # "closed_date" or "out_of_service"
    closure_date: str | None = None
    reason: str | None = None
