"""Bookable resource record."""

from dataclasses import dataclass

RESOURCE_TYPES = (
    "Study Room",
    "Computer Lab",
    "Specialist Equipment",
    "Academic Support Session",
    "Group-work Space",
)


@dataclass(frozen=True)
class Resource:
    resource_id: int
    name: str
    resource_type: str
    department: str | None
    capacity: int
    open_time: str
    close_time: str
    weekday_open: bool
    weekend_open: bool
    is_active: bool
