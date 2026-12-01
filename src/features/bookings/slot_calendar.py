"""Time-slot and date arithmetic for bookings."""

import calendar
from datetime import date

import config


class SlotCalendar:
    @staticmethod
    def to_minutes(value: str) -> int:
        hours, minutes = value.split(":")
        return int(hours) * 60 + int(minutes)

    @staticmethod
    def format_minutes(total: int) -> str:
        return f"{total // 60:02d}:{total % 60:02d}"

    @staticmethod
    def add_months(start: date, months: int) -> date:
        """Calendar-month arithmetic; clamps to the target month's last day."""
        month_index = start.month - 1 + months
        year = start.year + month_index // 12
        month = month_index % 12 + 1
        day = min(start.day, calendar.monthrange(year, month)[1])
        return date(year, month, day)

    @staticmethod
    def latest_bookable_date(today: date) -> date:
        return SlotCalendar.add_months(today, config.MAX_ADVANCE_MONTHS)

    @staticmethod
    def slot_times(
        opening: str = config.OPENING_TIME, closing: str = config.CLOSING_TIME
    ) -> list[str]:
        """Every 30-minute boundary from opening to closing inclusive."""
        return [
            SlotCalendar.format_minutes(m)
            for m in range(
                SlotCalendar.to_minutes(opening),
                SlotCalendar.to_minutes(closing) + 1,
                config.SLOT_MINUTES,
            )
        ]
