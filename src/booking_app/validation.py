"""Booking input validation (BR-08 to BR-14). Messages say what the user must fix."""

import calendar
import re
from datetime import date, datetime

from booking_app import config

_ID_PATTERN = re.compile(r"(STU|STF|MGR)\d{6}")


class ValidationError(Exception):
    def __init__(self, messages: list[str]):
        super().__init__("; ".join(messages))
        self.messages = messages


def to_minutes(value: str) -> int:
    hours, minutes = value.split(":")
    return int(hours) * 60 + int(minutes)


def format_minutes(total: int) -> str:
    return f"{total // 60:02d}:{total % 60:02d}"


def add_months(start: date, months: int) -> date:
    """Calendar-month arithmetic; clamps to the target month's last day."""
    month_index = start.month - 1 + months
    year = start.year + month_index // 12
    month = month_index % 12 + 1
    day = min(start.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def latest_bookable_date(today: date) -> date:
    return add_months(today, config.MAX_ADVANCE_MONTHS)


def slot_times(
    opening: str = config.OPENING_TIME, closing: str = config.CLOSING_TIME
) -> list[str]:
    """Every 30-minute boundary from opening to closing inclusive."""
    return [
        format_minutes(m)
        for m in range(to_minutes(opening), to_minutes(closing) + 1, config.SLOT_MINUTES)
    ]


def date_errors(booking_date: date, today: date) -> list[str]:
    latest = latest_bookable_date(today)
    if booking_date < today:
        return [f"Choose a date from today ({today:%d/%b/%Y}) onwards."]
    if booking_date > latest:
        return [f"Choose a date no later than {latest:%d/%b/%Y} (six months ahead)."]
    return []


def time_errors(start_time: str, end_time: str) -> list[str]:
    errors: list[str] = []
    try:
        start, end = to_minutes(start_time), to_minutes(end_time)
    except (ValueError, AttributeError):
        return ["Enter start and end times as HH:MM."]
    if start % config.SLOT_MINUTES or end % config.SLOT_MINUTES:
        errors.append("Start and end times must be on the hour or half hour (:00 or :30).")
    opening, closing = to_minutes(config.OPENING_TIME), to_minutes(config.CLOSING_TIME)
    if start < opening or end > closing:
        errors.append(
            f"Book within opening hours: start at or after {config.OPENING_TIME} "
            f"and finish by {config.CLOSING_TIME}."
        )
    if end <= start:
        errors.append("The end time must be later than the start time.")
    else:
        duration = end - start
        if duration < config.MIN_BOOKING_MINUTES:
            errors.append(f"Book for at least {config.MIN_BOOKING_MINUTES} minutes.")
        if duration > config.MAX_BOOKING_MINUTES:
            errors.append(
                f"Book for no more than {config.MAX_BOOKING_MINUTES // 60} hours; "
                "make a second booking for longer use."
            )
    return errors


def past_time_errors(booking_date: date, start_time: str, now: datetime) -> list[str]:
    """A booking for today must not start at a time that has already passed."""
    if booking_date == now.date() and to_minutes(start_time) < now.hour * 60 + now.minute:
        return [f"{start_time} today has already passed. Choose a later start time."]
    return []


def institutional_id_error(code: str) -> str | None:
    """BR-15: STU, STF or MGR followed by six digits."""
    if not _ID_PATTERN.fullmatch(code.strip().upper()):
        return "Enter an ID made of STU, STF or MGR followed by six digits, e.g. STU000001."
    return None


def merge_intervals(intervals: list[tuple[str, str]]) -> list[tuple[str, str]]:
    merged: list[list[int]] = []
    for start, end in sorted((to_minutes(s), to_minutes(e)) for s, e in intervals):
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return [(format_minutes(s), format_minutes(e)) for s, e in merged]


def free_start_times(
    busy: list[tuple[str, str]], earliest: str | None = None
) -> list[str]:
    """Start times where at least one 30-minute slot is free."""
    busy_m = [(to_minutes(s), to_minutes(e)) for s, e in busy]
    floor = to_minutes(earliest) if earliest else 0
    result = []
    for time_text in slot_times()[:-1]:
        start = to_minutes(time_text)
        end = start + config.SLOT_MINUTES
        if start >= floor and not any(start < b_end and end > b_start for b_start, b_end in busy_m):
            result.append(time_text)
    return result


def free_end_times(start_time: str, busy: list[tuple[str, str]]) -> list[str]:
    """End times from start + 30 min up to the next booking, closing time or 4 hours."""
    start = to_minutes(start_time)
    limit = min(
        to_minutes(config.CLOSING_TIME),
        start + config.MAX_BOOKING_MINUTES,
        *(to_minutes(s) for s, _ in busy if to_minutes(s) >= start),
    )
    return [
        format_minutes(m)
        for m in range(start + config.MIN_BOOKING_MINUTES, limit + 1, config.SLOT_MINUTES)
    ]


def clean_reason(reason: str | None) -> str:
    return (reason or "").strip()


def reason_errors(reason: str | None) -> list[str]:
    cleaned = clean_reason(reason)
    if not cleaned:
        return ["Enter a reason for the booking."]
    if len(cleaned) > config.REASON_MAX_LENGTH:
        return [
            f"Shorten the reason to {config.REASON_MAX_LENGTH} characters or fewer "
            f"(it is {len(cleaned)})."
        ]
    return []
