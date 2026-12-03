"""A timetabled session with a fixed resource, date, times and seat limit."""

from dataclasses import dataclass


@dataclass(frozen=True)
class SessionSlot:
    """``seats_taken`` counts active places only (Booked, Attended, No-show), so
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
