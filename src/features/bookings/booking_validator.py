"""Booking input validation (BR-08 to BR-14). Messages say what the user must fix."""

import re
from datetime import date, datetime

import config
from features.bookings.slot_calendar import SlotCalendar

_ID_PATTERN = re.compile(r"(STU|STF|MGR)\d{6}")


class BookingValidator:
    @staticmethod
    def date_errors(booking_date: date, today: date) -> list[str]:
        latest = SlotCalendar.latest_bookable_date(today)
        if booking_date < today:
            return [f"Choose a date from today ({today:%d/%b/%Y}) onwards."]
        if booking_date > latest:
            return [f"Choose a date no later than {latest:%d/%b/%Y} (six months ahead)."]
        return []

    @staticmethod
    def time_errors(start_time: str, end_time: str) -> list[str]:
        errors: list[str] = []
        try:
            start, end = SlotCalendar.to_minutes(start_time), SlotCalendar.to_minutes(end_time)
        except (ValueError, AttributeError):
            return ["Enter start and end times as HH:MM."]
        if start % config.SLOT_MINUTES or end % config.SLOT_MINUTES:
            errors.append("Start and end times must be on the hour or half hour (:00 or :30).")
        opening, closing = (
            SlotCalendar.to_minutes(config.OPENING_TIME),
            SlotCalendar.to_minutes(config.CLOSING_TIME),
        )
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

    @staticmethod
    def past_time_errors(booking_date: date, start_time: str, now: datetime) -> list[str]:
        """A booking for today must not start at a time that has already passed."""
        if (
            booking_date == now.date()
            and SlotCalendar.to_minutes(start_time) < now.hour * 60 + now.minute
        ):
            return [f"{start_time} today has already passed. Choose a later start time."]
        return []

    @staticmethod
    def institutional_id_error(code: str) -> str | None:
        """BR-15: STU, STF or MGR followed by six digits."""
        if not _ID_PATTERN.fullmatch(code.strip().upper()):
            return "Enter an ID made of STU, STF or MGR followed by six digits, e.g. STU000001."
        return None

    @staticmethod
    def clean_reason(reason: str | None) -> str:
        return (reason or "").strip()

    @staticmethod
    def reason_errors(reason: str | None) -> list[str]:
        cleaned = BookingValidator.clean_reason(reason)
        if not cleaned:
            return ["Enter a reason for the booking."]
        if len(cleaned) > config.REASON_MAX_LENGTH:
            return [
                f"Shorten the reason to {config.REASON_MAX_LENGTH} characters or fewer "
                f"(it is {len(cleaned)})."
            ]
        return []
