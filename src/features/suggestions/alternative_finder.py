"""Relevant free alternatives for a booking whose resource became unavailable (T2-05)."""

from datetime import date, datetime

import config
from features.bookings.slot_calendar import SlotCalendar
from features.suggestions.availability_finder import AvailabilityFinder
from models.booking import Booking
from models.booking_alert import ResourceSuggestion
from models.resource import Resource
from repositories.availability_repository import AvailabilityRepository
from repositories.database import Connection
from repositories.resource_repository import ResourceRepository
from repositories.session_slot_repository import SessionSlotRepository

# Never offered in place of an ordinary room: timetabled sessions and single-person kit.
_NOT_ROOMS = ("Academic Support Session", "Specialist Equipment")

SAME_TYPE_SAME_TIME = "Same type, same time"
SIMILAR_SAME_TIME = "Similar space, same time"
SAME_TYPE_OTHER_TIME = "Same type, other time"
ANOTHER_SESSION = "Another session"


class AlternativeFinder:
    def __init__(self, connection: Connection) -> None:
        self.resources = ResourceRepository(connection)
        self.availability = AvailabilityRepository(connection)
        self.slots = SessionSlotRepository(connection)
        self.busy = AvailabilityFinder(connection)

    def alternatives_for(
        self, booking: Booking, *, limit: int = 3, now: datetime | None = None
    ) -> list[ResourceSuggestion]:
        """Up to ``limit`` free alternatives, best first:

        1. the same resource type at the same time (closest capacity first),
        2. a similar space at the same time (another room type with enough seats),
        3. the same resource type at the nearest free time that day.

        A session place gets other upcoming sessions with free places instead.
        Special resources (BR-37) are only offered to Students listed for them.
        """
        now = now or datetime.now()
        blocked = self.availability.fetch_blocked_special_resources(booking.attendee_user_id)
        resources = {
            r.resource_id: r
            for r in self.resources.fetch_resources()
            if r.resource_id not in blocked or r.resource_id == booking.resource_id
        }
        if booking.slot_id is not None:
            return self._other_sessions(booking, resources, now, limit)

        day = date.fromisoformat(booking.booking_date)
        original = resources[booking.resource_id]
        candidates = self._open_on(resources.values(), original, day)

        def fit(resource: Resource) -> tuple[int, str]:
            return abs(resource.capacity - original.capacity), resource.name

        same_type = sorted(
            (r for r in candidates if r.resource_type == original.resource_type), key=fit
        )
        similar = []
        if original.resource_type not in _NOT_ROOMS:
            similar = sorted(
                (
                    r
                    for r in candidates
                    if r.resource_type != original.resource_type
                    and r.resource_type not in _NOT_ROOMS
                    and r.capacity >= original.capacity
                ),
                key=fit,
            )
        busy = {
            r.resource_id: self.busy.busy_intervals(r.resource_id, day)
            for r in same_type + similar
        }
        earliest = self._earliest_start(day, now)
        start, end = booking.start_time, booking.end_time

        picks: list[ResourceSuggestion] = []
        if earliest is None or start >= earliest:
            for match, group in ((SAME_TYPE_SAME_TIME, same_type), (SIMILAR_SAME_TIME, similar)):
                picks += [
                    self._suggest(r, day, start, end, match)
                    for r in group
                    if self._free(r, busy[r.resource_id], start, end)
                ]
        for resource in same_type:
            if len(picks) >= limit:
                break
            if any(p.resource_id == resource.resource_id for p in picks):
                continue
            other = self._nearest_free_start(
                resource, busy[resource.resource_id], start, end, earliest
            )
            if other is not None:
                other_end = SlotCalendar.format_minutes(
                    SlotCalendar.to_minutes(other) + self._duration(start, end)
                )
                picks.append(self._suggest(resource, day, other, other_end, SAME_TYPE_OTHER_TIME))
        return picks[:limit]

    # ------------------------------------------------------------- helpers

    def _open_on(self, resources, original: Resource, day: date) -> list[Resource]:
        weekend = day.weekday() >= 5
        return [
            r
            for r in resources
            if r.is_active
            and r.resource_id != original.resource_id
            and (r.weekend_open if weekend else r.weekday_open)
            and not self.availability.is_closed(r.resource_id, day)
        ]

    @staticmethod
    def _duration(start: str, end: str) -> int:
        return SlotCalendar.to_minutes(end) - SlotCalendar.to_minutes(start)

    @staticmethod
    def _plus(time_text: str, minutes: int) -> str:
        return SlotCalendar.format_minutes(SlotCalendar.to_minutes(time_text) + minutes)

    @staticmethod
    def _earliest_start(day: date, now: datetime) -> str | None:
        """On today's date, nothing that has already started can be suggested."""
        if day != now.date():
            return None
        minute = now.hour * 60 + now.minute
        return SlotCalendar.format_minutes(-(-minute // config.SLOT_MINUTES) * config.SLOT_MINUTES)

    @staticmethod
    def _free(resource: Resource, busy: list[tuple[str, str]], start: str, end: str) -> bool:
        return (
            resource.open_time <= start
            and end <= resource.close_time
            and not any(start < b_end and end > b_start for b_start, b_end in busy)
        )

    def _nearest_free_start(
        self, resource: Resource, busy, start: str, end: str, earliest: str | None
    ) -> str | None:
        duration = self._duration(start, end)
        close = SlotCalendar.to_minutes(resource.close_time)
        options = [
            t
            for t in SlotCalendar.slot_times(resource.open_time, resource.close_time)
            if t != start
            and SlotCalendar.to_minutes(t) + duration <= close
            and (earliest is None or t >= earliest)
            and self._free(resource, busy, t, self._plus(t, duration))
        ]
        target = SlotCalendar.to_minutes(start)
        return min(
            options,
            key=lambda t: (abs(SlotCalendar.to_minutes(t) - target), SlotCalendar.to_minutes(t)),
            default=None,
        )

    @staticmethod
    def _suggest(
        resource: Resource, day: date, start: str, end: str, match: str
    ) -> ResourceSuggestion:
        return ResourceSuggestion(
            resource_id=resource.resource_id,
            resource_name=resource.name,
            resource_type=resource.resource_type,
            capacity=resource.capacity,
            booking_date=day.isoformat(),
            start_time=start,
            end_time=end,
            match=match,
        )

    def _other_sessions(
        self, booking: Booking, resources: dict[int, Resource], now: datetime, limit: int
    ) -> list[ResourceSuggestion]:
        today = now.date().isoformat()
        current = f"{now.hour:02d}:{now.minute:02d}"
        booked_day = date.fromisoformat(booking.booking_date)
        target = SlotCalendar.to_minutes(booking.start_time)
        open_slots = [
            slot
            for slot in self.slots.fetch_session_slots(start_date=now.date())
            if slot.slot_id != booking.slot_id
            and not slot.is_full
            and (slot.session_date > today or slot.start_time >= current)
            and slot.resource_id in resources
            and resources[slot.resource_id].is_active
            and not self.availability.is_closed(
                slot.resource_id, date.fromisoformat(slot.session_date)
            )
        ]
        open_slots.sort(
            key=lambda slot: (
                abs((date.fromisoformat(slot.session_date) - booked_day).days),
                abs(SlotCalendar.to_minutes(slot.start_time) - target),
                slot.session_date,
            )
        )
        return [
            ResourceSuggestion(
                resource_id=slot.resource_id,
                resource_name=slot.resource_name,
                resource_type=resources[slot.resource_id].resource_type,
                capacity=resources[slot.resource_id].capacity,
                booking_date=slot.session_date,
                start_time=slot.start_time,
                end_time=slot.end_time,
                match=ANOTHER_SESSION,
                slot_id=slot.slot_id,
                seats_left=slot.seats_left,
            )
            for slot in open_slots[:limit]
        ]
