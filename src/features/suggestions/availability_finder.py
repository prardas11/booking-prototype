"""Finding free times for a resource."""

from datetime import date

import config
from repositories.booking_repository import BookingRepository
from repositories.database import Connection
from features.bookings.slot_calendar import SlotCalendar


class AvailabilityFinder:
    def __init__(self, connection: Connection) -> None:
        self.bookings = BookingRepository(connection)

    def busy_intervals(
        self,
        resource_id: int,
        booking_date: date,
        *,
        exclude_booking_id: int | None = None,
    ) -> list[tuple[str, str]]:
        """Merged times when the resource is taken by active bookings. No personal details."""
        taken = self.bookings.find_conflicts(
            resource_id,
            booking_date.isoformat(),
            "00:00",
            "23:59",
            exclude_booking_id=exclude_booking_id,
        )
        return self.merge_intervals([(b.start_time, b.end_time) for b in taken])

    @staticmethod
    def merge_intervals(intervals: list[tuple[str, str]]) -> list[tuple[str, str]]:
        merged: list[list[int]] = []
        for start, end in sorted(
            (SlotCalendar.to_minutes(s), SlotCalendar.to_minutes(e)) for s, e in intervals
        ):
            if merged and start <= merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], end)
            else:
                merged.append([start, end])
        return [(SlotCalendar.format_minutes(s), SlotCalendar.format_minutes(e)) for s, e in merged]

    @staticmethod
    def free_start_times(busy: list[tuple[str, str]], earliest: str | None = None) -> list[str]:
        """Start times where at least one 30-minute slot is free."""
        busy_m = [(SlotCalendar.to_minutes(s), SlotCalendar.to_minutes(e)) for s, e in busy]
        floor = SlotCalendar.to_minutes(earliest) if earliest else 0
        result = []
        for time_text in SlotCalendar.slot_times()[:-1]:
            start = SlotCalendar.to_minutes(time_text)
            end = start + config.SLOT_MINUTES
            if start >= floor and not any(
                start < b_end and end > b_start for b_start, b_end in busy_m
            ):
                result.append(time_text)
        return result

    @staticmethod
    def free_end_times(start_time: str, busy: list[tuple[str, str]]) -> list[str]:
        """End times from start + 30 min up to the next booking, closing time or 4 hours."""
        start = SlotCalendar.to_minutes(start_time)
        limit = min(
            SlotCalendar.to_minutes(config.CLOSING_TIME),
            start + config.MAX_BOOKING_MINUTES,
            *(SlotCalendar.to_minutes(s) for s, _ in busy if SlotCalendar.to_minutes(s) >= start),
        )
        return [
            SlotCalendar.format_minutes(m)
            for m in range(start + config.MIN_BOOKING_MINUTES, limit + 1, config.SLOT_MINUTES)
        ]
